# Hubballi Smart Waste AI – 24/7 Live Monitoring Persistence Architecture (Redis & MySQL)

**Document Version:** 1.0.0  
**Classification:** ARCHITECTURAL DESIGN & DDL PROPOSAL (Design Only; No Migrations Executed)  
**Target Environments:** Municipal Command & Operations Center (Hubballi Urban Scope Only)  
**Scope:** Multi-Worker Synchronization, High-Throughput Ingestion, and Historical Incident Persistence  

---

## 1. Executive Summary & Problem Formulation

### 1.1 The In-Memory Prototype Limitation
In the current Stage 2/3 prototype, the `LiveMonitoringService` operates as an **in-memory singleton** (`threading.RLock`, Python dictionaries `_areas`, `_vehicles`, `_alerts`, and circular list `_events`). While this architecture enables lightning-fast execution and zero database coupling in isolated testing (84/84 tests passing), it carries two fundamental production constraints:
1. **Multi-Worker WSGI Desynchronization:** In a production WSGI deployment (such as Gunicorn or uWSGI running 4–8 worker processes behind NGINX), each worker process maintains its own independent memory space. An incoming GPS telemetry batch processed by Worker A will not be reflected on the dashboard served by Worker B unless state is held in a shared data tier.
2. **Volatile Service Restart State:** If the Flask process restarts or the server reboots, active alert statuses (including staff acknowledgments), vehicle last-known coordinates, and transient event logs are lost.

### 1.2 Proposed Hybrid Persistence Architecture
To address these challenges without sacrificing sub-millisecond API response times or overwhelming relational storage with high-frequency GPS fixes, a **dual-tier hybrid persistence model** is specified:
- **Tier 1 (Sub-Millisecond Shared In-Memory State & Pub/Sub):** **Redis 7.x** manages live vehicle state hashes, heartbeat expiration sorted sets, active alert registries, and distributed leader locks.
- **Tier 2 (Relational Durability & Historical Audit):** **MySQL 8.0** provides persistent relational tables for alert lifecycle logs, historical vehicle trajectories, daily area performance summaries, and administrative audit trails.

---

## 2. Dual-Tier Data Flow & System Topology

```
+----------------------------------------------------------------------------------------------------+
|                                    INGESTION & CONSUMPTION CLIENTS                                 |
|  - Ingestion: Android Smartphones (Foreground Service) / AIS-140 Vehicle Hardware GNSS            |
|  - Consumption: Municipal Operations Center (Leaflet Map, Alerts Feed, Area Dashboards)            |
+-------------------------------------------------+--------------------------------------------------+
                                                  | HTTPS / REST (X-CSRF-Token / SHA-256 Bearer)
                                                  v
+----------------------------------------------------------------------------------------------------+
|                                    LOAD BALANCER & WSGI WORKERS                                    |
|                              NGINX Reverse Proxy -> Gunicorn (4-8 Workers)                         |
|  [Worker 1]                  [Worker 2]                  [Worker 3]                  [Worker 4]    |
+------+---------------------------+---------------------------+---------------------------+---------+
       |                           |                           |                           |
       +---------------------------+-------------+-------------+---------------------------+
                                                 |
                                                 v
+----------------------------------------------------------------------------------------------------+
|                              TIER 1: REDIS SHARED STATE & MESSAGING                                |
|  - Hashes: `hubli:monitoring:vehicle:{id}`         -> Live vehicle telemetry & coordinates          |
|  - Sorted Set: `hubli:monitoring:heartbeats`        -> Timestamp score for ZRANGEBYSCORE stale scan|
|  - Hashes: `hubli:monitoring:alert:{id}`           -> Active & Acknowledged municipal alerts       |
|  - Set: `hubli:monitoring:alerts:active`           -> Active alert IDs index                       |
|  - Bounded List: `hubli:monitoring:events`         -> Circular event log buffer (LPUSH + LTRIM)    |
|  - Distributed Lock: `hubli:monitoring:watchdog_lock` -> Single-worker watchdog leader election    |
|  - Pub/Sub: `hubli:monitoring:telemetry_feed`      -> Real-time WebSocket broadcasting             |
+------------------------------------------------+---------------------------------------------------+
                                                 | Asynchronous Write-Behind Worker (Celery / Thread)
                                                 v
+----------------------------------------------------------------------------------------------------+
|                              TIER 2: MYSQL 8.0 RELATIONAL PERSISTENCE                              |
|  - `monitoring_alerts`          -> Historical alert logs, occurrence counters, Ack/Resolve audit   |
|  - `monitoring_events`          -> Audit event buffer with severity, timestamps, and locality      |
|  - `area_daily_metrics`         -> 40-locality daily cleanliness trends and incident tallies       |
|  - `vehicle_telemetry_history`  -> Partitioned GPS trajectory points for compliance audit          |
+----------------------------------------------------------------------------------------------------+
```

