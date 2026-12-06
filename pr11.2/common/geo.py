"""Geographic calculations used by the route simulator."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

Coordinate = tuple[float, float]  # latitude, longitude
EARTH_RADIUS_M = 6_371_000.0


def haversine_m(a: Coordinate, b: Coordinate) -> float:
    """Return great-circle distance between two WGS84 points in metres."""
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def bearing_deg(a: Coordinate, b: Coordinate) -> float:
    """Return initial bearing from a to b, clockwise from true north."""
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlon = lon2 - lon1
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def square_geofence(center: Coordinate, half_side_m: float = 40.0) -> tuple[Coordinate, ...]:
    """Build a small rectangular stop geofence in latitude/longitude."""
    lat, lon = center
    lat_delta = half_side_m / 111_320.0
    lon_delta = half_side_m / (111_320.0 * max(0.1, math.cos(math.radians(lat))))
    return (
        (lat - lat_delta, lon - lon_delta),
        (lat - lat_delta, lon + lon_delta),
        (lat + lat_delta, lon + lon_delta),
        (lat + lat_delta, lon - lon_delta),
    )


def point_in_polygon(point: Coordinate, polygon: Sequence[Coordinate]) -> bool:
    """Ray-casting point-in-polygon check for a small local geofence."""
    lat, lon = point
    inside = False
    j = len(polygon) - 1
    for i, (yi, xi) in enumerate(polygon):
        yj, xj = polygon[j]
        crosses = (yi > lat) != (yj > lat)
        if crosses:
            edge_x = (xj - xi) * (lat - yi) / (yj - yi) + xi
            if lon < edge_x:
                inside = not inside
        j = i
    return inside


def interpolate(a: Coordinate, b: Coordinate, fraction: float) -> Coordinate:
    fraction = max(0.0, min(1.0, fraction))
    return (a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction)
