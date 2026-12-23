# Hubballi Smart Waste AI – 24/7 Area-Wise Live Monitoring & Fleet Tracking Architecture and API Specification

**Document Version:** 2.1.0  
**Status:** IMPLEMENTED & TESTED (In-Memory Core Engine & Redis Persistence Adapter; 31/31 Passing Monitoring Tests [20 isolated service tests + 11 isolated Redis persistence tests]; 95/95 Total Project Isolated Tests Passing; Physical Redis Wire Integration Probed & Degraded Fallback Audited; Hardware GPS & Relational DDL Migrations Pending)  
**Scope:** Hubballi Urban Area (40 Canonical Localities; Dharwad Strictly Excluded)  
**Primary Implementations:**  
- Engine & Service: `services/live_monitoring.py`  
- Redis Persistence Layer: `services/monitoring_redis_store.py`  
- REST Endpoints & Web Route: `app.py` (`/monitoring`, `/api/monitoring/*`, `/api/map-data`)  
- Frontend GIS Dashboard: `templates/live_monitoring.html`  
- Navigation Integration: `templates/base.html`  
- Isolated Test Suites:  
  - `tests/test_live_monitoring_isolated.py` (20/20 tests passing)  
  - `tests/test_redis_persistence_isolated.py` (11/11 tests passing)  
  - `tests/test_redis_live_integration.py` (10/10 tests reporting explicit pending status on absent daemon)  

---

## 1. Executive Summary & Purpose

The **24/7 Area-Wise Live Monitoring and Fleet Tracking System** extends the Hubballi Smart Waste AI platform with continuous operational oversight across all municipal wards and localities in Hubballi. It consolidates:
1. **Area-Wise Cleanliness Scoring:** Real-time computation of cleanliness indices ($0 - 100$) for every one of the 40 verified Hubballi localities.
2. **24/7 Fleet & GPS Telemetry Tracking:** Live tracking of waste collection vehicles, monitoring vehicle movement, heartbeat vitality, online/stale/offline state transitions, and preserving last known coordinates during telemetry outages.
3. **Automated Incident & Alert Engine:** Instant heuristic detection and deduplication of civic crises—including garbage accumulation hotspots, drainage overflow emergencies, vehicle offline disconnects, and repeated citizen complaints.
4. **Time-Series Reporting:** Historical metrics aggregation across Daily (24-hour), Weekly (7-day), and Monthly (30-day) operational cycles.
5. **Role-Based Incident Mitigation:** Supervised lifecycle for alerts (`Active` $\to$ `Acknowledged` $\to$ `Resolved`) protected by role checks (`staff`, `admin`) and CSRF validation, while completely masking citizen private contact information from monitoring feeds.

---

## 2. System Architecture & Component Interactions

```
+----------------------------------------------------------------------------------------------------+
|                                    CLIENT BROWSER LAYER                                            |
|  - Leaflet.js Interactive Map (Hubballi Bounds: [15.28, 75.05] to [15.42, 75.25])                  |
|  - Area Card Grid (40 Monitored Localities with Color-Coded Cleanliness Badges)                   |
|  - Real-Time Fleet Telemetry Table (Online / Stale / Offline Badges + Last Heartbeat)              |
|  - Automated Alert Feed with Staff / Admin Acknowledge & Resolve Actions                           |
+-------------------------------------------------+--------------------------------------------------+
                                                  | REST API (JSON) + CSRF
                                                  v
+----------------------------------------------------------------------------------------------------+
|                                      FLASK WEB APPLICATION                                         |
|  - GET  /monitoring                       -> Renders Jinja2 HTML Dashboard                         |
|  - GET  /api/monitoring/summary           -> Aggregated Municipal KPIs                             |
|  - GET  /api/monitoring/areas[/<name>]    -> Area-Wise Scoring & Incident Breakdown                |
|  - GET  /api/monitoring/vehicles          -> Live Telemetry & Connectivity Vitality                |
|  - GET  /api/monitoring/alerts            -> Deduplicated Incident Alert Feed                      |
|  - POST /api/monitoring/alerts/<id>/ack   -> RBAC (Staff/Admin) Alert Acknowledgment               |
|  - POST /api/monitoring/alerts/<id>/solve -> RBAC (Staff/Admin) Alert Resolution                   |
|  - GET  /api/monitoring/health            -> Watchdog Thread Diagnostics                           |
|  - GET  /api/monitoring/reports           -> Daily / Weekly / Monthly Aggregations                 |
|  - GET  /api/map-data                     -> Combined Spatial Payload (Areas, Bins, Vehicles)      |
+-------------------------------------------------+--------------------------------------------------+
                                                  | Thread-Safe Service Calls
                                                  v
+----------------------------------------------------------------------------------------------------+
|                             LIVE MONITORING SERVICE (live_monitoring.py)                           |
|  - Thread-Safe Service Singleton with threading.RLock()                                            |
|  - 40 Hubballi Localities State Registry (AreaMonitoringState)                                     |
|  - Live Vehicle State Registry (VehicleLiveState) with Provenance Isolation                        |
|  - Alert Deduplication & History Queue (MonitoringAlert)                                           |
|  - Event Audit Store (MonitoringEvent)                                                             |
|  - Background Daemon Watchdog Thread (_watchdog_loop, configurable 30s ticks)                      |
+----------------------+--------------------------+----------------------------+---------------------+
                       |                          |                            |
                       v                          v                            v
          +-----------------------+  +-------------------------+  +--------------------------+
          |  hubballi_localities  |  |      gps_telemetry      |  |   Database Provider      |
          |  40 Valid Localities  |  |  Stage 2.2 Offline Batch|  |   (Reports, Bins, Tasks) |
          |  (Dharwad Excluded)   |  |  Verified Telemetry Feed|  |   (Mocked in Tests)      |
          +-----------------------+  +-------------------------+  +--------------------------+
```

