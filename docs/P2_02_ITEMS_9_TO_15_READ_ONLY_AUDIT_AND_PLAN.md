# P2-02 — Items 9 to 15 Read-Only Technical Audit & Implementation Plan

**Audit ID:** `P2-02`  
**Date:** `2026-12-07` (`20:45 IST`)  
**Mode:** Strictly Read-Only Audit & Implementation Planning Only  
**Target Report:** `docs/P2_02_ITEMS_9_TO_15_READ_ONLY_AUDIT_AND_PLAN.md`

> [!IMPORTANT]
> **STRICT AUTHORIZATION BOUNDARY ENFORCED:**  
> This document is a **read-only audit and implementation plan**. Zero application code, templates, `.env*` configs, SQL scripts, or test files were modified; zero SQL statements were executed; `practice_db`, Redis, physical IoT devices, RTSP CCTV streams, and external GPS hardware were not connected; canonical Hubballi locality and ward records remain unchanged; and no synthetic test data or accuracy improvements were fabricated. **No implementation changes are authorized until this plan is reviewed and explicitly approved.**

---

## Task 9 — Development Database

- **Current Implementation Status:** **`PARTIALLY IMPLEMENTED`** *(Core development MySQL schema and isolated configuration/backup guards are implemented; `P2-01D` additive DDL parity, staging Gate 5 initialization, and automated SQL restore/integrity tooling remain `PENDING`.)*
- **Files Inspected:**
  - `database/db_config.py` (`#L1-L164`)
  - `database/schema.sql` (`#L1-L75`)
  - `database/migration_complete.sql` (`#L1-L244`)
  - `database/backup_restore.py`
  - `app.py` (`#L30-L39, L88-L98, L328-L370`)
  - `.env` (key names only), `tests/test_full_suite.py` (`#L26-L38`)
  - `docs/P2_01AA_GATE_3_DATABASE_IMPLEMENTATION_REPORT.md`, `docs/P2_01AB_GATE_4_CONNECTION_VERIFICATION_REPORT.md`, `docs/P2_01AC_GATE_5_SCHEMA_INITIALIZATION_REPORT.md`
- **Existing Functionality:**
  - `database/db_config.py` enforces root-anchored dotenv loading before backup/service imports (`app.py#L30-L39`), isolates `development`/`staging`/`production`, rejects `practice_db` and MySQL system schemas, and rejects placeholder passwords.
  - Prior verified Gate 3–5 preflight snapshots (`P2_01AA`, `P2_01AB`, `P2_01AC`) observed live MySQL `8.0.46` (`STRICT_TRANS_TABLES`) holding `12` tables in `hubli_smart_waste_ai` (`audit_logs=135`, `garbage_reports=60`, `users=6`, `smart_bins=6`, `collection_vehicles=4`, `drainage_reports=2`, `residential_streets=2`, `shops=2`, `green_spaces=1`, `violation_records=1`, `cleanup_tasks=0`, `complaint_feedback=0`), and the development Flask server (`app.py`) was verified serving HTTP `200` on `http://127.0.0.1:5000` (`env=development, database=hubli_smart_waste_ai`). *(Zero SQL executed during this Task 9 audit per Safety Rule 4.)*
  - `database/backup_restore.py` uses shared `get_db_config()` and collision-free exclusive `"x"` JSON snapshot exports.
- **Identified Gaps:**
  - `P2-01D` DDL alignment (`A-01` 4 ML columns on `garbage_reports`, `A-02` `'In Progress'` in `garbage_reports.status` ENUM, `A-04` `ascii_bin` collations on WebAuthn tables, `A-05` `users.is_active`) is not yet applied to staging (`P2_01AC` halted cleanly at `PF-06` due to DML-only user grants) or development.
  - `database/backup_restore.py` lacks an automated checksum-verified restore/rollback utility.
  - `tests/test_full_suite.py#L30` hardcodes `SHOW TABLES FROM hubli_smart_waste_ai` without verifying `SELECT DATABASE() == app.get_db_config()["database"]`.
- **Proposed Changes:**
  1. Guard `tests/test_full_suite.py#L30` and write paths against `app.get_db_config()["database"]` so live tests cannot target the wrong database.
  2. Complete staging validation (`P2-01AC` Option A or B) on `hubli_smart_waste_ai_staging` before proposing any dev DDL migration.
  3. Add a non-destructive read-only schema/integrity audit helper and SHA-256 pre-restore verification check to `database/backup_restore.py`.
