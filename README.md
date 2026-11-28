# Fleet Guardian AI

Real-time fleet intelligence on Condense: live tracking, overspeed / geofence / engine-temperature /
harsh-braking detection, and an **explainable 0-100 risk score per vehicle**.

## Status (what is actually built and tested)

| Area | State |
|---|---|
| Telemetry validation + normalisation | Done, unit-tested |
| Overspeed, geofence enter/exit, engine temp, harsh braking (derived) | Done, unit-tested |
| Explainable risk score (per-signal caps, episode dedupe, rolling window, repeat bonus) | Done, unit-tested |
| Critical vs normal severity, incident history (SQLite) | Done, tested via API |
| REST API + WebSocket live stream | Done, tested (`pytest`: 14 passing) |
| Dashboard (KPIs, live map, zones, vehicle detail, incident feed, filters) | Done, verified in a browser against the built-in simulator |
| Condense **HTTP output -> `/api/ingest`** | Endpoint implemented and tested; **connector not deployed yet** |
| Condense **Kafka consumer** (`SOURCE=kafka`) | Implemented, **not tested against a live cluster** (no credentials yet) |
| Condense Simulator / Geofence / Alerts / Split deployment | **Not done** - needs console access (see below) |
| Driver scorecards, leaderboard and coaching tips (incl. hard braking at junctions) | Done, unit-tested |
| Draw your own geofence on the map; takes effect immediately | Done, unit-tested, verified in a browser |
| Scale test: 100 to 10,000 vehicles, flat throughput, partitioned scale-out | Done, measured (see "Scale") |
| Critical incidents published to their own Kafka topic + webhook for a Condense output connector | Done, tested with a fake producer; **not yet run against real Condense** |
| Simulator drives on real OpenStreetMap roads; engine checks speed against each road's own limit | Done, unit-tested |
| Forecasting: time-to-overheat, fuel range and refuel planning, 10-min risk forecast | Done, unit-tested and backtested (see below) |
| Time machine: replay history and compare forecast vs what happened | Done, verified in a browser |
| Natural-language incident explanations, route deviation, congestion forecast | Not started |

## Architecture

```
Condense Data Simulator --> Kafka topic --+--> (A) HTTP Output connector --> POST /api/ingest --+
                                          +--> (B) Kafka consumer (SOURCE=kafka) -------------+
                                                                                              v
                                     FastAPI: validate -> geofence -> detectors -> risk engine -> SQLite
                                                                                              |
                                                          REST /api/*  +  WebSocket /ws  -->  React dashboard
```

Detection and scoring run in this app (not in Condense custom transforms) because Condense does not
document state storage for custom transforms, and per-vehicle risk needs state. Condense is the ingestion
and streaming backbone.

Input schema (Condense Telematics simulator): `deviceId, timestamp, latitude, longitude, speed, fuelLevel,
engineTemperature, ignition`. There is no braking field, so harsh braking is derived from the speed drop between
consecutive events (>= 15 km/h per second, 10 s cooldown).

