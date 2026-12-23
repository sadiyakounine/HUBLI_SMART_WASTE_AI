# P2-03 — Complete Implementation Execution Plan (Checklist Items 9–15)

**Plan ID:** `P2-03`  
**Date:** `2026-12-07` (`20:52 IST`)  
**Source Audit:** [`docs/P2_02_ITEMS_9_TO_15_READ_ONLY_AUDIT_AND_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_02_ITEMS_9_TO_15_READ_ONLY_AUDIT_AND_PLAN.md)  
**Selected Scope:** **ALL ITEMS 9–15** *(Note: the supplied prompt excerpt truncated after Task 13 `"Do not invent ward"`; Tasks 13–15 details below incorporate all verified boundaries and findings from `P2-02` conservatively.)*  
**Authorization Status:** **EXECUTION `NOT APPROVED`** *(Detailed implementation preparation, dependency analysis, sequencing, risk assessment, and verification planning ONLY. Zero code modifications, zero SQL execution, zero DB/Redis changes, and zero physical hardware, GPS, or CCTV connections authorized yet.)*

---

## 1. Execution Principles & Mandatory Safety Controls

Every future implementation step under Items 9–15 MUST satisfy these project-wide invariants:

1. **Staging-First Rule & Zero `practice_db` Access:** Never execute unverified DDL, migrations, or write tests directly against `hubli_smart_waste_ai` (development) or production schemas, and never access `practice_db`.
2. **Pre-Edit Backup Rule:** Before modifying any Python, JS, HTML, JSON, or SQL file, create a verified pre-edit ZIP archive (`zipfile.ZipFile.testzip() is None`) plus an `INFORMATION_SCHEMA` snapshot and `mysqldump --single-transaction` + `.sha256` before any approved DB change. Never auto-drop databases.
3. **Security Preservation:** Never weaken authentication (`scrypt`), session expiry, CSRF (`WTF_CSRF_ENABLED=True`), visual SVG CAPTCHA, login rate limiting, or FIDO2/WebAuthn guards. Device ingestion endpoints (`/api/gps/v1/*`, `/api/iot/v1/*`) remain isolated from browser sessions using SHA-256 Bearer tokens + `X-Device-Id`.
4. **Provenance & Data Honesty:** Always keep `Simulated` (`is_simulated=True`) records strictly separated from `Verified` physical hardware/device data (`is_simulated=False`); never invent official ward assignments; never modify canonical 40 Hubballi localities without explicit approval; never fabricate ML metrics or test images.
5. **Default-Disabled Hardware & Surveillance Flags:** Keep `ENABLE_REDIS_MONITORING=false` (unless explicitly enabled in staging/prod) and `ENABLE_CCTV_PIPELINE=false`; zero automatic connections to ESP32 nodes, external GPS trackers, or RTSP/ONVIF streams.

---

## 2. Dependency Analysis & Execution Sequence (DAG)

```text
[Track A: DB Foundation (Task 9)]
   A1. Resolve Gate 5 Staging DDL Blocker (P2-01AC Option A or B)
   A2. Guard tests/test_full_suite.py & add SHA-256 restore/verify helpers
   A3. Validate Gate 5/6 on hubli_smart_waste_ai_staging -> Dev DDL reconciliation (DBA)
         │
         ├──────────────────────────────────────────────────────────┐
         ▼                                                          ▼
[Track C: Telemetry Persistence (Tasks 11 & 10)]          [Track D: CCTV Design (Task 12)]
   C1. Task 11: gps_devices + gps_telemetry_fixes           D1. Gate-locked services/cctv_pipeline.py
       + MySQL repos + /api/map-data live overlay               (ENABLE_CCTV_PIPELINE=false) +
   C2. Task 10: iot_devices + iot_sensor_readings               migration_phase6a_cctv.sql DDL spec
       + POST /api/iot/v1/telemetry/batch                       (Zero live RTSP until pilot gate)

[Track B: Data & ML Validation (Tasks 13, 14, 15) — Zero Hardware Dependency; Independent of Track C]
   B1. Task 13: Expose ward_status in /api/map-data & UI + offline GIS/Gazette importer (no fake wards)
   B2. Task 14: Clarify PROVENANCE.md offsets + graph connectivity/anomaly checks (40 localities intact)
   B3. Task 15: Near-duplicate pHash/dHash leakage audit + ml/evaluate_independent_test.py (+ lazy TF)
```

### Sequenced Execution Checkpoints (All `NOT APPROVED` Until Signed)

| Checkpoint | Tasks Included | Dependencies | Gate Type |
|---|---|---|---|
| **Exec-Stage 1** | **Task 9** (`A1`–`A2`: Gate 5 staging init, `test_full_suite.py` guard, `backup_restore.py` SHA-256 verify/restore helper) | Gate 5 Option A/B approval (`P2-01AC`) | Staging DB + Isolated Tests |
| **Exec-Stage 2** | **Task 13, Task 14, Task 15** (`B1`–`B3`: `ward_status` UI/API, `PROVENANCE.md` + graph test, ML leakage audit + hold-out evaluator + optional lazy TF) | None (offline/read-only testable; GIS/unseen test images external for final sign-off) | Code + Isolated Tests + Data Audit |
| **Exec-Stage 3** | **Task 11** (`C1`: `MySqlGpsTelemetryRepository`, `gps_devices`/`gps_telemetry_fixes` DDL, `/api/map-data` & `static/app.js` live overlay) | Exec-Stage 1 + DBA DDL approval | Isolated Tests + Staging MySQL |
| **Exec-Stage 4** | **Task 10** (`C2`: `services/iot_telemetry.py`, `POST /api/iot/v1/telemetry/batch`, `iot_devices`/`iot_sensor_readings` DDL, simulated/physical UI split) | Exec-Stage 1 & 3 patterns + DBA DDL approval | Isolated Contract Tests *(Hardware Bench Separate)* |
| **Exec-Stage 5** | **Task 12** (`D1`: `services/cctv_pipeline.py` with `ENABLE_CCTV_PIPELINE=false`, `migration_phase6a_cctv.sql`, UI `PROPOSED` state) | Exec-Stage 1 + Legal/Privacy Spec | Offline Mock-Frame Tests Only *(Pilot Separate)* |

---

## 3. Detailed Execution Plans (`Task 9` through `Task 15`)

### Task 9 — Development Database Safety Plan
- **Objective:** Verify development DB health cleanly (`hubli_smart_waste_ai`), unblock staging schema verification (`Gate 5`), guard test runners, and close restore/DDL gaps safely.
- **Concrete Execution Steps (When Approved):**
  1. **Staging Unblock (`Gate 5`):** Execute `P2-01AC` Option A (DBA initializes `hubli_smart_waste_ai_staging` using `schema.sql` -> `migration_complete.sql` -> `P2-01D` `A-01`–`A-06` under `SIGNAL` guard, `--force` off; verify as `hubli_staging_app@127.0.0.1`) before proposing dev DDL changes.
  2. **Test-Suite Guard (`tests/test_full_suite.py`):** Prepend `SELECT DATABASE()` equality check against `app.get_db_config()["database"]` before `#L30` (`SHOW TABLES`) and `#L94` (`POST /report`) so staging tests fail closed if misrouted.
  3. **Backup & Restore Tooling (`database/backup_restore.py`):** Keep existing `"x"` JSON backup untouched; add `verify_backup_integrity(backup_path)` + `verify_sql_dump_sidecar(sql_path, sha256_path)` checking SHA-256 digest, `-- MySQL dump` header, `-- Dump completed on` footer, and zero cross-DB `USE` statements, plus read-only `inspect_schema_parity(expected_columns)` verifying `P2-01D` `A-01`..`A-05`.
  4. **Development DB Parity Reconciliation (Separate DBA Checkpoint Only):** After clean staging verification, DBA captures `hubli_smart_waste_ai` `mysqldump` + `.sha256` (`pre_dev_sync_*.sql`), runs read-only `SHOW COLUMNS` / `SELECT DISTINCT status` pre-checks (`A-02`, `A-04`), and applies ONLY additive guarded DDL (`A-01`–`A-05`).
- **Pre-Conditions / Prohibitions:** Never execute SQL without approval; never run `test_full_suite.py` unguarded against dev; zero auto-drop on failure.
- **Verification Criteria:** `219/219` isolated tests green (`test_database_backup_isolated.py` + new SHA-256 sidecar tests); staging `SHOW COLUMNS` matches `A-01`–`A-05`; dev row counts (`12` tables) preserved intact.
- **Exact Files Targeted:** `tests/test_full_suite.py`, `database/backup_restore.py`, `tests/test_database_backup_isolated.py`, `database/migration_complete.sql` *(only under separate DBA approval)*.

---

### Task 10 — Physical IoT Integration Plan (`ESP32`, Ultrasonic, HX711, MQ-135, Water-Level)
- **Objective:** Build the backend software contract, device authentication, validation, and provenance-isolated persistence for physical ESP32 bin and drainage sensors without enabling or simulating hardware as live.
- **Hardware & Communication Architecture:**
  - **Bin Telemetry Profile (`bin_node`):** ESP32 MCU reading ultrasonic sensor (fill height cm / derived `%` against calibrated `bin_height_cm` & deadband), HX711 load cell (`weight_kg` with tare offset & max capacity clamp), MQ-135 gas sensor (`mq135_ppm` / raw ADC baseline ratio), `battery_mv`, `rssi_dbm`.
  - **Drainage Telemetry Profile (`drainage_node`):** ESP32 MCU reading waterproof ultrasonic/pressure transducer (`water_level_cm`, derived overflow threshold flag), `battery_mv`, `rssi_dbm`.
  - **Transport Security:** Direct `HTTPS POST /api/iot/v1/telemetry/batch` (or internal MQTT-to-HTTP bridge translating broker messages into authenticated HTTPS batches) using `Authorization: Bearer <token>` + `X-Device-Id`, validated via constant-time `hmac.compare_digest` against stored SHA-256 digests (`0` plaintext tokens stored; CSRF/session cookie bypassed strictly for `/api/iot/v1/*` identical to `_is_gps_api_request()` at `app.py#L469`).
- **Proposed Database Tables (`database/migration_phase2_iot.sql` — Unexecuted Spec):**
  - `iot_devices`: `device_id` (`VARCHAR(64)` PK), `device_profile` (`ENUM('bin_node','drainage_node')`), `target_ref_code` (`bin_code` or drainage site ID), `token_sha256` (`CHAR(64)`), `is_active` (`BOOLEAN`), `is_simulated` (`BOOLEAN NOT NULL DEFAULT FALSE`), calibration metadata (`bin_height_cm`, `empty_weight_kg`, `mq135_baseline_r0`, `warning_water_cm`), `last_heartbeat_at`, `created_at`.
  - `iot_sensor_readings`: `reading_id` (`BIGINT AUTO_INCREMENT` PK), `device_id` (FK), `boot_epoch` (`INT UNSIGNED`), `sequence_no` (`BIGINT UNSIGNED`), `recorded_at` (`DATETIME(6)` UTC, year `>= 2020`, `<= received_at + 300s`), `received_at` (`DATETIME(6)` UTC server stamp), `fill_level_percent` (`DECIMAL(5,2)` NULL, `[0,100]`), `weight_kg` (`DECIMAL(8,2)` NULL, `[0, 5000]`), `mq135_ppm` (`DECIMAL(8,2)` NULL, `[0, 10000]`), `water_level_cm` (`DECIMAL(7,2)` NULL, `[0, 1000]`), `battery_mv` (`INT` NULL), `rssi_dbm` (`INT` NULL), `quality_flag` (`ENUM('VALID','CALIBRATION_REQUIRED','OUTLIER_QUARANTINED')`), `is_simulated` (`BOOLEAN NOT NULL DEFAULT FALSE`), `UNIQUE KEY uq_iot_seq (device_id, boot_epoch, sequence_no)`.
- **Proposed API Contract (`POST /api/iot/v1/telemetry/batch`):**
  - `256 KB` payload cap (`_read_bounded_json_body`), `<= 100` readings/batch, strict type/finite/range validation per `device_profile` (reject negative weights, >100% ultrasonic spikes quarantined with `OUTLIER_QUARANTINED` rather than clamped silently), idempotent duplicate handling on `(device_id, boot_epoch, sequence_no)`.
- **Separation of Simulated vs. Physical Readings & Connectivity Monitoring:**
  - Seeded `smart_bins` (`6` rows) retain `data_label='Simulated IoT Sensor'` (`is_simulated=True`).
  - `/smart-bins`, `/drainage`, `/monitoring`, and `/api/map-data` render distinct badges: `SIMULATED IoT TELEMETRY` vs `VERIFIED PHYSICAL SENSOR` (physical feed only populated when `iot_sensor_readings` receives authenticated `VALID` hardware frames).
  - Reuse `LiveMonitoringService` heartbeat window (`Online <= 90s`, `Stale 91-300s`, `Offline > 300s` adjusted for configurable IoT sleep duty cycle `expected_interval_sec`).
- **Risks & Dependencies:** Sensor fouling/condensation, HX711 temperature drift, MQ-135 sensor warmup & non-selective VOC response (treat MQ-135 as relative gas-index threshold, not certified OSHA ppm without lab calibration), and cellular/Wi-Fi TLS certificates on ESP32.
- **Verification Plan:** Offline `tests/test_iot_telemetry_isolated.py` (`>= 20` cases: SHA-256 auth, cross-device rejection, 256 KB cap, outlier quarantine, simulated vs physical separation, zero `get_db()` calls). Hardware tests deferred to separate Phase B bench approval.
- **Exact Files Targeted:** New `services/iot_telemetry.py`, `database/migration_phase2_iot.sql`, `tests/test_iot_telemetry_isolated.py`; modified `app.py`, `services/live_monitoring.py`, `templates/smart_bins.html`, `templates/drainage_reports.html`, `static/app.js`.

---

### Task 11 — Real-Time GPS Tracking Plan
- **Objective:** Replace volatile Stage 2.2 in-memory GPS storage with persistent MySQL repositories, wire non-averaged live coordinates into map/fleet UIs cleanly separated from simulated fleet rows, and enable live UI refresh without altering `services/route_optimizer.py`.
- **Proposed Database Tables (`database/migration_phase2_gps.sql` — Unexecuted Spec):**
  - `gps_devices`: `device_id` (`VARCHAR(64)` PK), `token_sha256` (`CHAR(64)`), `allowed_source_type` (`ENUM('phone_gps','dedicated_tracker')`), `bound_vehicle_id` (`VARCHAR(36)`), `vendor_adapter` (`VARCHAR(40)` DEFAULT `'common_json_v1'`), `is_active` (`BOOLEAN NOT NULL DEFAULT TRUE`), `created_at`, `revoked_at`.
  - `gps_telemetry_fixes`: `fix_id` (`BIGINT AUTO_INCREMENT` PK), `device_id` (FK), `source_type` (`ENUM('phone_gps','dedicated_tracker')`), `vehicle_id` (`VARCHAR(36)`), `boot_epoch` (`INT UNSIGNED`), `sequence_no` (`BIGINT UNSIGNED`), `client_record_id` (`VARCHAR(64)` NULL), `recorded_at` (`DATETIME(6)`), `received_at` (`DATETIME(6)`), `latitude` (`DECIMAL(10,7)`), `longitude` (`DECIMAL(10,7)`), `accuracy_m` (`DECIMAL(7,2)` NULL), `speed_mps` (`DECIMAL(7,2)` NULL), `heading_deg` (`DECIMAL(6,2)` NULL), `altitude_m` (`DECIMAL(8,2)` NULL), `location_provider` (`VARCHAR(40)`), `is_offline_buffered` (`BOOLEAN`), `server_flagged_buffered` (`BOOLEAN`), `geo_status` (`VARCHAR(48)`), `requires_review` (`BOOLEAN`), `ward_status` (`VARCHAR(80)`), `UNIQUE KEY uq_gps_seq (device_id, boot_epoch, sequence_no)`, `UNIQUE KEY uq_gps_client_rec (device_id, client_record_id)`, `INDEX idx_gps_veh_time (vehicle_id, source_type, recorded_at DESC)`.
- **Code & Frontend Plan:**
  1. Implement `MySqlDeviceAuthProvider` and `MySqlGpsTelemetryRepository` implementing existing ABCs in `services/gps_telemetry.py`, preserving SHA-256 auth, `revoke_device()`, replay dedup, `BORDER_CORRIDOR_ENVELOPE` review flags, and `DHARWAD_CORE_EXCLUSION_ENVELOPE` rejection.
  2. Update `/api/map-data` (`app.py#L2823-L2869`) and `/vehicles` (`app.py#L1344-L1377`) to merge live `phone_gps`/`dedicated_tracker` pins (`is_simulated=False`, `data_label="Verified Device Telemetry"`) separately from `collection_vehicles` demo seeds (`is_simulated=True`, `data_label="Simulated Fleet GPS"`), retaining `mask_driver_phone()` privacy.
  3. Fix `static/app.js#L294-L320` so map popups render `v.data_label` / `v.source_type` dynamically instead of hardcoded `"Simulated Fleet Telemetry"`, and add configurable live delta polling (`fetch("/api/monitoring/vehicles?since=...")` every `15s` when dashboard/monitoring tab is active, with pause on hidden visibility).
  4. **Explicit Preservations:** Zero changes to `services/route_optimizer.py` graph, Dijkstra/VRP algorithms, or `is_dharwad_locality()` exclusions.
- **Risks & Dependencies:** Concurrent InnoDB `INSERT` replay errors (`1062` must cleanly map to idempotent accepted duplicate count rather than HTTP 500), multi-worker state sync (`monitoring_redis_store.py`), and missing Android driver client / hardware tracker model selection.
- **Verification Plan:** Extend `tests/test_gps_telemetry_isolated.py` (`MockCursor`/`MockConn` InnoDB `1062` replay tests, multi-device non-averaging persistence tests, Dharwad envelope checks), extend `tests/test_live_monitoring_isolated.py`, and run `tests/test_route_optimizer_isolated.py` (`15/15`) unchanged.
- **Exact Files Targeted:** `services/gps_telemetry.py`, `services/live_monitoring.py`, `app.py`, `static/app.js`, `templates/live_monitoring.html`, `templates/fleet_vehicles.html`, `tests/test_gps_telemetry_isolated.py`, `tests/test_live_monitoring_isolated.py`, new `database/migration_phase2_gps.sql`.

---

### Task 12 — CCTV + AI Integration Plan
- **Objective:** Design a strictly feature-gated, privacy-compliant IP CCTV illegal-dumping detection pipeline integrating with `services/image_classifier.py` while keeping `ENABLE_CCTV_PIPELINE=false` and zero live cameras activated.
- **Proposed Architecture (`services/cctv_pipeline.py` — Default Disabled):**
  1. **Strict Startup Gate:** Check `os.getenv("ENABLE_CCTV_PIPELINE", "false").lower() == "true"`; when `false`, any stream open or capture call raises/returns explicit `PIPELINE_DISABLED` with zero network I/O.
  2. **Camera Isolation & Decoupled Worker:** Separate background/CLI frame worker consumes RTSP/ONVIF frames (`rtsp://` credentials read via env/encrypted vault only, never logged); never run video decoding inside Flask HTTP threads.
  3. **Dumping Event & Dwell-Time Filter:** Motion/foreground change + litter ROI object persistence (`>= N` seconds dwell time, e.g. `15s` continuous stationary presence after human/vehicle departure) triggers candidate event -> **Privacy Blur Hook** blurs detected faces and vehicle license plates on retained snapshot frames *before* saving to isolated evidence directory -> passes cropped waste ROI (not raw whole street image) to existing `classify_waste_image()` (`MobileNetV2`).
  4. **Human-in-the-Loop Gate:** Persists candidate event strictly with `resolution_status = 'Held_For_Review'` and `incident_geo_status = 'Unresolved'` (until homography calibrated `DEF-01` or officer confirms pin); prohibits automated civic fine issuance (`DEF-02`).
  5. **Schema Spec (`database/migration_phase6a_cctv.sql`):** Implements audited Phase 6A multi-tenant DDL (`cctv_cameras`, `cctv_waste_events`, audit log) in staging ONLY when explicitly authorized for Phase 6B pilot.
- **Risks & Dependencies:** Zero unconstrained street CCTV dataset metrics exist (`unconstrained accuracy = PENDING`); legal privacy clearance needed before saving public street frames; homography calibration (`DEF-01`) required to project pixel coordinates to GPS ground pins; high GPU/CPU inference load.
- **Verification Plan:** Isolated unit tests (`tests/test_cctv_pipeline_isolated.py`) using synthetic/mock frames checking `ENABLE_CCTV_PIPELINE=false` enforcement, zero RTSP socket calls, mandatory privacy-redaction hook invocation prior to disk write, and mandatory `Held_For_Review` initial status. Preserve `tests/test_image_classifier.py` unchanged.
- **Exact Files Targeted:** New `services/cctv_pipeline.py`, `database/migration_phase6a_cctv.sql`, `tests/test_cctv_pipeline_isolated.py`; gated read-only status indicators in `app.py`, `templates/live_monitoring.html`, `templates/project_docs.html`.

---

### Task 13 — Official Ward Verification Plan
- **Objective:** Make unverified/provisional ward status unmistakable across all APIs and UI views, prevent any guessed/invented ward assignments, and establish an evidence-based verification workflow ready for official HDMC GIS/Gazette records.
- **Concrete Execution Steps (Zero Invented Wards):**
  1. **API & UI Disclosure Hardening:** Update `/api/map-data` (`app.py#L2850-L2861`) to include `ward_status`, `boundary_verification`, and `boundary_warning` on every returned locality dict. Update `static/app.js` and templates displaying `ward_no` to show explicit badge `"Provisional / Unverified"` (and `"Ward: Unassigned / Boundary Uncertain"` for `Rayapur`).
  2. **Official Ingestion Tooling (`scripts/verify_hdmc_wards.py`):** Build offline deterministic spatial point-in-polygon validator comparing the 40 locality centroids & 4 depot coordinates against a supplied certified HDMC 82-ward GIS shapefile / GeoJSON + official Karnataka Gazette citation table, emitting a diff report (`VERIFIED` vs `CONFLICT` vs `OUTSIDE_BOUNDARY`) without auto-mutating `services/hubballi_localities.py`.
  3. **PIN Cross-Check Register (`app.py#L1980-L2005`):** Retain `"UNVERIFIED"` markers on `580026`, `580027`, `580030`, `580006`, `580008`, `580009` until an official `data.gov.in` All India Pincode CSV + India Post Karnataka lookup is hashed & verified.
- **Risks & Dependencies:** Strictly blocked on external municipal GIS shapefile (`HDMC 82-ward boundary`) and official India Post directory download; zero authority to assign or modify `ward_no` internally.
- **Verification Plan:** Extend `tests/test_phase1_data_integrity_isolated.py` verifying `/api/map-data` includes `ward_status="Unverified / Provisional"` for all current catalogue localities and rejects un-cited ward upgrades.
- **Exact Files Targeted:** `app.py` (`/api/map-data`), `static/app.js`, `tests/test_phase1_data_integrity_isolated.py`, new `scripts/verify_hdmc_wards.py`.

---

### Task 14 — Locality and Road-Network Validation Plan *(From P2-02 Audit)*
- **Objective:** Preserve all 40 canonical Hubballi localities, strict Dharwad exclusions, and zero-Chennamma-fallback guarantees while reconciling `PROVENANCE.md` snapping disclosures and preparing non-destructive graph/anomaly verification.
- **Concrete Execution Steps (No Canonical Locality Mutations Without Approval):**
  1. **Preserve Catalogue & Exclusions:** Keep all `40` `HUBBALLI_LOCALITIES`, `11` `EXCLUDED_DHARWAD_LOCALITIES`, `4` `HUBBALLI_DEPOTS`, and `resolve_coordinates() -> None` behavior strictly intact.
  2. **Reconcile Provenance Disclosure (`data/route_network/PROVENANCE.md`):** Explicitly clarify that `"Observed maximum snapping distance: 0.0 meters"` reflects synthetic centroid-to-node co-location in `snapped_localities.json`, whereas external OSM/OSRM projection measured `1.47 m`–`399.25 m` physical road offsets across the `7` unresolved anomalies (`Rayapur`, `Tarihal`, `Airport Road`, `Amargol`, `Bankapur Chowk`, `Akshay Colony`, `Gopankoppa`).
  3. **Automated Graph & Anomaly Integrity Validator:** Add automated assertions to `tests/test_route_optimizer_isolated.py` confirming `40/40` locality coordinate presence (`0` Dharwad names, `0` fallback to Chennamma `(15.3490, 75.1320)`), one-way `Broadway -> Durgad Bail` enforcement, `139` directed edges, all `4` depot nodes reachable, and explicit flagging of the `7` exception localities.
  4. **Gated Remediation Decision (Future User Choice):** Separate approval request later for handling `Rayapur` (`EXCLUDE_FROM_HUBBALLI` vs flagged boundary zone) and verified field coordinates for the other 6 exception sites.
- **Risks & Dependencies:** Removing or relocating any node alters VRP edge topology (`hubballi_road_network.json`) and snapshot metrics; requires field GPS ground survey or HDMC GIS before coordinate edits.
- **Verification Plan:** Run `tests/test_route_optimizer_isolated.py` and `tests/test_phase1_data_integrity_isolated.py`.
- **Exact Files Targeted:** `data/route_network/PROVENANCE.md`, `tests/test_route_optimizer_isolated.py` *(canonical `services/hubballi_localities.py` & `hubballi_road_network.json` modified ONLY upon later explicit user approval)*.

---

### Task 15 — ML Model Independent Validation Plan *(From P2-02 Audit)*
- **Objective:** Close independent test-set, duplicate-leakage, and class-imbalance evaluation gaps for `mobilenetv2_waste_classifier.keras` with strict mathematical honesty and zero fabricated metrics.
- **Concrete Execution Steps:**
  1. **Perceptual Near-Duplicate Audit (`ml/audit_split_leakage.py`):** Scan existing `ml/dataset/train/` (`5,786`) vs `ml/dataset/val/` (`1,444`) using SHA-256 + `dHash`/`pHash` (Hammings <= 5) to measure whether augmented Roboflow/benchmark near-duplicates leak between `train` and `val`.
  2. **Unseen Independent Hold-Out Evaluator (`ml/evaluate_independent_test.py`):**
     - Requires real, strictly disjoint test imagery under `ml/dataset/test/{Dry,Sanitary,Special-care,Wet}` (e.g., held-out non-augmented external subsets and/or genuine Hubballi municipal waste photos when collected; never synthetic generated images).
     - Enforces fail-closed SHA-256 & perceptual-hash overlap check (`0` overlap allowed against `train/` and `val/`).
     - Computes and exports: Accuracy, Balanced Accuracy, Macro/Weighted Precision/Recall/F1, Per-Class Support, 4x4 Raw & Normalized Confusion Matrices, Per-Class PR/ROC summary, and Misclassified Contact Sheet into `ml/evaluation/independent_test_report.md` & `independent_metrics.json`.
  3. **Optional Startup Optimization (`services/image_classifier.py`):** Move `import tensorflow as tf` lazily inside `load_image_model()` (protected by `_MODEL_LOCK`) to eliminate ~15–17s startup overhead for non-CV Flask routes & tests while preserving identical classification outputs.
- **Risks & Dependencies:** Unseen real-world municipal clutter/low-light imagery and balanced `Sanitary` (`> 38` samples) will likely score lower than curated benchmark `98.48%` validation accuracy — true results must be reported verbatim; requires sourcing/curating real held-out test imagery.
- **Verification Plan:** Run `tests/test_image_classifier.py` and verify `ml/audit_split_leakage.py` + `ml/evaluate_independent_test.py` on an isolated non-overlapping test folder (`get_db()` uninvolved).
- **Exact Files Targeted:** New `ml/audit_split_leakage.py`, `ml/evaluate_independent_test.py`, `ml/evaluation/independent_test_report.md` *(generated only upon real test data)*; optional lazy import in `services/image_classifier.py` + `tests/test_image_classifier.py`.

---

## 4. Consolidated Risk Assessment & Mitigation Summary

| Task | Highest Risk | Severity | Required Safeguard Before Execution |
|---:|---|---|---|
| **9** | Accidental DDL error or data loss on live `hubli_smart_waste_ai` (`60` reports, `135` logs) | **High** | Gate 5 staging proof first; verified `mysqldump` + `.sha256` before dev DDL; zero `--force`; no auto-drop. |
| **10** | Uncalibrated/corrupted hardware packets polluting real bin/drainage dashboards | **Medium** | `is_simulated` separation (`iot_*` tables vs `smart_bins`); bounds/outlier quarantine; TLS + SHA-256 auth. |
| **11** | High-frequency GPS writes locking InnoDB or breaking route optimization | **Medium** | Batch `UNIQUE` replay keys; non-averaging `(vehicle_id, source_type, device_id)` queries; zero `route_optimizer.py` edits. |
| **12** | Uncalibrated CCTV false positives or public privacy violations (unblurred faces/plates) | **High** | `ENABLE_CCTV_PIPELINE=false` default; mandatory privacy redaction before saving; `Held_For_Review` gate. |
| **13** | Presenting provisional ward integers as verified HDMC statutory boundaries | **Medium** | Surface `ward_status="Unverified / Provisional"` in `/api/map-data` & UI; forbid un-cited `ward_no` edits. |
| **14** | Disrupting 139-edge VRP routing or silently accepting Dharwad nodes via fallback | **Medium** | Keep `40` localities + `11` exclusions immutable unless explicitly approved; forbid Chennamma fallback. |
| **15** | Validation-split optimism (`best_epoch=15` selection bias) & minority `Sanitary` (`38` samples) variance | **Medium** | Strict SHA-256 + `pHash` leakage gate against `train/` & `val/`; honest reporting on unseen test images. |

---

## 5. Authorization Status (Plan-Only Boundary)

- **Gate 1–4 Baseline:** Unchanged (`APPROVED` / `COMPLETED` per `P2_01U`–`P2_01AB`).
- **Gate 5 (`hubli_smart_waste_ai_staging`):** Still **`BLOCKED / HALTED AT PREFLIGHT`** (`P2_01AC` awaiting Option A or B).
- **Exec-Stages 1–5 (Items 9–15 Implementation):** All **`NOT APPROVED`** pending your explicit stage-by-stage authorization.

Zero code, test, template, `.env*`, SQL, ACL, or database changes were performed during preparation of this plan.
