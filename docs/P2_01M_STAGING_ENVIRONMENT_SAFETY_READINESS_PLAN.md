# Hubballi Smart Waste AI — P2-01M Staging Environment Safety & Readiness Plan (Revised Post-P2-01N Review)

**Plan ID:** `P2-01M` (Revision 2 — Corrected per [`docs/P2_01N_INDEPENDENT_STAGING_READINESS_SAFETY_REVIEW.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01N_INDEPENDENT_STAGING_READINESS_SAFETY_REVIEW.md))  
**Date:** 2026-12-06 (`16:23 IST`)  
**Reference Reports Consolidated:**
- [`docs/P2_01H_GATE_1_IMPLEMENTATION_REPORT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01H_GATE_1_IMPLEMENTATION_REPORT.md)
- [`docs/P2_01I_INDEPENDENT_GATE_1_VERIFICATION.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01I_INDEPENDENT_GATE_1_VERIFICATION.md)
- [`docs/P2_01J_PRODUCTION_STAGING_ISOLATION_REVIEW.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01J_PRODUCTION_STAGING_ISOLATION_REVIEW.md)
- [`docs/P2_01K_PRODUCTION_STAGING_ISOLATION_IMPLEMENTATION_REPORT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01K_PRODUCTION_STAGING_ISOLATION_IMPLEMENTATION_REPORT.md)
- [`docs/P2_01L_INDEPENDENT_PRODUCTION_STAGING_VERIFICATION.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01L_INDEPENDENT_PRODUCTION_STAGING_VERIFICATION.md)
- [`docs/P2_01N_INDEPENDENT_STAGING_READINESS_SAFETY_REVIEW.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01N_INDEPENDENT_STAGING_READINESS_SAFETY_REVIEW.md)

**Mode:** Strictly Planning-Only & Read-Only (Zero code/test/config edits; zero MySQL/Redis/`practice_db` access; zero SQL/migrations run; zero staging DB or `.env.staging` created; zero backups or restores executed)  
**Target Report Path:** [`docs/P2_01M_STAGING_ENVIRONMENT_SAFETY_READINESS_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01M_STAGING_ENVIRONMENT_SAFETY_READINESS_PLAN.md)

> [!IMPORTANT]
> **HOLD NOTICE — GATE 1 `APPROVED`, GATE 2 `APPROVED / VERIFIED`; GATES 3–7 REMAIN `NOT APPROVED`:**  
> Gate 1 code-level sign-off was **`APPROVED`** ([`P2-01U`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01U_GATE_1_FORMAL_SIGN_OFF.md)) and Gate 2 configuration (`.env.staging` with fail-closed placeholders and user-only NTFS ACL) is **`APPROVED / VERIFIED`** ([`P2-01W`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01W_GATE_2_CONFIGURATION_IMPLEMENTATION_REPORT.md), [`P2-01X`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01X_INDEPENDENT_GATE_2_VERIFICATION.md)). **Gates 3 through 7 in Section 8 remain explicitly `NOT APPROVED`**. Provisioning of `hubli_smart_waste_ai_staging` and `'hubli_staging_app'@'127.0.0.1'`, database connections, SQL execution, and live testing remain blocked pending explicit approval.

---

## Executive Summary

Code-level environment isolation (`P2-01H` + `P2-01K`) has been implemented and independently verified (`P2-01I` + `P2-01L`) with **219/219** isolated tests passing (`0` failed, `0` skipped) across `18` suites. Both [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py) and [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py) now share a standalone pre-import loader and fail-closed configuration helper ([`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py)) that enforces `development` / `staging` / `production` isolation and blocks `practice_db` and MySQL system schemas. This revised plan incorporates all `P2-01N` safety review corrections to govern the gated transition into a synthetic-data-only local staging instance (`hubli_smart_waste_ai_staging`).

---

## Current Verified State & Readiness Assessments (`PASS` / `FAIL` / `NEEDS REVIEW`)

| Assessment Area | Verdict | Verified Current Baseline Evidence |
|---|---|---|
| **Code-Level DB Isolation & Import Order** | **PASS** | [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py) runs before `database/backup_restore` import (`app.py#L30-L39`), enforces `FORBIDDEN_DB_NAMES`, and isolates dev/staging/prod targets (`P2-01I`, `P2-01L`). |
| **Gitignore & Secret Protection** | **PASS** | [`.gitignore`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.gitignore) protects `.env`, `.env.*`, `*.cnf`, `database/backups/`, `scratch/staging_dumps/`, while explicitly preserving `database/schema.sql`, `database/migration_complete.sql`, and `.env.example`. |
| **Backup Code Path Isolation** | **PASS** | [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py) uses shared `get_db_config()`, dynamic metadata, and collision-free `"x"` exclusive writes under `database/backups/<app_env>/`. |
| **Offline Isolated Regression Baseline** | **PASS** | `219/219` tests across `18` `*_isolated.py` suites verified passing (`0` live DB/Redis connections). |
| **Auth, CSRF, Upload & Core Protection** | **PASS** | `app.py`, `services/webauthn_auth.py`, `.env`, `.env.example`, `schema.sql`, `migration_complete.sql`, and `backup_hdmc_20261120_192735.json` verified untouched via SHA-256 comparison (`P2-01L`). |
| **Staging Config (`.env.staging`) Provisioning** | **PASS** *(Gate 2 Complete; Placeholders Intentionally Fail-Closed)* | [`P2-01W`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01W_GATE_2_CONFIGURATION_IMPLEMENTATION_REPORT.md) and [`P2-01X`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01X_INDEPENDENT_GATE_2_VERIFICATION.md) (`12/12 PASS`) verified `.env.staging` (`17` keys), `64`-hex CSPRNG `SECRET_KEY`, `DESKTOP-55BALGA\hp:(R,W)` NTFS ACL, `ENABLE_REDIS_MONITORING=false`, and fail-closed `DB_USER=pending_gate3_staging_user` / `DB_PASSWORD=replace_me` until **Gate 3**. |
| **Staging DB & Deterministic SQL Init** | **NEEDS REVIEW** *(Gate 3 & Gate 5 `NOT APPROVED`)* | `hubli_smart_waste_ai_staging` and `'hubli_staging_app'@'127.0.0.1'` do not exist yet; requires explicit **Gate 3** DBA provisioning + dual `SHOW GRANTS` verification (strictly `SELECT, INSERT, UPDATE, DELETE` on `hubli_smart_waste_ai_staging.*`) and **Gate 5** `SIGNAL SQLSTATE '45000'` SQL stream (`--force` prohibited). |
| **Live Staging Test Suite Guard (`test_full_suite.py`)** | **NEEDS REVIEW** | [`tests/test_full_suite.py#L30`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_full_suite.py#L30) still hardcodes `SHOW TABLES FROM hubli_smart_waste_ai`; gated behind **Gate 6** (`SELECT DATABASE()` target guard required before any live write). |

---

## Proposed Staging Architecture Overview

- **Existing Development / Evaluation Path (Untouched):** `ENV_FILE` unset -> loads `<project_root>/.env` (`APP_ENV=development` -> `DB_NAME=hubli_smart_waste_ai`), outputs JSON backups to `database/backups/development/` (`backup_hdmc_20261120_192735.json` preserved).
- **Future Isolated Staging Path (All Gates Currently `NOT APPROVED`):** Fresh clean shell sets `ENV_FILE=.env.staging` -> loads `<project_root>/.env.staging` (`APP_ENV=staging` -> `DB_NAME=hubli_smart_waste_ai_staging`, `ENABLE_REDIS_MONITORING=false`), outputs logical dumps to `scratch/staging_dumps/`, outputs JSON backups to `database/backups/staging/`, and verifies `P2-01D` fixes without touching `hubli_smart_waste_ai`, production schemas, or `practice_db`.

---

## Section 1 — Environment Isolation

1. **Development, Staging, and Production Separation:**
   - Strictly three distinct modes governed by [`database/db_config.py#L16`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py#L16) (`ALLOWED_APP_ENVS = {"development", "staging", "production"}`).
   - Separate configuration files: `<project_root>/.env` (development), `<project_root>/.env.staging` loaded via `ENV_FILE=.env.staging` (staging), and dedicated external config (production).
2. **`APP_ENV` Requirements:**
   - Unset/blank defaults to `"development"` (backward compatibility for dev and `os.environ(..., clear=True)` tests).
   - Staging runs **MUST** explicitly set `APP_ENV=staging`. Unrecognized `APP_ENV` values fail closed (`DatabaseConfigurationError`).
3. **`DB_NAME` Validation Rules:**
   - Must match `^[A-Za-z0-9_]+$`.
   - Must NOT match `FORBIDDEN_DB_NAMES` (`practice_db`, `mysql`, `information_schema`, `performance_schema`, `sys`, case-insensitive).
   - Under `APP_ENV=staging` or `APP_ENV=production`, `DB_NAME` has **zero default fallback**.
4. **Staging Naming Restrictions:**
   - When `APP_ENV=staging`, `DB_NAME` **must** end with `"_staging"` and **must not** equal `"hubli_smart_waste_ai"`.
   - When `APP_ENV=development` or `APP_ENV=production`, any schema matching `*_staging`, `staging_*`, or `*_staging_*` is **rejected fail-closed**.
5. **Independent Credentials & Configuration:** Staging uses dedicated database credentials and an independent `SECRET_KEY` (`>= 32` chars) distinct from development and production.
6. **Prevention of Accidental Production / Dev DB Access:** Clean-shell `ENV_FILE=.env.staging`, root-anchored resolution, pre-backup-import env loading, and `APP_ENV`/`DB_NAME` cross-checks prevent targeting `hubli_smart_waste_ai`, `hubli_smart_waste_ai_prod`, or `practice_db`.

---

## Section 2 — Staging Database Plan *(Do Not Create Database)*

1. **Proposed Staging Database Naming:** **`hubli_smart_waste_ai_staging`** (MySQL 8.0, `utf8mb4` / `utf8mb4_unicode_ci`).
2. **Safe Database & Dedicated User Creation Procedure (Gate 3 — `NOT APPROVED`):**
   - **Pre-Creation Inventory & Abort Rule:** Inspect `SHOW DATABASES;` and record dev `hubli_smart_waste_ai` table/row baseline first so dev immutability is verifiable before and after. Check `SHOW DATABASES LIKE 'hubli_smart_waste_ai_staging';` and **abort immediately** if `hubli_smart_waste_ai_staging` already exists unexpectedly.
   - **Fail-Closed MySQL Administrator Prerequisite:**
     - If MySQL 8.0 is unavailable, **stop immediately**.
     - If administrator authentication fails, **stop immediately**.
     - Do **not** reset, modify, or recover administrator credentials.
     - Do **not** try alternative accounts or attempt privilege escalation.
     - Do **not** touch development (`hubli_smart_waste_ai`) or production databases.
     - Do **not** proceed to Gate 4.
   - **Empty Database Creation:** Execute `CREATE DATABASE hubli_smart_waste_ai_staging CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;` (after confirming `0` existing matches).
   - **Dedicated Staging Application User (`'hubli_staging_app'@'127.0.0.1'`):**
     - Username: `hubli_staging_app`, host binding: `127.0.0.1`, target schema: `hubli_smart_waste_ai_staging`.
     - **Least-Privilege Application Grants ONLY:** Grant strictly the minimum privileges required for documented staging application DML operations: ``GRANT SELECT, INSERT, UPDATE, DELETE ON `hubli_smart_waste_ai_staging`.* TO 'hubli_staging_app'@'127.0.0.1';``. (Gate 5 DDL schema initialization runs separately as DBA, not through app privileges.)
     - **Explicitly Prohibited Privileges:** Zero global privileges (`*.*` = implicit `USAGE` only), zero `GRANT OPTION`, zero `CREATE USER`, zero administrative privileges (`SUPER`, `PROCESS`, `FILE`, `RELOAD`, `SHUTDOWN`), and zero privileges on development (`hubli_smart_waste_ai`), production (`*_prod`), system schemas (`mysql`, `information_schema`, `performance_schema`, `sys`), or `practice_db`.
   - **Dual `SHOW GRANTS` Verification Protocol:**
     1. DBA-side verification: execute `SHOW GRANTS FOR 'hubli_staging_app'@'127.0.0.1';`.
     2. Staging-user self-check: connect as `'hubli_staging_app'@'127.0.0.1'` and execute `SHOW GRANTS;`.
     3. Confirm **every** grant is restricted strictly to `` `hubli_smart_waste_ai_staging`.* `` (plus `USAGE ON *.*`). If any unexpected or global grant exists, **stop immediately**.
   - **Credential Handling & Failure/Recovery Rules:**
     - Generate a unique independent staging password **only** during an explicitly approved Gate 3 execution; never reuse dev/prod credentials and never print real credentials to reports or console output. Keep `.env.staging` fail-closed (`pending_gate3_staging_user` / `replace_me`) until approved provisioning.
     - Verify `SELECT DATABASE()` / target DB identity before every authorized operation; stop on any grant mismatch; prohibit automatic destructive retries and `--force`; **never drop a database as an automatic recovery action** (any cleanup or rollback that could delete data requires separate explicit approval); re-verify dev `hubli_smart_waste_ai` table/row counts unchanged and `.cnf` deleted.
3. **Preserve Original SQL Scripts & Deterministic Fail-Closed Staging Initialization (Gate 5 — `NOT APPROVED`):**
   - **Original SQL Files Unchanged:** [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) and [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) remain unmodified on disk.
   - **Deterministic Fail-Closed SQL Initialization Sequence:**
     1. **Deterministic Identity Pre-Flight:** Connected runner executes `SELECT DATABASE();` and immediately aborts non-zero if active schema `!= 'hubli_smart_waste_ai_staging'` (or matches `NULL`, `practice_db`, `hubli_smart_waste_ai`, or `*_prod`).
     2. **Cross-Database Reference Scan:** Transform input SQL strictly in-memory/ephemeral staging stream: strip ONLY leading `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai;` (`schema.sql#L1`) and `USE hubli_smart_waste_ai;` (`schema.sql#L2`, `migration_complete.sql#L6`), and **fail closed** if regex scan finds any reference matching `\bpractice_db\b`, `\bhubli_smart_waste_ai\b(?!_staging)`, or `_prod\b` anywhere in the transformed stream.
     3. **SQL-Level `SIGNAL SQLSTATE '45000'` Abort Protection & No `--force`:** Prepend deterministic SQL guard checking `DATABASE()`:
        ```sql
        USE `hubli_smart_waste_ai_staging`;
        DELIMITER $$
        CREATE PROCEDURE _verify_staging_target_or_abort()
        BEGIN
            IF DATABASE() IS NULL OR DATABASE() <> 'hubli_smart_waste_ai_staging' THEN
                SIGNAL SQLSTATE '45000'
                    SET MESSAGE_TEXT = 'ABORT_INVALID_STAGING_TARGET';
            END IF;
        END$$
        DELIMITER ;
        CALL _verify_staging_target_or_abort();
        DROP PROCEDURE _verify_staging_target_or_abort;
        ```
        Execute strictly via `mysql.exe --defaults-extra-file="..." --database=hubli_smart_waste_ai_staging` with **`--force` explicitly PROHIBITED** so any SQL `SIGNAL` or schema mismatch halts execution immediately with non-zero exit code.
     4. **Exact DDL & Seed Execution Order:**
        - **Step 5.1:** [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) (5 base tables).
        - **Step 5.2:** [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) (operational & WebAuthn tables; preserves `SET @dbname = DATABASE();` at `#L55` resolving to `'hubli_smart_waste_ai_staging'`).
        - **Step 5.3:** Approved [`P2-01D`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01D_FINAL_CORRECTED_IMPLEMENTATION_PLAN.md) additive DDL stage (`A-01` 4 ML columns, `A-02` `'In Progress'` ENUM, `A-03` idempotent drainage seeds, `A-04` guarded `ascii_bin` collations, `A-05` `users.is_active` DDL, `A-06` prerequisite clarity) executed **before** deploying `P2-01D` Python `A-05` queries or running `tests/test_full_suite.py` (`POST /report`).
     5. Verify `SELECT @@sql_mode;` confirms `STRICT_TRANS_TABLES` is active.
4. **Data Isolation & Synthetic Test Data Strategy:**
   - Zero copy of production/dev personal data; seed strictly synthetic rows + Hubballi 40-locality fixtures (Dharwad excluded).

---

## Section 3 — Configuration Plan *(Do Not Create `.env.staging`)*

1. **Proposed `.env.staging` Structure (Placeholder Example Only):**
   ```ini
   APP_ENV=staging
   DB_HOST=127.0.0.1
   DB_USER=pending_gate3_staging_user
   DB_PASSWORD=replace_me
   DB_NAME=hubli_smart_waste_ai_staging
   SECRET_KEY=<unique_32_plus_char_random_hex_secret>

   FLASK_STRICT_SECURITY=true
   HTTPS_ENABLED=false
   ENABLE_DEMO_QUICK_LOGIN=false
   ALLOW_ADMIN_DEMO_QUICK_LOGIN=false
   LOGIN_RATE_LIMIT_ENABLED=true
   ENABLE_REDIS_MONITORING=false
   SESSION_IDLE_TIMEOUT_MINUTES=30
   SESSION_MAX_AGE_HOURS=8

   WEBAUTHN_RP_ID=localhost
   WEBAUTHN_RP_NAME=Hubballi Smart Waste AI (Staging)
   WEBAUTHN_ALLOWED_ORIGINS=http://localhost:5000
   ```
2. **Required Variables & Gate 2 Credential Rules:**
   - Gate 2 may create `.env.staging` using **dedicated staging credential placeholders only** (`DB_USER=pending_gate3_staging_user`, `DB_PASSWORD=replace_me` — note `replace_me` is explicitly blocked by `INVALID_DB_PASSWORD_PLACEHOLDERS` in `database/db_config.py#L29` so even accidental DB calls between Gate 2 and Gate 3 fail closed immediately!) alongside a freshly generated independent `SECRET_KEY` (`>= 32` chars), `APP_ENV=staging`, `DB_NAME=hubli_smart_waste_ai_staging`, and `ENABLE_REDIS_MONITORING=false`.
   - **Strict Credential Non-Reuse Prohibition:** Copying development or production `DB_USER`, `DB_PASSWORD`, or `SECRET_KEY` values into `.env.staging` is strictly prohibited.
   - **Gate 2 Zero-Connection Rule & Gate 3 Provisioning Dependency:** Gate 2 **must not connect to MySQL or Redis**. Actual staging DB credentials must be independently created and privilege-verified (`hubli_smart_waste_ai_staging.*` only) at **Gate 3** before populating live staging DB credentials into `.env.staging`.
3. **Stale Shell-Variable Risks & Clean Environment Startup Requirements:**
   - Because `load_project_environment()` invokes `load_dotenv(..., override=False)` (`database/db_config.py#L74`), pre-existing shell variables (`DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `APP_ENV`, `SECRET_KEY`, `FLASK_STRICT_SECURITY`, `HTTPS_ENABLED`, `ENABLE_REDIS_MONITORING`) take precedence over `.env.staging` and can cause configuration drift or fail-closed rejection.
   - **Mandatory Clean-Shell Startup Rule:** Launch staging processes **only** from a fresh/clean shell (or explicitly unset all `DB_*`, `APP_ENV`, `SECRET_KEY`, `FLASK_*`, `WEBAUTHN_*`, `HTTPS_ENABLED`, and `ENABLE_REDIS_MONITORING` variables first), setting solely `ENV_FILE=.env.staging` before launching Python or CLI tools.
4. **Credential Handling, ACLs, `.gitignore` Limitation & Startup Failure Conditions:**
   - Restrict `.env.staging` with user-only NTFS ACL (`icacls`) and verify static `.gitignore` pattern coverage (`.env.*` excludes `.env.staging` while preserving `!.env.example`; **known limitation:** `.git` is not initialized in the workspace, so `git check-ignore` could not be executed unless Git is initialized).
   - Ephemeral BOM-free ASCII/UTF-8 `[client]` `.cnf` in `%TEMP%` with user-only ACL, first-arg `--defaults-extra-file="..."`, and `try/finally` deletion + verification.
   - Fail-closed startup on missing explicit `ENV_FILE`, unsupported `APP_ENV`, blank/placeholder `DB_PASSWORD`, missing `DB_NAME`, forbidden schema, dev/prod DB mismatch, or weak `SECRET_KEY`.

---

## Section 4 — Backup and Recovery *(Do Not Execute Backups or Restores)*

1. **Staging Backup Directories:**
   - Logical dumps: `HUBLI_SMART_WASTE_AI_ANTIGRAVITY/scratch/staging_dumps/` (covered by `.gitignore` `#L9`).
   - App JSON exports: `HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backups/staging/` (covered by `.gitignore` `#L8`).
2. **Backup Naming, Pre-Existence Guard & Collision Prevention:**
   - **`mysqldump.exe` Pre-Existence Check:** Before calling `"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe" --result-file="<dump_path>"`, programmatically assert `not os.path.exists(dump_path)` (since `mysqldump` overwrites existing targets) using unique `<YYYYMMDD_HHMMSS_ffffff>_<hex6>` filenames and positional `hubli_smart_waste_ai_staging` (no PowerShell `>`, no `--databases`).
   - **App JSON Export:** `database/backup_restore.py#L77-L119` writes collision-free `"x"` exclusive files `backup_staging_<db>_<YYYYMMDD_HHMMSS_%f>_<hex6>.json`, preserving [`backup_hdmc_20261120_192735.json`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backups/backup_hdmc_20261120_192735.json).
3. **SHA-256 Verification & Temp `.cnf` Cleanup Verification:**
   - Compute SHA-256 checksum sidecar (`<dump>.sql.sha256`) immediately upon verified dump completion.
   - **Mandatory Pre-Restore Check:** Verify recalculated SHA-256 matches `<dump>.sql.sha256`, verify `-- MySQL dump` header and `-- Dump completed on` footer, and verify zero `USE \`hubli_smart_waste_ai\`` / `practice_db` directives before any restore starts.
   - **Temp `.cnf` Unlink Verification:** Assert `not os.path.exists(cnf_path)` after `try/finally` cleanup; raise an explicit security error if Windows file locking retained the file in `%TEMP%`.
4. **Incomplete Dump Quarantine & Partial Restore Recovery:**
   - **Incomplete Dump Quarantine:** If `mysqldump.exe` exits non-zero or the output misses `-- MySQL dump` / `-- Dump completed on`, immediately quarantine (`mv` to `scratch/staging_dumps/quarantine/<name>.incomplete` or delete) without creating `.sha256`; never permit restore/rollback from quarantined files.
   - **Partial Restore Cleanup & Recovery:** If `mysql.exe` aborts mid-restore (`--force` prohibited), halt promotion cleanly without automatic destructive retries or automatic database drops; mark `hubli_smart_waste_ai_staging` tainted, obtain separate explicit approval for any cleanup/rollback that could delete data, verify `target_db == 'hubli_smart_waste_ai_staging'` (`!= 'hubli_smart_waste_ai'` and `!= 'practice_db'`), and cleanly re-restore from a SHA-256-verified dump before resuming.

---

## Section 5 — Application Compatibility Review

| Subsystem | Compatibility Verification (`app.py` / Services) | Staging Requirement / Note |
|---|---|---|
| **Flask Startup** | `app.py#L30-L39` loads `ENV_FILE` before `backup_restore` import; `#L88-L98` logs sanitized target (`env`, `host`, `database`); `#L126-L130` enforces `FLASK_STRICT_SECURITY` + `SECRET_KEY`. | Launch from clean shell with `ENV_FILE=.env.staging`; `SECRET_KEY >= 32` chars; `ENABLE_REDIS_MONITORING=false`. |
| **Database Config** | `app.py#L328-L335` & `backup_restore.py#L30-L37` use `db_config.get_db_config()`. | Verified `P2-01I` & `P2-01L` (`219/219` isolated tests green). |
| **Authentication & Quick Login** | `login()` (`#L3176`), `quick_login()` (`#L3270`), `api_step_up_password()` (`#L3386`), CAPTCHA (`services/auth_captcha.py`). | Keep demo quick-login flags `false`; confirm live `users.is_active` exists before deploying `P2-01D` Python `A-05` queries. |
| **WebAuthn / Windows Hello** | `_get_webauthn_service()` (`#L201`), `services/webauthn_auth.py` (`consume_challenge` atomic TX, `0 -> 0` sign_count). | Set `WEBAUTHN_RP_ID=localhost`, `WEBAUTHN_ALLOWED_ORIGINS=http://localhost:5000`; `HTTPS_ENABLED=false`; apply `P2-01D` `A-04`/`A-07`. |
| **CSRF Protection** | `@app.before_request` (`#L462-L523`), `WTF_CSRF_ENABLED=True` (`#L146`), cookie flags `HttpOnly`, `SameSite=Lax`, `Secure=_https_enabled`. | Setting `HTTPS_ENABLED=false` locally ensures CSRF session cookies transmit over `http://localhost:5000`. |
| **Rate Limiting** | `login_rate_limiter` (`#L156-L160`), `429` + `Retry-After` untouched. | Preserved identically in staging. |
| **File Uploads & Errors** | `MAX_CONTENT_LENGTH = 16 * 1024 * 1024` (`#L133, L138`), `413` handler (`#L1845-L1865`), `@app.errorhandler(DatabaseConfigurationError)` (`#L3615`). | Clean synthetic uploads from `static/uploads/` after smoke tests; DB error sanitization verified. |
| **Domain Invariants** | `services/hubballi_localities.py` (40 Hubballi localities, Dharwad exclusion), Issues 1–7 protections. | Completely preserved; zero modifications. |

---

## Section 6 — Testing Strategy (Offline vs. Live Staging Separation)

### Group A — Offline / Isolated Tests (**Zero DB / Zero Redis Connections Required**)
1. **Configuration & Isolation Unit Tests (`test_webauthn_and_auth_security_isolated.py#L1501-L1646`):** `ENV_FILE` resolution, missing explicit `ENV_FILE` fail-closed, import-order check, `practice_db`/system DB blocks, `APP_ENV` validation, all 3 staging naming patterns rejected in dev & prod, valid prod names preserved.
2. **Backup Validation & Path Tests (`test_database_backup_isolated.py#L181-L258`):** Shared validation in `backup_restore.get_db()`, temp-dir staging path/metadata (`mysql.connector.connect` mocked to fail).
3. **Full Offline Regression (`python -m unittest discover -s HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests -p "*_isolated.py" -v`):** All `18` isolated suites (`219` tests) run before any live staging session.

### Group B — Live Staging Tests (**Requires Approved `hubli_smart_waste_ai_staging` Connection**)
*(Executed strictly from a clean shell with `ENV_FILE=.env.staging`, `APP_ENV=staging`, `DB_NAME=hubli_smart_waste_ai_staging`; NEVER run against `hubli_smart_waste_ai` dev or `practice_db`.)*
1. **Staging Connection & Startup Test:** Verify startup log (`env=staging`, `database=hubli_smart_waste_ai_staging`), `SELECT DATABASE() == 'hubli_smart_waste_ai_staging'`, and `ENABLE_REDIS_MONITORING=false`.
2. **Backup & Restore Verification Drill:** Run `mysqldump.exe --result-file=...`, emit & verify `.sha256`, verify trailer & `.cnf` removal, test `backup_database()` export to `database/backups/staging/`, and complete isolated restore verification on `hubli_smart_waste_ai_staging`.
3. **Authentication & WebAuthn Live Smoke Tests:** Login + CAPTCHA + CSRF, inactive user check (`A-05`), InnoDB `consume_challenge()` concurrency (`A-13`), case-distinct `ascii_bin` credentials (`A-04`), duplicate `1062 -> 409` (`A-07`), and `0 -> 0` vs positive counter updates.
4. **Target-Guarded Full Live Regression (`tests/test_full_suite.py` + `tests/test_phase1_ml.py`):** Allowed ONLY after Gate 6 adds `SELECT DATABASE() == app.get_db_config()["database"]` guard before `SHOW TABLES` (`#L30`) and `POST /report` (`#L94`).

---

## Exact Implementation Sequence (Future Execution — Gate 1 `APPROVED`, Gate 2 `APPROVED / VERIFIED`, Gates 3–7 `NOT APPROVED`)

1. **Gate 1** code safeguards verified (`P2-01H`–`P2-01L`) and **`APPROVED`** ([`P2-01U`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01U_GATE_1_FORMAL_SIGN_OFF.md)).
2. **Gate 2** `.env.staging` configuration (`17` keys, CSPRNG `64`-hex `SECRET_KEY`, `DESKTOP-55BALGA\hp:(R,W)` NTFS ACL, fail-closed `pending_gate3_staging_user` / `replace_me`, `ENABLE_REDIS_MONITORING=false`) implemented (`P2-01W`) and independently verified (`P2-01X` `12/12 PASS`) -> **`APPROVED / VERIFIED`**.
3. Under **Gate 3** *(`NOT APPROVED` — requires explicit approval first)*: Fail closed if MySQL 8.0 or admin auth fails (no credential resets, no fallback accounts, no touching dev/prod); capture `SHOW DATABASES;` + dev `hubli_smart_waste_ai` baseline; abort if `hubli_smart_waste_ai_staging` already exists; create empty `hubli_smart_waste_ai_staging` and `'hubli_staging_app'@'127.0.0.1'` (`SELECT, INSERT, UPDATE, DELETE` on `hubli_smart_waste_ai_staging.*` only); verify DBA `SHOW GRANTS FOR 'hubli_staging_app'@'127.0.0.1';` + staging-user `SHOW GRANTS;` (stop on any mismatch); update `.env.staging` with fresh independent password without exposing it; prohibit auto-drop/retry recovery; confirm dev DB unchanged.
4. Under **Gate 4** *(Blocked until Gate 3 confirms `'hubli_staging_app'@'127.0.0.1'` grants are restricted solely to `hubli_smart_waste_ai_staging.*`)*: Launch clean-shell staging test confirming `SELECT DATABASE() = 'hubli_smart_waste_ai_staging'` & sanitized startup log.
5. Under **Gate 5**: Execute deterministic SQL stream (`schema.sql` -> `migration_complete.sql` -> `P2-01D` DDL, `--force` prohibited, `SIGNAL SQLSTATE '45000'`), verify `@@sql_mode`, create `mysqldump` + `.sha256`, verify `.cnf` cleanup, and complete restore drill.
6. Under **Gate 6**: Confirm live `users.is_active`, deploy `P2-01D` Python fixes (`A-05`, `A-07`), guard `test_full_suite.py` (`SELECT DATABASE()`), run Group A (`219/219`) and Group B live staging tests.
7. Under **Gate 7**: Sign off final staging acceptance (`P2-01M` closure).

---

## Section 7 — Risk Register (11 Identified Risks & Mitigations)

| Risk | Likelihood / Impact | Specific Mitigation |
|---|---|---|
| **1. Production / Dev DB Contamination** | Low / **Critical** | `FORBIDDEN_DB_NAMES`, dev/prod/staging cross-target rejections in `db_config.py`, cross-DB regex scan, `SIGNAL SQLSTATE '45000'`, and `--force` prohibited. |
| **2. Credential Leakage** | Medium / **High** | `.env.*` + `*.cnf` in `.gitignore`; restrictive NTFS ACLs; zero `-p<pw>` / `MYSQL_PWD` CLI args; ephemeral BOM-free `.cnf` with verified deletion after `try/finally`. |
| **3. Incorrect Environment Selection** | Medium / **High** | Clean-shell launch with explicit `ENV_FILE=.env.staging`; missing `ENV_FILE` or mismatched `APP_ENV`/`DB_NAME` fails closed; startup banner prints target `(env, host, database)`. |
| **4. Backup / Restore Mistakes** | Medium / **High** | Non-existence pre-check for `mysqldump --result-file` (no PowerShell `>`, no `--databases`), `"x"` JSON creation, SHA-256 sidecar verification before restore, and pre-drop target equality guard. |
| **5. Authentication / WebAuthn Failures** | Medium / **Medium** | `HTTPS_ENABLED=false` on local HTTP `localhost`, enforce `A-04` (`ascii_bin`) & `A-05` (`users.is_active`) SQL DDL before Python queries, preserve `0 -> 0` Windows Hello compatibility (`A-07`). |
| **6. Data Loss** | Low / **High** | Synthetic-only staging seed strategy (`hubli_smart_waste_ai` untouched); verified `mysqldump` + `.sha256` & `testzip()` ZIP snapshots prior to any migration or rollback. |
| **7. Rollback Failures** | Low / **High** | Pre-verified restore drill in Gate 5 proves SHA-256 validity, trailer completion, row counts, and `target_db == 'hubli_smart_waste_ai_staging'` before migrations run. |
| **8. Partial Dumps & Incomplete Restores** *(Added per P2-01N)* | Medium / **High** | Quarantine any non-zero or missing-trailer dump to `.incomplete` without `.sha256`; treat mid-stream restore failure (`--force` off) as tainted -> gated drop/recreate & clean restore before continuing. |
| **9. Stale Shell Environment Variables** *(Added per P2-01N)* | Medium / **High** | Because `load_dotenv(..., override=False)` inherits existing shell variables, mandate clean/fresh shell startup explicitly unsetting `DB_*`, `APP_ENV`, `SECRET_KEY`, `FLASK_*`, and `ENABLE_REDIS_MONITORING`. |
| **10. Unguarded `tests/test_full_suite.py`** *(Added per P2-01N)* | Medium / **High** | Defer execution behind Gate 6 after adding `SELECT DATABASE() == app.get_db_config()["database"]` guard before `SHOW TABLES` (`#L30`) and `POST /report` writes (`#L94`). |
| **11. Redis & MySQL `sql_mode` Configuration Drift** *(Added per P2-01N)* | Low / **Medium** | Explicitly set `ENABLE_REDIS_MONITORING=false` in `.env.staging` for deterministic DB staging and verify `SELECT @@sql_mode` enforces `STRICT_TRANS_TABLES` during Gate 5. |

---

## Section 8 — Approval Gates *(GATE 1 `APPROVED`, GATE 2 `APPROVED / VERIFIED` — GATES 3–7 EXPLICITLY `NOT APPROVED`)*

| Gate | Checkpoint Name | Approval Status | Approvers Required | Mandatory Exit Criteria Before Proceeding |
|---|---|---|---|---|
| **Gate 1** | **Code Readiness** | **`APPROVED`** *(Formal code-level sign-off recorded in `docs/P2_01U_GATE_1_FORMAL_SIGN_OFF.md` on `2026-12-06`; does NOT authorize staging database operations)* | Project Owner / Audit | Written sign-off accepting `P2-01H`–`P2-01L` baseline (`219/219` isolated tests, pre-edit ZIPs verified) as cleared to enter Gate 2. |
| **Gate 2** | **Staging Configuration Creation** | **`APPROVED / VERIFIED`** *(Completed in `docs/P2_01W_GATE_2_CONFIGURATION_IMPLEMENTATION_REPORT.md` and independently verified `12/12 PASS` in `docs/P2_01X_INDEPENDENT_GATE_2_VERIFICATION.md` on `2026-12-06`)* | Project Owner / Ops | `.env.staging` created with `17` keys, `64`-hex CSPRNG `SECRET_KEY`, `DESKTOP-55BALGA\hp:(R,W)` NTFS ACL, `ENABLE_REDIS_MONITORING=false`, fail-closed placeholders (`pending_gate3_staging_user` / `replace_me`), zero MySQL/Redis calls. |
| **Gate 3** | **Staging Database Creation** | **`NOT APPROVED`** *(Readiness plan updated per `P2-01Z`)* | DBA + Project Owner | Fail-closed MySQL 8.0/admin prerequisite met (stop on unavailability/auth failure; zero admin password resets or fallback escalation); baseline `SHOW DATABASES;` + `hubli_smart_waste_ai` snapshot captured; abort if `hubli_smart_waste_ai_staging` already exists; create `hubli_smart_waste_ai_staging` and `'hubli_staging_app'@'127.0.0.1'` (`SELECT, INSERT, UPDATE, DELETE` on `hubli_smart_waste_ai_staging.*` only; zero `*.*`, dev, prod, system, or `practice_db` grants; zero `GRANT OPTION`/`CREATE USER`/admin privileges); verify DBA `SHOW GRANTS FOR 'hubli_staging_app'@'127.0.0.1';` + self `SHOW GRANTS;` (stop on any mismatch); update `.env.staging` with fresh independent password; no auto-drop recovery; dev DB untouched. |
| **Gate 4** | **Staging Connection** | **`NOT APPROVED`** | DBA + Owner | **Cannot proceed until Gate 3 confirms `'hubli_staging_app'@'127.0.0.1'` grants are restricted solely to `hubli_smart_waste_ai_staging.*`.** Clean-shell `ENV_FILE=.env.staging` dry startup confirms `env=staging, database=hubli_smart_waste_ai_staging` and read-only `SELECT DATABASE() = 'hubli_smart_waste_ai_staging'`. |
| **Gate 5** | **Schema Initialization** | **`NOT APPROVED`** | DBA + Reviewer | DBA initializes `schema.sql` -> `migration_complete.sql` -> `P2-01D` DDL (`A-01`–`A-06`) with `SIGNAL` guard (`--force` off), `STRICT_TRANS_TABLES` confirmed, `.cnf` unlink verified, and SHA-256-verified backup + restore row-count check passed (no auto-drop). |
| **Gate 6** | **Staging Application Testing** | **`NOT APPROVED`** | Project Owner + QA | Live `SHOW COLUMNS FROM users LIKE 'is_active'` confirmed before `P2-01D` Python `A-05`/`A-07` updates; `test_full_suite.py` `SELECT DATABASE()` guard verified; Group A (`219/219`) + Group B live staging suites pass. |
| **Gate 7** | **Final Staging Acceptance** | **`NOT APPROVED`** | Project Owner + DBA | All Group A + Group B suites green, InnoDB `consume_challenge()` verified, clean backup/restore confirmed, synthetic upload cleanup complete, zero dev/prod/`practice_db` impact. |

---

## Explicit List of Operations NOT Performed *(Current Plan Baseline Preserved)*

- Zero application source files (`app.py`, `database/db_config.py`, `database/backup_restore.py`, `services/*`), tests (`tests/*`), `.env`, `.env.example`, `.gitignore`, or SQL files were modified.
- `.env.staging` (created under Gate 2 with fail-closed `pending_gate3_staging_user` / `replace_me` placeholders) was **not** modified after Gate 2 verification.
- `hubli_smart_waste_ai_staging` database and `'hubli_staging_app'@'127.0.0.1'` user were **not** created.
- Zero connections were made to MySQL (`hubli_smart_waste_ai`, `practice_db`, or any schema) or Redis.
- Zero SQL statements, migrations, database backups, JSON exports, `mysqldump` runs, restores, or tests were executed.
- Zero changes were made to authentication, CSRF, rate limiting, WebAuthn, file uploads, 40 Hubballi localities, or Dharwad exclusions.