---

## 3. Tier 1: Redis Data Structures & Key Specifications

Redis keys follow strict namespacing with standard expiration (`TTL`) to prevent memory leaks:

| Key Name / Pattern | Redis Data Type | TTL | Purpose |
| :--- | :---: | :---: | :--- |
| `hubli:monitoring:vehicle:{vehicle_id}` | `Hash` | 86,400s (24h) | Stores live telemetry: `lat`, `lng`, `speed_kmh`, `battery_percent`, `connectivity_status`, `data_label`, `last_heartbeat`. |
| `hubli:monitoring:heartbeats` | `Sorted Set` | None | Score = UNIX timestamp. Evaluated via `ZRANGEBYSCORE` to detect `Stale` ($> 90$s) and `Offline` ($> 300$s) devices in $O(\log N)$ time. |
| `hubli:monitoring:alert:{alert_id}` | `Hash` | 604,800s (7d) | Stores alert metadata: `alert_type`, `severity`, `locality`, `status`, `occurrence_count`, `acknowledged_by`. |
| `hubli:monitoring:alerts:active` | `Set` | None | Index of active and acknowledged alert IDs for fast retrieval. |
| `hubli:monitoring:events` | `List` | None | Circular audit event buffer capped to 1,000 items using `LPUSH` + `LTRIM 0 999`. |
| `hubli:monitoring:area:{locality}` | `Hash` | 86,400s (24h) | Current cleanliness score ($0-100$), status, pending complaints count, active drainage issues. |
| `hubli:monitoring:watchdog_leader` | `String` | 35s | Distributed lock (`SET ... NX PX 35000`) ensuring only ONE WSGI worker runs the evaluation tick. |
| `hubli:monitoring:telemetry_feed` | `Pub/Sub` | N/A | Publishes real-time telemetry updates to connected dispatch screens. |

### 3.1 Distributed Watchdog Leader Election
In a multi-worker WSGI environment, running background threads on every worker causes duplicate evaluations and race conditions. The watchdog uses a distributed lock:
```python
# Acquire leader lease for 35 seconds
is_leader = redis_client.set(
    "hubli:monitoring:watchdog_leader",
    worker_id,
    nx=True,
    px=35000
)
if is_leader:
    try:
        service.tick()
    finally:
        # Extend or release lock gracefully
        pass
```

---

## 4. Tier 2: MySQL Relational Schema (DDL Proposal)

> [!IMPORTANT]
> The following DDL statements are proposed for future database migration after municipal DBA approval. **In strict adherence to project safety rules, NO database migrations have been executed on MySQL.**

