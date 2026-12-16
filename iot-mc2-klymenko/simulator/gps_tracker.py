import json
import logging
import os
import threading
import time

import paho.mqtt.client as mqtt

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("forklift-gps")

BASE_TOPIC = "iiot/workshop/machine01/forklift"
ZONE_CENTER = (50.4501, 30.5234)
OUTSIDE = (50.4520, 30.5234)
APPROACH = (50.4510, 30.5234)
INSIDE = ZONE_CENTER
EXIT = (50.4516, 30.5242)
ROUTE = [OUTSIDE, APPROACH, INSIDE, INSIDE, INSIDE, EXIT, OUTSIDE, OUTSIDE]
INTERVAL_SECONDS = float(os.getenv("GPS_INTERVAL_SECONDS", "3"))


class Tracker:
    def __init__(self):
        self.lock = threading.Lock()
        self.index = 0
        self.override = None
        self.override_until = 0.0
        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="mc2-forklift-gps",
            protocol=mqtt.MQTTv311,
        )
        self.client.username_pw_set(
            os.environ["MQTT_USERNAME"],
            os.environ["MQTT_PASSWORD"],
        )
        self.client.will_set(f"{BASE_TOPIC}/status", "offline", qos=1, retain=True)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.subscribe(f"{BASE_TOPIC}/command", qos=1)
            client.publish(f"{BASE_TOPIC}/status", "online", qos=1, retain=True)
            log.info("GPS tracker connected")

    def on_message(self, client, userdata, message):
        command = message.payload.decode("utf-8", errors="replace").strip().upper()
        with self.lock:
            if command == "ARRIVE":
                self.override = INSIDE
                self.override_until = time.monotonic() + 20
            elif command == "DEPART":
                self.override = OUTSIDE
                self.override_until = time.monotonic() + 20
        log.info("GPS demo command received: %s", command)

    def connect(self):
        self.client.connect(os.getenv("MQTT_HOST", "mqtt-broker"), 1883, keepalive=30)
        self.client.loop_start()
        self.client.publish(f"{BASE_TOPIC}/status", "online", qos=1, retain=True)

    def run(self):
        while True:
            with self.lock:
                now = time.monotonic()
                if self.override is not None and now < self.override_until:
                    latitude, longitude = self.override
                else:
                    self.override = None
                    latitude, longitude = ROUTE[self.index]
                    self.index = (self.index + 1) % len(ROUTE)
            payload = {
                "latitude": latitude,
                "longitude": longitude,
                "speed_kmh": 4.0 if (latitude, longitude) != INSIDE else 0.0,
                "timestamp": int(time.time()),
            }
            self.client.publish(
                f"{BASE_TOPIC}/telemetry",
                json.dumps(payload, separators=(",", ":")),
                qos=1,
                retain=True,
            )
            log.info("Published forklift position: %.6f, %.6f", latitude, longitude)
            time.sleep(INTERVAL_SECONDS)


def main():
    tracker = Tracker()
    tracker.connect()
    try:
        tracker.run()
    finally:
        tracker.client.publish(f"{BASE_TOPIC}/status", "offline", qos=1, retain=True)
        tracker.client.loop_stop()
        tracker.client.disconnect()


if __name__ == "__main__":
    main()
