"""SQLite persistence for telemetry history and incidents (zero-infra, swap for Postgres/Mongo later)."""
from __future__ import annotations

import json
import sqlite3
import threading
from typing import List, Optional


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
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
            """)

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
        with self.lock:
            rows = self.db.execute(
                "SELECT type, severity, COUNT(*) n FROM incidents WHERE ts>=? AND severity!='info' GROUP BY type, severity",
                (since,)).fetchall()
        out: dict = {}
        for r in rows:
            out.setdefault(r["type"], {})[r["severity"]] = r["n"]
        return out

    def trail(self, device: str, limit: int = 120) -> List[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT ts,lat,lon,speed,temp,risk FROM telemetry WHERE device=? ORDER BY ts DESC LIMIT ?",
                (device, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]
