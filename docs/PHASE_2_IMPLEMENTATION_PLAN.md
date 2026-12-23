# Hubballi Smart Waste AI — Phase 2 Implementation Plan & Architecture Review

**Plan Date:** 2026-12-05  
**Plan Type:** Read-Only Architectural Review & Implementation Roadmap  
**Geographic Mandate:** Hubballi Urban Area Only (40 Canonical Localities Preserved; Dharwad Strictly Excluded)  
**Target Output:** [`docs/PHASE_2_IMPLEMENTATION_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/PHASE_2_IMPLEMENTATION_PLAN.md)

> [!IMPORTANT]
> **EXECUTION BOUNDARY:** This document is a planning and architecture review only. No source files, templates, tests, or configuration files were modified; no SQL or database migrations were executed; `practice_db` was not accessed; and no connections to live MySQL or Redis services were opened. **No Phase 2 implementation work may begin until explicit approval is granted at the checkpoints defined in Section 11.**

---

## 1. Phase 1 Closure Summary

Phase 1 (Issues 1–7) is verified complete at the code and isolated-test level ([`docs/PHASE_1_CONSOLIDATED_AUDIT_REPORT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/PHASE_1_CONSOLIDATED_AUDIT_REPORT.md)):

- **All 7 Issues Verified:**
  1. **Issue 1:** Mandatory drainage PIN validation (`12` approved Hubballi PINs `580020`–`580032`, `11` rejected Dharwad PINs `580001`–`580011`), Dharwad description/field rejection (`400`), official-source caveats, and untouched `40`-locality catalogue.
  2. **Issue 2:** Removal of unsafe Chennamma Circle `(15.3490, 75.1320)` fallback coordinates in `services/route_optimizer.py` (`resolve_coordinates()` returns `None` + `"Unresolvable Locality (Not Found in Hubballi Catalogue)"`).
  3. **Issue 3:** Strict `HBL-YYYY-XXXXXX` / `DRN-YYYY-XXXXXX` validation before DB lookup, numeric-ID HTTP `400` block, session ownership + verified staff/admin authorization, and uniform anti-oracle responses.
  4. **Issue 4:** Server-side `mask_reporter_name()` and `reporter_contact` removal across `/`, `/track`, `/drainage`, and `/api/map-data` for public, citizen, expired, and malformed sessions, preserving full names only for verified `staff`/`admin`.
  5. **Issue 5:** Shared `validate_complaint_description()` enforcing outer trimming and `>= 5` non-whitespace meaningful characters across `/report`, `/reports`, `/drainage`, HTML forms, and `static/app.js`.
  6. **Issue 6:** `MAX_CONTENT_LENGTH = 16 * 1024 * 1024` (`16,777,216` bytes) with user-friendly HTML (`error_413.html`), structured JSON API `PAYLOAD_TOO_LARGE` (`413`), preserved GPS `413` responses, and client-side 16 MB upload guards.
  7. **Issue 7:** Global sanitized HTTP `500` / `Exception` / MySQL `Error` / `DatabaseConfigurationError` / ML JSON handlers logging tracebacks server-side only, removing `<pre>{{ error }}</pre>` leaks in `setup_error.html`, and gating `app.run(...)` debug mode on `FLASK_DEBUG`.
- **Pre-Edit Backups:** All 7 archives (`scratch/issue1_backup_20261205.zip` through `scratch/issue7_backup_20261205.zip`) passed `zipfile.ZipFile.testzip()` (`None`).
- **Isolated Verification:** **224/224 tests passed** across all 19 isolated test suites (`get_db()` patched to raise `AssertionError`; zero live SQL/Redis calls).
- **Phase 1 Live Sign-Off Gap:** **Conditional / Pending Live Integration** because live MySQL, live Redis, reverse-proxy/live browser E2E, physical Windows Hello biometrics, and authoritative India Post / HDMC boundary verification remain unexecuted.

---

## 2. Current Architecture Assessment (Static Codebase & Schema Review)

