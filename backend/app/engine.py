"""Fleet intelligence engine: validation, incident detection and explainable risk scoring.

Incidents are *episodes*: an overspeed that lasts 40 events is one incident, not 40.
Risk is computed from episodes inside a rolling window, with a cap per signal.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from .config import ForecastConfig, RiskConfig
from .forecast import FleetForecaster
from .roads import RoadNetwork
from .geofence import GeofenceTracker, Zone


class ValidationError(ValueError):
    pass


def parse_ts(value) -> float:
    if value is None:
        return datetime.now(timezone.utc).timestamp()
    if isinstance(value, (int, float)):
        return float(value) / 1000.0 if value > 1e11 else float(value)
    s = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        raise ValidationError("bad timestamp: %r" % value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def normalize(raw: dict) -> dict:
    """Validate and normalise one telemetry event (Condense Telematics simulator schema)."""
    if not isinstance(raw, dict):
        raise ValidationError("event must be an object")
    try:
        device = str(raw["deviceId"])
        lat = float(raw["latitude"])
        lon = float(raw["longitude"])
        speed = float(raw["speed"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError("missing/invalid field: %s" % exc)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValidationError("lat/lon out of range")
    if speed < 0 or speed > 400:
        raise ValidationError("speed out of range")
    temp = raw.get("engineTemperature")
    fuel = raw.get("fuelLevel")
    return {
        "deviceId": device,
        "ts": parse_ts(raw.get("timestamp")),
        "lat": lat,
        "lon": lon,
        "speed": speed,
        "temp": float(temp) if temp is not None else None,
        "fuel": float(fuel) if fuel is not None else None,
        "ignition": bool(raw.get("ignition", True)),
    }


def risk_level(score: float) -> str:
    return "low" if score < 30 else "medium" if score < 60 else "high" if score < 80 else "critical"


class VehicleState:
    def __init__(self, device: str):
        self.device = device
        self.last: Optional[dict] = None
        self.episodes: List[dict] = []           # {type, ts, severity, points_hint, ...}
        self.overspeed: Optional[dict] = None    # active overspeed episode
        self.temp_level = 0                      # 0 ok, 1 warn, 2 critical
        self.temp_episode: Optional[dict] = None
        self.geo_open: Dict[str, dict] = {}      # zone_id -> open violation episode
        self.last_brake_ts = -1e9
        self.zones_inside: List[str] = []
        self.road: Optional[dict] = None         # road the vehicle is on (name, limit)
        self.limit: float = 0.0
        self.score = 0.0
        self.explanation: List[dict] = []


class FleetEngine:
    def __init__(self, cfg: RiskConfig, zones: List[Zone], fcfg: Optional[ForecastConfig] = None,
                 stations: Optional[List[dict]] = None, roads: Optional[RoadNetwork] = None):
        self.roads = roads
        self.cfg = cfg
        self.zones = zones
        self.fc = FleetForecaster(fcfg or ForecastConfig(), cfg, stations)
        self.geo = GeofenceTracker(zones)
        self.vehicles: Dict[str, VehicleState] = {}

    # -- scoring ---------------------------------------------------------
    def score(self, vs: VehicleState, now: float) -> Tuple[float, List[dict]]:
        c = self.cfg
        eps = [e for e in vs.episodes if now - e["ts"] <= c.window_s]
        parts: List[dict] = []

        def add(signal: str, raw_points: float, cap: float, detail: str):
            if raw_points <= 0:
                return
            pts = min(raw_points, cap)
            note = detail + (" (capped at %g)" % cap if raw_points > cap else "")
            parts.append({"signal": signal, "points": round(pts, 1), "detail": note})

        over = [e for e in eps if e["type"] == "overspeed"]
        if over:
            raw = sum(min(c.overspeed_max_per_episode,
                          c.overspeed_base + c.overspeed_per_excess_kmh * e["peak_excess"]) for e in over)
            worst_ep = max(over, key=lambda e: e["peak_excess"])
            add("overspeed", raw, c.overspeed_cap,
                "%d overspeed episode(s), worst %.0f km/h over the %g km/h limit"
                % (len(over), worst_ep["peak_excess"], worst_ep.get("limit", c.speed_limit_kmh)))
        geo = [e for e in eps if e["type"] == "geofence"]
        if geo:
            add("geofence", c.geofence_per_episode * len(geo), c.geofence_cap,
                "%d geofence violation(s): %s" % (len(geo), ", ".join(sorted({e["zone_name"] for e in geo}))))
        temp = [e for e in eps if e["type"] == "engine_temp"]
        if temp:
            raw = sum(c.temp_critical_points if e["level"] == 2 else c.temp_warn_points for e in temp)
            add("engine_temp", raw, c.temp_cap,
                "%d engine temperature episode(s), peak %.0f C" % (len(temp), max(e["peak"] for e in temp)))
        brakes = [e for e in eps if e["type"] == "harsh_braking"]
        if brakes:
            add("harsh_braking", c.brake_per_episode * len(brakes), c.brake_cap,
                "%d harsh braking event(s)" % len(brakes))
        if len(eps) >= c.repeat_threshold:
            add("repeat_incidents", c.repeat_points, c.repeat_points,
                "%d incidents in the last %d min" % (len(eps), c.window_s // 60))
        total = min(100.0, sum(p["points"] for p in parts))
        return round(total, 1), parts

    # -- main entry ------------------------------------------------------
    def process(self, ev: dict) -> Tuple[dict, List[dict]]:
        c = self.cfg
        vs = self.vehicles.setdefault(ev["deviceId"], VehicleState(ev["deviceId"]))
        prev = vs.last
        if prev is not None and ev["ts"] < prev["ts"]:
            raise ValidationError("out-of-order event ignored")
        incidents: List[dict] = []
        ts, dev = ev["ts"], ev["deviceId"]

        def emit(type_: str, severity: str, title: str, detail: dict):
            incidents.append({"deviceId": dev, "ts": ts, "type": type_, "severity": severity,
                              "title": title, "detail": detail,
                              "lat": ev["lat"], "lon": ev["lon"]})

        # Overspeed (one incident per episode, escalation to critical emits once more)
        road = self.roads.match(ev["lat"], ev["lon"]) if self.roads else None
        limit = float(road["limit"]) if road else c.speed_limit_kmh      # per-road limit, else the global default
        vs.road, vs.limit = road, limit
        crit_excess = min(c.overspeed_critical_excess, 0.6 * limit)       # 30 km/h over, or 60% over a low limit
        road_name = road["name"] if road and road["name"] else None
        excess = ev["speed"] - limit
        if excess > 0:
            if vs.overspeed is None:
                crit = excess >= crit_excess
                vs.overspeed = {"type": "overspeed", "ts": ts, "peak_excess": excess, "critical": crit, "limit": limit}
                vs.episodes.append(vs.overspeed)
                emit("overspeed", "critical" if crit else "warning",
                     "Overspeed: %.0f km/h (limit %g)" % (ev["speed"], limit),
                     {"speed": ev["speed"], "limit": limit, "road": road_name})
            else:
                vs.overspeed["peak_excess"] = max(vs.overspeed["peak_excess"], excess)
                if excess >= crit_excess and not vs.overspeed["critical"]:
                    vs.overspeed["critical"] = True
                    emit("overspeed", "critical", "Overspeed escalated: %.0f km/h" % ev["speed"],
                         {"speed": ev["speed"], "limit": limit, "road": road_name, "escalation": True})
        elif vs.overspeed is not None and excess <= -c.hysteresis:
            vs.overspeed = None

        # Engine temperature
        t = ev["temp"]
        if t is not None:
            level = 2 if t >= c.temp_critical_c else 1 if t >= c.temp_warn_c else 0
            if level > vs.temp_level:
                if vs.temp_episode is None:
                    vs.temp_episode = {"type": "engine_temp", "ts": ts, "level": level, "peak": t}
                    vs.episodes.append(vs.temp_episode)
                else:
                    vs.temp_episode["level"] = level
                    vs.temp_episode["peak"] = max(vs.temp_episode["peak"], t)
                vs.temp_level = level
                emit("engine_temp", "critical" if level == 2 else "warning",
                     "Engine temperature %s: %.0f C" % ("critical" if level == 2 else "high", t),
                     {"temp": t, "warn": c.temp_warn_c, "critical": c.temp_critical_c})
            elif vs.temp_episode is not None:
                vs.temp_episode["peak"] = max(vs.temp_episode["peak"], t)
            if t < c.temp_warn_c - c.hysteresis:
                vs.temp_level, vs.temp_episode = 0, None
            elif vs.temp_level == 2 and t < c.temp_critical_c - c.hysteresis:
                vs.temp_level = 1

        # Harsh braking (derived from consecutive speeds)
        if prev is not None:
            dt = ev["ts"] - prev["ts"]
            if 0.5 <= dt <= 15:
                decel = (prev["speed"] - ev["speed"]) / dt
                if decel >= c.harsh_brake_kmh_per_s and ts - vs.last_brake_ts >= c.harsh_brake_cooldown_s:
                    vs.last_brake_ts = ts
                    vs.episodes.append({"type": "harsh_braking", "ts": ts})
                    emit("harsh_braking", "critical" if decel >= 2 * c.harsh_brake_kmh_per_s else "warning",
                         "Harsh braking: %.0f to %.0f km/h in %.1fs" % (prev["speed"], ev["speed"], dt),
                         {"from": prev["speed"], "to": ev["speed"], "decel_kmh_s": round(decel, 1)})

        # Geofence
        transitions, inside = self.geo.update(dev, ev["lat"], ev["lon"])
        vs.zones_inside = inside
        for tr in transitions:
            z: Zone = tr["zone"]
            violating = (z.kind == "restricted" and tr["event"] == "enter") or \
                        (z.kind == "allowed" and tr["event"] == "exit")
            if violating:
                ep = {"type": "geofence", "ts": ts, "zone_id": z.id, "zone_name": z.name}
                vs.episodes.append(ep)
                vs.geo_open[z.id] = ep
                emit("geofence", "critical" if z.kind == "restricted" else "warning",
                     ("Entered restricted zone: %s" if z.kind == "restricted" else "Left allowed area: %s") % z.name,
                     {"zone_id": z.id, "zone": z.name, "event": tr["event"], "kind": z.kind})
            else:
                vs.geo_open.pop(z.id, None)
                emit("geofence_info", "info", "%s %s" % ("Entered" if tr["event"] == "enter" else "Left", z.name),
                     {"zone_id": z.id, "zone": z.name, "event": tr["event"], "kind": z.kind})

        vs.episodes = [e for e in vs.episodes if ts - e["ts"] <= c.window_s]
        vs.last = ev
        vs.score, vs.explanation = self.score(vs, ts)
        for inc in incidents:
            inc["score_after"] = vs.score
        self.fc.vehicle(dev).update(ev, incidents)
        return self.snapshot(vs), incidents

    def snapshot(self, vs: VehicleState) -> dict:
        ev = vs.last or {}
        return {
            "deviceId": vs.device, "ts": ev.get("ts"), "lat": ev.get("lat"), "lon": ev.get("lon"),
            "speed": ev.get("speed"), "engineTemperature": ev.get("temp"), "fuelLevel": ev.get("fuel"),
            "ignition": ev.get("ignition"), "riskScore": vs.score, "riskLevel": risk_level(vs.score),
            "explanation": vs.explanation, "zonesInside": vs.zones_inside,
            "tempLevel": vs.temp_level, "overspeeding": vs.overspeed is not None,
            "violations": [e["zone_name"] for e in vs.geo_open.values()],
            "road": vs.road["name"] if vs.road and vs.road["name"] else None,
            "speedLimit": vs.limit or self.cfg.speed_limit_kmh,
            "forecast": self.fc.predict(
                vs.device, ev["ts"], vs.score, lambda t: self.score(vs, t),
                lambda t: sum(1 for e in vs.episodes if t - e["ts"] <= self.cfg.window_s)) if ev else None,
        }
