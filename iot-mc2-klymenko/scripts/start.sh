#!/bin/sh
set -eu

PROJECT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$PROJECT_DIR"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is required. Install and start Docker Desktop, then retry." >&2
  exit 1
fi

if [ ! -f .env ]; then
  if ! command -v openssl >/dev/null 2>&1; then
    echo "OpenSSL is required to create a local MQTT password." >&2
    exit 1
  fi
  MQTT_PASSWORD="$(openssl rand -hex 24)"
  umask 077
  printf 'MQTT_USERNAME=iot_mc2\nMQTT_PASSWORD=%s\n' "$MQTT_PASSWORD" > .env
  unset MQTT_PASSWORD
  echo "Created a private .env file with a random MQTT password."
fi

if ! grep -Eq '^MQTT_USERNAME=.+$' .env || ! grep -Eq '^MQTT_PASSWORD=.{16,}$' .env; then
  echo "Set MQTT_USERNAME and an MQTT_PASSWORD of at least 16 characters in .env." >&2
  exit 1
fi

docker compose up -d --build
echo "openHAB will be available at http://localhost:18082 after its first startup."
