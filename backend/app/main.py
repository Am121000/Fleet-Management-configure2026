"""Fleet Guardian AI - FastAPI app: ingestion, REST API, WebSocket stream, static dashboard."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .engine import FleetEngine, ValidationError, normalize, risk_level
from .forecast import load_stations
from .roads import load_roads
from .geofence import load_zones
from .simulator import build_fleet, tick
from .store import Store, accuracy, pair_forecasts, temp_eta_accuracy

log = logging.getLogger("fleet")
logging.basicConfig(level=logging.INFO)

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


class Hub:
    def __init__(self):
        self.clients: List[WebSocket] = []

    async def broadcast(self, msg: dict):
        dead = []
        for ws in self.clients:
            try:
                await ws.send_text(json.dumps(msg))
            except Exception:
                dead.append(ws)
        for ws in dead:
            if ws in self.clients:
                self.clients.remove(ws)


class App:
    """Holds the shared state so tests can build isolated instances."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.zones = load_zones(settings.zones_file)
        self.stations = load_stations(settings.stations_file)
        self.roads = None if settings.roads_file == "none" else load_roads(settings.roads_file)
        self.engine = FleetEngine(settings.risk, self.zones, settings.forecast, self.stations, self.roads)
        self.last_log: dict = {}
        self.store = Store(settings.db_path)
        self.hub = Hub()
        self.stats = {"received": 0, "rejected": 0, "started": time.time()}
        self.last_error: Optional[str] = None
        self.kafka_status: dict = {"connected": False, "error": None}

    async def handle(self, raw: dict) -> Optional[dict]:
        try:
            ev = normalize(raw)
            vehicle, incidents = self.engine.process(ev)
        except ValidationError as exc:
            self.stats["rejected"] += 1
            self.last_error = str(exc)
            return None
        self.stats["received"] += 1
        self.store.add_telemetry(ev, vehicle["riskScore"])
        fc = vehicle.get("forecast")
        if fc and ev["ts"] - self.last_log.get(ev["deviceId"], -1e9) >= self.s.forecast.log_every_s:
            self.last_log[ev["deviceId"]] = ev["ts"]
            self.store.add_forecast(ev["deviceId"], ev["ts"], vehicle["riskScore"], fc["risk"]["risk_pred"], ev["temp"],
                                    fc["temp"].get("etaCritical_s"), ev["fuel"], (fc["fuel"] or {}).get("minutes_left"))
        await self.hub.broadcast({"type": "vehicle", "data": vehicle})
        for inc in incidents:
            inc["id"] = self.store.add_incident(inc)
            await self.hub.broadcast({"type": "incident", "data": inc})
        return vehicle

    def summary(self) -> dict:
        now = time.time()
        vehicles = [self.engine.snapshot(v) for v in self.engine.vehicles.values() if v.last]
        active = [v for v in vehicles if now - v["ts"] <= self.s.active_within_s and v["ignition"]]
        window = self.s.risk.window_s
        critical_ids = {i["deviceId"] for i in self.store.incidents(limit=1000, severity="critical", since=now - window)}
        avg = round(sum(v["riskScore"] for v in vehicles) / len(vehicles), 1) if vehicles else 0.0
        return {
            "totalVehicles": len(vehicles), "activeVehicles": len(active),
            "criticalVehicles": len(critical_ids), "avgRisk": avg,
            "incidentsLastHour": self.store.count_by_type(now - 3600),
            "riskDistribution": {lvl: sum(1 for v in vehicles if v["riskLevel"] == lvl)
                                 for lvl in ("low", "medium", "high", "critical")},
            "source": self.s.source, "received": self.stats["received"], "rejected": self.stats["rejected"],
            "now": now,
            "limits": {"speed": self.s.risk.speed_limit_kmh, "tempWarn": self.s.risk.temp_warn_c,
                       "tempCritical": self.s.risk.temp_critical_c},
        }


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings()
    if settings.source == "sim" and "DB_PATH" not in os.environ:
        settings.db_path = ":memory:"   # demo data stays fresh on every start
    core = App(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks = []
        if settings.source == "sim":
            fleet = build_fleet(settings.sim_vehicles, settings.sim_seed, core.roads)

            async def sim_loop():
                while True:
                    for raw in tick(fleet, settings.sim_interval_s, settings.sim_scale):
                        await core.handle(raw)
                    await asyncio.sleep(settings.sim_interval_s)
            tasks.append(asyncio.create_task(sim_loop()))
        elif settings.source == "kafka":
            from .kafka_input import run_consumer
            tasks.append(asyncio.create_task(run_consumer(settings.kafka, core.handle, core.kafka_status)))
        yield
        for t in tasks:
            t.cancel()

    app = FastAPI(title="Fleet Guardian AI", lifespan=lifespan)
    app.state.core = core

    def check_token(authorization: str = Header(default="")):
        if settings.ingest_token and authorization != "Bearer " + settings.ingest_token:
            raise HTTPException(401, "invalid ingest token")

    @app.post("/api/ingest", dependencies=[Depends(check_token)])
    async def ingest(request: Request):
        """Target for the Condense HTTP output connector (POST, JSON object or array)."""
        body = await request.json()
        items = body if isinstance(body, list) else [body]
        ok = 0
        for item in items:
            if await core.handle(item):
                ok += 1
        return {"accepted": ok, "rejected": len(items) - ok}

    @app.get("/api/health")
    def health():
        extra = {"kafka": core.kafka_status} if settings.source == "kafka" else {}
        return {"status": "ok", "source": settings.source, **core.stats, "lastError": core.last_error, **extra}

    @app.get("/api/summary")
    def summary():
        return core.summary()

    @app.get("/api/vehicles")
    def vehicles():
        return sorted((core.engine.snapshot(v) for v in core.engine.vehicles.values() if v.last),
                      key=lambda v: -v["riskScore"])

    @app.get("/api/vehicles/{device}")
    def vehicle(device: str):
        vs = core.engine.vehicles.get(device)
        if not vs or not vs.last:
            raise HTTPException(404, "unknown vehicle")
        return {**core.engine.snapshot(vs), "trail": core.store.trail(device),
                "incidents": core.store.incidents(limit=30, device=device)}

    @app.get("/api/incidents")
    def incidents(limit: int = 100, severity: Optional[str] = None, type: Optional[str] = None,
                  device: Optional[str] = None):
        return core.store.incidents(limit=min(limit, 500), severity=severity, type_=type, device=device)

    @app.get("/api/zones")
    def zones():
        return [z.raw for z in core.zones]

    @app.get("/api/stations")
    def stations():
        return core.stations

    @app.get("/api/timeline")
    def timeline():
        t = core.store.timeline() or {"start": None, "end": None}
        return {**t, "horizon_s": settings.forecast.horizon_s}

    @app.get("/api/replay")
    def replay(ts: float):
        """Fleet as it was at `ts` (time machine), with the forecast we had made at that moment."""
        data = core.store.replay(ts, list(core.engine.vehicles))
        for v in data["vehicles"]:
            v["riskLevel"] = risk_level(v["riskScore"] or 0)
            v["overspeeding"] = v["speed"] > settings.risk.speed_limit_kmh
            v["replay"] = True
        return data

    @app.get("/api/vehicles/{device}/history")
    def history(device: str, minutes: float = 30):
        rows = core.store.forecast_rows(device=device)
        paired = pair_forecasts(rows, settings.forecast.horizon_s)
        if paired:
            cut = paired[-1]["ts"] - minutes * 60
            paired = [r for r in paired if r["ts"] >= cut]
        return {"horizon_s": settings.forecast.horizon_s, "series": paired, **accuracy(paired)}

    @app.get("/api/accuracy")
    def forecast_accuracy():
        rows = core.store.forecast_rows()
        paired = pair_forecasts(rows, settings.forecast.horizon_s)
        return {"horizon_s": settings.forecast.horizon_s, **accuracy(paired),
                "overheat": temp_eta_accuracy(rows, settings.risk.temp_critical_c)}

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        core.hub.clients.append(sock)
        try:
            await sock.send_text(json.dumps({"type": "snapshot", "data": vehicles()}))
            while True:
                await sock.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            if sock in core.hub.clients:
                core.hub.clients.remove(sock)

    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/")
        def index():
            return FileResponse(str(FRONTEND_DIR / "index.html"))

    return app


app = create_app()
