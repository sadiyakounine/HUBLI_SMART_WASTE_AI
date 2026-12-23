# P2-03 — Complete Implementation Execution Plan (Checklist Items 9–15)

**Document ID:** `P2-03`  
**Date:** `2026-12-07` (`20:54 IST`)  
**Source Audit:** [`docs/P2_02_ITEMS_9_TO_15_READ_ONLY_AUDIT_AND_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_02_ITEMS_9_TO_15_READ_ONLY_AUDIT_AND_PLAN.md)  
**Decision Scope:** **ALL ITEMS 9–15 Selected**  
**Target File:** `docs/P2_03_ITEMS_9_TO_15_IMPLEMENTATION_EXECUTION_PLAN.md`

> [!IMPORTANT]
> **STRICT AUTHORIZATION BOUNDARY — PLANNING ONLY (`NOT APPROVED` FOR EXECUTION):**  
> This document defines the technical implementation preparation, task sequencing, dependency graph, schema/API design specs, hardware/privacy controls, risk register, testing plans, and approval checkpoints for **Items 9–15**.  
> - **Zero application files, templates, tests, `.env*` files, or SQL scripts were modified.**  
> - **Zero SQL statements executed; zero MySQL, `practice_db`, or Redis connections made; zero packages installed.**  
> - **Zero physical IoT devices, GPS hardware, or CCTV/RTSP streams activated (`ENABLE_CCTV_PIPELINE=false`).**  
> - **Gates 3–7 remain explicitly `NOT APPROVED`, and every implementation checkpoint in Section 15 remains `NOT APPROVED` pending separate explicit authorization.**

---

## 1. Executive Summary

The **Hubballi Smart Waste AI** platform has completed isolated security/routing/contract foundations, while checklist **Items 9 through 15** remain in mixed prototype, simulated, proposed, or partially implemented states (`P2_02`). This execution plan organizes all seven selected items into five gated execution tracks (`Exec-1` through `Exec-5`) while preserving **all existing application behavior** (`scrypt` auth, CSRF, visual SVG CAPTCHA, login rate limiting, WebAuthn/RBAC, 40 Hubballi localities, 11 Dharwad exclusions, Dijkstra/VRP routing, and existing ML/NLP inference):

- **Item 9 (Development Database Safety):** Gate 5 staging DDL validation, `tests/test_full_suite.py` target guard, SHA-256 dump/restore verification tooling, and safe `P2-01D` `A-01`–`A-06` parity reconciliation.
- **Item 10 (Physical IoT Integration):** ESP32 smart-bin (`ultrasonic`, `HX711`, `MQ-135`) and `drainage` water-level telemetry architecture via `POST /api/iot/v1/telemetry/batch`, backed by `iot_devices` and `iot_sensor_readings` with strict `is_simulated` separation.
- **Item 11 (Real-Time GPS Tracking):** MySQL persistence (`gps_devices`, `gps_telemetry_fixes`) replacing Stage 2.2 in-memory storage, provenance-tagged live vehicle map overlays (`is_simulated=False` vs `True`), and delta polling while preserving `services/route_optimizer.py` and Dharwad exclusions intact.
- **Item 12 (CCTV + AI Integration):** Strictly gated `services/cctv_pipeline.py` (`ENABLE_CCTV_PIPELINE=false`) covering ROI dwell-time illegal-dumping detection, mandatory privacy face/plate blurring, MobileNetV2 waste classification hints, and human-in-the-loop `Held_For_Review` staging.
- **Item 13 (Official Ward Verification):** Surfacing `"Unverified / Provisional"` ward status in `/api/map-data` and UI views plus an inactive official HDMC 82-ward GIS/Gazette validator without inventing ward numbers.
- **Item 14 (Locality & Road-Network Validation):** Preserving the 40 canonical localities, 11 Dharwad exclusions, 4 depots, and 48-node / 139-edge road graph (`122.75 km`) with zero Chennamma fallback, while documenting `PROVENANCE.md` snapping offsets against the 7 external OSM anomalies.
- **Item 15 (Independent ML Validation):** Perceptual-hash (`pHash`/`dHash`) + SHA-256 leakage auditing between `train/` (`5,786`) and `val/` (`1,444`), plus an unseen hold-out evaluator (`ml/dataset/test/`) computing precision, recall, F1, and 4x4 confusion matrices without overwriting `ml/mobilenetv2_waste_classifier.keras` or modifying training datasets.

---

## 2. Current Audited Status of All Seven Items (Per `P2-02`)

| Item | Task Name | Current Status | Key Audited Baseline Facts & Primary Gaps |
|---:|---|---|---|
| **9** | **Development Database Safety** | **`PARTIALLY IMPLEMENTED`** | `database/db_config.py` guards dev/staging/prod & blocks `practice_db`; dev DB holds `12` core tables (`hubli_smart_waste_ai`); Flask dev server responds HTTP `200`. **Gaps:** `P2-01D` `A-01`–`A-06` DDL unapplied; Gate 5 halted cleanly at `PF-06` (`P2-01AC`); `test_full_suite.py#L30` unguarded; no SQL restore verification helper in `backup_restore.py`. |
| **10** | **Physical IoT Integration** | **`SIMULATED`** *(UI)* / **`PROPOSED`** *(Hardware)* | `6` seeded bins (`smart_bins`, `'Simulated IoT Sensor'`) shown on `/smart-bins` & `/api/map-data`. **Gaps:** Zero ESP32/sensor code, zero device auth, zero `/api/iot/v1/*` API, zero `iot_devices`/`iot_sensor_readings` tables, zero `is_simulated` hardware separation, zero calibration/outlier quarantine. |
| **11** | **Real-Time GPS Tracking** | **`PARTIALLY IMPLEMENTED`** *(API Contract)* / **`SIMULATED`** *(UI)* | `services/gps_telemetry.py` (`POST /api/gps/v1/locations/batch`) & `LiveMonitoringService` work in volatile memory (`F-02`); `/vehicles` & `/api/map-data` show `collection_vehicles` demo seeds; `static/app.js#L315` hardcodes `"Simulated Fleet Telemetry"`. **Gaps:** No MySQL persistence (`gps_devices`/`gps_telemetry_fixes`), no delta UI refresh, no hardware vendor adapters. |
| **12** | **CCTV + AI Integration** | **`PROPOSED`** | Citizen single-upload MobileNetV2 (`/api/classify-image`) is `IMPLEMENTED`; Phase 6A multi-tenant CCTV (`9+1` tables, 5-state geo, `Held_For_Review`) exists as `DESIGN ONLY` docs (`0` deployed tables, `0` RTSP cameras). **Gaps:** Domain mismatch (close-up training vs wide-angle CCTV), zero RTSP worker, zero dwell/ROI/blurring logic, no `DEF-01` homography. |
| **13** | **Official Ward Verification** | **`PARTIALLY IMPLEMENTED`** / **`PENDING`** | `40/40` `HUBBALLI_LOCALITIES` carry `ward_status="Unverified / Provisional"` (`Rayapur` ward `None`); `4` `HUBBALLI_DEPOTS` carry provisional wards; `gps_telemetry.py#L90` emits `UNVERIFIED_WARD_STATUS`. **Gaps:** `0/40` Gazette-verified wards; `/api/map-data#L2850-L2861` omits `ward_status`; missing HDMC 82-ward shapefile & `580026`/`580027` official PIN proofs. |
| **14** | **Locality & Road-Network Validation** | **`PARTIALLY IMPLEMENTED`** | `40` Hubballi localities, `11` excluded Dharwad zones (`0` in catalogue), `4` depots, `48` graph nodes (`40` canonical + `8` aliases), `139` directed edges (`122.75 km`), and zero Chennamma `(15.3490, 75.1320)` fallback verified. **Gaps:** `7` external OSM anomalies (`Rayapur`, `Tarihal`, `Airport Road`, `Amargol`, `Bankapur Chowk`, `Akshay Colony`, `Gopankoppa`) + `PROVENANCE.md` `0.0 m` snap-note clarification unresolved. |
| **15** | **Independent ML Validation** | **`PARTIALLY IMPLEMENTED`** / **`PENDING`** | `mobilenetv2_waste_classifier.keras` scored `98.48%` (`1,422/1,444`, Macro F1 `97.06%`, Weighted F1 `98.48%`) on `ml/dataset/val/` (`Dry=1096`, `Sanitary=38`, `Special-care=141`, `Wet=169`). **Gaps:** **`ml/dataset/test/` missing**; `val/` drove `best_epoch=15`; class skew (`Sanitary=38`); no perceptual-hash leakage check across Roboflow-augmented images; zero real Hubballi street imagery. |

---

## 3. Exact Implementation Sequence

Execution strictly follows five sequential, independently gated stages (**all currently `NOT APPROVED`**):

### Stage `Exec-1` — Task 9: Database Safety & Staging DDL Prerequisite
1. Obtain explicit Gate 5 resolution (`P2-01AC` Option A: DBA executes DDL against `hubli_smart_waste_ai_staging` leaving `hubli_staging_app@127.0.0.1` DML-only, **or** Option B: temporary scoped DDL elevation + mandatory revoke).
2. Create pre-edit ZIP archive of `tests/test_full_suite.py` and `database/backup_restore.py` (`testzip() is None`).
3. Add `SELECT DATABASE() == app.get_db_config()["database"]` target verification guard to `tests/test_full_suite.py#L30` & `#L94`.
4. Add read-only schema parity validator (`A-01`–`A-05`) and SHA-256 SQL/JSON checksum verification helpers (`verify_backup_integrity`, `verify_sql_dump_sidecar`) inside `database/backup_restore.py`.
5. Run staging initialization (`schema.sql` -> `migration_complete.sql` -> `P2-01D` `A-01`–`A-06`) under SQL `SIGNAL SQLSTATE '45000'` and `--force` prohibited, then verify dev `hubli_smart_waste_ai` row counts remain unchanged before proposing any separate dev DDL sync.

### Stage `Exec-2` — Tasks 13, 14 & 15: Provenance, Road-Network & ML Independent Validation
1. **Task 13:** Update `/api/map-data` (`app.py#L2850-L2861`) to include `ward_status`, `boundary_verification`, and `boundary_warning`; update `static/app.js` locality popups to render `"Unverified / Provisional"` explicitly; create offline GIS validator (`scripts/verify_hdmc_wards.py`, inactive until official HDMC 82-ward shapefile/Gazette input is supplied).
2. **Task 14:** Preserve `services/hubballi_localities.py` (`40` localities, `11` Dharwad exclusions, `4` depots) and `services/route_optimizer.py` zero-Chennamma-fallback behavior untouched; update `data/route_network/PROVENANCE.md` clarifying `0.0 m` synthetic self-snap vs physical OSM offsets across the `7` anomalies; add `40x40` connectivity & one-way tests in `tests/test_route_optimizer_isolated.py`.
3. **Task 15:** Create non-destructive read-only `ml/audit_split_leakage.py` (`SHA-256` + `dHash`/`pHash` scan across existing `train/` and `val/` without editing datasets) and `ml/evaluate_independent_test.py` (enforcing zero hash/perceptual overlap on any future `ml/dataset/test/` split and never overwriting `mobilenetv2_waste_classifier.keras`). Optionally benchmark lazy TensorFlow import inside `services/image_classifier.py`.

### Stage `Exec-3` — Task 11: Real-Time GPS Tracking Persistence & Live Overlay
1. Obtain separate DBA approval for additive `database/migration_phase2_gps.sql` (`gps_devices`, `gps_telemetry_fixes`) and execute on staging first (`hubli_smart_waste_ai_staging`).
2. Implement `MySqlDeviceAuthProvider` and `MySqlGpsTelemetryRepository` in `services/gps_telemetry.py` matching existing ABC contracts, enforcing `1062` idempotent batch dedup on `(device_id, boot_epoch, sequence_no)` / `(device_id, client_record_id)` and preserving `DHARWAD_CORE_EXCLUSION_ENVELOPE` & `BORDER_CORRIDOR_ENVELOPE`.
3. Wire `/api/map-data`, `/vehicles`, and `static/app.js#L294-L320` to display separate provenance badges (`Simulated Fleet GPS` vs `Verified Device Telemetry`), keep phone masking (`mask_driver_phone()`), add delta `/api/monitoring/vehicles?since=` polling (`15s`), and leave `services/route_optimizer.py` unchanged.

### Stage `Exec-4` — Task 10: Physical IoT Integration Backend & Device Contracts
1. Obtain DBA approval for `database/migration_phase2_iot.sql` (`iot_devices`, `iot_sensor_readings`) on staging.
2. Create `services/iot_telemetry.py` (`bin_node`: ultrasonic, HX711 kg, MQ-135 ppm; `drainage_node`: water-level cm; SHA-256 Bearer + `X-Device-Id`, bounded `256 KB` / `100` readings/batch, outlier quarantine) and register `POST /api/iot/v1/telemetry/batch` in `app.py` isolated from browser CSRF/session cookies.
3. Integrate verified device vitality into `LiveMonitoringService`, update `/smart-bins`, `/drainage`, `/api/map-data`, and `static/app.js` to strictly segregate `Simulated IoT Sensor` (`is_simulated=True`) from `Verified Physical Sensor` (`is_simulated=False`). Defer live ESP32 bench testing until hardware procurement & separate Gate.

### Stage `Exec-5` — Task 12: CCTV + AI Architecture (Feature-Gated, Default Disabled)
1. Implement strictly disabled-by-default `services/cctv_pipeline.py` enforcing `ENABLE_CCTV_PIPELINE=false` guard (refusing any RTSP/ONVIF stream capture when `false`), ROI dwell-time dumping detector hook, mandatory pre-save face/plate privacy redaction hook, `classify_waste_image()` integration, and default `Held_For_Review` status.
2. Keep `database/migration_phase6a_cctv.sql` (`cctv_cameras`, `cctv_waste_events`, audit trail) unexecuted until separate Phase 6B pilot & privacy legal approval; keep UI marked `PROPOSED / NOT CONNECTED`.

---

## 4. Dependencies Between Tasks

| Upstream Dependency | Downstream Consumer | Dependency Type & Reason |
|---|---|---|
| **Task 9 (`Gate 5` + `A-01`–`A-06`)** | Tasks 10, 11, 12 | Staging schema & InnoDB/strict-mode parity must be proven before adding new phase tables (`gps_*`, `iot_*`, `cctv_*`). |
| **Task 9 (`backup_restore.py` SHA-256 checks)** | Tasks 9 (dev sync), 10, 11 | Verified backup/checksum tooling must guard any live schema alteration. |
| **Task 11 (MySQL telemetry repo + `is_simulated` UI pattern)** | Task 10 | Task 10 reuses Stage 2.2 SHA-256 Bearer auth, `(device_id, boot_epoch, sequence_no)` dedup, bounded JSON read, and `is_simulated` UI pattern from Task 11. |
| **Task 13 (`ward_status` in `/api/map-data`) & Task 14 (40 localities intact)** | Tasks 10, 11, 12 | Telemetry pins and CCTV events must inherit strict Hubballi bounds, Dharwad exclusions, and `Unverified / Provisional` ward disclaimers. |
| **Task 15 (Independent ML eval + optional lazy TF)** | Task 12 | CCTV sub-classification relies on understanding true MobileNetV2 close-up vs street accuracy gaps; lazy TF load improves startup across workers. |
| **External Data / Hardware** | Final verification of Tasks 10–15 | Physical ESP32 sensors (10), GPS phone/tracker hardware (11), IP RTSP cameras + privacy clearance (12), HDMC 82-ward GIS shapefile (13), ground GPS for 7 anomalies (14), unseen real Hubballi test photos (15). |

---

## 5. Exact Proposed Files to Create or Modify

| Task | Files Proposed to Modify (Existing) | New Files Proposed to Create | Explicitly Protected (Never Modify Without Separate Gate) |
|---:|---|---|---|
| **9** | `tests/test_full_suite.py`, `database/backup_restore.py`, `tests/test_database_backup_isolated.py`, `database/migration_complete.sql` *(DBA Gate only)* | *(None required)* | `database/db_config.py`, `database/schema.sql`, `.env`, `.env.staging`, `app.py` auth |
| **10** | `app.py` (`/api/iot/v1/*`, `/smart-bins`, `/drainage`, `/api/map-data`), `services/live_monitoring.py`, `templates/smart_bins.html`, `templates/drainage_reports.html`, `static/app.js` | `services/iot_telemetry.py`, `database/migration_phase2_iot.sql`, `tests/test_iot_telemetry_isolated.py` | Existing `smart_bins` seeded rows (`Simulated IoT Sensor`) |
| **11** | `services/gps_telemetry.py`, `services/live_monitoring.py`, `app.py` (`/api/map-data`, `/vehicles`, `/api/monitoring/vehicles`), `static/app.js`, `templates/live_monitoring.html`, `templates/fleet_vehicles.html`, `tests/test_gps_telemetry_isolated.py`, `tests/test_live_monitoring_isolated.py` | `database/migration_phase2_gps.sql` | **`services/route_optimizer.py`**, `services/hubballi_localities.py` (`is_dharwad_locality`) |
| **12** | `app.py` *(gated status route)*, `templates/live_monitoring.html`, `templates/project_docs.html`, `.env.example` (`ENABLE_CCTV_PIPELINE=false`) | `services/cctv_pipeline.py`, `database/migration_phase6a_cctv.sql`, `tests/test_cctv_pipeline_isolated.py` | `ml/mobilenetv2_waste_classifier.keras`, `tests/test_image_classifier.py` |
| **13** | `app.py` (`#L2850-L2861`), `static/app.js`, `tests/test_phase1_data_integrity_isolated.py` | `scripts/verify_hdmc_wards.py` | `services/hubballi_localities.py` ward numbers *(until certified GIS/Gazette proof)* |
| **14** | `data/route_network/PROVENANCE.md`, `tests/test_route_optimizer_isolated.py` | *(None)* | **`services/hubballi_localities.py` (`40` localities)**, `hubballi_road_network.json`, `snapped_localities.json` |
| **15** | `services/image_classifier.py` *(optional lazy TF)*, `tests/test_image_classifier.py` | `ml/audit_split_leakage.py`, `ml/evaluate_independent_test.py`, `ml/evaluation/independent_test_report.md` *(when test set runs)* | **`ml/mobilenetv2_waste_classifier.keras`**, **`ml/dataset/train/`**, **`ml/dataset/val/`** |

---

## 6. Database Changes Proposed *(Documentation Only — Zero SQL Executed)*

1. **`P2-01D` Parity (`hubli_smart_waste_ai_staging` first at Gate 5, then DBA-gated dev sync):**
   - `A-01`: `garbage_reports` + `category_confidence DECIMAL(5,2)`, `priority_confidence DECIMAL(5,2)`, `duplicate_of_report_id INT NULL`, `duplicate_similarity_score DECIMAL(5,4) NULL`.
   - `A-02`: `garbage_reports.status` `ENUM('Reported','Under Review','Cleaning Assigned','In Progress','Resolved')` (after `SELECT DISTINCT status` pre-check).
   - `A-03`: Idempotent `WHERE NOT EXISTS` seed pattern on `drainage_reports`.
   - `A-04`: `user_webauthn_credentials.credential_id VARCHAR(512)` & `webauthn_challenges.challenge_id VARCHAR(64)` -> `CHARACTER SET ascii COLLATE ascii_bin`.
   - `A-05`: `users.is_active BOOLEAN NOT NULL DEFAULT TRUE AFTER role`.
   - `A-06`: `CREATE DATABASE` guard / `schema.sql` prerequisite clarity.
2. **Task 11 (`database/migration_phase2_gps.sql`):**
   - `gps_devices` (`device_id` PK, `token_sha256 CHAR(64)`, `allowed_source_type`, `bound_vehicle_id`, `vendor_adapter`, `is_active`, `created_at`, `revoked_at`).
   - `gps_telemetry_fixes` (`fix_id` PK, `device_id` FK, `source_type`, `vehicle_id`, `boot_epoch`, `sequence_no`, `client_record_id`, `recorded_at`, `received_at`, `latitude`, `longitude`, `accuracy_m`, `speed_mps`, `heading_deg`, `altitude_m`, `location_provider`, `is_offline_buffered`, `server_flagged_buffered`, `geo_status`, `requires_review`, `ward_status`, `UNIQUE(device_id, boot_epoch, sequence_no)`, `UNIQUE(device_id, client_record_id)`).
3. **Task 10 (`database/migration_phase2_iot.sql`):**
   - `iot_devices` (`device_id` PK, `device_profile ENUM('bin_node','drainage_node')`, `target_ref_code`, `token_sha256 CHAR(64)`, `is_active`, `is_simulated DEFAULT FALSE`, calibration fields, `last_heartbeat_at`, `created_at`).
   - `iot_sensor_readings` (`reading_id` PK, `device_id` FK, `boot_epoch`, `sequence_no`, `recorded_at`, `received_at`, `fill_level_percent`, `weight_kg`, `mq135_ppm`, `water_level_cm`, `battery_mv`, `rssi_dbm`, `quality_flag`, `is_simulated DEFAULT FALSE`, `UNIQUE(device_id, boot_epoch, sequence_no)`).
4. **Task 12 (`database/migration_phase6a_cctv.sql`):**
   - Phase 6A multi-tenant DDL (`municipal_corporations`, `cctv_cameras`, `public_jurisdictions`, `officer_city_assignments`, `cctv_waste_events` defaulting `resolution_status='Held_For_Review'`, audit log) strictly deferred to explicit Phase 6B pilot gate.

---

## 7. API Changes Proposed *(Documentation Only — Not Implemented)*

| Endpoint | Method & Auth | Proposed Request / Response Change | Provenance / Safety Control |
|---|---|---|---|
| **`/api/iot/v1/telemetry/batch`** | `POST` (`Authorization: Bearer <token>` + `X-Device-Id`, CSRF-exempt device path) | Accepts `<= 100` bin/drainage sensor records (`<= 256 KB` body); returns `accepted`, `duplicates`, `quarantined`, `rejected` + `received_at` UTC | Rejects out-of-profile fields; quarantines calibration anomalies (`OUTLIER_QUARANTINED`); `is_simulated=False`. |
| **`/api/gps/v1/locations/batch`** & **`/api/gps/v1/vehicles/<id>/latest`** | `POST` / `GET` (existing SHA-256 device Bearer auth) | Persistent MySQL backing keeping exact Stage 2.2 schema `1.0` contract unchanged | Idempotent `1062` replay handling; zero silent averaging across `phone_gps` & `dedicated_tracker`. |
| **`/api/map-data`** | `GET` (public map feed) | Adds `ward_status`, `boundary_verification`, `boundary_warning` on `localities[]`; adds `is_simulated` + `data_label` on `vehicles[]` & `bins[]` (and optional `live_vehicles[]`) | Preserves `mask_reporter_name()` & `mask_driver_phone()`; `Unverified / Provisional` always exposed. |
| **`/api/monitoring/vehicles`** | `GET` (existing monitoring feed) | Adds optional `?since=<iso_utc>` delta filter + `is_simulated` separation | Preserves `Online <= 90s`, `Stale 91-300s`, `Offline > 300s`; zero PII leakage. |
| **`/api/cctv/v1/status`** | `GET` (`@login_required`, `@role_required("staff","admin")`) | Returns `{"enabled": false, "status": "PROPOSED / NOT CONNECTED", "cameras": 0}` while `ENABLE_CCTV_PIPELINE=false` | Zero RTSP connections; events cannot auto-issue fines (`Held_For_Review`). |

---

## 8. IoT Hardware Requirements (Task 10 Scope)

| Hardware Component | Specification & Technical Considerations | Integration Requirement |
|---|---|---|
| **MCU / Edge Controller** | **ESP32** (Wi-Fi/BLE or paired SIM7600/NB-IoT cellular uplink) with hardware RTC/NTP sync (`year >= 2020`), monotonic `boot_epoch` in NVS flash, and ring buffer for offline outages | TLS 1.2+ (`HTTPS`) or authenticated local MQTT-to-HTTPS bridge; unique burned SHA-256 device token provisioned per unit. |
| **Ultrasonic Waste-Level** | Waterproof ultrasonic (e.g., **JSN-SR04T** / sealed IP65 HC-SR04 variant) mounted inside bin lid; `20 cm` minimum blind zone factored into `bin_height_cm` | Median-of-5 pulse filter to suppress bag/condensation echoes; calibrated empty-to-full mapping (`0–100%`). |
| **Weight Sensor** | **HX711** 24-bit ADC + strain-gauge load cells (`50 kg–200 kg` bin base rating) | Zero-tare calibration stored in `iot_devices.empty_weight_kg`; temperature drift compensation & overload clamping check. |
| **Gas Sensor** | **MQ-135** SnO<sub>2</sub> air-quality sensor (`NH3`, sulfide, benzene/VOC smoke) | Requires 24–48h initial burn-in + `60–180s` heater warmup (`quality_flag='CALIBRATION_REQUIRED'` until warmed); report relative baseline ratio (`R_s / R_0`) and advisory odor index rather than uncalibrated OSHA ppm. |
| **Drainage Water-Level** | Non-contact downward waterproof ultrasonic (`JSN-SR04T`) or submersible hydrostatic sensor above stormwater drain | Configured `warning_water_cm` & `critical_water_cm` per manhole/drain depth; spikes flagged for sensor obstruction before triggering drainage alerts. |
| **Power & Enclosure** | IP65/IP67 weatherproof housing, LiFePO<sub>4</sub> + solar trickle or regulated AC/backup battery reporting `battery_mv` | Deep-sleep duty cycle configurable so heartbeat staleness monitor distinguishes expected sleep windows from node failure. |

---

## 9. Security and Privacy Considerations

1. **Zero Regressions to Core Security:** Password hashing (`scrypt`), session cookies (`HttpOnly`, `SameSite=Lax`), `WTF_CSRF_ENABLED=True`, vector SVG CAPTCHA, login rate limiter, and FIDO2/WebAuthn step-up/RBAC (`services/webauthn_auth.py`) remain strictly untouched.
2. **Device API Auth Isolation:** `/api/gps/v1/*` and `/api/iot/v1/*` never accept user session cookies and never bypass `hmac.compare_digest(hash_device_token(token), stored_sha256)`. Only truncated `sha256:<8-char>...` prefixes may appear in logs.
3. **CCTV Privacy Protection (Task 12):** Raw video streams are never stored publicly; automated face + vehicle license-plate blurring must execute **in-memory before writing any frame crop**; access to snapshot review requires `@role_required("staff", "admin")`, and audit logs record every human review action.
4. **Data Integrity & Geographic Safeguards:** Simulated rows (`is_simulated=True`) are visually and structurally isolated from verified hardware readings (`is_simulated=False`); citizen reporter contacts (`mask_reporter_name`) and driver phones (`mask_driver_phone`) remain masked for public/citizen callers; Dharwad exclusion & `Unverified / Provisional` ward honesty remain enforced across all endpoints.

---

## 10. Testing Strategy (New Feature Verification)

| Stage / Task | Offline / Mocked Test Plan | Live / Hardware Verification Plan (Gated Later) |
|---|---|---|
| **Task 9** | `test_database_backup_isolated.py`: SHA-256 sidecar mismatch, missing dump trailer, cross-DB `USE` rejection; mocked parity check. | Staging `hubli_smart_waste_ai_staging` Gate 5/6 only: verify `SHOW COLUMNS`, `@@sql_mode`, `test_full_suite.py` guard; verify dev `hubli_smart_waste_ai` untouched. |
| **Task 10** | `test_iot_telemetry_isolated.py` (`get_db()` blocked): SHA-256 auth, `X-Device-Id` check, `256 KB` cap, `OUTLIER_QUARANTINED`, `is_simulated` separation. | Single ESP32 prototype bench test on isolated staging (`ENV_FILE=.env.staging`) checking ultrasonic, HX711, MQ-135 warmup, and water-level payloads. |
| **Task 11** | `test_gps_telemetry_isolated.py`: mocked MySQL `1062` duplicate replay, `phone_gps` vs `dedicated_tracker` separation, Dharwad reject, `app.js` popup logic. | Multi-fix smartphone batch upload to staging MySQL confirming persistence across Flask restart + `/monitoring` live update without route drift. |
| **Task 12** | `test_cctv_pipeline_isolated.py`: verify `ENABLE_CCTV_PIPELINE=false` blocks capture cleanly, privacy blur runs before save, `Held_For_Review` default. | Controlled Phase 6B pilot only: offline recorded local Hubballi video clip test -> verified RTSP test stream with manual staff review sign-off. |
| **Task 13** | `test_phase1_data_integrity_isolated.py`: verify `/api/map-data` includes `ward_status="Unverified / Provisional"` for all `40` localities; zero fake ward upgrades. | Run `scripts/verify_hdmc_wards.py` offline against official HDMC 82-ward shapefile + `data.gov.in` PIN CSV when obtained. |
| **Task 14** | `test_route_optimizer_isolated.py`: assert `40x40` connectivity under one-way edges, `11` Dharwad exclusions, `0` Chennamma fallback, `7` anomaly disclosures. | Ground-truth GPS verification of the `7` exception locations upon field survey/GIS approval. |
| **Task 15** | `tests/test_image_classifier.py` + `ml/audit_split_leakage.py` on existing `train/` vs `val/` + `evaluate_independent_test.py` unit test on mock manifest check. | Run `ml/evaluate_independent_test.py` against genuinely unseen `ml/dataset/test/` & balanced Hubballi waste frames reporting unadjusted metrics. |

---

## 11. Regression Testing Strategy

1. **Mandatory Offline Regression Baseline After Every Code Stage:** Execute `python -m unittest discover -s HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests -p "*_isolated.py" -v` (`18` suites, `219+` passing tests with `get_db()` blocked and zero live DB/Redis calls).
2. **Domain-Critical Regressions Strictly Preserved:**
   - Auth, CAPTCHA, Rate Limiting, WebAuthn (`test_webauthn_and_auth_security_isolated.py`, `test_auth_captcha_and_confirmation_isolated.py`, `test_login_rate_limiting_isolated.py`).
   - Route Optimizer & Hubballi/Dharwad Boundaries (`test_route_optimizer_isolated.py` `15/15`, `test_phase1_data_integrity_isolated.py`).
   - GPS Dual-Source & Live Monitoring (`test_gps_telemetry_isolated.py` `24/24`, `test_live_monitoring_isolated.py` `20/20`).
   - MobileNetV2 API & Report Flow (`test_image_classifier.py`, never degrading `/api/classify-image` or modifying `ml/mobilenetv2_waste_classifier.keras`).
3. **Rule of Zero Silent Relaxation:** Zero skipped tests, zero loosened HTTP status assertions, and zero mocked workarounds masking broken contracts.

---

## 12. Risks and Rollback Strategy

| Risk Area | Impact | Rollback & Recovery Procedure (Zero Auto-Drop) |
|---|---|---|
| **DB Schema / DDL Failure (Tasks 9, 10, 11, 12)** | High | Pre-edit verified `mysqldump --single-transaction` + `.sha256` taken before any DDL; `--force` prohibited; failed runs stop immediately and require explicit operator approval before any clean restore (`never auto-drop DB`). |
| **Application Code Regression (Flask / JS / Services)** | High | Pre-edit ZIP snapshots (`zipfile.ZipFile.testzip() is None`) for every modified file set permit instant byte-exact rollback without affecting DB tables (`additive DDL`). |
| **Hardware / Sensor Noise (Tasks 10, 11)** | Medium | `quality_flag='OUTLIER_QUARANTINED'` & `requires_review=True` prevent bad sensor packets from corrupting live scores or dispatching alerts; instant toggle off via device revocation (`revoke_device()`). |
| **Surveillance / Privacy Incident (Task 12)** | Critical | Keep `ENABLE_CCTV_PIPELINE=false` kill-switch; worker process completely decoupled from web app; disable flag stops all stream ingestion immediately. |
| **Geospatial / ML Misrepresentation (Tasks 13, 14, 15)** | Medium | Immutable canonical `HUBBALLI_LOCALITIES` & `.keras` model preserved; only audit/metadata clarifications proceed until verified official GIS / unseen test data exist. |

---

## 13. Estimated Implementation Complexity

| Task | Scope Summary | Complexity | Primary Driver |
|---:|---|---|---|
| **9** | Staging Gate 5 unblock + test guard + SHA-256 restore/verify helpers | **Medium** | Careful DBA sequencing & existing dev safety verification |
| **10** | ESP32 telemetry service, DDL, `/api/iot/v1/*`, calibration/quarantine, UI split | **High** | Four heterogeneous sensor physics/calibration profiles & physical device integration |
| **11** | MySQL GPS repos + `1062` idempotency + UI provenance overlay + delta polling | **Medium–High** | Multi-device `(vehicle_id, source_type, device_id)` SQL queries & UI live updates |
| **12** | Decoupled RTSP worker (`ENABLE_CCTV_PIPELINE=false`), ROI/dwell, face blur, Phase 6A DDL | **Very High** | Computer vision domain gap, privacy blurring, homography `DEF-01`, legal gating |
| **13** | `/api/map-data` + UI `"Unverified / Provisional"` badges + offline GIS verifier | **Low–Medium** | Software wiring is small; full ward verification depends on external HDMC GIS |
| **14** | `PROVENANCE.md` reconciliation + graph/anomaly unit tests | **Low** | Documentation & isolated graph assertions (canonical edits gated separately) |
| **15** | `pHash`/`SHA-256` leakage audit + unseen `evaluate_independent_test.py` + lazy TF | **Medium** | Algorithmically clean; true validation requires curated/field unseen dataset |

---

## 14. Required Approvals and External Dependencies

| Requirement | Owner / External Source | Blocks Task(s) |
|---|---|---|
| **Gate 5 Option A/B DBA Decision & Execution** | Project Owner + DBA | **Task 9** (`Exec-1`) & all staging SQL tests (`Tasks 10–12`) |
| **Code Modification & Additive DDL Approvals (`Exec-1`–`Exec-5`)** | Project Owner + DBA | All Python, JS, HTML, and SQL file creations/edits |
| **Physical Hardware Procurement & Calibration Specs** | Project Owner / Hardware Team | Live validation of **Task 10** (ESP32/sensors) & **Task 11** (Android/tracker) |
| **Municipal Privacy Counsel & RTSP Camera Authorization** | HDMC / Project Owner / DBA | Live **Task 12** (CCTV Phase 6B/6C pilot; `ENABLE_CCTV_PIPELINE=true`) |
| **Official HDMC 82-Ward Shapefile / Gazette & `data.gov.in` PIN CSV** | HDMC / Karnataka Gazette / India Post | Authoritative completion of **Task 13** & **Task 14** (`7` anomalies) |
| **Unseen Balanced Waste Images & Hubballi Street Photos** | Project Owner / Field Collection | Real-world completion of **Task 15** independent test report |

---

## 15. Explicit Authorization Checkpoints

> [!CAUTION]
> **ALL GATES 3–7 AND ALL EXECUTION STAGES BELOW REMAIN `NOT APPROVED`.**  
> Implementation may proceed **only** after explicit written approval naming the specific Gate or Execution Stage.

| Checkpoint | Exact Authorized Action Upon Future Approval | Current Status |
|---|---|---|
| **Gate 1 & Gate 2** | Code isolation sign-off (`P2-01U`) & `.env.staging` + NTFS ACL (`P2-01W`/`P2-01X`) | `APPROVED` *(Completed)* |
| **Gate 3 & Gate 4** | Staging DB/user creation (`P2-01AA`) & clean connection test (`P2-01AB`); **keep operational Gate 3–7 hold compliance intact** | **`NOT APPROVED`** *(Per Global Safety Rule 13 Hold Notice for Downstream Gates 3–7; prior DB artifacts remain isolated and untouched)* |
| **Gate 5 (`Exec-1` Prereq)** | DBA or temporary-grant staging DDL initialization (`schema.sql` -> `migration_complete.sql` -> `P2-01D`) | **`NOT APPROVED`** *(Blocked at `PF-06` per `P2-01AC`)* |
| **Gate 6 & Gate 7** | Guarded staging live regression & final staging acceptance | **`NOT APPROVED`** |
| **Exec-Stage 1 (Task 9)** | Guard `tests/test_full_suite.py`, add SHA-256 SQL/JSON integrity helpers to `backup_restore.py`, staging parity verification | **`NOT APPROVED`** |
| **Exec-Stage 2 (Tasks 13–15)** | Expose `ward_status` in `/api/map-data` + UI, reconcile `PROVENANCE.md` + graph test, add `audit_split_leakage.py` + `evaluate_independent_test.py` | **`NOT APPROVED`** |
| **Exec-Stage 3 (Task 11)** | `MySqlGpsTelemetryRepository` + `gps_*` DDL + provenance-tagged `/api/map-data` live overlay + delta polling | **`NOT APPROVED`** |
| **Exec-Stage 4 (Task 10)** | `services/iot_telemetry.py` + `POST /api/iot/v1/telemetry/batch` + `iot_*` DDL + simulated/physical UI separation (`0` physical nodes auto-connected) | **`NOT APPROVED`** |
| **Exec-Stage 5 (Task 12)** | Gated `services/cctv_pipeline.py` (`ENABLE_CCTV_PIPELINE=false`) + `migration_phase6a_cctv.sql` spec + offline mock tests only (`0` live RTSP streams) | **`NOT APPROVED`** |
