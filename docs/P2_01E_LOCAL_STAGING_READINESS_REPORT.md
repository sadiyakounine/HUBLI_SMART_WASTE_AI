# Hubballi Smart Waste AI — P2-01E Local Staging Readiness & Isolation Preflight Report

**Preflight ID:** `P2-01E`  
**Date:** 2026-12-05 (`23:26 IST`)  
**Mode:** Strictly Local & Read-Only Preflight (Zero MySQL connections, zero SQL execution, zero Redis connections, zero `practice_db` access, zero code/config edits, zero backups or dumps created)  
**Target Report Path:** [`docs/P2_01E_LOCAL_STAGING_READINESS_REPORT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01E_LOCAL_STAGING_READINESS_REPORT.md)

> [!NOTE]
> **EXECUTIVE PREFLIGHT VERDICT: CONDITIONAL GO (For Read-Only Staging Inspection Only) / NO-GO (For Unattended Migration Without Prerequisites).**  
> All credentials, secrets, usernames, tokens, and full connection strings were intentionally redacted during inspection and omitted from this report.

---

## 1. Database & Runtime Configuration Readiness

### 1.1 Configuration Loading Modules Inspected
| Module | Loading Mechanism | Key Behaviors Observed |
|---|---|---|
| [`app.py#L74`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L74), [`#L305-L362`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L305-L362) | `load_dotenv()`, `get_db_config()`, `get_db()` | Strictly reads `DB_HOST` (default `127.0.0.1`), `DB_USER`, `DB_PASSWORD`, and `DB_NAME` (default `hubli_smart_waste_ai`). Rejects empty/placeholder passwords (`INVALID_DB_PASSWORD_PLACEHOLDERS`) by raising `DatabaseConfigurationError`. Never supplies hardcoded credentials. |
| [`app.py#L80-L134`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L80-L134) | Startup security & session config | Validates `SECRET_KEY` (falls back to ephemeral runtime secret unless `FLASK_STRICT_SECURITY=true`). `ENABLE_DEMO_QUICK_LOGIN` and `ALLOW_ADMIN_DEMO_QUICK_LOGIN` default safely to `false`; `WTF_CSRF_ENABLED=True`. |
| [`database/backup_restore.py#L11-L29, L53`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L11-L29) | `load_dotenv()`, standalone `get_db()` | **Configuration Gap (`A-08`):** Bypasses `app.get_db_config()`, retaining fallback defaults `DB_USER="root"` and `DB_PASSWORD=""`, and hardcodes `"database": "hubli_smart_waste_ai"` in exported JSON metadata (`line 53`) instead of reading configured `DB_NAME`. |
| [`services/monitoring_redis_store.py#L662, L1042-L1051`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/monitoring_redis_store.py#L1042-L1051) | Optional Redis tier (`ENABLE_REDIS_MONITORING`, `REDIS_URL`) | Disabled by default (`InMemoryMonitoringStore`); only connects when `ENABLE_REDIS_MONITORING=true` or explicitly enabled in `app.py#L250-L255`. |
| [`.env.example`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.env.example) | Template reference (`19` lines) | Documents DB, secret, session, strict-security, and WebAuthn variables. No separate `config.py`, `.env.staging`, `.env.development`, or `.env.production` file exists. |

### 1.2 Environment Configuration Status (Sanitized — Zero Secrets Displayed)
- **Active `.env` File:** Present at [`HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.env`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.env) with `5` keys configured:
  - `DB_HOST`: `127.0.0.1`
  - `DB_NAME`: `hubli_smart_waste_ai`
  - `DB_USER`: `[SET — redacted]`
  - `DB_PASSWORD`: `[SET — non-empty, non-placeholder, redacted]`
  - `SECRET_KEY`: `[SET — non-empty, non-placeholder, redacted]`
- **Process OS Environment Variables (`DB_*`, `FLASK_*`, `REDIS_*`, `APP_*`, `WEBAUTHN_*`, `SECRET*`):** None currently injected in shell process (`[]`); runtime loads exclusively from `.env` + code defaults.
- **Security Flags Omitted from `.env` (Defaulting in Code):** `FLASK_ENV`, `APP_ENV`, `FLASK_STRICT_SECURITY` (default `false`), `HTTPS_ENABLED` (default `false`), `ENABLE_DEMO_QUICK_LOGIN` (default `false`), `ALLOW_ADMIN_DEMO_QUICK_LOGIN` (default `false`), `ENABLE_REDIS_MONITORING` (default disabled).

---

## 2. Staging Database Identification & Environment Distinguishability

| Check Question | Status | Findings |
|---|---|---|
| **Is a separate staging DB configuration present?** | **NO** | There is no `.env.staging`, `STAGING_DB_*`, `APP_ENV`, or `FLASK_ENV` discriminator in `.env`, `.env.example`, or OS env. Only one `.env` exists (`DB_HOST=127.0.0.1`, `DB_NAME=hubli_smart_waste_ai`). |
| **What is the configured database name?** | **`hubli_smart_waste_ai`** | Matches `.env` (`DB_NAME=hubli_smart_waste_ai`), `app.py#L325` default, `backup_restore.py#L28` default, `schema.sql#L1-L2`, and `migration_complete.sql#L6`. |
| **Are staging and development configs distinguishable?** | **NO** | **Not distinguishable.** Local development, academic evaluation, and any candidate staging work all resolve identically to `127.0.0.1` / `hubli_smart_waste_ai` via the same `.env`, with `FLASK_STRICT_SECURITY` and `HTTPS_ENABLED` unset (`false`). |

---

## 3. Isolation Safeguards & Risk Assessment

1. **Intended Database Confirmation (`CONFIRMED`):**
   - Active configuration specifies `DB_NAME=hubli_smart_waste_ai` on local `127.0.0.1`.
2. **Accidental `practice_db` Connection Risk (`LOW FROM CODE / MEDIUM WITHOUT RUNTIME GUARD`):**
   - **Codebase state:** Zero Python modules or SQL scripts reference `practice_db` for execution (`services/webauthn_auth.py#L413` and `tests/test_*_isolated.py` only mention it in documentation/isolation assertions).
   - **Gap identified:** Neither `app.get_db_config()` nor `database/backup_restore.get_db()` implements an explicit runtime denylist blocking `DB_NAME == 'practice_db'`. If `DB_NAME` were ever overridden in OS env or `.env`, no code-level guardrail rejects it.
3. **Production / Staging / Development Confusion Risk (**HIGH OPERATIONAL RISK**):**
   - Because `.env` lacks environment separation (`APP_ENV` / separate `.env.*` files) and hardcodes a single shared `DB_NAME=hubli_smart_waste_ai`, an operator cannot distinguish statically whether local `127.0.0.1/hubli_smart_waste_ai` holds live evaluation/demo data or a disposable staging copy.
   - [`tests/test_full_suite.py#L30`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_full_suite.py#L30) also hardcodes `SHOW TABLES FROM hubli_smart_waste_ai` rather than reading `app.get_db_config()["database"]`, preventing simple override to an alternate schema name like `hubli_smart_waste_ai_staging` without adjusting the test query.
   - **Repository hygiene observation:** No `.gitignore` file was observed inside `HUBLI_SMART_WASTE_AI_ANTIGRAVITY/`, requiring care never to stage `.env` or future SQL dumps if version control is used.
4. **Backup Output Path Separation (`PARTIAL — NAMING NEEDS STAGING ISOLATION`):**
   - Phase 1 code archives exist separately in top-level [`scratch/`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/scratch) (`issue1_backup_20261205.zip` through `issue7_backup_20261205.zip`).
   - Application JSON backups write to [`database/backups/`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backups) (currently holding 1 existing snapshot: `backup_hdmc_20261120_192735.json`, `12,961` bytes).
   - **Separation gap:** `database/backup_restore.py#L90` writes generic `backup_hdmc_{timestamp}.json` without an environment tag (`staging_` vs `dev_`), and no dedicated subdirectory for staging `.sql` logical dumps exists yet.

---

## 4. Local Backup Readiness (`mysqldump` & Directories)

### 4.1 `mysqldump` Discovery
- **System `PATH` Status:** **NOT on `PATH`** (`Get-Command mysqldump` and `Get-Command mysql` both returned no match).
- **Discovered Windows Installations (Verified Read-Only on Disk):**
  - `C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe` (`7,097,984` bytes; `mysql.exe` also present at `C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe`)
  - `C:\Program Files\MySQL\MySQL Workbench 8.0 CE\mysqldump.exe` (`7,097,984` bytes)
- **Operational Impact:** Any shell command or script invoking bare `mysqldump` will fail (`CommandNotFoundException`) unless invoked with explicit full path `"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe"` (and using `--defaults-extra-file` or interactive prompt rather than exposing passwords on the CLI).

### 4.2 Existing Backup Directories (No Files Created/Modified)
- [`c:\Users\hp\Downloads\HUBLI_SMART_WASTE_AI_ANTIGRAVITY\scratch`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/scratch) — exists; contains Phase 1 ZIP archives (`issue1..7_backup_20261205.zip`).
- [`HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backups`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backups) — exists; contains `backup_hdmc_20261120_192735.json`.
- **Missing dedicated target:** No staging-specific `.sql` dump folder (e.g., `scratch/staging_dumps/`) currently exists; should be pre-designated before Task 1 executes so future staging dumps never mix with Phase 1 ZIPs or existing JSON snapshots.

---

## 5. Missing Prerequisites Before Staging Execution

1. **Operator Confirmation of Target DB Identity:** Explicitly confirm that local MySQL `127.0.0.1` -> `hubli_smart_waste_ai` is approved for staging inspection/dump and is not an unbacked-up live demo instance.
2. **Explicit `mysqldump` / `mysql` Executable Path:** Use `"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe"` (or `mysql.exe`) directly because MySQL `bin` is not in `PATH`.
3. **Environment Discrimination & Safe Backup Path:** Designate `scratch/staging_dumps/` for future `mysqldump` `.sql` files and `scratch/p201_backup_<YYYYMMDD>.zip` for pre-edit code archives, and optionally add `APP_ENV=staging` (and `.gitignore` protection for `.env` / `.sql` dumps).
4. **Pending Approval Gates (`P2-01D`):** Obtain **Gate 0 (Project Owner + DBA)** sign-off before running read-only `Task 1` staging inspection and dump creation; **Tasks 2–3** (`migration_complete.sql` + `backup_restore.py` / `webauthn_auth.py` / `app.py` fixes) remain blocked until Task 1 passes.

---

## 6. GO / NO-GO Recommendation

| Activity | Recommendation | Rationale & Required Conditions |
|---|---|---|
| **Future Read-Only Staging Inspection (`P2-01D` Task 1 — `SHOW TABLES`, `SELECT DISTINCT status`, `mysqldump`)** | **CONDITIONAL GO** | `.env` safely targets `DB_NAME=hubli_smart_waste_ai` on `127.0.0.1` with non-placeholder credentials, `mysqldump.exe` (MySQL 8.0) exists locally, and zero code paths reference `practice_db`. **Proceed ONLY after:** (1) Gate 0 DBA/Owner approval, (2) confirming local `127.0.0.1/hubli_smart_waste_ai` ownership, (3) invoking `"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe"` without exposing secrets, and (4) storing dumps in a separated staging path (e.g., `scratch/staging_dumps/`). |
| **Schema DDL / Python Code Execution (`P2-01D` Tasks 2–3)** | **NO-GO (HELD)** | Blocked pending Task 1 read-only live schema probe results, verified `mysqldump` + ZIP backups, and explicit Gate 1 / Gate 2 approvals. |