- **Risks & Dependencies:** Executing DDL directly on `hubli_smart_waste_ai` without verified backup/staging rehearsal risks corrupting existing records (`60` reports, `135` audit logs); depends on explicit DBA approval and staging Gate 5 completion.
- **Testing & Verification Plan:** Keep `tests/test_database_backup_isolated.py` green offline; verify staging schema/row counts via read-only `INFORMATION_SCHEMA` and `SHOW COLUMNS` checks on approved staging before touching dev; never run unguarded `test_full_suite.py` against dev.
- **Exact Files That Would Be Modified:**
  - `tests/test_full_suite.py`
  - `database/backup_restore.py`
  - `database/migration_complete.sql` *(only under separate DBA approval)*

---

## Task 10 — Physical IoT Device Integration

- **Current Implementation Status:** **`SIMULATED`** *(UI/DB seeded telemetry)* / **`PROPOSED`** *(Physical ESP32, ultrasonic, load-cell, MQ-135 gas, and water-level integration)*
- **Files Inspected:**
  - `app.py` (`#L244, L630, L1338-L1343, L2822`)
  - `templates/smart_bins.html` (`#L1-L64`)
  - `database/migration_complete.sql` (`#L22-L35, L130-L143, L183-L189`)
  - `docs/LIVE_MONITORING_ARCHITECTURE_AND_API.md`
  - `docs/MONITORING_PERSISTENCE_ARCHITECTURE_REDIS_MYSQL.md`
- **Existing Functionality:**
  - `smart_bins` defines 6 seeded demonstration bins (`BIN-HBL-001`..`006`, `data_label DEFAULT 'Simulated IoT Sensor'`).
  - `/smart-bins` and `/api/map-data` render simulated fill percentage, status (`Empty`, `Half-Full`, `Full`, `Overflowing`), waste type, and capacity explicitly labeled `SIMULATED IoT TELEMETRY`.
  - `drainage_reports` accepts citizen web reports manually; no water-level sensor ingestion exists.
- **Identified Gaps:**
  - Zero ESP32 firmware communication contracts, device authentication, or `/api/iot/v1/*` ingestion endpoints exist.
  - Zero schema columns or tables capture physical telemetry channels (ultrasonic distance/fill %, HX711 load-cell weight kg, MQ-135 gas ppm/air quality index, drainage ultrasonic/pressure water-level cm, battery voltage, RSSI) or separate `is_simulated` hardware provenance from seeded `smart_bins` rows.
  - Zero calibration/outlier filtering for ultrasonic condensation/multipath reflections, HX711 tare/drift, or MQ-135 temperature/humidity/pre-heat sensitivity.
- **Proposed Changes:**
  1. Design an isolated hardware-ingestion module (`services/iot_telemetry.py`) mirroring Stage 2.2 `gps_telemetry.py`: SHA-256 Bearer device token auth (`Authorization: Bearer` + `X-Device-Id`, isolated from browser session/CSRF), bounded JSON payload (`POST /api/iot/v1/telemetry/batch`), replay deduplication `(device_id, boot_epoch, sequence_no)`, and server UTC timestamping.
  2. Support two explicit hardware profiles via typed payloads: **Smart Bin Node** (ESP32 + waterproof ultrasonic + HX711 load cell + MQ-135 gas + battery/RSSI) and **Drainage Water-Level Node** (ESP32 + ultrasonic/pressure depth cm + battery/RSSI).
  3. Add additive MySQL tables (`iot_devices`, `iot_sensor_readings`, `iot_device_latest`) with mandatory `is_simulated` (`False` for verified physical nodes vs `True` for `Simulated IoT Sensor` seeds) so UI dashboards (`/smart-bins`, `/drainage`, `/monitoring`, `/api/map-data`) display simulated vs verified hardware telemetry in distinct tagged layers without altering existing seeded records.