```sql
-- =============================================================================
-- Hubballi Smart Waste AI — 24/7 Monitoring Persistence Schema
-- Scope: Hubballi Urban Area Only (Dharwad Localities Excluded)
-- Status: PROPOSED DDL (Awaiting Migration Approval)
-- =============================================================================

-- 1. MONITORING ALERTS TABLE
CREATE TABLE IF NOT EXISTS `monitoring_alerts` (
    `alert_id` VARCHAR(32) NOT NULL,
    `alert_type` VARCHAR(64) NOT NULL,
    `severity` ENUM('Low', 'Medium', 'High', 'Critical') NOT NULL DEFAULT 'Medium',
    `locality` VARCHAR(100) NOT NULL,
    `vehicle_id` VARCHAR(64) NULL,
    `message` TEXT NOT NULL,
    `status` ENUM('Active', 'Acknowledged', 'Resolved') NOT NULL DEFAULT 'Active',
    `occurrence_count` INT UNSIGNED NOT NULL DEFAULT 1,
    `created_at` DATETIME NOT NULL,
    `last_seen_at` DATETIME NOT NULL,
    `acknowledged_by` VARCHAR(100) NULL,
    `acknowledged_at` DATETIME NULL,
    `resolved_at` DATETIME NULL,
    `metadata_json` JSON NULL,
    PRIMARY KEY (`alert_id`),
    INDEX `idx_alerts_status_locality` (`status`, `locality`),
    INDEX `idx_alerts_created_at` (`created_at`),
    INDEX `idx_alerts_vehicle` (`vehicle_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. MONITORING EVENT AUDIT LOG TABLE
