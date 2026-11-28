"""Geofence zones (circle or polygon) and per-vehicle enter/exit tracking."""
from __future__ import annotations

import json
import math
from typing import Dict, List, Optional, Tuple

DEFAULT_ZONES = [
    {"id": "ops-area", "name": "Bengaluru Operating Area", "kind": "allowed",
     "shape": "circle", "center": [12.9716, 77.5946], "radius_m": 7000},
    {"id": "school-zone", "name": "Cubbon Park School Zone", "kind": "restricted",
     "shape": "circle", "center": [12.9763, 77.5929], "radius_m": 600},
    {"id": "no-go-east", "name": "Old Airport Rd No-Go", "kind": "restricted",
     "shape": "polygon",
     "points": [[12.962, 77.636], [12.962, 77.648], [12.953, 77.648], [12.953, 77.636]]},
]


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _in_polygon(lat: float, lon: float, pts: List[List[float]]) -> bool:
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        yi, xi = pts[i]
        yj, xj = pts[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class Zone:
    def __init__(self, d: dict):
        self.id: str = d["id"]
        self.name: str = d.get("name", d["id"])
        self.kind: str = d.get("kind", "restricted")  # restricted: entering is bad; allowed: leaving is bad
        if self.kind not in ("restricted", "allowed"):
            raise ValueError("zone kind must be 'restricted' or 'allowed': %s" % self.id)
        self.shape: str = d.get("shape", "circle")
        self.center: Optional[Tuple[float, float]] = tuple(d["center"]) if "center" in d else None
        self.radius_m: float = float(d.get("radius_m", 0))
        self.points: List[List[float]] = d.get("points", [])
        self.raw = d

    def contains(self, lat: float, lon: float) -> bool:
        if self.shape == "circle":
            return haversine_m(lat, lon, self.center[0], self.center[1]) <= self.radius_m
        return _in_polygon(lat, lon, self.points)


def load_zones(path: str = "") -> List[Zone]:
    data = DEFAULT_ZONES
    if path:
        with open(path) as fh:
            data = json.load(fh)
    return [Zone(z) for z in data]


class GeofenceTracker:
    """Remembers which zones each vehicle is inside; reports enter/exit transitions."""

    def __init__(self, zones: List[Zone]):
        self.zones = zones
        self._inside: Dict[str, Dict[str, bool]] = {}

    def update(self, device: str, lat: float, lon: float) -> Tuple[List[dict], List[str]]:
        """Returns (transitions, zone_ids_currently_inside).

        The first sighting of a vehicle only sets state for 'restricted' zones' enter and
        'allowed' zones' exit when the vehicle is already in violation, so a vehicle that
        starts outside the ops area is still flagged once.
        """
        prev = self._inside.get(device)
        state: Dict[str, bool] = {}
        transitions: List[dict] = []
        for z in self.zones:
            now_in = z.contains(lat, lon)
            state[z.id] = now_in
            was_in = prev[z.id] if prev is not None else (True if z.kind == "allowed" else False)
            if now_in and not was_in:
                transitions.append({"zone": z, "event": "enter"})
            elif was_in and not now_in:
                transitions.append({"zone": z, "event": "exit"})
        self._inside[device] = state
        return transitions, [zid for zid, v in state.items() if v]