---

## 3. Core Subsystems

### 3.1 40-Locality Canonical Registry & Cleanliness Scoring
The monitoring system initializes state for all 40 canonical Hubballi localities defined in `services/hubballi_localities.py`. All Dharwad localities (`Malmaddi`, `Saptapur`, `Sattur`, `Lakamanahalli`, `Navalur`, `Haliyal Road`, `Kelageri`, `Gandhi Nagar Dharwad`, `Tewari Nagar`, `Prabhat Colony`, `CB Nagar`) are strictly excluded.

**Cleanliness Scoring Algorithm:**
Every locality starts with a base cleanliness score of $100.0$. Scores are adjusted dynamically upon evaluation:
$$\text{Score} = \max\Big(0.0, \, 100.0 - (15.0 \times N_{\text{complaints}}) - (25.0 \times N_{\text{drainage}}) - (10.0 \times N_{\text{hotspots}})\Big)$$

**Cleanliness Status Tiers:**
- **Clean ($80.0 - 100.0$):** Normal operations, green badge.
- **Moderate ($60.0 - 79.9$):** Isolated incidents, yellow/amber badge.
- **Needs Attention ($40.0 - 59.9$):** Multiple active incidents, orange badge.
- **Critical ($0.0 - 39.9$):** Severe waste accumulation or drainage overflow, crimson badge.

### 3.2 24/7 Fleet Telemetry & Connectivity State Machine
The system ingests GPS fixes from two sources:
1. **Live Ingested Telemetry (Stage 2.2 API):** Authenticated via SHA-256 Bearer tokens through `/api/gps/v1/locations/batch`. Carries `is_simulated = False` and `data_label = "Verified Device Telemetry"`.
2. **Database Demo Seeds:** Static seeded collection vehicles from `collection_vehicles` table. Carries `is_simulated = True` and `data_label = "Simulated Fleet GPS"`.

**Heartbeat & Vitality Transitions:**
Connectivity vitality is computed using the elapsed time $\Delta t = T_{\text{current}} - T_{\text{heartbeat}}$:
- **Online:** $\Delta t \le 90\text{ seconds}$. Vehicle actively transmitting fixes.
- **Stale:** $90\text{ seconds} < \Delta t \le 300\text{ seconds}$. Communication delayed; warning state.
- **Offline:** $\Delta t > 300\text{ seconds}$ (or no heartbeat recorded). Device considered disconnected.

**Graceful Degradation & Last Known Location:**
When live GPS ingestion ceases for a verified vehicle:
- The system preserves its last recorded valid latitude, longitude, and speed.
- It calculates telemetry age from the last verified heartbeat.
- It transitions status to `Stale` and then `Offline`.
- **CRITICAL:** The system never clobbers last known live coordinates with static database fallback seeds.