## Run locally (no Condense needed)

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r ../requirements-dev.txt
.venv/bin/python -m pytest -q tests
.venv/bin/uvicorn app.main:app --port 8000
```

Open http://localhost:8000. The built-in simulator emits the same schema as the Condense simulator and
includes scripted misbehaving vehicles so the demo always has signal. The frontend is a single HTML file
(React, Tailwind, Leaflet from CDNs), so no Node build step is required.

Docker: `docker build -t fleet-guardian . && docker run -p 8000:8000 -v fg-data:/data fleet-guardian`

## Connect to Condense

1. In the Condense console create the topic (e.g. `vehicle_telematics`); topics must exist before deploying.
2. Deploy **Data Simulator**: Type = *Telematics Data Simulator*, Time Interval >= 1000 ms, Publish Topic = your topic.
3. Pick one delivery path:
   - **HTTP output (simplest)**: deploy the HTTP Output connector with Input Kafka Topic = your topic,
     Method = POST, Content Type = JSON, Endpoint URL = a public HTTPS URL of this app + `/api/ingest`
     (host it, or use a tunnel such as cloudflared/ngrok; the URL must be reachable from Condense).
     If you set `INGEST_TOKEN`, add header `Authorization: Bearer <token>`. Use Retry error handling.
     Run the app with `SOURCE=http`.
   - **Kafka consumer**: set the `KAFKA_*` variables from `.env.example` (from Broker Registry / Kafka Management)
     and run with `SOURCE=kafka`. Needs `aiokafka` (in requirements). External-client onboarding on the managed
     cluster is flagged "not fully defined" in the Condense docs, so confirm credentials with the Condense mentors.
   Kafka steps: `cp .env.example .env`, fill the `KAFKA_*` values, then verify before running the app:

   ```bash
   cd backend && set -a && . ../.env && set +a
   .venv/bin/python scripts/check_kafka.py     # connects, lists partitions, validates 5 recent messages
   SOURCE=kafka .venv/bin/uvicorn app.main:app --port 8000
   curl localhost:8000/api/health              # shows kafka.connected / kafka.error
   ```

   The consumer reconnects with backoff and reports its error in `/api/health`.
4. Optional: Geofence / Alerts / Split transforms can sit between the simulator and the app. Their config forms and
   output schemas are not documented, so the app does its own geofencing and alerting instead.
   Each deployed component counts toward your services-per-environment allowance.

## Scale

`backend/scripts/loadtest.py` (also the dashboard's **Pipeline** tab) runs the full pipeline (validate, road match, geofence, detectors,
risk, forecast state, batched store writes) for simulated fleets, each vehicle reporting once per second. Measured on a 15-core Mac:

| Vehicles | Events/s (1 worker) | us/event | p99 us | x real time |
|---|---|---|---|---|
| 100 | 31,073 | 32 | 88 | 311 |
| 1,000 | 32,501 | 31 | 83 | 32.5 |
| 5,000 | 32,524 | 31 | 79 | 6.5 |
| 10,000 | 32,394 | 31 | 78 | 3.2 |

Throughput is **flat within 4% from 100 to 10,000 vehicles** because cost per event does not depend on fleet size. Partitioning vehicles
across worker processes (like Kafka partitions keyed by device) scales it out: 10,000 vehicles on 2 / 4 / 8 workers handled
61k / 114k / 208k events/s.

What this does and does not show: it is the processing pipeline only. It excludes Kafka transport, HTTP/WebSocket delivery and the
browser, and the simulator's own cost. A first version was **not** flat (18k events/s at 100 vehicles, 2k at 2,000) because the forecaster
averaged over every vehicle on every event; it now keeps fleet statistics incrementally, which is what fixed it. The live app also
sustains 5,000 vehicles end to end (`SIM_VEHICLES=5000 ./run.sh`, about 5,000 events/s, API calls under 30 ms, about 200 MB); above 150
vehicles the dashboard switches to dots, batched 1 Hz updates and top-50 lists, and the time machine is turned off.

## Driver scorecards

Each vehicle is treated as one driver (the telemetry has no driver id; names are synthetic unless `DRIVERS_FILE` maps real ones).
Score = 100 minus capped penalties for speeding episodes, time over the limit, hard braking, zone violations and engine overheating,
measured per 100 km. Penalties phase in over the first 3 km so short runs do not produce misleading grades. Tips are rule-based
from the driver's own pattern, for example hard braking within 45 m of a junction (using the road network), the road where most
speeding happens, or a repeated restricted zone. API: `GET /api/drivers`, `GET /api/drivers/{id}`.

## Draw your own geofence

On the Live tab, pick Circle or Polygon, choose Restricted (entering is a violation) or Allowed (leaving is a violation), name it
and click on the map. The zone applies immediately, including to vehicles already inside, and is shared with every open dashboard.
API: `POST /api/zones`, `DELETE /api/zones/{id}`. Built-in zones cannot be deleted. Zones are stored in the app database
(in-memory in simulator mode, so they reset on restart); the endpoints have no authentication, so put them behind your own auth
before exposing the app.

## Critical alerts topic and output connector

```
Fleet Guardian --(Kafka producer)--> Condense topic ALERTS_TOPIC --(Condense HTTP Output connector)--> POST /api/alerts/webhook
```

1. In Condense, create the topic (topics must exist before use), e.g. `fleet_alerts_critical`.
2. Set `ALERTS_TOPIC` plus the same `KAFKA_*` credentials used for reading telemetry. Alerts are JSON (`schema: fleet.alert.v1`)
   keyed by device id, with `deviceId, driver, timestamp, type, severity, message, road, speed, speedLimit, lat, lon, riskScore`.
3. Deploy an **HTTP Output** connector: Input Kafka Topic = your alerts topic, Method POST, Content-Type JSON, Endpoint URL =
   `https://<your-app>/api/alerts/webhook`, and an `Authorization: Bearer <INGEST_TOKEN>` header if you set a token; use Retry.
   (A Kafka Output connector to another cluster works the same way.) The webhook shows what the connector delivered on the Pipeline tab.
