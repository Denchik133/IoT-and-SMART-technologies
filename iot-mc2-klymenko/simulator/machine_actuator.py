import logging
import os

import paho.mqtt.client as mqtt

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("machine-actuator")

BASE_TOPIC = "iiot/workshop/machine01"
SET_TOPIC = f"{BASE_TOPIC}/machine_ready/set"
STATE_TOPIC = f"{BASE_TOPIC}/machine_ready/state"


def main():
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="mc2-machine-ready-actuator",
        protocol=mqtt.MQTTv311,
    )
    client.username_pw_set(
        os.environ["MQTT_USERNAME"],
        os.environ["MQTT_PASSWORD"],
    )
    client.will_set(f"{BASE_TOPIC}/machine_ready/status", "offline", qos=1, retain=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.subscribe(SET_TOPIC, qos=1)
            client.publish(f"{BASE_TOPIC}/machine_ready/status", "online", qos=1, retain=True)
            client.publish(STATE_TOPIC, "OFF", qos=1, retain=True)
            log.info("Ready actuator connected; initial state OFF")

    def on_message(client, userdata, message):
        state = message.payload.decode("utf-8", errors="replace").strip().upper()
        if state not in ("ON", "OFF"):
            log.warning("Ignored unsupported actuator command %s", state)
            return
        client.publish(STATE_TOPIC, state, qos=1, retain=True)
        log.info("Machine readiness state set to %s", state)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(os.getenv("MQTT_HOST", "mqtt-broker"), 1883, keepalive=30)
    client.loop_forever()


if __name__ == "__main__":
    main()