- **Risks & Dependencies:** Requires ESP32 hardware procurement, waterproof IP65/IP67 field enclosures, GSM/Wi-Fi/LoRaWAN backhaul, TLS reverse proxy (`HTTPS`), HX711 tare calibration, and MQ-135 gas baseline calibration against reference gas measurements; until hardware is connected and tested, physical readings remain strictly `PROPOSED / NOT CONNECTED`.
- **Testing & Verification Plan:** Phase A isolated unit tests (`tests/test_iot_telemetry_isolated.py`) verifying payload schema validation, SHA-256 device auth, out-of-range sensor quarantine, simulated-vs-physical separation, and zero `get_db()` calls. Phase B bench test only upon hardware authorization using 1 staging-bound ESP32 unit.
- **Exact Files That Would Be Modified / Created:**
  - New: `services/iot_telemetry.py`, `database/migration_phase2_iot.sql`, `tests/test_iot_telemetry_isolated.py`
  - Modified: `app.py`, `services/live_monitoring.py`, `templates/smart_bins.html`, `templates/drainage_reports.html`, `static/app.js`

---

## Task 11 — Real-Time GPS Tracking

- **Current Implementation Status:** **`PARTIALLY IMPLEMENTED`** *(Stage 2.2 dual-source GPS API contract & `LiveMonitoringService` watchdog exist in-memory; UI/DB vehicle markers are `SIMULATED`; persistent MySQL GPS storage, hardware vendor adapters, and live map push/delta streaming remain `PENDING`.)*
- **Files Inspected:**
  - `services/gps_telemetry.py` (`#L1-L120`, full contract verified)
  - `services/live_monitoring.py`, `services/route_optimizer.py`
  - `app.py` (`#L1344-L1377, L1909-L1971, L2819-L2870`)
  - `docs/OFFLINE_GPS_DATA_CONTRACT_AND_API.md`, `docs/LIVE_MONITORING_ARCHITECTURE_AND_API.md`
- **Existing Functionality:**
  - `POST /api/gps/v1/locations/batch` and `GET /api/gps/v1/vehicles/<vehicle_id>/latest` enforce SHA-256 Bearer device auth, `256 KB` / `100`-record caps, independent `(vehicle_id, source_type, device_id)` tracking (`phone_gps` vs `dedicated_tracker`, `averaging_applied=False`), Hubballi-only border/Dharwad checks, and `UNVERIFIED_WARD_STATUS`.
  - `LiveMonitoringService` computes vehicle heartbeats (`Online <=90s`, `Stale 91-300s`, `Offline >300s`) and preserves last known coordinates upon disconnection.
  - However, `app.py#L1346` (`/vehicles`) and `app.py#L2823` (`/api/map-data`) query `collection_vehicles` static demo rows (`Simulated Fleet GPS`), while `InMemoryGpsTelemetryRepository` and `InMemoryTestDeviceAuthProvider` wipe all registered devices and GPS fixes on restart (`F-02`).
- **Identified Gaps:**
  - Volatile in-memory GPS & device-token persistence across restarts/workers (`InMemoryGpsTelemetryRepository`).
  - `/vehicles` and `/api/map-data` do not merge live `Verified Device Telemetry` fixes alongside `Simulated Fleet GPS` rows with provenance tagging (`is_simulated`).
  - Frontend map/table views lack live incremental push/delta polling from `/api/monitoring/vehicles`.
  - Vendor-specific dedicated tracker protocol adapters (`BaseTrackerAdapter` subclasses) and MySQL `gps_devices` / `gps_telemetry_fixes` DDL are pending.
- **Proposed Changes:**
  1. Implement `MySqlGpsTelemetryRepository` and `MySqlDeviceAuthProvider` under the existing repository ABCs in `services/gps_telemetry.py`, backed by additive DDL (`gps_devices`, `gps_telemetry_fixes`) enforcing `UNIQUE (device_id, boot_epoch, sequence_no)` and `(device_id, client_record_id)` idempotency.
  2. Expose non-averaging live vehicle state (`phone_gps` vs `dedicated_tracker` pins, `is_simulated=False`) in `/api/map-data` and `/vehicles` cleanly separated from `collection_vehicles` demo seeds (`is_simulated=True`), preserving `mask_driver_phone()` privacy rules.
  3. Add delta polling / SSE endpoint (`/api/monitoring/vehicles?since=...`) wired into `templates/live_monitoring.html` and `static/app.js`.
  4. **Explicit Preservation Guarantee:** Do **not** alter Dijkstra/VRP routing algorithms, road edges, or depot coordinates in `services/route_optimizer.py`.
