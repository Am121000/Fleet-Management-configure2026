"""Central configuration. Everything is overridable via environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


@dataclass
class RiskConfig:
    # Detection thresholds
    speed_limit_kmh: float = field(default_factory=lambda: _f("SPEED_LIMIT_KMH", 80))
    overspeed_critical_excess: float = field(default_factory=lambda: _f("OVERSPEED_CRITICAL_EXCESS", 30))
    temp_warn_c: float = field(default_factory=lambda: _f("TEMP_WARN_C", 100))
    temp_critical_c: float = field(default_factory=lambda: _f("TEMP_CRITICAL_C", 110))
    hysteresis: float = field(default_factory=lambda: _f("HYSTERESIS", 3))
    # Harsh braking is derived (the simulator has no such field): speed drop per second.
    harsh_brake_kmh_per_s: float = field(default_factory=lambda: _f("HARSH_BRAKE_KMH_PER_S", 15))
    harsh_brake_cooldown_s: float = 10

    # Scoring: points per incident episode, with a cap per signal (prevents double-counting
    # and runaway scores). Only incidents inside the window count.
    window_s: float = field(default_factory=lambda: _f("RISK_WINDOW_S", 1800))
    overspeed_base: float = 8
    overspeed_per_excess_kmh: float = 1 / 3   # extra points per km/h above limit at peak
    overspeed_max_per_episode: float = 20
    overspeed_cap: float = 40
    geofence_per_episode: float = 15
    geofence_cap: float = 30
    temp_warn_points: float = 10
    temp_critical_points: float = 20
    temp_cap: float = 30
    brake_per_episode: float = 6
    brake_cap: float = 18
    repeat_threshold: int = 4      # total episodes in window that triggers the repeat bonus
    repeat_points: float = 10


@dataclass
class Settings:
    source: str = field(default_factory=lambda: os.getenv("SOURCE", "sim"))  # sim | kafka | http
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", "fleet.db"))
    zones_file: str = field(default_factory=lambda: os.getenv("ZONES_FILE", ""))
    ingest_token: str = field(default_factory=lambda: os.getenv("INGEST_TOKEN", ""))
    sim_vehicles: int = field(default_factory=lambda: int(os.getenv("SIM_VEHICLES", 12)))
    sim_interval_s: float = field(default_factory=lambda: _f("SIM_INTERVAL_S", 1.0))
    sim_seed: int = field(default_factory=lambda: int(os.getenv("SIM_SEED", 7)))
    active_within_s: float = field(default_factory=lambda: _f("ACTIVE_WITHIN_S", 30))
    kafka: Dict[str, str] = field(default_factory=lambda: {
        "bootstrap": os.getenv("KAFKA_BOOTSTRAP", ""),
        "topic": os.getenv("KAFKA_TOPIC", ""),
        "group": os.getenv("KAFKA_GROUP", "fleet-guardian"),
        "protocol": os.getenv("KAFKA_SECURITY_PROTOCOL", "SASL_SSL"),
        "mechanism": os.getenv("KAFKA_SASL_MECHANISM", "SCRAM-SHA-512"),
        "username": os.getenv("KAFKA_USERNAME", ""),
        "password": os.getenv("KAFKA_PASSWORD", ""),
        "ca_file": os.getenv("KAFKA_CA_FILE", ""),
        "client_cert": os.getenv("KAFKA_CLIENT_CERT", ""),
        "client_key": os.getenv("KAFKA_CLIENT_KEY", ""),
        "offset_reset": os.getenv("KAFKA_OFFSET_RESET", "latest"),
    })
    risk: RiskConfig = field(default_factory=RiskConfig)
