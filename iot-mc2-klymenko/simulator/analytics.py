"""Pure functions used by the telemetry validator and trend analyzer."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable


MEASUREMENT_LIMITS = {
    "vibration": (0.0, 50.0, "mm/s"),
    "bearing_temperature": (-20.0, 150.0, "C"),
    "motor_current": (0.0, 100.0, "A"),
    "parts_count": (0.0, 4_294_967_295.0, "pcs"),
}

ENUM_MEASUREMENTS = {
    "machine_state": ({"IDLE", "RUN", "FAULT"}, "code"),
    "signal_tower": ({"GREEN", "YELLOW", "RED"}, "code"),
}

FAILURE_THRESHOLD_MM_S = 7.1


def decode_payload(payload: bytes | str) -> tuple[dict | None, str | None]:
    """Decode a JSON measurement and reject malformed or incomplete records."""
    try:
        decoded = json.loads(payload)
    except (TypeError, ValueError, UnicodeDecodeError):
        return None, "Некоректний JSON"
    if not isinstance(decoded, dict):
        return None, "Повідомлення має бути JSON-об'єктом"
    if "value" not in decoded or decoded["value"] is None:
        return None, "У повідомленні немає числового поля value"
    if "unit" not in decoded or "ts" not in decoded:
        return None, "Відсутні обов'язкові поля unit або ts"
    return decoded, None


def validate_measurement(field: str, payload: dict) -> tuple[float | str | bool | None, str | None]:
    """Validate required numeric fields and their physical bounds."""
    if not isinstance(payload, dict) or "value" not in payload:
        return None, "Відсутнє поле value"
    if field in ENUM_MEASUREMENTS:
        allowed, expected_unit = ENUM_MEASUREMENTS[field]
        value = payload.get("value")
        if payload.get("unit") != expected_unit or value not in allowed:
            return None, f"Некоректне значення для {field}"
        return str(value), None
    if field == "emergency_stop":
        if payload.get("unit") != "bool":
            return None, "Очікується одиниця вимірювання bool"
        value = payload.get("value")
        if isinstance(value, bool):
            return value, None
        if value in (0, 1):
            return bool(value), None
        return None, "Некоректне значення аварійної зупинки"
    if field not in MEASUREMENT_LIMITS:
        return None, f"Невідомий параметр: {field}"
    if payload.get("value") is None or isinstance(payload.get("value"), bool):
        return None, "Значення не є числом"
    try:
        value = float(payload["value"])
    except (TypeError, ValueError):
        return None, "Значення не є числом"
    if not math.isfinite(value):
        return None, "Значення не є скінченним числом"
    lower, upper, expected_unit = MEASUREMENT_LIMITS[field]
    if payload.get("unit") != expected_unit:
        return None, f"Очікується одиниця вимірювання {expected_unit}"
    if value < lower or value > upper:
        return None, f"Значення {value:g} поза фізичним діапазоном {lower:g}..{upper:g}"
    return value, None


def linear_slope_per_minute(samples: Iterable[tuple[float, float]]) -> float:
    """Return a least-squares trend slope in measurement units per minute."""
    points = list(samples)
    if len(points) < 3:
        return 0.0
    times = [point[0] for point in points]
    values = [point[1] for point in points]
    mean_t = sum(times) / len(times)
    mean_v = sum(values) / len(values)
    denominator = sum((t - mean_t) ** 2 for t in times)
    if denominator <= 0:
        return 0.0
    slope_per_second = sum(
        (t - mean_t) * (v - mean_v) for t, v in points
    ) / denominator
    return slope_per_second * 60.0


def z_score_against_history(
    value: float,
    prior_values: Iterable[float],
    minimum_samples: int = 10,
    sigma_limit: float = 3.0,
    minimum_sigma: float = 0.05,
) -> tuple[float, float, float, bool]:
    """Compare a reading with the prior window and flag a statistical outlier."""
    values = list(prior_values)
    if len(values) < minimum_samples:
        mean = sum(values) / len(values) if values else value
        return 0.0, mean, 0.0, False
    mean = sum(values) / len(values)
    variance = sum((sample - mean) ** 2 for sample in values) / len(values)
    standard_deviation = math.sqrt(variance)
    z_score = (value - mean) / max(standard_deviation, minimum_sigma)
    return z_score, mean, standard_deviation, abs(z_score) > sigma_limit


def time_to_failure_minutes(value: float, slope_per_minute: float) -> float | None:
    """Estimate time to the MC1 vibration threshold only for a rising trend."""
    if value >= FAILURE_THRESHOLD_MM_S:
        return 0.0
    if slope_per_minute <= 0.05:
        return None
    return (FAILURE_THRESHOLD_MM_S - value) / slope_per_minute


def geofence_distance_m(
    latitude: float,
    longitude: float,
    center_latitude: float,
    center_longitude: float,
) -> float:
    """Compute distance between two WGS84 coordinates using haversine."""
    earth_radius_m = 6_371_000.0
    lat1 = math.radians(latitude)
    lat2 = math.radians(center_latitude)
    delta_lat = math.radians(center_latitude - latitude)
    delta_lon = math.radians(center_longitude - longitude)
    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return earth_radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