- **Risks & Dependencies:** Requires MySQL DDL approval (`gps_devices`, `gps_telemetry_fixes`), multi-worker Redis/DB coordination for cross-process visibility, table retention/indexing for GPS fix volume, and physical device/Android client provisioning; must preserve all `24/24` GPS + `20/20` monitoring + `15/15` routing isolated tests.
- **Testing & Verification Plan:** Add mocked-MySQL concurrency & idempotency tests to `tests/test_gps_telemetry_isolated.py`; verify `/api/map-data` provenance separation and phone masking; run `tests/test_route_optimizer_isolated.py` (`15/15`) unchanged to confirm zero route-engine regression.
- **Exact Files That Would Be Modified / Created:**
  - `services/gps_telemetry.py`, `services/live_monitoring.py`, `app.py`, `static/app.js`, `templates/live_monitoring.html`, `templates/fleet_vehicles.html`, `tests/test_gps_telemetry_isolated.py`, `tests/test_live_monitoring_isolated.py`
  - New: `database/migration_phase2_gps.sql`

---

## Task 12 — CCTV + AI Integration

- **Current Implementation Status:** **`PROPOSED`** *(Single-image citizen MobileNetV2 upload inference is `IMPLEMENTED`; IP CCTV RTSP/ONVIF ingestion, Phase 6A multi-tenant DDL, homography calibration, and automated illegal-dumping detection remain `PROPOSED / DESIGN ONLY` with `0` connected cameras.)*
- **Files Inspected:**
  - `services/image_classifier.py` (`#L1-L202`)
  - `ml/image_detector.py` (`#L1-L107`)
  - `app.py` (`#L2752-L2815`)
  - `docs/HUBBALLI_SMART_WASTE_AI_PROJECT_IMPLEMENTATION_AND_PROGRESS_REPORT.md` (`#L233-L240`)
  - `templates/project_docs.html` (`#L485-L501`)
- **Existing Functionality:**
  - `services/image_classifier.py` classifies uploaded single images (`224x224x3` MobileNetV2, `CATEGORIES = ["Dry", "Sanitary", "Special-care", "Wet"]`).
  - `ml/image_detector.py` combines MobileNetV2 predictions with an empirical pixel-brightness variance heuristic (`density_score > 48.0`) for overflow estimation on `/report` and `/ai/test-cv`.
  - Architecture docs specify Phase 6A CCTV (`9+1` multi-tenant tables, separated camera mounting vs incident ground geolocation, and `Held_For_Review` officer sign-off gate) strictly as `DESIGN ONLY`.
- **Identified Gaps:**
  - **Domain mismatch:** The existing MobileNetV2 model was trained exclusively on close-up waste datasets (`TrashNet`, `RealWaste`, `Sanitary`, `Biomedical`), not wide-angle outdoor CCTV street scenes; real-world CCTV illegal-dumping detection accuracy is `NOT AVAILABLE / PENDING`.
  - Zero RTSP/ONVIF stream handler, background/temporal dwell-time dumping detector, object localization (YOLO/SSD ROI cropper before MobileNetV2 sub-classification), face/license-plate privacy redaction, or camera-to-ground homography calibration (`DEF-01`).
  - Phase 6A DDL (`cctv_cameras`, `cctv_waste_events`, audit log) is unimplemented and zero cameras are connected.
- **Proposed Changes:**
  1. Design an isolated, strictly gated CCTV worker blueprint (`services/cctv_pipeline.py`, disabled by default via `ENABLE_CCTV_PIPELINE=false`, zero auto-connection to external RTSP streams) separating stream decoding from Flask request workers.
  2. Two-stage detection design: frame sampler + object/dumping-event ROI detector + dwell-time filter -> privacy blurring hook (faces/plates) -> `classify_waste_image()` category tag -> `Held_For_Review` event queue requiring staff/admin verification (no automated legal/fine enforcement).
  3. Keep UI/API (`templates/project_docs.html`, `/monitoring`) explicitly displaying `PROPOSED / NOT CONNECTED` until physical IP camera hardware, homography parameters, and Hubballi CCTV benchmark frames exist and are explicitly authorized.
- **Risks & Dependencies:** Privacy & municipal legal authorization (`DEF-02`), high GPU/CPU decoding load if co-located with Flask app, homography calibration (`DEF-01`), and complete absence of Hubballi street CCTV evaluation imagery.
- **Testing & Verification Plan:** Keep `tests/test_image_classifier.py` untouched for uploaded-image paths; create isolated mock-frame pipeline tests (`tests/test_cctv_pipeline_isolated.py`) verifying `ENABLE_CCTV_PIPELINE=false` default rejection, zero outbound RTSP attempts, and mandatory `Held_For_Review` staging.
- **Exact Files That Would Be Modified / Created:**
  - New (gated/proposed): `services/cctv_pipeline.py`, `database/migration_phase6a_cctv.sql`, `tests/test_cctv_pipeline_isolated.py`
  - Modified (read-only status integration only when authorized): `app.py`, `templates/live_monitoring.html`, `templates/project_docs.html`