| Subsystem | Key Files Reviewed | Current Runtime State & Structural Gaps |
|---|---|---|
| **Flask App & Routing** | [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py) | ~70 routes across citizen UI, admin/staff portals, AI APIs, GPS ingestion, monitoring, RFID/weighbridge, and WebAuthn. Uncaught `500`s and `413`s are sanitized; non-GPS `404`/`405` on `/api/*` still return Werkzeug HTML defaults (`@app.errorhandler(404)`/`405` only inspect `_is_gps_api_request()`). |
| **MySQL Schema & Data Model** | [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql), [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) | `schema.sql` defines 5 core tables with synthetic demo rows; `migration_complete.sql` adds 7 operational tables (`users`, `smart_bins`, `collection_vehicles`, `cleanup_tasks`, `drainage_reports`, `complaint_feedback`, `audit_logs`), extends `garbage_reports`, and declares 2 WebAuthn tables (`user_webauthn_credentials`, `webauthn_challenges`) **not yet executed against live MySQL**. `users` lacks `is_active`; `credential_id`/`challenge_id` lack `ascii_bin` collation. Proposed drainage/monitoring tables (`docs/DRAINAGE_MODULE_SCHEMA_PROPOSAL.md`, `docs/MONITORING_PERSISTENCE_ARCHITECTURE_REDIS_MYSQL.md`) remain `DESIGN ONLY`. |
| **Auth, RBAC, CSRF & WebAuthn** | [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py), [`services/webauthn_auth.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py), [`services/auth_captcha.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/auth_captcha.py), [`services/login_rate_limiter.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/login_rate_limiter.py) | Strong password hashing (`scrypt`), vector SVG CAPTCHA, HMAC CSRF, idle/max session expiry, atomic WebAuthn challenge update (`FIX 1`), env-only DB secrets (`FIX 2`), `/staff/*` RBAC+IDOR protection (`FIX 3`). **Remaining gaps:** rate limiter is single-worker in-memory; credential revoke/remove lacks fresh password/step-up confirmation; cookie roles can remain valid up to 8h after DB demotion; `FLASK_STRICT_SECURITY` defaults `false`. |
| **ML Waste & Duplicate Pipeline** | [`ml/predictor.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/ml/predictor.py), [`ml/duplicate_detector.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/ml/duplicate_detector.py), [`services/image_classifier.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/image_classifier.py) | NLP trained on 192 synthetic records; MobileNetV2 benchmarked at 98.48% on curated close-up images (not Hubballi street feeds). Importing `app.py` eagerly initializes TensorFlow (~15s). Active duplicate queries scan all non-resolved descriptions per complaint submission. |
| **Garbage, Drainage, Tracking & Privacy** | [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py), [`templates/drainage_reports.html`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/templates/drainage_reports.html), [`templates/report_form.html`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/templates/report_form.html), [`templates/track_complaint.html`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/templates/track_complaint.html) | Validated PINs, `>= 5` char descriptions, `16 MB` limit, tracking-ID format + authorization checks, and `mask_reporter_name()` all active. Workarounds remain in drainage persistence (`data_label[:60]` packing `tracking_code` + status; `description` string prepending `[issue_type]`; session-scoped user-submitted areas instead of DB persistence; `pin_code` validated before insert but not persisted as a column). Unused legacy `templates/reports.html` still exists on disk. |
| **Locality, PIN & Route Optimization** | [`services/hubballi_localities.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/hubballi_localities.py), [`services/route_optimizer.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/route_optimizer.py) | 40 canonical Hubballi localities (`3` boundary uncertain: `Rayapur`, `Kusugal Road`, `Gopankoppa`; `0` Gazette-verified), 11 excluded Dharwad localities, `12`/`11` PIN split (`UNVERIFIED` live India Post sources noted for `580026`, `580027`/`580030`, and Dharwad mirrors), Dijkstra/VRP road graph (48 nodes, 139 edges, no unknown-to-Chennamma fallback). 7 external OSM/census anomalies (`Rayapur` western overlap, `Tarihal`, `Airport Road`, `Amargol`, `Bankapur Chowk`, `Akshay Colony`, `Gopankoppa`) remain unresolved. |
| **GPS Telemetry, Live Monitoring & Redis** | [`services/gps_telemetry.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/gps_telemetry.py), [`services/live_monitoring.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/live_monitoring.py), [`services/monitoring_redis_store.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/monitoring_redis_store.py) | Stage 2.2 GPS contract uses volatile `InMemoryGpsTelemetryRepository` & `InMemoryTestDeviceAuthProvider` (`is_persistent = False`). Live monitoring degrades gracefully (`DEGRADED_IN_MEMORY` / `IN_MEMORY_ISOLATED`, `is_production_safe() == False`) when physical Redis is offline. No hardware tracker adapters beyond `common_json_v1` or mobile client exist. |
| **Fleet & Municipal Operations** | [`services/fleet_area_manager.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/fleet_area_manager.py), [`services/municipal_operations.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/municipal_operations.py) | `+ Add Area` workflow, approval queue, RFID scans, weighbridge tickets, and route replay run cleanly in isolated tests (`12/12` + `11/11`) using volatile in-memory state; not yet backed by MySQL tables across restarts. |
| **Test Suite Landscape** | `tests/` (22 suites total) | **19 isolated suites (`224/224` PASS)** run cleanly without DB/Redis. **3 non-isolated suites (`test_full_suite.py`, `test_image_classifier.py`, `test_redis_live_integration.py`) remain PENDING** live MySQL/Redis execution. |

---

## 3. Pending Phase 1 Live Verification Items

Before declaring Phase 1 production-ready, four deferred verification activities must be executed under approved staging credentials:

1. **Live MySQL Execution (`migration_complete.sql` + `test_full_suite.py` + `test_phase1_ml.py` + WebAuthn InnoDB locking):** Verify all DDL statements, constraints, parameterized queries, transaction commit/rollback in `execute_in_transaction()`, and backup/restore round-trips against a staging `hubli_smart_waste_ai` schema (never `practice_db`).
2. **Live Redis Daemon Verification (`test_redis_live_integration.py`):** Confirm all 10 skipped `[INTEGRATION PENDING]` Redis socket/wire tests pass against a live local/staging `redis-server` (`Redis 7.x`) and verify `get_persistence_mode() == "PERSISTENT_REDIS"`.
3. **Live Browser DOM & Reverse-Proxy `413` Verification:** Test `setupDescriptionValidation()`, `setupFileSizeValidation()`, oversized multipart POSTs (>16 MB) behind reverse-proxy/WSGI settings, and `error_413.html`/`error_500.html` rendering in Edge and Chrome, plus manual physical **Windows Hello** biometric prompts.
4. **Authoritative India Post & HDMC Boundary Evidence Reconciliation:** Retrieve and verify official `data.gov.in` All India Pincode Directory CSV / 12 Nov 2020 India Post PDF / India Post portal records and certified HDMC 82-ward GIS boundaries.

---

## 4. Proposed Phase 2 Tasks (Categorized & Prioritized)

### Summary Priority Index

| Order | ID | Task Name | Category | Priority | Requires Live Services / External Official Data? |
|---:|---|---|---|---|---|
| 1 | **P2-01** | Live MySQL Staging Setup, Pre-Migration Audit Checks & Execution of `migration_complete.sql` | 1. Pending Live Integration Verification | **High** | Yes (Live staging MySQL) |
| 2 | **P2-02** | Security Schema Hardening (`ascii_bin` Collation, `users.is_active`, Revoke Step-Up & API 404/405 JSON) | 4. Security and Privacy Improvements | **High** | Optional isolated first; staging MySQL to verify DDL |
| 3 | **P2-03** | Live Redis Daemon Deployment & Execution of `test_redis_live_integration.py` | 1. Pending Live Integration Verification | **High** | Yes (Live `redis-server`) |
| 4 | **P2-04** | Multi-Worker State Backing: Shared Redis for Login Rate Limiter & Persistent Fleet Areas | 3. Reliability and Performance Improvements | **High** | Isolated testable; Redis for multi-worker E2E |
| 5 | **P2-05** | Official India Post Pincode Verification & HDMC 82-Ward Geospatial Exception Reconciliation | 2. Data Accuracy and Official Evidence Verification | **High** | Yes (**External Official India Post + HDMC GIS/RTI**) |
| 6 | **P2-06** | Automated Browser DOM, Reverse-Proxy 16 MB Alignment & Physical Windows Hello QA | 1. Pending Live Integration Verification | **Medium** | Yes (Live Edge/Chrome, WSGI proxy, Windows Hello hardware) |
| 7 | **P2-07** | Drainage Module Schema Migration & User-Submitted Area Persistence | 5. Existing Feature Completion | **Medium** | Isolated testable; DBA MySQL DDL approval for live DB |
| 8 | **P2-08** | Stage 3 Persistent Offline GPS & Device Authentication Repositories | 5. Existing Feature Completion | **Medium** | Isolated testable; MySQL DDL for live storage |
| 9 | **P2-09** | Role / Session Freshness Check (`users.is_active` & Role Re-Sync on Privileged Actions) | 4. Security and Privacy Improvements | **Medium** | Isolated testable |
| 10 | **P2-10** | Duplicate Query Optimization & Lazy ML Initialization Guard | 3. Reliability and Performance Improvements | **Medium** | Isolated benchmarkable (`test_image_classifier.py` live check) |
| 11 | **P2-11** | Fleet & Monitoring End-to-End Persistence (`monitoring_alerts`, `area_daily_metrics`) & Dashboard Analytics Hookup | 5. Existing Feature Completion | **Low** | Isolated testable; MySQL DDL for live storage |
| 12 | **P2-12** | Cleanup of Unused `templates/reports.html` & Production Deployment Checklist (`FLASK_STRICT_SECURITY`) | 4. Security and Privacy Improvements | **Low** | Isolated testable |
| 13 | **P2-13** | Hardware GPS Adapter Extensions (`BaseTrackerAdapter` Subclasses) Upon Device Procurement | 6. Supported New Features | **Low** *(Deferred)* | Yes (Selected physical tracker specs) |

---

### Detailed Task Specifications

#### 1. **P2-01 — Live MySQL Staging Setup & Execution Verification of Pending Migrations** *(Category 1: Pending Live Integration Verification | Priority: **High**)*
- **Why needed:** Phase 1 isolated tests forbid `get_db()`, leaving `migration_complete.sql` DDL (WebAuthn credentials/challenges, `drainage_reports`, `cleanup_tasks`), `execute_in_transaction()` InnoDB locking semantics, and `test_full_suite.py` unverified against a real MySQL engine.
- **Files/modules involved:** `database/schema.sql`, `database/migration_complete.sql`, `database/backup_restore.py`, `app.py`, `services/webauthn_auth.py`, `tests/test_full_suite.py`, `tests/test_phase1_ml.py`.
- **Dependencies:** Explicit DBA approval; staging `.env` credentials (`hubli_smart_waste_ai` only, never `practice_db`).
- **Risks:** Schema alteration failure on an existing populated DB (`INFORMATION_SCHEMA` dynamic `ALTER` statements in `migration_complete.sql`), InnoDB index length limits on `credential_id VARCHAR(512)` under older `utf8mb4` settings.
- **Required backup:** Pre-migration ZIP backup of `database/`, `app.py`, and a staging MySQL `mysqldump` snapshot.
- **Suggested isolated tests:** Re-verify `test_database_backup_isolated.py` + `test_webauthn_and_auth_security_isolated.py` (`test_10`, `test_11`), followed by live execution of `test_full_suite.py` against disposable staging DB.
- **Live services / external evidence required:** **Yes — Live staging MySQL 8.0 server required.**

#### 2. **P2-02 — Security Schema & Endpoint Hardening (Remaining Audit Backlog)** *(Category 4: Security and Privacy Improvements | Priority: **High**)*
- **Why needed:** Closes verified remaining MEDIUM/LOW gaps from `ADMIN_USER_BIOMETRIC_LOGIN_SECURITY_AUDIT.md` & Issue 7 inspection: case-insensitive `_ci` collation mismatch on Base64URL WebAuthn `credential_id`/`challenge_id`, missing `users.is_active` DB column, lack of password/step-up confirmation before credential revocation/removal, missing `Origin` check when `Origin is None`, uniform error parity on `/api/webauthn/login/options`, unused `ALLOW_EPHEMERAL_DEV_SECRET`, and non-GPS `/api/*` returning HTML `404`/`405`.
- **Files/modules involved:** `database/migration_complete.sql`, `app.py`, `services/webauthn_auth.py`, `static/webauthn_client.js`, `.env.example`, `tests/test_webauthn_and_auth_security_isolated.py`, `tests/test_error_sanitization_isolated.py`.
- **Dependencies:** `P2-01` DBA alignment if updating `migration_complete.sql` before first live execution.
- **Risks:** Altering `/api/webauthn/login/options` or `/api/*` `404`/`405` payloads could break existing UI error banners or GPS test assertions if `handle_gps_*` precedence changes.
- **Required backup:** ZIP backup of `app.py`, `services/webauthn_auth.py`, `database/migration_complete.sql`, `tests/test_webauthn_and_auth_security_isolated.py`, `tests/test_error_sanitization_isolated.py`.
- **Suggested isolated tests:** Update `test_webauthn_and_auth_security_isolated.py` (case-sensitive key collision test, revoke step-up enforcement test, `Origin`-required test in strict mode) and `test_error_sanitization_isolated.py` (`/api/*` JSON `404`/`405` tests).
- **Live services / external evidence required:** Isolated code checks require **No**; DDL verification requires **Live staging MySQL**.

#### 3. **P2-03 — Live Redis Deployment & `test_redis_live_integration.py` Execution** *(Category 1: Pending Live Integration Verification | Priority: **High**)*
- **Why needed:** Although `services/monitoring_redis_store.py` passes `11/11` emulated tests, all `10/10` live socket/Lua tests in `test_redis_live_integration.py` skipped due to absent `redis-server`. Live Redis verification is required before enabling multi-worker monitoring.
- **Files/modules involved:** `services/monitoring_redis_store.py`, `services/live_monitoring.py`, `tests/test_redis_live_integration.py`, `app.py`.
- **Dependencies:** Local/staging `redis-server` (`Redis 7.x`) running with `REDIS_URL` configured.
- **Risks:** Host service installation / Windows firewall or Redis AUTH configuration failures; must remain strictly isolated to `hubli:test_disposable:*` keys during testing.
- **Required backup:** ZIP backup of `services/monitoring_redis_store.py` and `.env.example` (if config variables change).
- **Suggested isolated tests:** Re-run `test_redis_persistence_isolated.py` (`11/11`) and `test_live_monitoring_isolated.py` (`20/20`) alongside live `test_redis_live_integration.py`.
- **Live services / external evidence required:** **Yes — Live Redis daemon required.**

#### 4. **P2-04 — Shared Redis Persistence for Login Rate Limiter & Approved Fleet Areas** *(Category 3: Reliability and Performance Improvements | Priority: **High**)*
- **Why needed:** `services/login_rate_limiter.py` and `services/fleet_area_manager.py` currently store throttle counters and custom approved areas in process-local Python memory, causing worker desynchronization and state loss on restart under Gunicorn/Waitress.
- **Files/modules involved:** `services/login_rate_limiter.py`, `services/fleet_area_manager.py`, `services/monitoring_redis_store.py`, `app.py`, `tests/test_login_rate_limiting_isolated.py`, `tests/test_fleet_areas_isolated.py`.
- **Dependencies:** `P2-03` (for live multi-worker testing; isolated fallback must continue working when Redis is absent).
- **Risks:** Rate limiter lock contention or accidental permanent lockouts if TTL handling errs; custom fleet area promotion could violate the 40-locality baseline integrity if persistence merges custom entries into `HUBBALLI_LOCALITIES`.
- **Required backup:** ZIP backup of `services/login_rate_limiter.py`, `services/fleet_area_manager.py`, `app.py`, and both test files.
- **Suggested isolated tests:** Two emulated worker instances sharing an `IsolatedRedisClient` verifying cross-worker HTTP `429` throttling, cross-worker fleet approval visibility, safe degraded fallback, and immutable 40 baseline localities.
- **Live services / external evidence required:** **No** for isolated unit verification; **Live Redis** recommended for multi-worker concurrency checks.

#### 5. **P2-05 — Official India Post PIN Directory & HDMC 82-Ward Geospatial Evidence Reconciliation** *(Category 2: Data Accuracy and Official Evidence Verification | Priority: **High**)*
- **Why needed:** In Issue 1 & the external OSM audit, official records for `580026` Tarihal, `580027` Gokul S.O. vs legacy `580030` Gokul B.O., Dharwad mirror PINs (`580006`/`580008`/`580009`), and 7 locality geometry exceptions (`Rayapur` western Dharwad Taluka overlap `602277`, `Tarihal`, `Airport Road`, `Amargol`, `Bankapur Chowk`, `Akshay Colony`, `Gopankoppa`) remain `UNVERIFIED` / `UNRESOLVED`. Without official evidence, urban-vs-rural boundary classification cannot be claimed authoritative.
- **Files/modules involved:** `app.py` (`APPROVED_HUBBALLI_PIN_CODES`, `DHARWAD_PIN_CODES`, `PIN_CODE_EVIDENCE_REGISTER`), `services/hubballi_localities.py`, `services/route_optimizer.py`, `data/route_network/hubballi_road_network.json`, `data/route_network/PROVENANCE.md`, `tests/test_phase1_data_integrity_isolated.py`, `tests/test_route_optimizer_isolated.py`.
- **Dependencies:** **External authoritative sources only** — official `data.gov.in` All India Pincode Directory download, India Post Karnataka Circle directory / portal lookups, and official HDMC 82-ward GIS boundary / RTI dataset.
- **Risks:** Breaking route graph connectivity (`122.75 km` network) or shifting canonical locality catalogue counts if `Rayapur` is removed vs flagged without administrative sign-off.
- **Required backup:** ZIP backup of `app.py`, `services/hubballi_localities.py`, `services/route_optimizer.py`, `data/route_network/*`, `tests/test_phase1_data_integrity_isolated.py`, `tests/test_route_optimizer_isolated.py`.
- **Suggested isolated tests:** Update `test_phase1_data_integrity_isolated.py` (`test_11`, `test_12`, `test_13`) and `test_route_optimizer_isolated.py` verifying zero disconnected nodes, strict Dharwad exclusion, and updated evidence classifications.
- **Live services / external evidence required:** **Yes — External Official India Post + HDMC GIS/RTI Evidence Required.**

#### 6. **P2-06 — Live Browser DOM QA, Reverse-Proxy 16 MB Alignment & Physical Windows Hello Verification** *(Category 1: Pending Live Integration Verification | Priority: **Medium**)*
- **Why needed:** Isolated `test_client()` checks cannot verify client JavaScript execution (`setupDescriptionValidation`, `setupFileSizeValidation`, preview feedback), reverse-proxy body limits (matching `client_max_body_size 16m`), or OS `Consent.exe` / Windows Hello fingerprint/IR sensor gestures.
- **Files/modules involved:** `static/app.js`, `static/webauthn_client.js`, `templates/report_form.html`, `templates/drainage_reports.html`, `templates/error_413.html`, `templates/error_500.html`, `templates/login.html`, `scratch/test_browser_webauthn.py`.
- **Dependencies:** `P2-01` (live MySQL if running full authenticated browser session against DB); Windows workstation with Edge/Chrome and physical Windows Hello hardware.
- **Risks:** Browser/proxy truncation causing HTML `413` from NGINX before reaching Flask unless reverse-proxy custom error handling is documented/aligned; Windows Hello requires manual human interaction.
- **Required backup:** ZIP backup of `static/app.js`, `static/webauthn_client.js`, and affected templates if UI tweaks are needed.
- **Suggested isolated tests:** Keep `test_description_validation_isolated.py`, `test_upload_limit_413_isolated.py`, and `test_error_sanitization_isolated.py` green; pair with headless browser QA script verifying JS custom validity and error DOM states.
- **Live services / external evidence required:** **Yes — Real browser (Edge/Chrome), optional WSGI/NGINX proxy, and manual Windows Hello hardware gesture.**

#### 7. **P2-07 — Drainage Schema Migration & Persistent User-Submitted Area Registry** *(Category 5: Existing Feature Completion | Priority: **Medium**)*
- **Why needed:** Currently `app.py` packs `tracking_code` + `area_label` into `data_label[:60]`, prepends `[issue_type] [Observed: ...]` inside `description`, stores citizen-submitted uncatalogued Hubballi areas only in volatile Flask `session["user_registered_drainage_areas"]`, and discards submitted `pin_code` after validating it instead of storing structured audit columns (`docs/DRAINAGE_MODULE_SCHEMA_PROPOSAL.md`).
- **Files/modules involved:** `docs/DRAINAGE_MODULE_SCHEMA_PROPOSAL.md`, `database/migration_complete.sql` (or additive `database/migration_phase2_drainage.sql`), `app.py`, `tests/test_drainage_isolated.py`, `tests/test_phase1_data_integrity_isolated.py`, `tests/test_tracking_enumeration_isolated.py`, `tests/test_reporter_privacy_isolated.py`.
- **Dependencies:** `P2-01` (live staging MySQL baseline) + explicit DBA migration approval.
- **Risks:** Query breakage against legacy rows lacking `tracking_code` / `pin_code` unless backward-compatible fallback parsing (`COALESCE`/legacy `data_label`) is retained.
- **Required backup:** Full ZIP archive of `app.py`, `database/`, `tests/test_drainage_isolated.py`, `tests/test_phase1_data_integrity_isolated.py`, `tests/test_tracking_enumeration_isolated.py`, `tests/test_reporter_privacy_isolated.py`, plus MySQL dump before applying DDL.
- **Suggested isolated tests:** Extend `test_phase1_data_integrity_isolated.py` and `test_drainage_isolated.py` to test structured column inserts (`pin_code`, `tracking_code`, `issue_type`, `verification_status`), `drainage_user_areas` lookup, and legacy row compatibility.
- **Live services / external evidence required:** Isolated logic tests: **No**; Schema DDL execution: **Yes — Staging MySQL + DBA sign-off.**

#### 8. **P2-08 — Stage 3 Persistent Offline GPS & Device Auth Repositories** *(Category 5: Existing Feature Completion | Priority: **Medium**)*
- **Why needed:** As warned in `docs/OFFLINE_GPS_DATA_CONTRACT_AND_API.md` (`F-02`), Stage 2.2 currently uses `InMemoryGpsTelemetryRepository` and `InMemoryTestDeviceAuthProvider`, losing registered device SHA-256 hashes, latest vehicle coordinates, and duplicate-detection keys (`boot_epoch`, `sequence_no`, `client_record_id`) across every restart.
- **Files/modules involved:** `services/gps_telemetry.py`, `app.py`, `docs/OFFLINE_GPS_DATA_CONTRACT_AND_API.md`, `docs/MONITORING_PERSISTENCE_ARCHITECTURE_REDIS_MYSQL.md`, `tests/test_gps_telemetry_isolated.py`.
- **Dependencies:** `P2-01`, `P2-03`, and DBA approval of `gps_devices`, `gps_telemetry_fixes`, and `vehicle_telemetry_history` DDL with `UNIQUE` deduplication constraints.
- **Risks:** High-frequency GPS writes locking InnoDB tables if batch inserts are unindexed or lack partitioning/retention policy; dual-source state mixing if `UNIQUE` keys omit `(vehicle_id, source_type, device_id)`.
- **Required backup:** ZIP backup of `services/gps_telemetry.py`, `app.py`, `database/`, and `tests/test_gps_telemetry_isolated.py`.
- **Suggested isolated tests:** Add mocked transactional MySQL repository concurrency & integrity tests (matching `test_10` in WebAuthn) verifying `UNIQUE` constraint dedup handling and `revoke_device()` multi-token atomic invalidation.
- **Live services / external evidence required:** Isolated adapter/repo tests: **No**; DDL & batch load testing: **Yes — Live staging MySQL.**

#### 9. **P2-09 — Server-Side Role & Active-Status Re-Verification on Privileged Operations** *(Category 4: Security and Privacy Improvements | Priority: **Medium**)*
- **Why needed:** Flask cookies are signed client-side tokens valid up to `8` hours (`SESSION_MAX_AGE_SECONDS`); if an admin deactivates an account (`is_active = FALSE`) or demotes a `staff`/`admin` user in MySQL, existing cookies would otherwise stay valid until session expiry.
- **Files/modules involved:** `app.py` (`enforce_session_expiry_and_csrf`, `role_required`), `services/webauthn_auth.py`, `tests/test_webauthn_and_auth_security_isolated.py`, `tests/test_reporter_privacy_isolated.py`.
- **Dependencies:** `P2-02` (requires `users.is_active` column in `users` table and mocked fallback compatibility in isolated suites).
- **Risks:** Adding a DB lookup on every GET request can impact latency or break isolated tests that only mock specific queries unless cleanly cached/scoped to state-changing or privileged routes (or fallback-safe when Redis/DB is scoped).
- **Required backup:** ZIP backup of `app.py` and `tests/test_webauthn_and_auth_security_isolated.py`.
- **Suggested isolated tests:** Simulate DB role downgrade (`admin -> citizen`) and `is_active = False` mid-session, asserting immediate session invalidation (`401`/`302`) and reporter-name masking (`PII` downgrade).
- **Live services / external evidence required:** **No** (mockable in isolated suites).

#### 10. **P2-10 — Duplicate Complaint Query Optimization & Lazy ML Initialization** *(Category 3: Reliability and Performance Improvements | Priority: **Medium**)*
- **Why needed:** `submit_report()` loads `SELECT report_id, tracking_code, latitude, longitude, description FROM garbage_reports WHERE status <> 'Resolved'` unbounded on every complaint POST, and importing `app.py` eagerly loads TensorFlow (~15s cold import) via `services/image_classifier.py`.
- **Files/modules involved:** `app.py`, `services/image_classifier.py`, `ml/duplicate_detector.py`, `tests/test_phase1_ml.py`, `tests/test_image_classifier.py`.
- **Dependencies:** None (isolated tests preserve existing ML behavior; verify `test_image_classifier.py` stays green).
- **Risks:** Bounding duplicate query by time window or spatial bounding box could alter duplicate matching sensitivity; lazy TF init must remain thread-safe (`threading.Lock`) under concurrent requests.
- **Required backup:** ZIP backup of `app.py`, `services/image_classifier.py`, `ml/duplicate_detector.py`, `tests/test_phase1_ml.py`.
- **Suggested isolated tests:** Thread-safe lazy initialization test under concurrent calls, bounded active-report query test, and full `test_phase1_ml.py` (`8/8`) + `test_image_classifier.py` regression pass.
- **Live services / external evidence required:** **No** for logic; live TensorFlow environment needed for `test_image_classifier.py`.

#### 11. **P2-11 — Monitoring MySQL Write-Behind & Dashboard Real-Data Analytics Wiring** *(Category 5: Existing Feature Completion | Priority: **Low**)*
- **Why needed:** Completes `monitoring_alerts`, `monitoring_events`, and `area_daily_metrics` DDL from `docs/MONITORING_PERSISTENCE_ARCHITECTURE_REDIS_MYSQL.md` so incident history survives Redis TTLs, and connects KPI analytics while retaining explicit synthetic-demo labels for seeded tables (`shops`, `residential_streets`, `violation_records`).
- **Files/modules involved:** `docs/MONITORING_PERSISTENCE_ARCHITECTURE_REDIS_MYSQL.md`, `services/live_monitoring.py`, `app.py`, `templates/dashboard.html`, `tests/test_live_monitoring_isolated.py`, `tests/test_municipal_operations_isolated.py`.
- **Dependencies:** `P2-01`, `P2-03`, `P2-07`.
- **Risks:** Mixing synthetic seeded table rows with live operational counters if `data_label` separation is weakened.
- **Required backup:** ZIP backup of `services/live_monitoring.py`, `app.py`, `templates/dashboard.html`, `tests/test_live_monitoring_isolated.py`.
- **Suggested isolated tests:** Verify strict `"Synthetic demo data"` disclosure preservation alongside daily metric aggregation tests.
- **Live services / external evidence required:** Optional for isolated unit mocks; **Live MySQL & Redis** for write-behind integration.

#### 12. **P2-12 — Legacy Template Cleanup & Strict Production Config Guardrails** *(Category 4: Security and Privacy Improvements | Priority: **Low**)*
- **Why needed:** Removes unreferenced legacy `templates/reports.html` (whose markup lacks CSRF, mandatory PIN, description `minlength="5"`, and 16 MB upload hints, unlike rendered `templates/report_form.html`), adds startup config warning if `FLASK_STRICT_SECURITY=false` in non-testing mode, and removes `.bak` clutter cleanly after sign-off.
- **Files/modules involved:** `templates/reports.html`, `app.py`, `.env.example`, `tests/test_phase1_data_integrity_isolated.py`.
- **Dependencies:** `P2-02`.
- **Risks:** External bookmarks or academic docs referencing `reports.html` (must verify zero route references first — already confirmed unused by `/reports`).
- **Required backup:** ZIP archive including `templates/reports.html` and `app.py`.
- **Suggested isolated tests:** Assert `/report` and `/reports` render `report_form.html` cleanly and startup strict-security checks behave consistently.
- **Live services / external evidence required:** **No**.

#### 13. **P2-13 — Vendor-Specific Dedicated GPS Tracker Adapters (`BaseTrackerAdapter`)** *(Category 6: Supported New Features Only | Priority: **Low / Deferred**)*
- **Why needed:** Objective #5 explicitly targets vendor-neutral dual-source telemetry (`phone_gps` + `dedicated_tracker`). Once municipal hardware trackers (e.g., AIS-140 units) are procured, implementing concrete subclasses in `TrackerAdapterRegistry` will allow native hardware ingestion without modifying core validation.
- **Files/modules involved:** `services/gps_telemetry.py`, `docs/OFFLINE_GPS_DATA_CONTRACT_AND_API.md`, `tests/test_gps_telemetry_isolated.py`.
- **Dependencies:** `P2-08` + external vendor hardware protocol selection/specification.
- **Risks:** Scope creep or protocol lock-in if built before hardware procurement; unsupported protocols must continue failing explicitly (`400`/`501`).
- **Required backup:** ZIP backup of `services/gps_telemetry.py` and `tests/test_gps_telemetry_isolated.py`.
- **Suggested isolated tests:** Adapter normalization, Hubballi/Dharwad bounds enforcement, and unsupported-protocol rejection tests.
- **Live services / external evidence required:** **Yes — Vendor hardware specification & staging test feed.**

---

## 5. Task Dependency Graph

```text
[Checkpoint 1: DBA & Env Approval]
   ├──> P2-01 (Live MySQL Migration + Full Suite)
   │       ├──> P2-02 (SQL ascii_bin / is_active / Step-up Revoke / JSON 404-405)
   │       │       ├──> P2-09 (Session Role & is_active Re-Verification)
   │       │       └──> P2-12 (Legacy Template Cleanup & Strict Config)
   │       ├──> P2-07 (Drainage Schema Migration & Area Registry)
   │       └──> P2-08 (Stage 3 Persistent GPS & Device Tokens) ──> P2-13 (Hardware Trackers - Deferred)
   │
[Checkpoint 2: Infra Approval]
   └──> P2-03 (Live Redis Daemon + Integration Suite)
           └──> P2-04 (Shared Redis Rate Limiter & Fleet Area Sync)
                   └──> P2-11 (Monitoring MySQL Write-Behind & Metrics)

[Checkpoint 3: External Official Records]
   └──> P2-05 (India Post CSV/PDF + HDMC 82-Ward GIS Reconciliation) ──> Unblocks P2-07 geo verification

[Independent / After P2-01 & P2-02]
   ├──> P2-06 (Live Browser DOM, Proxy 413 & Manual Windows Hello QA)
   └──> P2-10 (Lazy ML Load & Bounded Duplicate Query Optimization)
```

---

## 6. Recommended Implementation Sequence

1. **Track A — Foundation & Live Infrastructure Gates (Weeks 1–2):**
   - `P2-01` (Live MySQL staging setup & migration baseline verification) — **MUST BE FIRST** (or co-scheduled alongside `P2-02` DDL updates BEFORE executing `migration_complete.sql` cleanly once).
   - `P2-02` (SQL `ascii_bin` collation, `users.is_active`, revoke step-up, JSON `404`/`405` parity).
   - `P2-03` (Live Redis server verification & `test_redis_live_integration.py` pass).
2. **Track B — External Data Reconciliation & Multi-Worker Reliability:**
   - `P2-05` (Official India Post + HDMC GIS/RTI evidence verification — in parallel as external data arrives).
   - `P2-04` (Redis-backed rate limiter & cross-worker fleet approval state).
   - `P2-06` (Live browser E2E, proxy 16 MB alignment, manual physical Windows Hello biometric test).
3. **Track C — Persistence Completion & Performance:**
   - `P2-07` (Drainage schema migration + `drainage_user_areas` persistence).
   - `P2-08` (Stage 3 persistent MySQL GPS repositories).
   - `P2-09` (Live session role/active-status re-verification).
   - `P2-10` (Bounded duplicate search & lazy ML initialization).
4. **Track D — Operational Polish & Hardware Readiness:**
   - `P2-11`, `P2-12`, and (upon procurement) `P2-13`.

---

## 7. Backup and Rollback Strategy

1. **Mandatory Pre-Edit ZIP Archive:** Before editing any task's files, capture all target source files, templates, JS, SQL files, and modified test files into `scratch/phase2_<task_id>_backup_<YYYYMMDD>.zip` and verify zero CRC/archive errors with `zipfile.ZipFile.testzip() is None`.
2. **Pre-Migration Database Snapshot (`P2-01`, `P2-02`, `P2-07`, `P2-08`):** Before running any `ALTER` or `CREATE TABLE` DDL on staging MySQL `hubli_smart_waste_ai`, create an offline `mysqldump` snapshot plus JSON backup via `database/backup_restore.py`. Never touch `practice_db`.
3. **Additive DDL & Paired Down-Migration Script:** Keep all Phase 2 SQL migrations additive (`CREATE TABLE IF NOT EXISTS`, guarded `ALTER TABLE ... ADD COLUMN`) so rollback can revert `app.py` cleanly from the task ZIP backup while preserving schema backward compatibility (mirroring `DRAINAGE_MODULE_SCHEMA_PROPOSAL.md` Section 4).
4. **Feature Flag Fallback:** Persist degraded-mode fallbacks (e.g., Redis offline -> `DEGRADED_IN_MEMORY`, disabled quick-login) behind explicit environment flags (`REDIS_URL`, `FLASK_STRICT_SECURITY`).

---

## 8. Testing Strategy

1. **Isolated Regression Gate (Mandatory After Every Task):** Run the full `unittest` suite across all 19 isolated suites (`224` baseline tests + new task-specific isolated tests) with `get_db()` patched to raise `AssertionError`. Zero live DB/Redis leakage permitted.
2. **Live Staging Integration Gate (`P2-01`, `P2-03`, `P2-07`, `P2-08`):** Run `test_full_suite.py`, `test_phase1_ml.py` (with real staging DB flag), `test_image_classifier.py`, `test_redis_live_integration.py` (using disposable `hubli:test_disposable:*` keys), and multi-threaded MySQL InnoDB lock tests for `consume_challenge()`.
3. **Live Browser & Manual Hardware Gate (`P2-06`):** Execute automated headless Edge/Chrome verification for JS validations (`setupDescriptionValidation`, `setupFileSizeValidation`), reverse-proxy `413` behavior, error pages, plus manual physical Windows Hello registration, authentication, revocation, and password fallback testing.

---

## 9. External Evidence & Infrastructure Requirements

| Requirement | Owner / Source | Unlocks Task(s) |
|---|---|---|
| **Staging MySQL 8.0 Instance** (`hubli_smart_waste_ai` schema; DBA credentials; `practice_db` isolated) | Local Env / DBA | `P2-01`, `P2-02` DDL, `P2-07`, `P2-08`, `P2-11` |
| **Redis 7.x Server / Service (`REDIS_URL`)** | Host Infra | `P2-03`, `P2-04` |
| **Official `data.gov.in` All India Pincode Directory CSV & India Post Karnataka Circle Records** | Department of Posts (Govt. of India) | `P2-05` (`580026`, `580027`/`580030`, rural B.O.s, Dharwad PINs) |
| **Certified HDMC 82-Ward Boundary Dataset / Shapefile (or RTI Response)** | Hubballi-Dharwad Municipal Corporation | `P2-05` (`Rayapur`, `Kusugal Road`, `Gopankoppa`, `40` canonical locations) |
| **Physical Windows 10/11 TPM + Windows Hello Biometric Hardware + Real Edge/Chrome** | Manual QA Tester | `P2-06` |
| **Selected Dedicated GPS Tracker Protocol Spec (e.g., AIS-140 / Concox / Teltonika)** | Fleet Procurement | `P2-13` |

---

## 10. Risks and Limitations

1. **Premature Migration Without `P2-02` Collation Fixes:** Executing `database/migration_complete.sql` verbatim before updating `credential_id`/`challenge_id` collation to `ascii_bin` and adding `users.is_active` requires a follow-up `ALTER TABLE` migration later. Scheduling `P2-02` DDL review together with `P2-01` mitigates this cleanly.
2. **Boundary Dispute Disruption (`Rayapur` & 6 Unresolved Locations):** Prematurely deleting `Rayapur` or unconfirmed stops without HDMC shapefile confirmation could break baseline 40-locality catalogue invariants tested by existing suites. Changes to the 40-locality catalogue must remain gated behind `P2-05` official evidence approval.
3. **Multi-Worker Drift Until `P2-03`/`P2-04` Complete:** Running multiple WSGI worker processes before backing `login_rate_limiter` and `live_monitoring` onto live Redis causes silent state divergence (`is_production_safe() == False`).
4. **No Claims of Live Compliance or HDMC Deployment:** Until official HDMC integration, physical IoT sensors, calibrated street CCTV data, and live DB/Redis tests pass, the system remains an academic/municipal prototype—not a legally authoritative enforcement or production municipal dispatch platform.

---

## 11. Approval Checkpoints Before Implementation

No Phase 2 code edits, migrations, or service integrations may start without explicit user/project-owner sign-off at each gate:

- **Checkpoint 1 — Live DB & Security DDL Review (Before `P2-01` / `P2-02`):**
  - Approve target staging MySQL database (`hubli_smart_waste_ai` only; zero `practice_db` access), approve updating `migration_complete.sql` with `ascii_bin` collations + `users.is_active` prior to execution, and approve running non-isolated suites (`test_full_suite.py`).
- **Checkpoint 2 — Redis & Worker Coordination Review (Before `P2-03` / `P2-04`):**
  - Approve starting/configuring a local or staging `redis-server` (`REDIS_URL`) and migrating rate limiting / fleet approval state cleanly with isolated fallback preserved.
- **Checkpoint 3 — Authoritative Geo & Boundary Evidence Review (Before `P2-05`):**
  - Supply or authorize retrieval of official India Post PIN CSV/PDF records and HDMC 82-ward GIS boundary files before updating PIN registers or modifying any of the 40 canonical localities.
- **Checkpoint 4 — Feature Schema Migrations & Hardware QA (Before `P2-06`, `P2-07`, `P2-08`):**
  - Authorize DBA execution of `DRAINAGE_MODULE_SCHEMA_PROPOSAL.md` (`drainage_reports` alterations + `drainage_user_areas`), GPS persistence tables, and schedule manual physical Windows Hello browser QA.