### 3.3 Automated Incident Alerting & Deduplication Engine
The watchdog evaluates operational rules every cycle:
- **`GARBAGE_ACCUMULATION`:** Emitted when a locality has $\ge 3$ unresolved citizen complaints.
- **`DRAINAGE_OVERFLOW`:** Emitted when an active drainage/flood report is recorded in the locality.
- **`VEHICLE_OFFLINE`:** Emitted when a verified device (`is_simulated = False`) transitions to `Offline`.
- **`MISSED_COLLECTION`:** Emitted when a locality's collection schedule is overdue.
- **`REPEATED_COMPLAINTS`:** Emitted when unresolved complaints persist across multiple evaluation windows.

**Deduplication Protocol:**
To prevent operator alert fatigue:
1. A unique deterministic deduplication key is generated:  
   `key = "{alert_type}_{locality}_{vehicle_id}"`
2. If an active alert with this key already exists:
   - Its `occurrence_count` is incremented by 1.
   - Its `last_seen` timestamp is updated to the current time.
   - No duplicate alert record is created.
3. If an alert is explicitly resolved by staff, a subsequent violation generates a new active alert cycle.

### 3.4 Operational Watchdog Thread & Recovery
- The watchdog runs as a background Python daemon thread (`_watchdog_loop`) with configurable tick intervals (default 30 seconds).
- All shared mutations use `threading.RLock()` to guarantee thread safety across concurrent web requests and watchdog ticks.
- `reset_state()` provides clean recovery during server restarts or isolated unit testing, restoring pristine state for all 40 localities.

---

## 4. API Specification

### 4.1 Summary KPIs
- **Endpoint:** `GET /api/monitoring/summary`
- **Authentication:** Public
- **Response Format:**
```json
{
  "total_monitored_areas": 40,
  "active_monitoring_areas": 40,
  "average_cleanliness_score": 92.5,
  "cleanliness_breakdown": {
    "clean": 36,
    "moderate": 3,
    "needs_attention": 1,
    "critical": 0
  },
  "pending_complaints_total": 5,
  "active_drainage_reports_total": 1,
  "active_hotspots_total": 2,
  "fleet_status": {
    "total_vehicles": 8,
    "online": 4,
    "stale": 1,
    "offline": 3,
    "verified_live_devices": 2,
    "simulated_vehicles": 6
  },
  "alerts_summary": {
    "active": 3,
    "acknowledged": 1,
    "resolved": 12,
    "critical_count": 1
  },
  "watchdog": {
    "is_running": true,
    "tick_count": 142,
    "last_tick": "2026-11-26T14:15:30.123456"
  },
  "server_time": "2026-11-26T14:15:45.000000"
}
```

### 4.2 Locality Monitoring
- **Endpoint:** `GET /api/monitoring/areas`
- **Optional Parameter:** `?status=Clean|Moderate|Needs Attention|Critical`
- **Response Format:**
```json
{
  "total_areas": 40,
  "areas": [
    {
      "locality": "Gokul Road",
      "zone": "Industrial / Commercial",
      "cleanliness_score": 85.0,
      "cleanliness_status": "Clean",
      "pending_complaints": 1,
      "drainage_reports_active": 0,
      "unresolved_hotspots": 0,
      "collection_active": true,
      "assigned_vehicles": ["KA-25-G-1102"],
      "last_updated": "2026-11-26T14:15:30.123456",
      "is_online": true,
      "center_lat": 15.3582,
      "center_lng": 75.1124
    }
  ]
}
```

### 4.3 Single Area Detail
- **Endpoint:** `GET /api/monitoring/areas/<locality_name>`
- **Response Format:**
```json
{
  "locality": "Keshwapur",
  "cleanliness_score": 60.0,
  "cleanliness_status": "Moderate",
  "pending_complaints": 2,
  "drainage_reports_active": 1,
  "unresolved_hotspots": 1,
  "complaint_details": [
    {
      "id": 104,
      "tracking_code": "HBL-2026-000104",
      "waste_type": "Wet Waste",
      "status": "In Progress",
      "created_at": "2026-11-26 09:30:00"
    }
  ],
  "drainage_details": [
    {
      "reference_code": "DRN-2026-000012",
      "issue_type": "Blockage",
      "severity": "High",
      "status": "Under Investigation"
    }
  ],
  "vehicles_nearby": ["KA-25-G-1105"]
}
```
*(Note: Reporter names, personal emails, and phone numbers are stripped to preserve citizen privacy).*

