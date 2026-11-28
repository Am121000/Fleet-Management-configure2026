"""SQLite persistence for telemetry history and incidents (zero-infra, swap for Postgres/Mongo later)."""
from __future__ import annotations

import bisect
import json
import sqlite3
import threading
import time
from typing import List, Optional


class Store:
    def __init__(self, path: str, telemetry_every_s: float = 0.0, forecast_every_s: float = 0.0):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        # Telemetry and forecast rows are buffered and written in batches (fast at scale); reads flush first.
        self.tel_every, self.fc_every = telemetry_every_s, forecast_every_s
        self._tel: list = []
        self._fc: list = []
        self._last_tel: dict = {}
        self._last_fc: dict = {}
        self._last_flush = time.time()
        with self.lock:
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS telemetry(
              id INTEGER PRIMARY KEY AUTOINCREMENT, device TEXT, ts REAL, lat REAL, lon REAL,
              speed REAL, temp REAL, fuel REAL, ignition INTEGER, risk REAL);
            CREATE INDEX IF NOT EXISTS ix_tel_dev_ts ON telemetry(device, ts);
            CREATE TABLE IF NOT EXISTS incidents(
              id INTEGER PRIMARY KEY AUTOINCREMENT, device TEXT, ts REAL, type TEXT, severity TEXT,
              title TEXT, detail TEXT, lat REAL, lon REAL, score_after REAL);
            CREATE INDEX IF NOT EXISTS ix_inc_ts ON incidents(ts);
            CREATE TABLE IF NOT EXISTS forecast_log(
              id INTEGER PRIMARY KEY AUTOINCREMENT, device TEXT, ts REAL, risk REAL, risk_pred REAL,
              temp REAL, temp_eta REAL, fuel REAL, fuel_min REAL);
            CREATE INDEX IF NOT EXISTS ix_fc_dev_ts ON forecast_log(device, ts);
            CREATE TABLE IF NOT EXISTS custom_zones(id TEXT PRIMARY KEY, name TEXT, kind TEXT, spec TEXT, created REAL);
            """)

    # -- buffered writes -----------------------------------------------------------------
    def buffer_telemetry(self, ev: dict, risk: float) -> None:
        d, ts = ev["deviceId"], ev["ts"]
        if ts - self._last_tel.get(d, -1e18) < self.tel_every:
            return
        self._last_tel[d] = ts
        with self.lock:
            self._tel.append((d, ts, ev["lat"], ev["lon"], ev["speed"], ev["temp"], ev["fuel"], int(ev["ignition"]), risk))
            self._maybe_flush_locked()

    def buffer_forecast(self, device: str, ts: float, risk: float, risk_pred: float, temp: Optional[float],
                        temp_eta: Optional[float], fuel: Optional[float], fuel_min: Optional[float]) -> None:
        if ts - self._last_fc.get(device, -1e18) < self.fc_every:
            return
        self._last_fc[device] = ts
        with self.lock:
            self._fc.append((device, ts, risk, risk_pred, temp, temp_eta, fuel, fuel_min))
            self._maybe_flush_locked()

    def _maybe_flush_locked(self) -> None:
        if len(self._tel) + len(self._fc) >= 1000 or time.time() - self._last_flush >= 1.0:
            self._flush_locked()

    def _flush_locked(self) -> None:
        if self._tel:
            self.db.executemany("INSERT INTO telemetry(device,ts,lat,lon,speed,temp,fuel,ignition,risk) VALUES(?,?,?,?,?,?,?,?,?)", self._tel)
            self._tel = []
        if self._fc:
            self.db.executemany("INSERT INTO forecast_log(device,ts,risk,risk_pred,temp,temp_eta,fuel,fuel_min) VALUES(?,?,?,?,?,?,?,?)", self._fc)
            self._fc = []
        self.db.commit()
        self._last_flush = time.time()

    def flush(self) -> None:
        with self.lock:
            self._flush_locked()

    def critical_devices(self, since: float) -> int:
        self.flush()
        with self.lock:
            return self.db.execute("SELECT COUNT(DISTINCT device) n FROM incidents WHERE severity='critical' AND ts>=?",
                                   (since,)).fetchone()["n"]

    # -- custom geofences ------------------------------------------------------------------
    def add_zone(self, z: dict) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO custom_zones(id,name,kind,spec,created) VALUES(?,?,?,?,?)",
                            (z["id"], z["name"], z["kind"], json.dumps(z), time.time()))
            self.db.commit()

    def delete_zone(self, zone_id: str) -> bool:
        with self.lock:
            cur = self.db.execute("DELETE FROM custom_zones WHERE id=?", (zone_id,))
            self.db.commit()
            return cur.rowcount > 0

    def list_zones(self) -> List[dict]:
        with self.lock:
            return [json.loads(r["spec"]) for r in self.db.execute("SELECT spec FROM custom_zones ORDER BY created").fetchall()]

    def add_telemetry(self, ev: dict, risk: float):
        with self.lock:
            self.db.execute(
                "INSERT INTO telemetry(device,ts,lat,lon,speed,temp,fuel,ignition,risk) VALUES(?,?,?,?,?,?,?,?,?)",
                (ev["deviceId"], ev["ts"], ev["lat"], ev["lon"], ev["speed"], ev["temp"], ev["fuel"],
                 int(ev["ignition"]), risk))
            self.db.commit()

    def add_incident(self, inc: dict) -> int:
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO incidents(device,ts,type,severity,title,detail,lat,lon,score_after) VALUES(?,?,?,?,?,?,?,?,?)",
                (inc["deviceId"], inc["ts"], inc["type"], inc["severity"], inc["title"],
                 json.dumps(inc["detail"]), inc["lat"], inc["lon"], inc.get("score_after")))
            self.db.commit()
            return cur.lastrowid

    @staticmethod
    def _inc(r: sqlite3.Row) -> dict:
        return {"id": r["id"], "deviceId": r["device"], "ts": r["ts"], "type": r["type"],
                "severity": r["severity"], "title": r["title"], "detail": json.loads(r["detail"]),
                "lat": r["lat"], "lon": r["lon"], "score_after": r["score_after"]}

    def incidents(self, limit: int = 100, severity: Optional[str] = None, type_: Optional[str] = None,
                  device: Optional[str] = None, since: Optional[float] = None) -> List[dict]:
        self.flush()
        q, args = "SELECT * FROM incidents WHERE 1=1", []
        if severity:
            q += " AND severity=?"; args.append(severity)
        if type_:
            q += " AND type=?"; args.append(type_)
        if device:
            q += " AND device=?"; args.append(device)
        if since is not None:
            q += " AND ts>=?"; args.append(since)
        q += " ORDER BY ts DESC, id DESC LIMIT ?"; args.append(limit)
        with self.lock:
            return [self._inc(r) for r in self.db.execute(q, args).fetchall()]

    def count_by_type(self, since: float) -> dict:
        self.flush()
        with self.lock:
            rows = self.db.execute(
                "SELECT type, severity, COUNT(*) n FROM incidents WHERE ts>=? AND severity!='info' GROUP BY type, severity",
                (since,)).fetchall()
        out: dict = {}
        for r in rows:
            out.setdefault(r["type"], {})[r["severity"]] = r["n"]
        return out

    def trail(self, device: str, limit: int = 120) -> List[dict]:
        self.flush()
        with self.lock:
            rows = self.db.execute(
                "SELECT ts,lat,lon,speed,temp,risk FROM telemetry WHERE device=? ORDER BY ts DESC LIMIT ?",
                (device, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    # -- forecasts, replay and backtesting ------------------------------------
    def add_forecast(self, device: str, ts: float, risk: float, risk_pred: float, temp: Optional[float],
                     temp_eta: Optional[float], fuel: Optional[float], fuel_min: Optional[float]) -> None:
        with self.lock:
            self.db.execute(
                "INSERT INTO forecast_log(device,ts,risk,risk_pred,temp,temp_eta,fuel,fuel_min) VALUES(?,?,?,?,?,?,?,?)",
                (device, ts, risk, risk_pred, temp, temp_eta, fuel, fuel_min))
            self.db.commit()

    def timeline(self) -> Optional[dict]:
        self.flush()
        with self.lock:
            r = self.db.execute("SELECT MIN(ts) a, MAX(ts) b FROM telemetry").fetchone()
        return {"start": r["a"], "end": r["b"]} if r and r["a"] is not None else None

    def replay(self, ts: float, devices: List[str], window_s: float = 60.0) -> dict:
        self.flush()
        """Fleet state as it was at `ts`: last telemetry at or before ts, plus the forecast we had then."""
        vehicles = []
        with self.lock:
            for d in devices:
                t = self.db.execute(
                    "SELECT ts,lat,lon,speed,temp,fuel,ignition,risk FROM telemetry WHERE device=? AND ts<=? "
                    "ORDER BY ts DESC LIMIT 1", (d, ts)).fetchone()
                if t is None or ts - t["ts"] > 30:
                    continue
                f = self.db.execute(
                    "SELECT ts,risk,risk_pred,temp_eta,fuel_min FROM forecast_log WHERE device=? AND ts<=? "
                    "ORDER BY ts DESC LIMIT 1", (d, ts)).fetchone()
                vehicles.append({"deviceId": d, "ts": t["ts"], "lat": t["lat"], "lon": t["lon"], "speed": t["speed"],
                                 "engineTemperature": t["temp"], "fuelLevel": t["fuel"],
                                 "ignition": bool(t["ignition"]), "riskScore": t["risk"],
                                 "logged": dict(f) if f else None})
            inc = self.db.execute(
                "SELECT * FROM incidents WHERE ts<=? AND ts>? AND severity!='info' ORDER BY ts DESC LIMIT 40",
                (ts, ts - window_s)).fetchall()
        return {"ts": ts, "vehicles": vehicles, "incidents": [self._inc(r) for r in inc]}

    def forecast_rows(self, device: Optional[str] = None, since: Optional[float] = None) -> List[dict]:
        self.flush()
        q, args = "SELECT device,ts,risk,risk_pred,temp,temp_eta,fuel,fuel_min FROM forecast_log WHERE 1=1", []
        if device:
            q += " AND device=?"; args.append(device)
        if since is not None:
            q += " AND ts>=?"; args.append(since)
        q += " ORDER BY device, ts"
        with self.lock:
            return [dict(r) for r in self.db.execute(q, args).fetchall()]


def pair_forecasts(rows: List[dict], horizon_s: float, tol_s: float = 6.0) -> List[dict]:
    """For each logged row at time t, find the row logged ~horizon earlier and attach what it predicted for t.

    `rows` must be sorted by (device, ts). Returns rows with predicted_for_now and naive_for_now.
    """
    out: List[dict] = []
    by_dev: dict = {}
    for r in rows:
        by_dev.setdefault(r["device"], []).append(r)
    for dev_rows in by_dev.values():
        times = [r["ts"] for r in dev_rows]
        for r in dev_rows:
            target = r["ts"] - horizon_s
            i = bisect.bisect_left(times, target)
            cands = [j for j in (i - 1, i) if 0 <= j < len(times)]
            if not cands:
                out.append({**r, "predicted_for_now": None, "naive_for_now": None})
                continue
            j = min(cands, key=lambda k: abs(times[k] - target))
            if abs(times[j] - target) > tol_s:
                out.append({**r, "predicted_for_now": None, "naive_for_now": None})
            else:
                out.append({**r, "predicted_for_now": dev_rows[j]["risk_pred"], "naive_for_now": dev_rows[j]["risk"]})
    return out


def accuracy(paired: List[dict]) -> dict:
    ok = [r for r in paired if r["predicted_for_now"] is not None]
    if not ok:
        return {"n": 0, "mae_model": None, "mae_naive": None}
    mae_m = sum(abs(r["predicted_for_now"] - r["risk"]) for r in ok) / len(ok)
    mae_n = sum(abs(r["naive_for_now"] - r["risk"]) for r in ok) / len(ok)
    return {"n": len(ok), "mae_model": round(mae_m, 2), "mae_naive": round(mae_n, 2)}


def temp_eta_accuracy(rows: List[dict], crit: float = 110.0, max_lead_s: float = 900.0) -> dict:
    """Overheat alerts (ETA <= 15 min): how many came true, and how far off was the predicted time?

    `rows` must be sorted by (device, ts) and contain temp and temp_eta from the forecast log.
    """
    by_dev: dict = {}
    for r in rows:
        by_dev.setdefault(r["device"], []).append(r)
    n = hits = 0
    errs: List[float] = []
    for dev_rows in by_dev.values():
        for i, r in enumerate(dev_rows):
            eta = r.get("temp_eta")
            if eta is None or eta <= 0 or eta > max_lead_s or r["temp"] is None or r["temp"] >= crit:
                continue
            n += 1
            for x in dev_rows[i + 1:]:
                if x["ts"] - r["ts"] > max_lead_s * 1.5:
                    break
                if x["temp"] is not None and x["temp"] >= crit:
                    hits += 1
                    errs.append(abs((x["ts"] - r["ts"]) - eta))
                    break
    return {"n": n, "hit_rate": round(hits / n, 2) if n else None,
            "mae_s": round(sum(errs) / len(errs), 1) if errs else None}