4. Check the wiring: `curl -X POST localhost:8000/api/alerts/test`, then `backend/scripts/check_alerts_topic.py` and the Pipeline tab.

Without `ALERTS_TOPIC` the app runs in **local loopback**: alerts are shown as delivered inside the app and nothing is sent to Kafka
(the Pipeline tab says so). The producer is covered by tests against a fake Kafka producer, including retry; it has **not** yet been run
against a real Condense cluster, and the connector is not deployed.

## Roads and speed limits

The simulator drives vehicles along **real OpenStreetMap roads** (about 6,800 trunk, primary, secondary and tertiary road segments within
8 km of central Bengaluru, bundled as `backend/app/data/roads.json`). They follow road geometry, slow for turns and junctions, stop at random
junctions and cruise below the limit unless misbehaving.

The engine matches every GPS point to the nearest road (within 35 m) and checks speed against **that road's limit**, for any data source,
not just the simulator. Off-road or unmatched points fall back to `SPEED_LIMIT_KMH` (default 80). Incidents and the dashboard show the road
name and limit ("Over the limit: 62 km/h on Hosur Road (limit 50)"). A driver counts as critical when 30 km/h over, or 60% over a low limit.

Where the data comes from and its limits:
- Limits come from the OSM `maxspeed` tag where mapped (about 15% of segments); otherwise a class default (trunk 60, primary 50,
  secondary and tertiary 40, links 30 to 40 km/h). These defaults are estimates, **not legal limits**.
- Matching is nearest-road, so at junctions or beside parallel roads a point can be attributed to the neighbouring road.
- Rebuild or change the area: fetch ways from the Overpass API, then `python backend/scripts/build_roads.py raw_overpass.json`.
  Set `ROADS_FILE=none` to disable road logic, or point it at your own file.
- Road data (c) OpenStreetMap contributors, licensed under the ODbL.

## Forecasting and the time machine

All forecasters are **streaming and incremental**: state updates on every event, no batch training, pure Python.

| Forecast | Method |
|---|---|
| Time to overheat | Rolling least-squares trend over the last 90 s; alerts only when the slope is at least 3 standard errors from zero and at least 0.5 C/min, and the 110 C ETA is under 15 min |
| Fuel and refuel | Burn per minute and per km over a rolling 3 min window gives minutes left and range; nearest station from `STATIONS_FILE` (defaults to 5 Bengaluru stations) |
| Risk in 10 min | Known decay (incidents leaving the 30 min window) plus expected new incidents from exponentially decayed per-signal rates, **shrunk toward the fleet average** (partial pooling, `POOL_STRENGTH`), capped by the same per-signal caps as the live score |

