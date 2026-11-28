# 🚛 Fleet Guardian AI
### Intelligent Fleet Monitoring, Real-Time Telemetry & Predictive Risk Intelligence

<p align="center">
  <strong>Turning vehicle telemetry into actionable fleet intelligence.</strong>
</p>

Fleet Guardian AI is a real-time fleet monitoring and intelligence platform designed to help fleet operators gain visibility into vehicle activity, identify operational risks, and respond to critical events before they escalate.

Powered by **Condense's real-time data streaming capabilities** and **Vapr AI**, the platform processes vehicle telemetry, detects anomalies, evaluates vehicle risk, and delivers actionable insights through a centralized fleet intelligence dashboard.

---

## 📌 Table of Contents

- [The Problem](#-the-problem)
- [Our Solution](#-our-solution)
- [Key Capabilities](#-key-capabilities)
- [System Architecture](#-system-architecture)
- [Functional Requirements](#-functional-requirements)
- [Non-Functional Requirements](#-non-functional-requirements)
- [Technology Stack](#-technology-stack)
- [Project Roadmap](#-project-roadmap)
- [Getting Started](#-getting-started)
- [Team](#-team)

---

## 🚨 The Problem

Modern fleet operations generate large volumes of vehicle telemetry, but turning this data into timely and meaningful decisions remains a challenge.

Fleet operators often struggle with:

- Limited real-time visibility into vehicle locations and operational status.
- Delayed identification of overspeeding and unsafe driving conditions.
- Difficulty detecting abnormal engine conditions before they become serious failures.
- Manual monitoring of geofence violations and route deviations.
- Fragmented telemetry data across multiple systems.
- Lack of a unified view of vehicle health and fleet-wide operational risk.

**The result:** delayed responses, increased operational costs, vehicle downtime, and avoidable safety risks.

## 💡 Our Solution

Fleet Guardian AI introduces an intelligent, event-driven fleet monitoring system that transforms raw vehicle telemetry into actionable operational insights.

The platform continuously processes vehicle events, evaluates configurable safety and health conditions, calculates explainable risk scores, and routes critical alerts to the appropriate monitoring workflows.

Our objective is simple:

**Move fleet management from reactive monitoring to proactive intelligence.**

## ⚡ Key Capabilities

| Capability | Description |
|---|---|
| 📍 Live Fleet Tracking | Monitor vehicle locations and movement in real time. |
| 🚦 Overspeed Detection | Identify vehicles exceeding configurable speed thresholds. |
| 🗺️ Geofence Intelligence | Detect vehicle entry into and exit from predefined geographical zones. |
| 🌡️ Engine Anomaly Detection | Identify abnormal engine temperature and other telemetry conditions. |
| 🧠 Vehicle Risk Scoring | Generate explainable risk scores based on detected events. |
| 🚨 Intelligent Alerting | Prioritize and route critical events for faster response. |
| 📊 Fleet Analytics | Visualize fleet activity, vehicle health, and incident trends. |
| 📜 Event History | Maintain a historical record of vehicle telemetry and detected incidents. |

## 🏗️ System Architecture

The platform follows an event-driven architecture designed to process continuous streams of vehicle telemetry.

```mermaid
flowchart LR
    A[Vehicle Telemetry / Data Simulator] --> B[Condense Streaming Pipeline]
    B --> C[Data Normalization]
    C --> D[Geofence & Alert Detection]
    D --> E[Fleet Intelligence Engine]
    E --> F{Event Classification}
    F -->|Normal Events| G[Historical Storage]
    F -->|Critical Events| H[Alert Processing]
    G --> I[Backend API]
    H --> I
    I --> J[Fleet Guardian Dashboard]
```

**High-level processing flow:**

1. **Data Ingestion:** Vehicle telemetry is received through supported data sources or simulated vehicle events.
2. **Stream Processing:** Condense processes incoming events through configurable pipeline components.
3. **Event Detection:** Geofence rules, overspeed conditions, and engine anomalies are evaluated.
4. **Risk Intelligence:** The Fleet Intelligence Engine calculates vehicle risk scores and classifies events.
5. **Event Routing:** Normal and critical events are routed to their respective processing workflows.
6. **Visualization:** Processed information is exposed through backend services and presented on the dashboard.

*The architecture will evolve as the implementation progresses.*

## 📋 Functional Requirements

Functional requirements define what Fleet Guardian AI must do.

### FR-01: Vehicle Telemetry Ingestion
- The system shall ingest vehicle telemetry from supported data sources.
- The system shall support simulated telemetry for development and demonstration.
- Each telemetry event shall contain a vehicle identifier, timestamp, and relevant vehicle metrics.
- The system shall validate incoming telemetry before processing.

### FR-02: Real-Time Vehicle Monitoring
- The system shall display the latest available location of each vehicle.
- The system shall display vehicle speed and operational status.
- The system shall update vehicle information as new telemetry is received.
- The system shall provide a consolidated fleet overview.

### FR-03: Overspeed Detection
- The system shall detect vehicles exceeding configurable speed limits.
- The system shall generate an overspeed event containing vehicle details and event timestamp.
- The system shall classify overspeed events according to configured severity rules.

### FR-04: Geofence Monitoring
- The system shall support predefined geographical boundaries.
- The system shall detect vehicle entry into and exit from configured geofences.
- The system shall generate corresponding geofence events.
- The system shall make geofence violations visible on the dashboard.

### FR-05: Engine Health Monitoring
- The system shall monitor available engine telemetry, including engine temperature.
- The system shall identify values exceeding configured operational thresholds.
- The system shall generate alerts for abnormal engine conditions.
- The system shall retain detected engine anomalies for historical analysis.

### FR-06: Intelligent Vehicle Risk Scoring
- The system shall calculate a risk score for each monitored vehicle.
- Risk calculations shall consider configurable operational and safety conditions.
- The system shall classify vehicles into risk categories.
- The system shall provide an explanation of the factors contributing to each risk score.

### FR-07: Alert Management
- The system shall generate alerts for critical vehicle events.
- Alerts shall include vehicle identification, event type, severity, timestamp, and relevant telemetry.
- The system shall distinguish between normal and critical events.
- The dashboard shall provide visibility into active and historical alerts.

### FR-08: Fleet Analytics & Historical Data
- The system shall maintain historical vehicle telemetry and incident records.
- The dashboard shall display fleet-level statistics.
- The system shall provide vehicle-specific event history.
- The system shall support analysis of vehicle activity and detected incidents.

## 🛡️ Non-Functional Requirements

Non-functional requirements define how reliably, efficiently, and securely Fleet Guardian AI should operate.

### NFR-01: Performance
- The platform should process incoming telemetry with minimal processing delay.
- Dashboard updates should reflect newly processed events with minimal latency.
- APIs should respond efficiently under expected demonstration workloads.

### NFR-02: Scalability
- The architecture should support increasing numbers of monitored vehicles.
- The streaming pipeline should support continuous event ingestion.
- Processing components should be designed to scale independently where practical.

### NFR-03: Reliability & Availability
- The system should handle temporary interruptions in telemetry sources gracefully.
- Processing failures should be logged and observable.
- Critical events should not be silently discarded.
- The system should support recovery from transient service failures.

### NFR-04: Data Integrity
- Incoming telemetry should be validated before processing.
- Events should include consistent vehicle identifiers and timestamps.
- Duplicate or delayed events should be handled safely.
- Historical records should preserve the original event context.

### NFR-05: Security
- APIs and system integrations should use appropriate authentication and authorization.
- Sensitive configuration and credentials should not be committed to source control.
- Data transmission should use secure communication protocols where supported.
- Access to operational information should follow least-privilege principles.

### NFR-06: Maintainability
- The codebase should use modular and clearly defined components.
- Business rules and alert thresholds should be configurable.
- Components should include appropriate logging and error handling.
- Documentation should be maintained alongside implementation changes.

### NFR-07: Observability
- The system should expose meaningful application logs.
- Processing errors and critical failures should be identifiable.
- Key processing and system health metrics should be measurable.

### NFR-08: Usability
- The dashboard should provide a clear overview of fleet health.
- Critical events should be visually distinguishable from normal events.
- Vehicle risk information should be easy to understand.
- The interface should support efficient navigation between fleet, vehicle, and incident views.

## 🧰 Technology Stack

| Layer | Technology |
|---|---|
| Streaming & Data Processing | Condense |
| Engineering AI Assistant | Vapr AI |
| Data Simulation | Condense Data Simulator |
| Backend | Python, FastAPI |
| Frontend | React |
| Streaming / Messaging | Kafka (subject to pipeline configuration) |
| Database | PostgreSQL or MongoDB |
| Real-Time Updates | WebSockets / HTTP |
| Version Control | Git & GitHub |

*The final technology choices will reflect the components successfully integrated into the working implementation.*

## 🗺️ Project Roadmap

- [ ] Establish Condense workspace and pipeline.
- [ ] Configure a simulated vehicle telemetry source.
- [ ] Validate end-to-end telemetry ingestion.
- [ ] Implement telemetry normalization and validation.
- [ ] Configure overspeed and geofence detection.
- [ ] Implement engine anomaly detection.
- [ ] Develop the Fleet Intelligence and risk-scoring engine.
- [ ] Configure normal and critical event routing.
- [ ] Implement backend APIs.
- [ ] Develop the live fleet monitoring dashboard.
- [ ] Integrate historical event storage.
- [ ] Test end-to-end event processing.
- [ ] Prepare the final demonstration.

## 🚀 Getting Started

### Prerequisites

- Python 3.11+
- Node.js and npm
- Git
- Access to a configured Condense workspace

### Clone the Repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd fleet-guardian-ai
```

### Project Structure

```text
fleet-guardian-ai/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── services/
│   │   ├── models/
│   │   └── core/
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   └── hooks/
│   └── package.json
│
├── condense/
│   ├── pipelines/
│   └── transforms/
│
├── docs/
│   ├── architecture.md
│   └── requirements.md
│
├── .gitignore
└── README.md
```

*The directory structure is a proposed starting point and will be updated to match the actual implementation.*

## 👥 Team

Built by a two-member engineering team for **Configure 2026 Hackathon**.

Our focus: combining real-time data streaming, intelligent event processing, and an intuitive operational dashboard to solve real-world fleet management challenges.

---

## 🎯 Project Vision

Fleet Guardian AI aims to make fleet operations smarter, safer, and more proactive.

**Every vehicle generates data. We turn that data into decisions.**
