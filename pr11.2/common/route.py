"""Load the GTFS-compatible stop list and simplified route shape."""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass
from pathlib import Path

from common.geo import Coordinate, haversine_m, interpolate


@dataclass(frozen=True)
class Stop:
    stop_id: str
    name: str
    lat: float
    lon: float
    progress_m: float


class Route:
    def __init__(self, data_dir: str | Path | None = None) -> None:
        base = Path(data_dir or os.environ.get("ROUTE_DATA_DIR", "data"))
        raw_shape = json.loads((base / "shape.json").read_text(encoding="utf-8"))
        self.route_id = raw_shape["route_id"]
        self.points: list[Coordinate] = [(float(p["lat"]), float(p["lon"])) for p in raw_shape["points"]]
        if len(self.points) < 2:
            raise ValueError("Route shape must contain at least two points")
        self.segment_lengths = [haversine_m(a, b) for a, b in zip(self.points, self.points[1:])]
        self.cumulative = [0.0]
        for length in self.segment_lengths:
            self.cumulative.append(self.cumulative[-1] + length)
        self.length_m = self.cumulative[-1]
        with (base / "stops.txt").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.stops = [
            Stop(row["stop_id"], row["stop_name"], float(row["stop_lat"]), float(row["stop_lon"]),
                 self.project((float(row["stop_lat"]), float(row["stop_lon"]))))
            for row in rows
        ]
        self.stops.sort(key=lambda stop: stop.progress_m)

    def project(self, point: Coordinate) -> float:
        """Project a point to the nearest route segment and return distance along it."""
        best_distance = float("inf")
        best_progress = 0.0
        lat_scale = 111_320.0
        lon_scale = 111_320.0 * 0.64  # Kyiv latitude, sufficient for local segment projection
        for i, (a, b) in enumerate(zip(self.points, self.points[1:])):
            ax, ay = a[1] * lon_scale, a[0] * lat_scale
            bx, by = b[1] * lon_scale, b[0] * lat_scale
            px, py = point[1] * lon_scale, point[0] * lat_scale
            dx, dy = bx - ax, by - ay
            denominator = dx * dx + dy * dy
            t = 0.0 if denominator == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denominator))
            projected = (ax + t * dx, ay + t * dy)
            distance = math_hypot(px - projected[0], py - projected[1])
            if distance < best_distance:
                best_distance = distance
                best_progress = self.cumulative[i] + self.segment_lengths[i] * t
        return best_progress

    def location_at(self, progress_m: float) -> Coordinate:
        progress_m = max(0.0, min(self.length_m, progress_m))
        for index, length in enumerate(self.segment_lengths):
            start = self.cumulative[index]
            if progress_m <= start + length or index == len(self.segment_lengths) - 1:
                fraction = 0.0 if length == 0 else (progress_m - start) / length
                return interpolate(self.points[index], self.points[index + 1], fraction)
        return self.points[-1]

    def heading_at(self, progress_m: float, direction: int) -> float:
        from common.geo import bearing_deg

        offset = min(5.0, max(0.5, self.length_m * 0.0001))
        start = max(0.0, min(self.length_m, progress_m))
        end = max(0.0, min(self.length_m, progress_m + direction * offset))
        if end == start:
            start, end = self.location_at(max(0, min(self.length_m, progress_m - direction * offset))), self.location_at(progress_m)
            return bearing_deg(start, end)
        return bearing_deg(self.location_at(start), self.location_at(end))


def math_hypot(x: float, y: float) -> float:
    return (x * x + y * y) ** 0.5