CREATE TABLE IF NOT EXISTS `monitoring_events` (
    `event_id` VARCHAR(32) NOT NULL,
    `event_type` VARCHAR(64) NOT NULL,
    `locality` VARCHAR(100) NULL,
    `vehicle_id` VARCHAR(64) NULL,
    `details` TEXT NOT NULL,
    `severity` ENUM('Info', 'Warning', 'Critical') NOT NULL DEFAULT 'Info',
    `created_at` DATETIME NOT NULL,
    PRIMARY KEY (`event_id`),
    INDEX `idx_events_created_at` (`created_at`),
    INDEX `idx_events_locality` (`locality`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. AREA DAILY PERFORMANCE METRICS TABLE
CREATE TABLE IF NOT EXISTS `area_daily_metrics` (
    `metric_date` DATE NOT NULL,
    `locality_name` VARCHAR(100) NOT NULL,
    `avg_cleanliness_score` DECIMAL(5, 2) NOT NULL DEFAULT 100.00,
    `cleanliness_status` ENUM('Clean', 'Moderate', 'Needs Attention', 'Critical') NOT NULL DEFAULT 'Clean',
    `complaints_reported` INT UNSIGNED NOT NULL DEFAULT 0,
    `complaints_resolved` INT UNSIGNED NOT NULL DEFAULT 0,
    `drainage_incidents` INT UNSIGNED NOT NULL DEFAULT 0,
    `collection_completed` TINYINT(1) NOT NULL DEFAULT 0,
    `assigned_vehicle_number` VARCHAR(32) NULL,
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`metric_date`, `locality_name`),
    INDEX `idx_metrics_date` (`metric_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. HISTORICAL VEHICLE TELEMETRY TABLE (PARTITIONED BY MONTH)
CREATE TABLE IF NOT EXISTS `vehicle_telemetry_history` (
    `fix_id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    `vehicle_id` VARCHAR(64) NOT NULL,
    `recorded_at` DATETIME NOT NULL,
    `latitude` DECIMAL(10, 7) NOT NULL,
    `longitude` DECIMAL(10, 7) NOT NULL,
    `speed_kmh` DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    `battery_percent` TINYINT UNSIGNED NULL,
    `source_type` ENUM('phone_gps', 'dedicated_tracker', 'simulated') NOT NULL DEFAULT 'phone_gps',
    `data_label` VARCHAR(64) NOT NULL DEFAULT 'Verified Device Telemetry',
    `is_simulated` TINYINT(1) NOT NULL DEFAULT 0,
    `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`fix_id`, `recorded_at`),
    INDEX `idx_veh_time` (`vehicle_id`, `recorded_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
PARTITION BY RANGE (YEAR(recorded_at) * 100 + MONTH(recorded_at)) (
    PARTITION p202611 VALUES LESS THAN (202612),
    PARTITION p202612 VALUES LESS THAN (202701),
    PARTITION p_future VALUES LESS THAN MAXVALUE
);
```

---

## 5. Graceful Degradation & Production-Safety Audit

### 5.1 Vulnerabilities of Silent In-Memory Fallback
An exhaustive production-safety audit conducted on the persistence architecture revealed 5 critical failure modes if an in-memory fallback operates silently in a multi-worker production environment:
1. **Lost Telemetry on Process Restart:** In-memory state is volatile; process restarts or container recycling wipes current GPS coordinates, vehicle velocities, and battery telemetry.
2. **Lost Alerts and Acknowledgment State:** Municipal incident alerts and staff triage acknowledgments are stored exclusively in process RAM; restarts wipe critical unresolved incident histories.
3. **WSGI Worker Desynchronization:** In multi-worker deployments (Gunicorn/uWSGI), incoming telemetry processed by Worker A is invisible to Worker B, causing dashboard inconsistency.
4. **Duplicate Watchdog Execution:** Without shared Redis distributed locks, each independent worker process elects itself as leader, causing multiple simultaneous watchdog loops and duplicated alert generation.
5. **False Offline Detection:** Worker B inspecting heartbeats will find no record for a vehicle that transmitted exclusively to Worker A, generating false `OFFLINE` alerts.

### 5.2 Safe Degraded Mode Reporting
To prevent silent failure in production, the service enforces **Explicit Safe Degraded Mode**:
- `get_persistence_mode()` explicitly returns `PERSISTENT_REDIS`, `DEGRADED_IN_MEMORY`, or `IN_MEMORY_ISOLATED`.
- `is_production_safe()` returns `False` whenever physical Redis is disconnected.
- `get_degraded_reasons()` provides human-readable explanations of active risks.
- Dashboard KPI cards display the active persistence tier badge and render an alert banner when degraded.
- Diagnostic endpoint (`GET /api/monitoring/health`) exposes detailed `persistence_tier` status for automated uptime monitors (Prometheus/Grafana).

---

## 6. Implementation Readiness & Risk Mitigation

| Component | Status | Implementation Readiness & Precautions |
| :--- | :---: | :--- |
| **In-Memory Service Core** | `IMPLEMENTED & TESTED` | 20/20 isolated tests passing in `test_live_monitoring_isolated.py`. Thread-safe with `threading.RLock`. |
| **Redis Persistence Store Adapter** | `IMPLEMENTED & TESTED (ISOLATED)` | Implemented in `services/monitoring_redis_store.py`. Verified via 11/11 isolated unit tests in `test_redis_persistence_isolated.py`. Multi-worker consistency, heartbeat sorted sets, event deduplication, and safe degraded mode verified. |
| **Distributed Leader Election** | `IMPLEMENTED & TESTED (ISOLATED)` | Implemented with atomic `SET NX PX` and Redlock Lua release script. Lease expiration and standby worker takeover verified in isolated tests. |
| **Safe Degraded Mode & Health Reporting** | `IMPLEMENTED & TESTED (ISOLATED)` | Tested in isolated test harness; exposes explicit `is_production_safe=False` and warning reasons when physical Redis is offline. |
| **Physical Redis Live Integration** | `PENDING DEPLOYMENT` | Wire integration probed via `test_redis_live_integration.py` (10/10 tests reporting explicit `[INTEGRATION PENDING]` status due to absent Redis daemon on host). |
| **MySQL Relational Tables** | `PROPOSED DDL (DESIGN ONLY)` | Complete DDL drafted and partitioned. Strictly unexecuted in adherence to the zero-migration policy; awaiting municipal DBA review. |
| **Physical IoT & GNSS Trackers** | `PENDING HARDWARE` | Pending deployment of physical AIS-140 GPS hardware units on municipal fleet and ultrasonic IoT fill sensors in street bins. |
