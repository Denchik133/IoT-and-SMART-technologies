"""Consume bus telemetry and publish retained predictions for each stop."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

from common.route import Route

ROOT = os.environ.get("MQTT_ROOT", "transport").strip("/")
HOST = os.environ.get("MQTT_HOST", "localhost")
PORT = int(os.environ.get("MQTT_PORT", "1883"))
EXPECTED_SPEED = float(os.environ.get("EXPECTED_SPEED_MPS", "8.5"))
DWELL_ESTIMATE = int(os.environ.get("DWELL_ESTIMATE_SECONDS", "20"))
ROUTE = Route()
STATES: dict[str, dict] = {}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def arrival_candidates(progress_m: float, direction: int, doors_open: bool, dwell_remaining: int,
                       speed_mps: float, stop_id: str) -> tuple[float, bool]:
    """Return the earliest cycle ETA and whether the vehicle is currently at the stop."""
    cycle_length = ROUTE.length_m * 2.0
    current = progress_m if direction > 0 else cycle_length - progress_m
    current %= cycle_length
    stop = next(stop for stop in ROUTE.stops if stop.stop_id == stop_id)
    occurrence = stop.progress_m if direction > 0 else cycle_length - stop.progress_m
    # Each physical stop is visited once in each direction during the closed shuttle cycle.
    candidates = [occurrence, (cycle_length - occurrence) % cycle_length]
    candidates = sorted(set(round(value, 3) for value in candidates))
    at_stop = doors_open and min(abs((current - value + cycle_length / 2) % cycle_length - cycle_length / 2)
                                 for value in candidates) <= 1.0
    if at_stop:
        return 0.0, True
    future = [value for value in candidates if value > current + 0.5]
    target = min(future) if future else min(candidates) + cycle_length
    distance = target - current

    stop_occurrences: list[tuple[float, str]] = []
    for route_stop in ROUTE.stops:
        forward = route_stop.progress_m
        reverse = (cycle_length - forward) % cycle_length
        stop_occurrences.append((forward, route_stop.stop_id))
        if abs(reverse - forward) > 0.5:
            stop_occurrences.append((reverse, route_stop.stop_id))
    intermediate = 0
    for position, _ in stop_occurrences:
        ahead = position
        while ahead <= current + 0.5:
            ahead += cycle_length
        if ahead < target - 0.5:
            intermediate += 1
    current_dwell = max(0, dwell_remaining) if doors_open else 0
    effective_speed = max(3.0, min(15.0, speed_mps or EXPECTED_SPEED))
    seconds = distance / effective_speed + intermediate * DWELL_ESTIMATE + current_dwell
    return seconds, False


def publish_arrivals(client: mqtt.Client) -> None:
    now = utc_now()
    active = [state for state in STATES.values() if state.get("status") == "online" and state.get("telemetry")]
    for stop in ROUTE.stops:
        arrivals = []
        for state in active:
            telemetry = state["telemetry"]
            eta, at_stop = arrival_candidates(
                float(telemetry["progress_m"]), int(telemetry.get("direction", 1)),
                bool(telemetry.get("doors_open", False)), int(telemetry.get("dwell_seconds_remaining", 0)),
                float(telemetry.get("speed_mps", EXPECTED_SPEED)), stop.stop_id,
            )
            arrivals.append({
                "vehicle_id": telemetry["vehicle_id"],
                "eta_seconds": round(eta),
                "eta": now if at_stop else None,
                "state": "at_stop" if at_stop else "en_route",
                "direction": "to_radunska" if int(telemetry.get("direction", 1)) > 0 else "to_railway",
            })
        arrivals.sort(key=lambda item: item["eta_seconds"])
        payload = {
            "route_id": ROUTE.route_id,
            "stop_id": stop.stop_id,
            "stop_name": stop.name,
            "generated_at": now,
            "arrivals": arrivals,
        }
        client.publish(f"{ROOT}/stops/{stop.stop_id}/arrivals", json.dumps(payload, ensure_ascii=False), qos=1, retain=True)


def on_connect(client, userdata, flags, reason_code, properties) -> None:
    if reason_code == 0:
        client.subscribe([(f"{ROOT}/+/telemetry", 1), (f"{ROOT}/+/status", 1)])
        print(f"[ETA] connected to {HOST}:{PORT}; subscribed to {ROOT}/+/telemetry and {ROOT}/+/status", flush=True)


def on_message(client, userdata, message) -> None:
    try:
        data = json.loads(message.payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        print(f"[ETA] ignored invalid JSON on {message.topic}", flush=True)
        return
    parts = message.topic.split("/")
    if len(parts) != 3:
        return
    vehicle_id = parts[1]
    state = STATES.setdefault(vehicle_id, {"status": "unknown", "telemetry": None})
    if parts[2] == "status":
        state["status"] = data.get("status", "unknown")
        state["status_seen_at"] = utc_now()
        print(f"[STATUS] {vehicle_id}: {state['status']}", flush=True)
        publish_arrivals(client)
    elif parts[2] == "telemetry":
        if not all(key in data for key in ("vehicle_id", "timestamp", "lat", "lon", "speed_mps", "progress_m")):
            print(f"[ETA] ignored incomplete telemetry from {vehicle_id}", flush=True)
            return
        state["telemetry"] = data
        state["status"] = "online"
        publish_arrivals(client)


def main() -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="route-114-eta-processor")
    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.connect(HOST, PORT, keepalive=30)
    print(f"[ETA] route {ROUTE.route_id}: {len(ROUTE.stops)} stops, {ROUTE.length_m:.0f} m one-way", flush=True)
    client.loop_forever(retry_first_connection=True)


if __name__ == "__main__":
    main()