### 4.4 Live Vehicle Tracking
- **Endpoint:** `GET /api/monitoring/vehicles`
- **Response Format:**
```json
{
  "total": 2,
  "vehicles": [
    {
      "vehicle_id": "KA-25-G-4401",
      "driver_name": "Ramesh Kumar",
      "current_lat": 15.3647,
      "current_lng": 75.1240,
      "last_known_lat": 15.3647,
      "last_known_lng": 75.1240,
      "speed_kmh": 22.4,
      "heading_deg": 180.0,
      "status": "Online",
      "last_heartbeat": "2026-11-26T14:15:10.000000",
      "heartbeat_age_seconds": 20,
      "assigned_area": "Vidya Nagar",
      "is_simulated": false,
      "data_label": "Verified Device Telemetry"
    }
  ]
}
```

### 4.5 Alert Management (RBAC Enforced)
- **GET `/api/monitoring/alerts`:** Returns active, acknowledged, and resolved alerts.
- **POST `/api/monitoring/alerts/<alert_id>/ack`:** Acknowledges an active alert.
  - **Required Role:** `staff` or `admin` (Unauthenticated or `citizen` returns `403 Forbidden`).
  - **Header Required:** `X-CSRF-Token` or form field `csrf_token`.
- **POST `/api/monitoring/alerts/<alert_id>/resolve`:** Resolves an alert.
  - **Required Role:** `staff` or `admin`.
  - **Header Required:** `X-CSRF-Token` or form field `csrf_token`.

### 4.6 Watchdog Health Diagnostics
- **Endpoint:** `GET /api/monitoring/health`
- **Response Format:**
```json
{
  "service_status": "HEALTHY",
  "watchdog_worker_running": true,
  "watchdog_interval_sec": 30.0,
  "tick_count": 892,
  "uptime_seconds": 26760,
  "uptime_human": "7h 26m 0s",
  "last_tick_at": "2026-11-26T14:15:30Z",
  "total_areas_monitored": 40,
  "total_vehicles_tracked": 8,
  "active_alerts": 2,
  "total_events_recorded": 50,
  "persistence_tier": {
    "store_type": "RedisMonitoringStore",
    "persistence_mode": "PERSISTENT_REDIS",
    "is_production_safe": true,
    "degraded_reasons": [],
    "connected": true,
    "worker_id": "worker-primary",
    "is_leader": true
  },
  "hardware_dependencies": {
    "gps_receivers": "Android Smartphone GPS (Foreground Service) or AIS-140 Vehicle Tracker",
    "telemetry_protocol": "HTTPS POST /api/gps/v1/locations/batch (Common JSON v1.0)",
    "server_runtime": "WSGI Python Application + Persistent Background Watchdog Thread"
  }
}
```

### 4.7 Time-Series Historical Reporting
- **Endpoint:** `GET /api/monitoring/reports?timeframe=daily|weekly|monthly`
- **Response Format:**
```json
{
  "timeframe": "weekly",
  "window_days": 7,
  "average_cleanliness": 91.2,
  "total_complaints_filed": 42,
  "total_complaints_resolved": 38,
  "drainage_incidents": 4,
  "vehicle_uptime_percentage": 94.6,
  "alerts_raised": 8,
  "alerts_resolved": 7,
  "generated_at": "2026-11-26T14:15:30.123456"
}
```

---

## 5. Security & Data Integrity Protections

1. **Role-Based Mutation Controls:** Only authenticated accounts with role `staff` or `admin` are permitted to acknowledge or resolve alerts. Citizens or unauthenticated requests are rejected with HTTP 403.
2. **CSRF Protection:** State-changing alert endpoints validate `X-CSRF-Token` or form `csrf_token` against the authenticated session token.
3. **Hubballi Boundary Validation:** Telemetry coordinates and locality assignments are strictly checked against Hubballi bounding boxes ($15.28^\circ\text{N} \le \text{lat} \le 15.42^\circ\text{N}$ and $75.05^\circ\text{E} \le \text{lng} \le 75.25^\circ\text{E}$). Dharwad locations are rejected.
4. **Citizen Privacy Safeguards:** Area detail and incident responses strictly filter out citizen personal identifiers (`phone`, `email`, `reporter_name`) preventing unauthorized public surveillance.
5. **Audit Logging:** Alert acknowledgments and resolutions trigger audit records in the database `audit_logs` table.

---

## 6. Testing & Verification

