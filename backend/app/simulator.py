"""Local telemetry generator that mimics the Condense Telematics Data Simulator schema:
{deviceId, timestamp, latitude, longitude, speed, fuelLevel, engineTemperature, ignition}

Used for local development and as a fallback demo source. In production the same events
arrive from Condense (Kafka consumer or HTTP output connector) through the same pipeline.
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timezone
from typing import Iterator, List

CENTER = (12.9716, 77.5946)
SCENARIO_TARGETS = {0: (12.9763, 77.5929), 1: (12.958, 77.642)}  # school zone, no-go-east


class SimVehicle:
    def __init__(self, idx: int, rng: random.Random):
        self.rng = rng
        self.id = "VH-%d" % (1001 + idx)
        ang, dist = rng.uniform(0, 2 * math.pi), rng.uniform(500, 5000)
        self.lat = CENTER[0] + (dist * math.cos(ang)) / 111000.0
        self.lon = CENTER[1] + (dist * math.sin(ang)) / (111000.0 * math.cos(math.radians(CENTER[0])))
        self.heading = rng.uniform(0, 360)
        self.speed = rng.uniform(25, 55)
        self.temp = rng.uniform(84, 94)
        self.fuel = rng.uniform(40, 95)
        self.target = SCENARIO_TARGETS.get(idx)
        self.burst = 0
        self.heat = 0
        # Vehicles 0-2 are guaranteed to misbehave early so a demo always has signal.
        self.script = {0: ["overspeed"], 1: ["heat"], 2: ["brake", "overspeed"]}.get(idx, [])
        self.age = 0

    def step(self, dt: float, scale: float) -> dict:
        r = self.rng
        self.age += 1
        if self.age == 8 and self.script:
            act = self.script.pop(0)
            if act == "overspeed":
                self.burst = 12
            elif act == "heat":
                self.heat = 25
            elif act == "brake":
                self.speed = 85
        if self.burst == 0 and r.random() < 0.003:
            self.burst = r.randint(6, 14)
        if self.heat == 0 and r.random() < 0.0012:
            self.heat = r.randint(15, 30)
        if r.random() < 0.0015 and self.speed > 60:
            self.speed = max(5, self.speed - r.uniform(30, 55))   # harsh braking
        target = r.uniform(95, 118) if self.burst > 0 else r.uniform(30, 60)
        self.burst = max(0, self.burst - 1)
        delta = (target - self.speed) * 0.35 + r.uniform(-3, 3)
        self.speed = max(0.0, self.speed + max(-9.0, delta))   # gentle slowdowns; harsh braking is its own event
        if self.heat > 0:
            self.temp += r.uniform(1.0, 2.2)
            self.heat -= 1
        else:
            self.temp += (r.uniform(86, 94) - self.temp) * 0.2
        self.fuel = max(0.0, self.fuel - 0.01)

        if self.target:
            d_lat, d_lon = self.target[0] - self.lat, self.target[1] - self.lon
            if abs(d_lat) < 0.0015 and abs(d_lon) < 0.0015 and self.age > 30:
                self.target = None
            else:
                self.heading = math.degrees(math.atan2(d_lon * math.cos(math.radians(self.lat)), d_lat)) % 360
        else:
            self.heading += r.uniform(-12, 12)
            off_lat, off_lon = (self.lat - CENTER[0]) * 111000.0, (self.lon - CENTER[1]) * 108000.0
            if math.hypot(off_lat, off_lon) > 6400:           # drift back toward the city
                self.heading = math.degrees(math.atan2(-off_lon, -off_lat)) % 360
        dist = self.speed / 3.6 * dt * scale
        self.lat += dist * math.cos(math.radians(self.heading)) / 111000.0
        self.lon += dist * math.sin(math.radians(self.heading)) / (111000.0 * math.cos(math.radians(self.lat)))
        return {
            "deviceId": self.id,
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "latitude": round(self.lat, 6), "longitude": round(self.lon, 6),
            "speed": round(self.speed, 1), "fuelLevel": round(self.fuel, 1),
            "engineTemperature": round(self.temp, 1), "ignition": True,
        }


def build_fleet(n: int, seed: int) -> List[SimVehicle]:
    rng = random.Random(seed)
    return [SimVehicle(i, random.Random(rng.random())) for i in range(n)]


def tick(fleet: List[SimVehicle], dt: float, scale: float = 6.0) -> Iterator[dict]:
    for v in fleet:
        yield v.step(dt, scale)