---

## Task 13 — Official Ward Verification

- **Current Implementation Status:** **`PARTIALLY IMPLEMENTED`** *(Provenance & unverified status fields exist cleanly in code; official ward boundary verification is **`PENDING`** official HDMC 82-ward Gazette / GIS shapefile data.)*
- **Files Inspected:**
  - `services/hubballi_localities.py` (`#L1-L120, L950-L1209`)
  - `services/gps_telemetry.py` (`#L90`)
  - `app.py` (`#L1980-L2020, L2850-L2861`)
  - `docs/HUBBALLI_SMART_WASTE_AI_PROJECT_IMPLEMENTATION_AND_PROGRESS_REPORT.md` (`#L214-L230`)
- **Existing Functionality:**
  - Automated audit across `HUBBALLI_LOCALITIES` confirms **`40/40` (`100%`) entries carry `ward_status = "Unverified / Provisional"`** (`Rayapur` has `ward_no = None`; `Kusugal Road` `ward_no=57` and `Gopankoppa` `ward_no=58` carry `boundary_warning=True`).
  - `HUBBALLI_DEPOTS` defines `provisional_ward_no` (`CBT Area=50`, `Navanagar=30`, `Gabbur=78`, `Tarihal=34`), also unverified against Gazette street schedules.
  - `get_locality_verification_register()` marks `evidence_classification` as `PARTIAL` (`37`) or `UNVERIFIED` (`3`) and `EXCLUDED` (`11` Dharwad sites); `gps_telemetry.py#L90` attaches `UNVERIFIED_WARD_STATUS`.
- **Identified Gaps:**
  - `0` of `40` Hubballi localities and `0` of `4` depots are Gazette-verified; no official HDMC 82-ward GIS shapefile exists in the repository.
  - External audit identified unresolved ward ambiguity (`Gopankoppa` Ward 58 vs Ward 41; `Rayapur` falling in Dharwad Taluka) and unverified India Post PIN sources (`580026`, `580027`/`580030`, Dharwad mirror PINs).
  - `/api/map-data` (`app.py#L2850-L2861`) outputs `ward_no` per locality **without** forwarding `ward_status`, creating UI risk if map popups display a provisional ward integer without its unverified disclaimer.
- **Proposed Changes:**
  1. Preserve all `ward_no` fields unchanged (zero fabricated or guessed official ward assignments).
  2. Add `ward_status` (`loc.get("ward_status", "Unverified / Provisional")`) to `/api/map-data` locality JSON (`app.py#L2850-L2861`) and render explicit `(Unverified / Provisional)` badges alongside any displayed ward number in `static/app.js` / templates.
  3. Add an offline verification importer (`scripts/verify_hdmc_wards.py`) that stays inactive until an official HDMC 82-ward GeoJSON/shapefile + Gazette citation file is placed in a designated verification directory.
- **Risks & Dependencies:** Presenting provisional integers as statutory HDMC wards misleads municipal audits; completely dependent on official HDMC 82-ward GIS boundary shapefile / RTI Gazette release and `data.gov.in` official PIN directory CSV.
- **Testing & Verification Plan:** Extend `tests/test_phase1_data_integrity_isolated.py` to assert all `40` localities expose `ward_status` in `/api/map-data`, verify zero un-cited ward upgrades, and confirm `UNVERIFIED_WARD_STATUS` remains enforced when GIS polygons are absent.
- **Exact Files That Would Be Modified / Created:**
  - `app.py` (`/api/map-data` JSON field addition)
  - `static/app.js`, `tests/test_phase1_data_integrity_isolated.py`
  - New (offline helper, only when official GIS supplied): `scripts/verify_hdmc_wards.py`
  - *(Do NOT edit `services/hubballi_localities.py` ward numbers without official Gazette/GIS citation + explicit user approval.)*

---

## Task 14 — Locality and Road-Network Validation