The live monitoring module has been verified via `tests/test_live_monitoring_isolated.py` with **20/20 passing tests** with `get_db()` mocked to raise `AssertionError` to guarantee zero database coupling:

| Test ID | Test Name | Verified Behavior |
|---------|-----------|-------------------|
| `test_01` | `test_catalogue_initialization_40_areas_dharwad_excluded` | Exactly 40 Hubballi localities initialized; zero Dharwad localities. |
| `test_02` | `test_cleanliness_scoring_and_status_transitions` | Deterministic score deductions; Clean $\to$ Moderate $\to$ Needs Attention $\to$ Critical. |
| `test_03` | `test_live_telemetry_ingestion` | Ingests coordinates, speed, and updates area link with `Verified Device Telemetry`. |
| `test_04` | `test_vehicle_connectivity_online_stale_offline` | Heartbeat age correctly dictates Online ($\le 90\text{s}$), Stale ($91-300\text{s}$), and Offline ($> 300\text{s}$). |
| `test_05` | `test_missing_gps_graceful_last_known_location` | Telemetry cessation preserves last known coordinates without clobbering by database fallback. |
| `test_06` | `test_garbage_accumulation_alert_generation` | $\ge 3$ unresolved complaints generates `GARBAGE_ACCUMULATION` alert. |
| `test_07` | `test_drainage_overflow_alert_generation` | Active drainage report generates `DRAINAGE_OVERFLOW` alert. |
| `test_08` | `test_vehicle_offline_alert_generation` | Verified vehicle disconnecting generates `VEHICLE_OFFLINE` alert. |
| `test_09` | `test_alert_deduplication` | Repeated evaluation ticks increment `occurrence_count` without duplicate records. |
| `test_10` | `test_alert_acknowledgment_and_resolution` | Complete alert lifecycle: `Active` $\to$ `Acknowledged` $\to$ `Resolved`. |
| `test_11` | `test_role_based_alert_authorization_and_csrf` | Citizens/unauthenticated rejected with 403; staff/admin authorized with CSRF. |
| `test_12` | `test_time_series_reports_daily_weekly_monthly` | Aggregates uptime, complaints, and scores across daily, weekly, and monthly frames. |
| `test_13` | `test_watchdog_health_and_service_state` | Diagnostics endpoint reports uptime, tick count, and thread vitality. |
| `test_14` | `test_deterministic_reset_and_server_recovery` | `reset_state()` clears volatile history and resets clean 40-area baseline. |
| `test_15` | `test_citizen_privacy_protected_in_monitoring` | Citizen emails and phone numbers are completely masked from monitoring payloads. |
| `test_16` | `test_duplicate_watchdog_thread_prevention_and_lifecycle` | Calling `start_watchdog()` repeatedly does not spawn duplicate threads; start/stop cycle is clean. |
| `test_17` | `test_acknowledged_alert_lifecycle_preservation` | Ticks while an alert is acknowledged increment occurrence count while preserving `Acknowledged` status. |
| `test_18` | `test_multi_vehicle_offline_alert_isolation` | Distinct offline alerts generated for multiple vehicles in same area; resolving one does not resolve others. |
| `test_19` | `test_dharwad_locality_endpoint_exclusion` | Requesting `/api/monitoring/areas/Malmaddi` returns HTTP 400 with `DHARWAD_LOCALITY_EXCLUDED`. |
| `test_20` | `test_vehicle_speed_and_connectivity_retention` | Retains live speed when Online; drops speed to 0.0 when transitioning to Stale or Offline. |

### 6.2 Redis Persistence State Layer Test Suite (`tests/test_redis_persistence_isolated.py`)

The persistent state layer adapter has been independently verified via `tests/test_redis_persistence_isolated.py` with **11/11 passing tests** with zero database coupling:

