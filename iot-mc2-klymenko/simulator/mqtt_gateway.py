import argparse
import json
import logging
import os
import time

import paho.mqtt.client as mqtt
from pymodbus.client import ModbusTcpClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("mqtt-gateway")

DEVICE = "machine01"
BASE_TOPIC = f"iiot/workshop/{DEVICE}"
MODBUS_HOST = os.getenv("MODBUS_HOST", "machine-simulator")
MODBUS_PORT = int(os.getenv("MODBUS_PORT", "5020"))
MQTT_HOST = os.getenv("MQTT_HOST", "mqtt-broker")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
PUBLISH_INTERVAL = float(os.getenv("PUBLISH_INTERVAL", "2"))


def decode_registers(registers):
    parts_count = (registers[3] << 16) | registers[4]
    states = {0: "IDLE", 1: "RUN", 2: "FAULT"}
    towers = {0: "GREEN", 1: "YELLOW", 2: "RED"}
    return {
        "vibration": registers[0] * 0.1,
        "bearing_temperature": registers[1] * 0.1,
        "motor_current": registers[2] * 0.01,
        "parts_count": parts_count,
        "machine_state": states.get(registers[5], "UNKNOWN"),
        "signal_tower": towers.get(registers[6], "UNKNOWN"),
        "emergency_stop": bool(registers[7]),
    }


def mqtt_client():
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="mc2-modbus-gateway",
        protocol=mqtt.MQTTv311,
    )
    client.username_pw_set(os.environ["MQTT_USERNAME"], os.environ["MQTT_PASSWORD"])
    client.will_set(f"{BASE_TOPIC}/gateway/status", "offline", qos=1, retain=True)
    client.connect(MQTT_HOST, MQTT_PORT, keepalive=30)
    client.loop_start()
    client.publish(f"{BASE_TOPIC}/gateway/status", "online", qos=1, retain=True)
    return client


def main():
    parser = argparse.ArgumentParser(description="Modbus TCP to MQTT gateway")
    parser.add_argument("--once", action="store_true", help="Publish one sample and exit")
    args = parser.parse_args()

    client = mqtt_client()
    modbus = ModbusTcpClient(MODBUS_HOST, port=MODBUS_PORT, timeout=3)
    if not modbus.connect():
        client.loop_stop()
        client.disconnect()
        raise RuntimeError(f"Cannot connect to Modbus server at {MODBUS_HOST}:{MODBUS_PORT}")

    try:
        while True:
            response = modbus.read_holding_registers(address=0, count=8)
            if response.isError():
                log.error("Modbus read failed: %s", response)
            else:
                data = decode_registers(response.registers)
                timestamp = int(time.time())
                for field, value in data.items():
                    units = {
                        "vibration": "mm/s",
                        "bearing_temperature": "C",
                        "motor_current": "A",
                        "parts_count": "pcs",
                        "machine_state": "code",
                        "signal_tower": "code",
                        "emergency_stop": "bool",
                    }
                    payload = {
                        "value": value,
                        "unit": units[field],
                        "ts": timestamp,
                    }
                    topic = f"{BASE_TOPIC}/raw/{field}/telemetry"
                    info = client.publish(
                        topic,
                        json.dumps(payload, separators=(",", ":")),
                        qos=1,
                        retain=False,
                    )
                    if info.rc != mqtt.MQTT_ERR_SUCCESS:
                        log.error("MQTT publish failed for %s: rc=%s", field, info.rc)
                log.info("Published raw machine telemetry: %s", data)
            if args.once:
                break
            time.sleep(PUBLISH_INTERVAL)
    finally:
        modbus.close()
        client.publish(f"{BASE_TOPIC}/gateway/status", "offline", qos=1, retain=True)
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