- **Current Implementation Status:** **`PARTIALLY IMPLEMENTED`** *(Internal 40-locality catalogue, 11 Dharwad exclusions, 139-edge road graph, and no-Chennamma-fallback safeguard are `IMPLEMENTED`; 7 external OSM/ground coordinate anomalies and `PROVENANCE.md` snapping-offset disclosure remain `PENDING` explicit approval.)*
- **Files Inspected:**
  - `services/hubballi_localities.py` (`#L1-L120, L950-L1209`)
  - `services/route_optimizer.py` (`#L1-L250, L650-L670`)
  - `data/route_network/PROVENANCE.md`, `data/route_network/hubballi_road_network.json`, `data/route_network/snapped_localities.json`
  - `app.py` (`#L568-L610, L1660-L1685`), `static/app.js` (`#L106`)
  - `docs/HUBBALLI_SMART_WASTE_AI_PROJECT_IMPLEMENTATION_AND_PROGRESS_REPORT.md` (`#L212-L230`)
- **Existing Functionality:**
  - Verified programmatically: `LEN(HUBBALLI_LOCALITIES) == 40`, `EXCLUDED_DHARWAD_COUNT == 11`, `DHARWAD_IN_CATALOGUE == []`.
  - `hubballi_road_network.json`: `40` canonical nodes (`48` including aliases), `139` directed edges, `122.75 km` network, one-way rule `Broadway -> Durgad Bail` (`0.5 km`) enforced.
  - Depots verified (`HUBBALLI_DEPOTS`): `CBT Area` `(15.349, 75.132)`, `Navanagar` `(15.405, 75.087)`, `Gabbur` `(15.318, 75.145)`, `Tarihal` `(15.335, 75.085)`.
  - Verified `resolve_coordinates("NonExistentPlaceXYZ") is None` and `resolve_coordinates("Sattur") is None` — Chennamma Circle `(15.3490, 75.1320)` fallback is confirmed **absent** from `route_optimizer.py` and `app.py` (used only in `app.js#L106` as Leaflet map initial pan center and as an explicit `Chennamma Circle` named locality).
  - Speed (`25.0 km/h`), stop duration (`8.0 min`), diesel (`0.35 L/km`), and CO<sub>2</sub> (`2.68 kg/L`) are transparently marked as non-HDMC simulation assumptions.
- **Identified Gaps:**
  - **7 external OSM/census coordinate anomalies** remain unresolved (`Rayapur` western seed `1,663.3 m` inside Dharwad Taluka; `Tarihal` ~4.96 km from industrial estate; `Airport Road` inside airfield polygon; `Amargol` trackland NNW of APMC; `Bankapur Chowk` stream offset; `Akshay Colony` inside Unkal Lake polygon; `Gopankoppa` unmapped farmland offset).
  - `PROVENANCE.md#L35-L36` reports `"Observed maximum snapping distance: 0.0 meters"`, which measures only graph-node co-location against synthetic coordinates rather than actual physical OSM road offsets (`1.47 m` to `399.25 m`).
- **Proposed Changes:**
  1. **Zero Unauthorized Catalogue Mutations:** Preserve all `40` canonical Hubballi localities, coordinates, and `11` Dharwad exclusions untouched unless explicitly approved per corrected record.
  2. Update `data/route_network/PROVENANCE.md` to clarify the `0.0 m` internal self-graph snap metric vs observed physical OSM road offsets and mark the 7 flagged stops cleanly.
  3. Build a read-only route/graph integrity validator (`tests/test_route_optimizer_isolated.py` extension or offline script) verifying `40x40` connectivity under one-way constraints, zero Dharwad entries, valid coordinates without Chennamma fallback, and anomaly flag reporting.
- **Risks & Dependencies:** Shifting or excluding `Rayapur` or `Tarihal` directly affects VRP graph edge weights (`hubballi_road_network.json`, `snapped_localities.json`) and existing route test fixtures; requires ground/GIS verification and explicit user sign-off before editing any canonical locality coordinates.
- **Testing & Verification Plan:** Run `tests/test_route_optimizer_isolated.py` (`15/15`) and `tests/test_phase1_data_integrity_isolated.py` verifying zero fallback, zero Dharwad acceptance, and full graph reachability.
- **Exact Files That Would Be Modified:**
  - `data/route_network/PROVENANCE.md`
  - *(Only under explicit user approval + verified coordinates later: `services/hubballi_localities.py`, `data/route_network/hubballi_road_network.json`, `data/route_network/snapped_localities.json`, `tests/test_route_optimizer_isolated.py`)*