The dashboard has four tabs: **Live** (map, vehicles, geofence drawing, time machine, incidents), **Forecast** (urgency-sorted fleet forecast, per-vehicle detail,
actual-vs-forecast chart, accuracy), **Drivers** (leaderboard and scorecards) and **Pipeline** (alerts topic and scale test). Forecast snapshots are logged every 10 s, so the time machine can replay the fleet at any past moment and show
what we predicted then against what actually happened. `GET /api/accuracy` scores the forecasts live.

**Backtest** (`./run.sh` venv, then `backend/.venv/bin/python backend/scripts/backtest.py --minutes 90`): simulator in fast-forward through
the real engine, scored after the 30 min warm-up. Three seeds, 20 vehicles, 10 min horizon:

| Metric | Forecast | "Assume no change" |
|---|---|---|
| Risk, mean absolute error | 4.8 to 5.2 pts | 5.3 to 6.4 pts |
| Risk, RMSE | 7.5 to 8.7 | 9.6 to 10.8 |
| Overheat alerts that came true | 83 to 88% | n/a |
| Overheat ETA timing error | about 2.2 to 2.8 min | n/a |

Honest caveats: this is **synthetic data** whose incidents are random, so the risk gain mostly comes from modelling decay and
repeat-incident penalties, and pooling helps because simulated vehicles are statistically identical. A first version without
pooling was clearly *worse* than "no change" in an earlier backtest; the backtest is how we found and fixed that. Real fleets with persistent driver
habits should use a lower `POOL_STRENGTH`. Overheat ETAs far in the future are less accurate than near ones. Shorter live runs
look worse than the backtest because risk is still accumulating from zero.

Demo tip: `FORECAST_HORIZON_S=120 ./run.sh` shows the forecast-vs-actual chart within a couple of minutes.

## Risk scoring (see `backend/app/config.py`)

Incidents are episodes (a 40-event overspeed is one incident). Only episodes in the last 30 minutes count.

| Signal | Points | Cap |
|---|---|---|
| Overspeed | 8 + 1/3 point per km/h over limit at peak, max 20 per episode | 40 |
| Geofence violation (enter restricted / leave allowed area) | 15 each | 30 |
| Engine temperature | 10 (>= 100 C) or 20 (>= 110 C) per episode | 30 |
| Harsh braking | 6 each | 18 |
| Repeat incidents (>= 4 episodes) | +10 | 10 |

Total is capped at 100. Every vehicle exposes the contributing signals in `explanation`. All thresholds are
environment-configurable.

## Custom geofences

Set `ZONES_FILE` to a JSON list. `kind` is `restricted` (entering is a violation) or `allowed` (leaving is a violation):

```json
[{"id":"depot","name":"Depot","kind":"allowed","shape":"circle","center":[12.97,77.59],"radius_m":3000},
 {"id":"hazmat","name":"Hazmat","kind":"restricted","shape":"polygon","points":[[12.96,77.60],[12.96,77.61],[12.95,77.61]]}]
```

## API

`POST /api/ingest`, `GET /api/health`, `/api/summary`, `/api/vehicles`, `/api/vehicles/{id}`,
`/api/incidents?severity=&type=&device=&limit=`, `/api/zones`, `/api/stations`, `/api/timeline`, `/api/replay?ts=`,
`/api/vehicles/{id}/history`, `/api/accuracy`, `/api/drivers`, `/api/drivers/{id}`, `POST/DELETE /api/zones`,
`/api/alerts/status`, `POST /api/alerts/webhook`, `POST /api/alerts/test`, `/api/scale/status`, `POST /api/scale/run`, `WS /ws`.

## Layout

```
backend/app/   config.py geofence.py engine.py forecast.py roads.py drivers.py alerts.py scale.py store.py simulator.py kafka_input.py main.py
backend/tests/ test_engine.py test_api.py test_kafka_input.py test_forecast.py test_roads.py test_features.py
backend/scripts/ check_kafka.py check_alerts_topic.py backtest.py loadtest.py build_roads.py
frontend/index.html
```
