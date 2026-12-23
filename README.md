# Hubballi Smart Waste AI

An academic MCA final-year Flask + MySQL prototype engineered strictly for the **Hubballi Urban Area** (40 canonical Hubballi localities; Dharwad strictly excluded) with AI-assisted waste classification, MCDA hotspot scoring, Dijkstra route planning, drainage reporting, 40-locality vehicle scheduling, RBAC department portals, and WebAuthn authentication.

## AI Waste Classification & Accuracy Disclosure
- **Implemented Model:** `services/image_classifier.py` loads `ml/mobilenetv2_waste_classifier.keras` (MobileNetV2 transfer learning, ImageNet base weights, Epoch 15 checkpoint) to classify close-up waste photographs across **4 categories**: `Dry`, `Sanitary`, `Special-care`, and `Wet`.
- **Benchmark Validation Result:** **98.48% benchmark validation accuracy** (`1,422 / 1,444` correct; macro F1: `97.06%`, validation loss: `0.04587`) evaluated on curated validation splits from `7,230` benchmark images (`5,786` train / `1,444` validation).
- **Important Evaluation Limitations:**
  - **No Independent Test Set:** `ml/evaluation/independent_test_status.json` records `BLOCKED_NO_INDEPENDENT_TEST_SET` (`ml/dataset/test/` has not been evaluated). `98.48%` is validation performance only — **not** an independent held-out test accuracy and **not** a claim of real-world Hubballi municipal accuracy.
  - **Dataset Split Leakage Audit (`ml/evaluation/split_leakage_audit.json`):** `0` exact SHA-256 train/val overlaps, and `28` perceptual dHash near-duplicate pairs (`6` genuine Roboflow-augmented `Sanitary/` pairs — `15.8%` of `38` Sanitary validation images — `3` same-session capture burst pairs, and `19` plain-background `TrashNet` false positives).
  - **Dataset Attribution & Licenses (`ml/dataset/dataset_manifest.json`):** Sourced from `TrashNet` (Gary Thung & Mindy Yang, Stanford University — GitHub educational reuse; formal SPDX license requires verification), `RealWaste` (Sam Single et al., MDPI 2023 — manifest notes UCI `CC BY 4.0` vs GitHub `CC BY-NC-SA 4.0` divergence), `Sanitary-Pad-Waste-Segregation-System` (`pm0221`, Roboflow — formal SPDX license requires verification), and `Biomedical_Waste_Dataset` (`akmalahmed525`, Roboflow — formal SPDX license requires verification).
- **NLP Text Models:** Category and priority classifiers in `ml/predictor.py` were trained on `192` synthetic records (not municipal complaint logs).

## Feature Status Classification

### Implemented Features
- **Authentication, Session Security & WebAuthn:** Guest-enabled public dashboard `/` (`templates/_login_section.html`), standalone `/login`, single-use SVG CAPTCHA (`services/auth_captcha.py`), login rate limiting (`services/login_rate_limiter.py`), CSRF validation, FIDO2/WebAuthn passkeys (`services/webauthn_auth.py`), and a production safeguard blocking default `Password@123` seeded accounts when `APP_ENV=production` or `FLASK_STRICT_SECURITY=true`.
- **RBAC & Department Dashboards:** 10 canonical roles (`services/rbac_permissions.py`) covering `/admin/super`, `/admin/waste`, `/admin/field`, `/admin/fleet`, `/admin/complaints`, `/admin/portal`, `/staff/tasks`, and user/staff governance.
- **Garbage & Drainage Reporting:** Hubballi-only validation across 40 canonical localities (Dharwad excluded; unknown Hubballi entries tagged `User-Submitted / Pending Verification`), `HBL-...` / `DRN-...` tracking IDs, reporter PII masking, duplicate checks, 5 MB upload limits (HTTP 413), and validated complaint feedback.
- **AI Waste Classification & Route Engine:** MobileNetV2 `/api/classify-image` + `/ai` tool, NLP `/api/predict-waste`, MCDA 7-day time-decay hotspot scoring (`services/hotspot_scoring.py`), and Dijkstra route solver across 4 approved depots (`CBT Central`, `Navanagar`, `Gabbur`, `Tarihal`).

### Prototype / Simulated Features
- **Demo Database Records, IoT Bins & Telemetry:** Seeded database complaints, smart bin fill percentages, RFID verification logs, weighbridge totals, and fleet GPS replay coordinates are **synthetic demonstration data**, not live Hubballi-Dharwad Municipal Corporation (HDMC) hardware telemetry.
- **Fuel & Route Savings Estimates:** Projected `~28%` fuel-consumption reduction and CO2/fuel formulas (`0.35 L/km`, `2.68 kg/L`) are assumption-based simulation estimates, not measured municipal savings.
- **40-Locality Vehicle Scheduling:** Baseline in-memory scheduling (`services/vehicle_scheduler.py`) supports admin CRUD, driver completion/missed-collection logging, and citizen views using simulated timetables; MySQL schema persistence remains a proposed DDL (`database/migration_vehicle_scheduling_proposal.sql`).

### Proposed / Design-Only Features
- **Automated CCTV Waste Detection Pipeline (`services/cctv_pipeline.py`):** Scaffolded design-only module; disabled (`ENABLE_CCTV_PIPELINE=false`) with zero active RTSP streams or municipal camera integration.
- **External SMS / Live Field Hardware Dispatch:** SMS gateway delivery, physical weighbridge sensors, live GPS transponders, and official HDMC API feeds are out of scope for this prototype.

## Local Setup
1. **Requirements:** Python `3.10+`, MySQL `8.x` (local or cloud).
2. **Install Dependencies:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. **Configure Environment:** Copy `.env.example` to `.env` and fill your local MySQL credentials and `SECRET_KEY`. Never commit `.env` or `.env.staging`.
4. **Initialize Database:** Execute `database/schema.sql` followed by `database/migration_complete.sql` in MySQL (never target `practice_db`). Change all seeded `Password@123` credentials before any shared or public deployment.
5. **Run Locally:**
   ```powershell
   python app.py
   ```
   Open `http://localhost:5000/`.

## Testing & Deployment Notes
- Isolated tests (zero MySQL/Redis): `python -B -m unittest discover -s tests -p "test_*_isolated.py"`
- Deployment blueprint for Render (`render.yaml`) uses `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120` with `DB_PORT` and optional `DB_SSL_CA`/`DB_SSL_DISABLED` support in `database/db_config.py`.