---

## Task 15 — ML Model Independent Validation

- **Current Implementation Status:** **`PARTIALLY IMPLEMENTED`** *(MobileNetV2 classification report, per-class precision/recall/F1, and 4x4 confusion matrix exist on `ml/dataset/val/`; **an independent unseen hold-out `test/` split and Hubballi municipal field test set are `PENDING` / `MISSING`**.)*
- **Files Inspected:**
  - `services/image_classifier.py` (`#L1-L202`), `ml/image_detector.py` (`#L1-L107`)
  - `ml/train_image_classifier.py` (`#L1-L220`), `ml/evaluate_image_classifier.py` (`#L1-L160`), `ml/import_dataset.py` (`#L1-L110`)
  - `ml/image_model_metadata.json`, `ml/training_state.json`
  - `ml/evaluation/evaluation_metrics.json`, `ml/evaluation/classification_report.txt`
  - `ml/dataset/README.md`, `ml/dataset/exclusion_report.md`, `ml/dataset/` directory scan, `tests/test_image_classifier.py`
- **Existing Functionality & Verified Validation Metrics (`ml/evaluation/evaluation_metrics.json`, `classification_report.txt`):**
  - Model: `ml/mobilenetv2_waste_classifier.keras` (`224x224x3` MobileNetV2 ImageNet backbone frozen + custom head, `15` epochs, `5,430` optimizer steps, `best_epoch=15`, `best_val_loss=0.045868`).
  - Current Split Counts on Disk (`7,230` total images across external TrashNet / UCI RealWaste / Kirouane Sanitary / Harsh Garg Biomedical datasets, excluding `633` mixed/corrupted and holding `429` for review):
    - `ml/dataset/train/` (`5,786`): `Dry=4,386`, `Sanitary=152`, `Special-care=570`, `Wet=678`
    - `ml/dataset/val/` (`1,444`): `Dry=1,096`, `Sanitary=38`, `Special-care=141`, `Wet=169`
    - **`ml/dataset/test/`: `MISSING` (`0` independent test images)**
  - **Observed `ml/dataset/val/` Evaluation Results (`1,422 / 1,444` correct, Accuracy `98.48%`, Val Loss `0.04587`, Macro F1 `97.06%`, Weighted F1 `98.48%`):**

| Class | Precision | Recall | F1-Score | Support | Raw Confusion Row `[Dry, Sanitary, Special-care, Wet]` |
|---|---|---|---|---:|---|
| **`Dry`** | `0.9909` | `0.9891` | `0.9900` | `1,096` | `[1084, 1, 0, 11]` |
| **`Sanitary`** | `0.9722` | `0.9211` | `0.9459` | `38` | `[3, 35, 0, 0]` |
| **`Special-care`** | `1.0000` | `0.9858` | `0.9929` | `141` | `[2, 0, 139, 0]` |
| **`Wet`** | `0.9371` | `0.9704` | `0.9535` | `169` | `[5, 0, 0, 164]` |

- **Identified Gaps & Missing Independent Validation:**
  1. **No Unseen Independent Test Split (`ml/dataset/test` MISSING):** Reported `98.48%` metrics were computed on `ml/dataset/val/`, which was monitored every epoch for checkpoint selection (`best_epoch=15`), introducing validation-selection optimism.
  2. **Severe Class Skew:** `Dry` makes up `75.9%` (`1,096/1,444`) of validation samples while `Sanitary` has only `38` samples (`2.6%`; `3/38 = 7.89%` misclassified as `Dry`).
  3. **Duplicate-Leakage Risk Across Splits:** `ml/import_dataset.py` uses exact binary `SHA-256` deduplication (`compute_sha256`), which cannot detect re-encoded, cropped, or augmented near-duplicates (`ml/dataset/annotations/sanitary_labels` carries `.rf.<hash>` Roboflow markers).
  4. **Out-of-Domain Municipal Field Gap:** Zero real Hubballi street-litter, low-light, occluded, or multi-waste test images exist; `ml/image_detector.py` overflow density heuristic (`density_score > 48.0`) has zero empirical ground-truth calibration; `tests/test_image_classifier.py` relies on a uniform-color synthetic JPEG for API tests.
