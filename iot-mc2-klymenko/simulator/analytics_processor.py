import json
import logging
import math
import os
import statistics
import time
from collections import deque

import paho.mqtt.client as mqtt

from simulator.analytics import (
    FAILURE_THRESHOLD_MM_S,
    decode_payload,
    linear_slope_per_minute,
    time_to_failure_minutes,
    validate_measurement,
    z_score_against_history,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("analytics-processor")

BASE_TOPIC = "iiot/workshop/machine01"
RAW_FILTER = f"{BASE_TOPIC}/raw/+/telemetry"
COMMAND_TOPIC = f"{BASE_TOPIC}/simulator/command"
WINDOW_SIZE = 30
ANOMALY_SIGMA = 3.0


class AnalyticsProcessor:
    def __init__(self):
        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="mc2-analytics-processor",
            protocol=mqtt.MQTTv311,
        )
        self.client.username_pw_set(
            os.environ["MQTT_USERNAME"],
            os.environ["MQTT_PASSWORD"],
        )
        self.client.will_set(f"{BASE_TOPIC}/analytics/status", "offline", qos=1, retain=True)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.histories = {
            "vibration": deque(maxlen=WINDOW_SIZE),
            "bearing_temperature": deque(maxlen=WINDOW_SIZE),
        }
        self.invalid_count = 0
        self.anomaly_latched = False
        self.client.connect(os.getenv("MQTT_HOST", "mqtt-broker"), 1883, keepalive=30)

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.subscribe([(RAW_FILTER, 1), (COMMAND_TOPIC, 1)])
            client.publish(f"{BASE_TOPIC}/analytics/status", "online", qos=1, retain=True)
            client.publish(f"{BASE_TOPIC}/diagnostics/invalid_samples", "0", qos=1, retain=True)
            log.info("Connected and subscribed to raw measurements")

    def publish_diagnostic(self, reason):
        self.invalid_count += 1
        self.client.publish(
            f"{BASE_TOPIC}/diagnostics/invalid_samples",
            str(self.invalid_count),
            qos=1,
            retain=True,
        )
        self.client.publish(
            f"{BASE_TOPIC}/diagnostics/last_reject",
            reason,
            qos=1,
            retain=True,
        )
        log.warning("Rejected sample #%d: %s", self.invalid_count, reason)

    def on_message(self, client, userdata, message):
        if message.topic == COMMAND_TOPIC:
            command = message.payload.decode("utf-8", errors="replace").strip().upper()
            if command == "ACKNOWLEDGE":
                self.anomaly_latched = False
                self.client.publish(f"{BASE_TOPIC}/analytics/anomaly/active", "OFF", qos=1, retain=True)
                self.client.publish(
                    f"{BASE_TOPIC}/analytics/anomaly/message",
                    "Тривогу підтверджено оператором",
                    qos=1,
                    retain=True,
                )
            elif command == "TEST_MISSING":
                _, reason = validate_measurement("vibration", {"unit": "mm/s", "ts": int(time.time())})
                self.publish_diagnostic(reason or "Некоректне вимірювання")
            return

        field = message.topic.split("/")[4]
        decoded, reason = decode_payload(message.payload)
        if decoded is None:
            self.publish_diagnostic(reason or "Некоректне повідомлення")
            return
        value, reason = validate_measurement(field, decoded)
        if value is None:
            self.publish_diagnostic(reason or "Некоректне значення")
            return

        forwarded = dict(decoded)
        forwarded["value"] = value
        forwarded["validated"] = True
        self.client.publish(
            f"{BASE_TOPIC}/accepted/{field}/telemetry",
            json.dumps(forwarded, separators=(",", ":")),
            qos=1,
            retain=False,
        )
        if field in self.histories:
            self.process_valid_measurement(field, value, float(decoded["ts"]))

    def process_valid_measurement(self, field, value, timestamp):
        history = self.histories[field]
        anomaly = False
        z_score = 0.0
        rolling_mean = value
        rolling_stddev = 0.0
        if field == "vibration":
            prior_values = [point[1] for point in history]
            z_score, rolling_mean, rolling_stddev, anomaly = z_score_against_history(
                value,
                prior_values,
                minimum_samples=10,
                sigma_limit=ANOMALY_SIGMA,
            )
        history.append((timestamp, value))

        if field == "vibration":
            points = list(history)
            values = [point[1] for point in points]
            if values:
                rolling_mean = statistics.fmean(values)
                rolling_stddev = statistics.pstdev(values) if len(values) > 1 else 0.0
            slope = linear_slope_per_minute(points)
            eta = time_to_failure_minutes(value, slope)
            trend_status = "Зростає" if slope > 0.05 else "Стабільна"
            if value >= FAILURE_THRESHOLD_MM_S:
                trend_status = "Критичний поріг перевищено"
            trend = {
                "rolling_mean": round(rolling_mean, 3),
                "rolling_stddev": round(rolling_stddev, 3),
                "z_score": round(z_score, 3),
                "slope_mm_s_per_min": round(slope, 3),
                "time_to_threshold_min": round(eta, 2) if eta is not None else None,
                "trend_status": trend_status,
                "sample_count": len(history),
                "timestamp": int(time.time()),
            }
            self.client.publish(
                f"{BASE_TOPIC}/analytics/trend",
                json.dumps(trend, ensure_ascii=False, separators=(",", ":")),
                qos=1,
                retain=True,
            )
            if anomaly:
                self.anomaly_latched = True
                message = (
                    f"Аномалія вібрації: z-score {z_score:.2f}, "
                    f"значення {value:.2f} мм/с"
                )
                self.client.publish(
                    f"{BASE_TOPIC}/analytics/anomaly/message",
                    message,
                    qos=1,
                    retain=True,
                )
                log.warning(message)
            self.client.publish(
                f"{BASE_TOPIC}/analytics/anomaly/active",
                "ON" if self.anomaly_latched else "OFF",
                qos=1,
                retain=True,
            )


def main():
    processor = AnalyticsProcessor()
    processor.client.loop_forever()


if __name__ == "__main__":
    main()
