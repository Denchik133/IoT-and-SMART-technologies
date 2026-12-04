"""Simulate three buses along the Kyiv route 114 stop sequence."""

from __future__ import annotations

import json
import os
import random
import signal
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

from common.geo import bearing_deg, point_in_polygon, square_geofence
from common.route import Route, Stop

ROOT = os.environ.get("MQTT_ROOT", "transport").strip("/")
HOST = os.environ.get("MQTT_HOST", "localhost")
PORT = int(os.environ.get("MQTT_PORT", "1883"))
TICK = float(os.environ.get("TICK_SECONDS", "2"))
BASE_SPEED = float(os.environ.get("BASE_SPEED_MPS", "8.5"))
DWELL_MIN = int(os.environ.get("DWELL_MIN_SECONDS", "10"))
DWELL_MAX = int(os.environ.get("DWELL_MAX_SECONDS", "30"))
ROUTE = Route()
RUNNING = True


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class Vehicle:
    def __init__(self, vehicle_id: str, initial_progress: float, seed: int) -> None:
        self.vehicle_id = vehicle_id
        self.progress_m = initial_progress
        self.direction = 1
        self.dwell_remaining = 0
        self.doors_open = False
        self.active_stop: Stop | None = None
        self.last_position = ROUTE.location_at(initial_progress)
        self.random = random.Random(seed)
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{vehicle_id}")
        will = json.dumps({"vehicle_id": vehicle_id, "status": "offline", "source": "last_will"})
        self.client.will_set(f"{ROOT}/{vehicle_id}/status", will, qos=1, retain=True)
        self.client.on_connect = self.on_connect
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.connect_async(HOST, PORT, keepalive=30)
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code == 0:
            self.publish_status("online", "connect")
            print(f"[BUS] {self.vehicle_id} connected", flush=True)

    def publish_status(self, status: str, source: str) -> None:
        payload = {"vehicle_id": self.vehicle_id, "status": status, "timestamp": utc_now(), "source": source}
        self.client.publish(f"{ROOT}/{self.vehicle_id}/status", json.dumps(payload), qos=1, retain=True)

    def next_stop(self) -> Stop:
        if self.direction > 0:
            upcoming = [stop for stop in ROUTE.stops if stop.progress_m > self.progress_m + 0.5]
            return min(upcoming, key=lambda stop: stop.progress_m) if upcoming else ROUTE.stops[-1]
        upcoming = [stop for stop in ROUTE.stops if stop.progress_m < self.progress_m - 0.5]
        return max(upcoming, key=lambda stop: stop.progress_m) if upcoming else ROUTE.stops[0]

    def publish_event(self, event_type: str, stop: Stop) -> None:
        payload = {
            "event_id": f"{self.vehicle_id}-{int(time.time() * 1000)}-{event_type}",
            "vehicle_id": self.vehicle_id,
            "route_id": ROUTE.route_id,
            "event_type": event_type,
            "stop_id": stop.stop_id,
            "stop_name": stop.name,
            "timestamp": utc_now(),
            "lat": round(self.last_position[0], 6),
            "lon": round(self.last_position[1], 6),
            "doors_open": self.doors_open,
        }
        topic = f"{ROOT}/{self.vehicle_id}/events"
        self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1, retain=False)
        print(f"[EVENT] {self.vehicle_id} {event_type} at {stop.name}", flush=True)

    def begin_stop(self, stop: Stop) -> None:
        self.progress_m = stop.progress_m
        self.last_position = (stop.lat, stop.lon)
        geofence = square_geofence((stop.lat, stop.lon))
        # The arrival event fires only when the position falls inside the stop polygon.
        if point_in_polygon(self.last_position, geofence):
            self.active_stop = stop
            self.doors_open = True
            self.dwell_remaining = self.random.randint(DWELL_MIN, DWELL_MAX)
            self.publish_event("arrived", stop)

    def complete_stop(self) -> None:
        stop = self.active_stop
        if stop is None:
            return
        self.doors_open = False
        self.publish_event("departed", stop)
        if self.direction > 0 and stop.progress_m >= ROUTE.length_m - 1:
            self.direction = -1
        elif self.direction < 0 and stop.progress_m <= 1:
            self.direction = 1
        self.active_stop = None
        self.dwell_remaining = 0

    def tick(self, seconds: float) -> None:
        if self.active_stop is not None:
            self.dwell_remaining = max(0, self.dwell_remaining - int(round(seconds)))
            if self.dwell_remaining == 0:
                self.complete_stop()
        else:
            stop = self.next_stop()
            distance = abs(stop.progress_m - self.progress_m)
            speed = max(5.0, min(13.0, BASE_SPEED + self.random.uniform(-1.5, 1.5)))
            movement = speed * seconds
            if distance <= movement + 1.0:
                self.begin_stop(stop)
                speed = 0.0
            else:
                self.progress_m += self.direction * movement
                self.progress_m = max(0.0, min(ROUTE.length_m, self.progress_m))
                self.last_position = ROUTE.location_at(self.progress_m)
            self.current_speed = speed
        self.publish_telemetry()

    def publish_telemetry(self) -> None:
        location = self.last_position
        following = self.next_stop()
        payload = {
            "vehicle_id": self.vehicle_id,
            "route_id": ROUTE.route_id,
            "timestamp": utc_now(),
            "lat": round(location[0], 6),
            "lon": round(location[1], 6),
            "speed_mps": round(0.0 if self.active_stop else getattr(self, "current_speed", BASE_SPEED), 2),
            "speed_unit": "m/s",
            "heading_deg": round(bearing_deg(location, (following.lat, following.lon)), 1),
            "progress_m": round(self.progress_m, 1),
            "direction": self.direction,
            "next_stop_id": following.stop_id,
            "doors_open": self.doors_open,
            "dwell_seconds_remaining": self.dwell_remaining,
        }
        self.client.publish(f"{ROOT}/{self.vehicle_id}/telemetry", json.dumps(payload, ensure_ascii=False), qos=1, retain=False)

    def close(self) -> None:
        self.publish_status("offline", "graceful_shutdown")
        time.sleep(0.2)
        self.client.disconnect()
        self.client.loop_stop()


def stop_signal(signum, frame) -> None:
    global RUNNING
    RUNNING = False


def main() -> None:
    global RUNNING
    signal.signal(signal.SIGTERM, stop_signal)
    signal.signal(signal.SIGINT, stop_signal)
    spacing = ROUTE.length_m / 12.0
    fleet = [
        Vehicle("bus-114-01", spacing, 11401),
        Vehicle("bus-114-02", spacing * 2.0, 11402),
        Vehicle("bus-114-03", spacing * 3.0, 11403),
    ]
    print(f"[SIM] route {ROUTE.route_id}: {len(ROUTE.stops)} stops, {ROUTE.length_m:.0f} m one-way; fleet=3", flush=True)
    try:
        while RUNNING:
            started = time.monotonic()
            for vehicle in fleet:
                vehicle.tick(TICK)
            delay = max(0.0, TICK - (time.monotonic() - started))
            time.sleep(delay)
    finally:
        for vehicle in fleet:
            vehicle.close()
        print("[SIM] fleet stopped", flush=True)


if __name__ == "__main__":
    main()