- **Proposed Changes (Zero Metric Fabrication):**
  1. Create an **independent hold-out evaluation script** (`ml/evaluate_independent_test.py`) that verifies zero `SHA-256` AND perceptual-hash (`dHash`/`pHash`) overlap against `train/` and `val/` before computing overall accuracy, balanced accuracy, macro/weighted F1, per-class Precision/Recall/F1, and 4x4 raw/normalized confusion matrices on an unseen `ml/dataset/test/` split.
  2. Run a read-only near-duplicate (`pHash`/`dHash`) leakage audit between existing `ml/dataset/train/` and `ml/dataset/val/` and record honest adjusted results cleanly.
  3. Optionally refactor `import tensorflow` inside `services/image_classifier.py` to lazy-load inside `load_image_model()`, eliminating ~15–17s startup delay on non-CV operations without changing model behavior.
- **Risks & Dependencies:** Testing on truly unseen, balanced, and non-curated municipal imagery will almost certainly produce lower metrics than `98.48%` and must be reported transparently; depends on sourcing/labeling unseen held-out external and/or local Hubballi waste photographs.
- **Testing & Verification Plan:** Run `tests/test_image_classifier.py`; execute `ml/evaluate_independent_test.py` against verified non-overlapping `ml/dataset/test/` and save unmodified raw metrics + confusion matrix to `ml/evaluation/independent_test_report.md` (zero synthetic test images or metric inflation).
- **Exact Files That Would Be Modified / Created:**
  - New: `ml/evaluate_independent_test.py`, `ml/evaluation/independent_test_report.md` *(populated only after real unseen `test/` data exists)*
  - Modified (if approved): `services/image_classifier.py` (lazy TF import), `tests/test_image_classifier.py`

---

## Consolidated Project Status Matrix (Items 9 to 15)

| Item | Task Name | Consolidated Status Classification | Readiness / Implementation Summary |
|---:|---|---|---|
| **9** | **Development Database** | **`PARTIALLY IMPLEMENTED`** | `db_config.py`, `12` core tables in `hubli_smart_waste_ai`, and local HTTP `200` dev connectivity verified; `P2-01D` DDL parity, Gate 5 staging DDL (`PF-06`), `test_full_suite.py#L30` guard, and verified SQL restore helper remain **`PENDING`**. |
| **10** | **Physical IoT Device Integration** | **`SIMULATED`** *(UI)* / **`PROPOSED`** *(Hardware)* | `smart_bins` (`6` bins) and UI explicitly `SIMULATED`; ESP32 + ultrasonic + HX711 + MQ-135 + drainage water-level ingestion endpoints, provenance tables, and calibration are **`PROPOSED`** (`0` devices connected). |
| **11** | **Real-Time GPS Tracking** | **`PARTIALLY IMPLEMENTED`** *(Contract)* / **`SIMULATED`** *(UI Seeds)* | Stage 2.2 `/api/gps/v1/*` contract & `LiveMonitoringService` watchdog exist in-memory; UI/DB vehicles are `SIMULATED`; MySQL GPS persistence, delta UI push, and vendor tracker adapters remain **`PENDING`**. |
| **12** | **CCTV + AI Integration** | **`PROPOSED`** | Single-upload MobileNetV2 (`/api/classify-image`) is `IMPLEMENTED`; Phase 6A CCTV multi-tenant DDL, RTSP ingestion worker, homography, and dumping detection remain **`PROPOSED`** (`0` tables, `0` live cameras). |
| **13** | **Official Ward Verification** | **`PARTIALLY IMPLEMENTED`** / **`PENDING`** | `40/40` localities cleanly tagged `Unverified / Provisional` (`Rayapur` ward `None`); `/api/map-data` ward-status exposure proposed; Gazette/HDMC 82-ward GIS verification remains **`PENDING`** official records. |
| **14** | **Locality & Road-Network Validation** | **`PARTIALLY IMPLEMENTED`** | `40` canonical localities, `11` Dharwad exclusions, `139`-edge graph, `4` depots, and zero Chennamma fallback verified; `7` external coordinate anomalies and `PROVENANCE.md` offset clarification remain **`PENDING`** approval. |
| **15** | **ML Model Independent Validation** | **`PARTIALLY IMPLEMENTED`** / **`PENDING`** | MobileNetV2 achieves `98.48%` (`1,422/1,444`) on `ml/dataset/val/` with P/R/F1/confusion matrix recorded; **`ml/dataset/test/` unseen hold-out split**, perceptual-duplicate audit, and Hubballi street validation remain **`PENDING`**. |
