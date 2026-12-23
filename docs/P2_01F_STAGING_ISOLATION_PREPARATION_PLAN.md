# Hubballi Smart Waste AI — P2-01F Dedicated Staging Environment Isolation Plan (Revised Post-Safety-Review)

**Plan ID:** `P2-01F` (Revision 2 — Corrected per [`docs/P2_01F_INDEPENDENT_SAFETY_REVIEW.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01F_INDEPENDENT_SAFETY_REVIEW.md))  
**Date:** 2026-12-06 (`12:53 IST`)  
**Prerequisite Baseline:** [`docs/P2_01E_LOCAL_STAGING_READINESS_REPORT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01E_LOCAL_STAGING_READINESS_REPORT.md)  
**Mode:** Strictly Read-Only Planning (Zero source/SQL/test/env/gitignore edits; zero MySQL/Redis/`practice_db` connections; zero databases created; zero backups, dumps, tests, or migrations executed)  
**Target Documentation Path:** [`docs/P2_01F_STAGING_ISOLATION_PREPARATION_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01F_STAGING_ISOLATION_PREPARATION_PLAN.md)

> [!IMPORTANT]
> **PLANNING SPECIFICATION ONLY — NOT YET IMPLEMENTED:**  
> Do **not** assume `hubli_smart_waste_ai_staging`, `ENV_FILE`, or `APP_ENV` already exists or works in the current codebase. Every code, configuration, and backup change below is a future implementation proposal gated by explicit approvals (`Section 7`).

---

## 1. Current Environment Findings Summary

Verified directly in [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py), [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py), [`.env.example`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.env.example), sanitized [`.env`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.env) metadata, [`requirements.txt`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/requirements.txt), [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql), [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql), [`tests/test_full_suite.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_full_suite.py), [`tests/test_database_backup_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py), [`tests/test_webauthn_and_auth_security_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py), and [`docs/P2_01E_LOCAL_STAGING_READINESS_REPORT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01E_LOCAL_STAGING_READINESS_REPORT.md):

1. **Single Shared `.env` & Missing Env Selector:** `.env` sets `DB_HOST=127.0.0.1`, `DB_NAME=hubli_smart_waste_ai`, and redacted credentials/secret key (`SECRET_KEY`). Neither `ENV_FILE` nor `APP_ENV` exists in `app.py` or `database/backup_restore.py` yet.
2. **Import-Order Trap in Current Code:** [`app.py#L59`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L59) imports `database.backup_restore` **before** [`app.py#L74`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L74) calls `load_dotenv()`. Meanwhile, [`database/backup_restore.py#L13`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L13) invokes bare `load_dotenv()` on import, populating `os.environ` from `.env` (dev) **before** `app.py#L74` runs.
3. **Disconnected DB Helpers (`backup_restore.py` Bypass):** Only two modules call `mysql.connector.connect(...)`: `app.py#L355-L362` (via `get_db_config()`) and [`database/backup_restore.py#L23-L29`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L23-L29), which bypasses `app.get_db_config()`, retains an empty `DB_PASSWORD` default, hardcodes `"database": "hubli_smart_waste_ai"` at `#L53`, and uses 1-second overwritable filenames (`#L89-L92`).
4. **Hardcoded Database Directives in Source SQL & Live Test:** `schema.sql#L1-L2` runs `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai; USE hubli_smart_waste_ai;`, `migration_complete.sql#L6` runs `USE hubli_smart_waste_ai;` (required when devs invoke `mysql < script.sql` without selecting a schema, since `line 55` uses `SET @dbname = DATABASE();`), and `tests/test_full_suite.py#L30` runs `SHOW TABLES FROM hubli_smart_waste_ai`.
5. **No `.gitignore` & MySQL CLI Off-`PATH`:** No `.gitignore` protects `.env` or dumps yet, and MySQL 8.0 tools reside off-`PATH` at `C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe` and `mysql.exe`.

---

## 2. Proposed Staging Isolation Architecture & Naming

### 2.1 Environment Separation Matrix

| Dimension | Existing Development / Demo (`development`) | Future Isolated Staging (`staging`) |
|---|---|---|
| **Environment Identifier (`APP_ENV`)** | `development` *(default only when `APP_ENV` unset)* | `staging` *(explicitly required)* |
| **Database Name (`DB_NAME`)** | `hubli_smart_waste_ai` *(never overridden by staging defaults)* | **`hubli_smart_waste_ai_staging`** *(not yet provisioned)* |
| **Config File Path (`ENV_FILE`)** | `<project_root>/.env` *(untouched)* | `<project_root>/.env.staging` *(gitignored; fail-closed if missing when specified)* |
| **Logical `.sql` Dump Destination** | Keep separate from staging dumps | **`scratch/staging_dumps/`** (`staging_<db>_<YYYYMMDD_HHMMSS>_<hex>.sql`) |
| **App JSON Backup Destination** | `database/backups/development/` *(existing `backup_hdmc_20261120_192735.json` preserved)* | **`database/backups/staging/`** (`backup_staging_<db>_<YYYYMMDD_HHMMSS>_<hex>.json`) |
| **Pre-Edit Code ZIP Archives** | Phase 1 archives in `../scratch/issue*_backup_*.zip` | `scratch/p201_staging_code_backup_<YYYYMMDD>.zip` |
| **Security Posture** | `ENABLE_DEMO_QUICK_LOGIN=false`, `ALLOW_ADMIN_DEMO_QUICK_LOGIN=false` | `ENABLE_DEMO_QUICK_LOGIN=false`, `ALLOW_ADMIN_DEMO_QUICK_LOGIN=false`, `FLASK_STRICT_SECURITY=true` (strong `SECRET_KEY`), `WEBAUTHN_RP_ID=localhost` |

### 2.2 Shared Standalone Env & Database Config Helper (Zero Circular Imports)
Create a standalone lower-level module (e.g., [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py)) that imports **zero** application or backup modules (`app.py`, `database/backup_restore.py`), and is imported **first** by both `app.py` (above line `59`) and `database/backup_restore.py` (at line `13`):

1. **Deterministic Root-Anchored `load_project_environment()`:**
   - Computes `PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))`.
   - Reads `env_file = os.getenv("ENV_FILE")`. If set, resolves `env_path` relative to `PROJECT_ROOT` (unless absolute) and **fails closed** (`DatabaseConfigurationError`) if that file does not exist — never silently falling back to `.env`.
   - If `ENV_FILE` is unset, preserves existing development behavior by loading `os.path.join(PROJECT_ROOT, ".env")` with `override=False`.
   - Must execute **before** importing `database.backup_restore` in `app.py` (`#L59`) and **before** `app.py#L106-L134` reads startup security settings (`SECRET_KEY`, `FLASK_STRICT_SECURITY`, etc.).
2. **Strict Validation in Shared `get_db_config()` (Used by Both `app.py` and `backup_restore.py`):**
   - Preserve `app.get_db_config` and `app.DatabaseConfigurationError` API names in `app.py` for full backward compatibility with [`tests/test_webauthn_and_auth_security_isolated.py#L1200-L1234`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py#L1200-L1234).
   - `ALLOWED_APP_ENVS = frozenset({"development", "staging", "production"})`:
     - When `APP_ENV` is unset/empty (`mock.patch.dict(..., clear=True)` compatibility!), default strictly to `"development"`.
     - If `APP_ENV` is set to any unknown string (typo protection), fail closed with `DatabaseConfigurationError`.
   - `FORBIDDEN_DB_NAMES = frozenset({"practice_db", "mysql", "information_schema", "performance_schema", "sys"})`:
     - Immediately raise `DatabaseConfigurationError` if normalized `database.lower() in FORBIDDEN_DB_NAMES` or if `database` fails strict identifier validation (`^[A-Za-z0-9_]+$`).
   - Deterministic Cross-Targeting Protection:
     - **Development (`APP_ENV == "development"`):** Default `DB_NAME` (only if unset) stays `"hubli_smart_waste_ai"`. Reject any `*_staging` database name (including `"hubli_smart_waste_ai_staging"`) with `DatabaseConfigurationError`. Never put staging defaults into development paths.
     - **Staging (`APP_ENV == "staging"`):** Require explicit `DB_NAME` (zero fallback default), and **reject** `"hubli_smart_waste_ai"` (must equal `"hubli_smart_waste_ai_staging"` or approved `*_staging` schema), raising `DatabaseConfigurationError` if dev `.env` is accidentally loaded.
   - Enforce identical `INVALID_DB_PASSWORD_PLACEHOLDERS` checks across both `app.py` and `database/backup_restore.py` (`DatabaseConfigurationError` logged cleanly and sanitized inside `backup_database()`).
   - Emit a single non-secret startup log line (`env`, `host`, `database` only; zero passwords, users, or keys).

---

## 3. Configuration & Narrowly Scoped `.gitignore` Strategy

1. **Gitignore Safety Rules ([`HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.gitignore`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.gitignore)):**
   - **Never globally ignore `*.sql` or `scratch/`!** Preserve [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql), [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql), and tracked SQL files.
   - Scope rules narrowly to secrets, generated dumps, and runtime backups:
     ```gitignore
     # Environment secrets & local credential option files
     .env
     .env.*
     !.env.example
     *.cnf

     # Generated runtime backups & staging SQL dumps only
     database/backups/
     scratch/staging_dumps/
     pre_*_staging*.sql
     staging_*.sql

     # Preserve versioned source SQL scripts explicitly
     !database/schema.sql
     !database/migration_complete.sql

     __pycache__/
     *.pyc
     ```
2. **Non-Secret Template Updates (`.env.example`):**
   - Document `APP_ENV=development` and placeholder staging notes (`ENV_FILE=.env.staging`, `DB_NAME=hubli_smart_waste_ai_staging`) using placeholder strings only.

---

## 4. SQL Script Safety Strategy (Without Breaking Development Installs)

- **Preserve `database/schema.sql` and `database/migration_complete.sql` Dev Behavior:**
  - Do **NOT** delete `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai;` (`schema.sql#L1`) or `USE hubli_smart_waste_ai;` (`schema.sql#L2`, `migration_complete.sql#L6`) from source SQL files. Doing so breaks baseline developer runs (`mysql < database/schema.sql`) and turns `SET @dbname = DATABASE();` (`migration_complete.sql#L55`) into `NULL`.
- **Safe Staging-Specific Execution Design (Used Only During Approved Staging Runs):**
  1. Staging execution reads `schema.sql` and `migration_complete.sql` via a controlled staging runner/stream check that **targets only `hubli_smart_waste_ai_staging`** (`--database=hubli_smart_waste_ai_staging`).
  2. Before executing statements, the staging stream validator strips ONLY the known leading dev schema directives (`CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai;` and `USE hubli_smart_waste_ai;`), prepends an explicit assertion & selection header:
     ```sql
     USE `hubli_smart_waste_ai_staging`;
     -- Pre-check rejects practice_db, dev, NULL, or unexpected schemas
     SELECT IF(DATABASE() = 'hubli_smart_waste_ai_staging', 1,
       (SELECT table_name FROM information_schema.tables WHERE table_schema = '__invalid_target__' LIMIT 1));
     ```
     *(Or `SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'INVALID_STAGING_SCHEMA';` inside a tiny pre-check procedure/Python pre-flight query asserting `SELECT DATABASE() == 'hubli_smart_waste_ai_staging'` before running any script statement!)*
  3. Asserts **zero occurrences** of `hubli_smart_waste_ai;` (without `_staging`) or `practice_db` remain anywhere in the staging SQL stream before passing to MySQL.
  4. Preserves `migration_complete.sql#L55` `SET @dbname = DATABASE();` cleanly because `DATABASE()` resolves explicitly to `'hubli_smart_waste_ai_staging'`.

---

## 5. Test Scope & Separation Strategy

- **Keep Isolated Tests Strictly Separate from Live Tests:** Isolated suites (`tests/test_*_isolated.py`) continue patching `get_db()` to fail with `AssertionError` and zero real MySQL/Redis access.
- **Do NOT Modify [`tests/test_full_suite.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_full_suite.py) Unless Staging Verification Requires It:**
  - `test_full_suite.py` is **excluded** from initial runtime isolation implementation (`Step A`).
  - Only when preparing for later live staging verification (`P2-01D` Task 5), update `test_01_database_connectivity` (`#L26-L37`)—which also guards subsequent DB-writing tests like `test_08` (`#L91-L103`)—so that any live test suite run:
    1. Queries `SELECT DATABASE()` on the active `app.get_db()` connection and asserts it equals `app.get_db_config()["database"]`, **strictly forbids `practice_db`**, and refuses execution if `APP_ENV == "staging"` does not match the active MySQL database (`hubli_smart_waste_ai_staging`), and
    2. Queries `SHOW TABLES` cleanly against that verified target schema (never silently writing to `hubli_smart_waste_ai` if staging was intended).

---

## 6. Windows-Safe Backup, Restore Verification & Rollback Design

### 6.1 Logical Backup (`mysqldump.exe` — No PowerShell `>` Redirection)
- **Executable:** `"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe"` (`mysql.exe` in same directory; neither is on `PATH`).
- **Windows-Safe Execution Rules:**
  1. **Always use `--result-file="<output_path>"`** on `mysqldump.exe` (NEVER PowerShell `>` redirection, which emits UTF-16 LE BOM in Windows PowerShell 5.1 and corrupts dumps).
  2. **Use positional database argument (`hubli_smart_waste_ai_staging`) without `--databases`:** Produces clean schema-agnostic table DDL/DML without injecting `CREATE DATABASE` / `USE` statements.
  3. **Collision-Free Exclusive Filenames:** Include microsecond/UUID suffix or pre-check existence (e.g., `staging_hubli_smart_waste_ai_staging_20261206_125300_a1b2c3.sql`), preventing same-second overwrites.
  4. **App JSON Backup (`database/backup_restore.py`):** Write into `database/backups/<app_env>/` using `"x"` (exclusive create) mode with unique suffix (`backup_<app_env>_<db>_<YYYYMMDD_HHMMSS>_<hex>.json`), preserving existing `database/backups/backup_hdmc_20261120_192735.json`.

### 6.2 Windows-Safe Temporary Credential Handling
- **Zero CLI Password Exposure:** Never pass `-p<password>` or `MYSQL_PWD` in command arguments or logs.
- **Approved Credential Flow:**
  - Create a temporary `.cnf` file outside the repo (`%TEMP%\hdmc_mysql_<rand>.cnf`) written as **ASCII / UTF-8 WITHOUT BOM** (BOM breaks MySQL 8.0 Windows option parsing!) containing `[client]` `host`, `user`, `password`, restricted with Windows NTFS user-only ACL (`icacls`), pass `--defaults-extra-file="<path>"` as the **first** CLI argument (double-quoted for paths with spaces), and delete immediately inside a `try / finally` block. Alternatively use `mysql_config_editor.exe` `--login-path`.

### 6.3 Backup Integrity & Pre-Rollback Safeguards
1. **Integrity Verification (Before Restore or Migration):**
   - Verify byte size > 0, valid UTF-8, starts with `-- MySQL dump`, ends with `-- Dump completed on`, contains **zero** `USE \`hubli_smart_waste_ai\`` or `USE \`practice_db\``, and record a SHA-256 checksum (`.sha256`).
   - Verify paired code ZIP snapshot via `zipfile.ZipFile.testzip() is None`.
2. **Isolated Restore Drill (`hubli_smart_waste_ai_staging` Only):**
   - Run pre-flight `SELECT DATABASE();` confirming `hubli_smart_waste_ai_staging`; load dump using `mysql.exe --defaults-extra-file="..." --database=hubli_smart_waste_ai_staging < dump.sql` (or `SOURCE` / stdin UTF-8 stream); verify `SHOW TABLES`, column schemas, and row counts.
3. **Destructive Rollback Guard (`DROP DATABASE`):**
   - Any rollback executing `DROP DATABASE IF EXISTS ...` MUST pass two pre-checks first: (a) backup dump passed full integrity verification (`-- Dump completed on`, expected `CREATE TABLE` list, SHA-256 check), and (b) explicit programmatic equality verifies `target_db == "hubli_smart_waste_ai_staging"` (explicitly NOT `"hubli_smart_waste_ai"` and NOT `"practice_db"`).

---

## 7. Exact Future Implementation Sequence & Approvals Required

1. **Step A — Runtime Config, `.gitignore`, and Backup Path Hardening (No DB Connection / Zero Live Tests):**
   - Take verified pre-edit code ZIP snapshot.
   - Add [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py), update [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py) import order & `get_db_config()`, update [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py) (`get_db()`, metadata, collision-free path), add narrowly scoped [`.gitignore`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.gitignore) and [`.env.example`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.env.example) docs, and add isolated unit tests in [`tests/test_database_backup_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py) & [`tests/test_webauthn_and_auth_security_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py).
   - Run all isolated unit test suites (`get_db()` blocked).
2. **Step B — Staging Env & Empty Schema Provisioning (Owner + DBA Approval):**
   - Operator creates gitignored `.env.staging`; DBA creates empty `hubli_smart_waste_ai_staging` (`hubli_smart_waste_ai` untouched). Verify non-secret startup log confirms `env=staging database=hubli_smart_waste_ai_staging`.
3. **Step C — Baseline Load & Windows Backup/Restore Verification (DBA Approval):**
   - Load baseline schema via staging-verified SQL stream (never touching `hubli_smart_waste_ai`), take `mysqldump.exe --result-file=...` backup into `scratch/staging_dumps/`, validate SHA-256 + trailer, and verify restore drill.
4. **Step D — Proceed to `P2-01D` Migrations & Optional Staging Suite Verification (`hubli_smart_waste_ai_staging` Only):**
   - Apply approved `P2-01D` DDL & Python fixes strictly against `hubli_smart_waste_ai_staging`; apply target-guarded `test_full_suite.py` safety update ONLY if staging integration verification of `test_full_suite.py` is authorized.

### Approvals Required
- **Gate 1 (Before Step A):** Project Owner / Reviewer approval for `database/db_config.py`, `app.py`, `database/backup_restore.py`, `.gitignore`, `.env.example`, and isolated unit tests.
- **Gate 2 (Before Steps B & C):** DBA + Infrastructure approval for `.env.staging`, empty `hubli_smart_waste_ai_staging` creation, and `mysqldump.exe` restore verification drill.
- **Gate 3 (Before Step D):** Confirmed Step C restore drill + `P2-01D` approval gates before applying `P2-01D` migrations or updating `tests/test_full_suite.py`.