| Test ID | Test Name | Verified Behavior |
|---------|-----------|-------------------|
| `test_01` | `test_redis_connection_failure_and_graceful_fallback` | Simulates socket drop; verifies fallback to in-memory store without throwing 500 errors. |
| `test_02` | `test_redis_automatic_reconnection` | Simulates daemon recovery; verifies `try_reconnect()` restores normal operations. |
| `test_03` | `test_state_persistence_across_service_restarts` | State in Redis survives service destruction; newly instantiated service reloads full state. |
| `test_04` | `test_multi_worker_state_consistency` | Worker 1 ingests telemetry; Worker 2 concurrently reads synchronized live vehicle state. |
| `test_05` | `test_distributed_watchdog_leader_election_and_atomic_release` | Single worker acquires leader lock; atomic Lua release script prevents unauthorized unlock. |
| `test_06` | `test_distributed_watchdog_lock_expiry_and_standby_takeover` | Short lease expiry triggers clean takeover by standby worker without duplicate ticks. |
| `test_07` | `test_alert_lifecycle_persistence_across_workers` | Alert created by Worker 1, acknowledged by Worker 2, and resolved; history preserved. |
| `test_08` | `test_vehicle_heartbeat_persistence_and_stale_offline_transitions` | Heartbeat in Redis sorted set triggers Offline ($> 300\text{s}$) transition and alert across workers. |
| `test_09` | `test_duplicate_event_prevention` | Duplicate event IDs are atomically rejected via Redis `SADD seen` check. |
| `test_10` | `test_isolated_tests_forbid_real_mysql_and_practice_db` | Guarantees real database `get_db()` is strictly forbidden and never contacted. |
| `test_11` | `test_11_production_safety_audit_degraded_mode_reporting` | Validates production safety audit: transitions to DEGRADED_IN_MEMORY and is_production_safe=False during Redis failure; surfaces WSGI worker desync warnings; recovers cleanly. |

---

## 7. Operational Realities, Production Hardware Dependencies & Persistence Architecture

### 7.1 Current Implementation State
- **Runtime:** Single-process or multi-worker WSGI runtime with thread-safe singleton or distributed Redis state store.
- **Python Redis Client:** Installed (`redis==8.1.0` with `async-timeout==5.0.1`).
- **Data Persistence:** 
  - **Tier 1 (Redis):** `IMPLEMENTED & TESTED (ISOLATED)`. `services/monitoring_redis_store.py` manages vehicle hashes, heartbeat sorted sets, alert sets, and distributed leader locks. 11/11 isolated tests passing.
  - **Tier 2 (MySQL DDL):** `PROPOSED DDL (DESIGN ONLY)`. Partitioned schema proposed in `MONITORING_PERSISTENCE_ARCHITECTURE_REDIS_MYSQL.md`. Strictly unexecuted in adherence to safety restrictions.
  - **In-Memory Fallback & Safe Degraded Mode:** `IMPLEMENTED & TESTED`. Automatically active when Redis is unconfigured, offline, or during isolated unit testing. Surfaces `is_production_safe: False`, `persistence_mode: DEGRADED_IN_MEMORY`, and specific degradation warnings.
- **Telemetry Feeds:** Tested via software HTTP clients and mock providers.
- **Physical Integration Status:** Live wire integration probed via `test_redis_live_integration.py` (10/10 tests reporting explicit `[INTEGRATION PENDING]` status due to absent physical Redis daemon on the Windows host).

### 7.2 Requirements for Genuine 24/7 Production Deployment
To transition this prototype into a 24/7 municipal operations center deployment, the following hardware and infrastructure prerequisites are required:

1. **Vehicle Hardware (AIS-140 GNSS Trackers):**
   - Commercial AIS-140 compliant GPS/GSM telematics control units hardwired to vehicle battery and ignition with internal battery backup.
   - Dual-frequency GNSS receivers (GPS + NavIC/IRNSS) supporting $\le 2.5\text{m}$ CEP positioning accuracy.
   - SIM cards with dedicated M2M APN connectivity supporting MQTT or HTTPS batch store-and-forward.
2. **Alternative Driver Mobile Hardware (Android):**
   - Android enterprise-managed smartphones (Samsung Knox or Android Enterprise Dedicated Device mode).
   - Dedicated foreground service (`FOREGROUND_SERVICE_LOCATION`) with `WAKE_LOCK` and persistent sticky notification.
   - Offline SQLite/Room buffer storing fixes during cellular dead zones with exponential backoff upload.
3. **Server & Infrastructure Resilience:**
   - Multi-worker WSGI deployment (Gunicorn / uWSGI) backed by physical **Redis 7.x cluster** for distributed vehicle state synchronization across worker processes.
   - Persistent MySQL 8.0 schema for historical GPS fixes and alert audit logs (see proposed DDL in `MONITORING_PERSISTENCE_ARCHITECTURE_REDIS_MYSQL.md`).
   - Systemd service unit or Kubernetes deployment with health liveness and readiness probes (`/api/monitoring/health`).
   - 24/7 uninterrupted power supply (UPS) and dual ISP failover for municipal monitoring screens.
