# Hubballi Smart Waste AI — HOD & External Examiner Demonstration & Viva Checklist

**Document ID:** `P2-04-VIVA-CHECKLIST`  
**Target Scope:** Hubballi Municipal Corporation (`40` Canonical Hubballi Localities, `4` Depots, `11` Dharwad Exclusions)  
**Honesty & Evidence Policy:** Every capability below is strictly categorized into `IMPLEMENTED`, `TESTED`, `SIMULATED`, `PROPOSED`, or `PENDING EXTERNAL DEPENDENCY`. No unverified claims, no live RTSP/IoT hardware claims, and no fabricated ML test metrics.

---

## 1. Pre-Demonstration Environment Verification (Read-Only Checks)

| Check | Expected Observation | Classification |
| :--- | :--- | :--- |
| Active Database Target | `APP_ENV=development` -> `hubli_smart_waste_ai` (`12` core tables; `practice_db` blocked) | `IMPLEMENTED` / `TESTED` |
| Staging Database Isolation | `hubli_smart_waste_ai_staging` created in Gate 3 & verified in Gate 4; Gate 5 schema initialization remains `NOT APPROVED` | `HOLD / NOT APPROVED` |
| CCTV Feature Flag | `ENABLE_CCTV_PIPELINE=false` (`active_rtsp_streams = 0`, `PROPOSED_NOT_CONNECTED`) | `PROPOSED` |
| Physical IoT Hardware Status | `GET /api/iot/v1/status` returns `hardware_connection_state = "DISCONNECTED"` (`0` physical nodes connected) | `IMPLEMENTED` / `DISCONNECTED` |
| Official Ward GIS Status | `python scripts/verify_hdmc_wards.py` returns `PENDING_EXTERNAL_GIS_DATA` (`40/40` provisional) | `PENDING EXTERNAL DEPENDENCY` |
| Independent ML Test Set | `python ml/evaluate_independent_test.py` returns `BLOCKED_NO_INDEPENDENT_TEST_SET` (missing `ml/dataset/test/`) | `PENDING EXTERNAL DEPENDENCY` |

---

## 2. Step-by-Step Live Demonstration Script (`http://127.0.0.1:5000`)

1. **Citizen Complaint & AI Classification (`/report`):**
   - Upload a waste image to demonstrate real-time **MobileNetV2** classification across `4` classes (`Dry`, `Wet`, `Sanitary`, `Special-care`).
   - Show invalid/Dharwad locality rejection (zero fallback to Chennamma Circle) and meaningful complaint description validation.
   - **Clarify to Examiner:** Current published ML metrics (`98.48%` accuracy, `97.06%` macro F1 across `1,444` images) are **validation** metrics (`val/`), NOT independent held-out test metrics (`test/`).

2. **Geographic Decision Map & Ward Provenance (`/map` & `/api/map-data`):**
   - Inspect locality markers and ward labels (`ward_status: "Unverified / Provisional"`).
   - Inspect municipal vehicle markers showing explicit provenance badges (`Simulated Fleet Telemetry (Demonstration Data)` vs `Verified Device Telemetry`).
   - Filter out Dharwad localities and show Hubballi-only bounds enforcement.

3. **Route Optimization Engine (`/routes`):**
   - Run **Sector Sweep + Dijkstra Shortest Path** over `48` road nodes and `186` directed edges (`139` OSM edge metadata records) anchored at `4` Hubballi depots (`CBT Area`, `Navanagar`, `Gabbur`, `Tarihal`).
   - Verify off-graph coordinates use the flagged `simulated_circuity_1.32x` label cleanly rather than masquerading as OSM road paths.

4. **Smart IoT Bins & ESP32 Telemetry Separation (`/smart-bins` & `/api/iot/v1/*`):**
   - Point out the explicit UI banner distinguishing **SIMULATED IoT TELEMETRY (Demonstration Data)** from `Physical ESP32 Hardware Status: DISCONNECTED (0 Online Physical Nodes)`.
   - Explain the implemented software endpoints (`POST /api/iot/v1/telemetry/batch`, `GET /api/iot/v1/devices/<device_id>/latest`, `GET /api/iot/v1/status`) supporting ultrasonic fill, HX711 weight, MQ-135 gas, and drainage water-level profiles.

5. **24/7 Surveillance, Redis Fallback & Proposed CCTV Governance (`/live-monitoring`, `/api/cctv/v1/status`):**
   - Show the **PROPOSED_NOT_CONNECTED (`ENABLE_CCTV_PIPELINE=false`)** badge.
   - Demonstrate role-gated access (`staff`/`admin` only) to `/api/cctv/v1/status` and `/api/cctv/v1/events`.
   - Explain mandatory PIL Gaussian privacy blur (`redact_frame_privacy`) prior to storage and human-in-the-loop `Held_For_Review` moderation.

6. **Security & Governance Walkthrough (`/login`, `/admin/backup`):**
   - Mention WebAuthn FIDO2 MFA (`py_webauthn`), CAPTCHA, login rate limiting, CSRF protection, upload size enforcement (`413`), and SHA-256 backup/sidecar integrity checks (`database/backup_restore.py`).

---

## 3. High-Frequency Examiner Viva Questions & Fact-Based Answers

- **Q1: Are live IoT sensors, GPS trackers, or RTSP CCTV cameras running right now?**  
  **Answer:** No. Physical hardware connections are currently `DISCONNECTED` (IoT/GPS) and `PROPOSED_NOT_CONNECTED` (`ENABLE_CCTV_PIPELINE=false` for CCTV). All displayed dashboard bins and vehicles are transparently tagged as simulated demonstration data, while production-ready software ingestion APIs, SHA-256 token auth, validation, quarantine, and persistence layers are implemented and unit-tested.

- **Q2: Why are all 40 Hubballi ward numbers labeled `Unverified / Provisional`?**  
  **Answer:** Official HDMC ward boundary GIS polygons/Gazette street maps are an external municipal dependency (`PENDING_EXTERNAL_GIS_DATA`). Rather than guessing boundaries, the app exposes `"Unverified / Provisional"` honestly and provides `scripts/verify_hdmc_wards.py` to validate against an official GeoJSON when supplied.

- **Q3: What did your ML dataset split integrity audit find?**  
  **Answer:** Running `ml/audit_split_leakage.py` read-only across `5,786` `train/` and `1,444` `val/` images found `0` exact SHA-256 file duplicates across splits, and flagged `28` perceptual near-duplicate pairs (64-bit `dHash` Hamming distance `<= 4`). Because no independent `ml/dataset/test/` directory exists yet, `ml/evaluate_independent_test.py` fails closed (`BLOCKED_NO_INDEPENDENT_TEST_SET`) instead of reporting inflated or fabricated test scores.

- **Q4: How do you prevent Dharwad addresses or bad inputs from corrupting Hubballi routes?**  
  **Answer:** `resolve_coordinates()` explicitly rejects all `11` excluded Dharwad localities and unmapped strings by returning `None` (zero fallback to Chennamma Circle), and `validate_road_network_integrity()` programmatically verifies all `40` Hubballi localities, `4` depots, and `0` fallback leaks.

- **Q5: Why did `PROVENANCE.md` mention `0.0 m` snap distances alongside `7` anomalies?**  
  **Answer:** Canonical Hubballi localities share exact coordinates with their primary graph vertices (`0.0 m` self-snap), while `7` alias/non-canonical street lookups reflect legitimate physical offsets against OpenStreetMap intersections rather than silent centroid drift.
