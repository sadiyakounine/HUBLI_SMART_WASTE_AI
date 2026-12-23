# Hubballi Smart Waste AI — P2-01G Corrected Staging Plan Verification & Readiness Review

**Review ID:** `P2-01G`  
**Date:** 2026-12-06 (`12:54 IST`)  
**Documents Reviewed:**
- Revised [`docs/P2_01F_STAGING_ISOLATION_PREPARATION_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01F_STAGING_ISOLATION_PREPARATION_PLAN.md)
- Prior Findings [`docs/P2_01F_INDEPENDENT_SAFETY_REVIEW.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01F_INDEPENDENT_SAFETY_REVIEW.md)

**Mode:** Strictly Read-Only Planning & Review (Zero edits to source, SQL, tests, `.env`, `.gitignore`, or credentials; zero MySQL/Redis/`practice_db` access; zero SQL, migration, backup, dump, or test executions)  
**Target Documentation Path:** [`docs/P2_01G_CORRECTED_STAGING_PLAN_REVIEW.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01G_CORRECTED_STAGING_PLAN_REVIEW.md)

---

## 1. Point-by-Point Response to All Six Findings from `P2-01F` Safety Review

| Finding Area | Prior Status (`P2_01F_INDEPENDENT_SAFETY_REVIEW.md`) | Resolution Incorporated in Revised `P2-01F` | Post-Revision Status |
|---|---|---|---|
| **1. Gitignore Safety** | **NEEDS CORRECTION** (Ignored `*.sql` and global `scratch/`) | Removed global `*.sql` and `scratch/`. Scoped `.gitignore` strictly to `.env`, `.env.*` (`!.env.example`), `*.cnf`, `database/backups/`, `scratch/staging_dumps/`, `pre_*_staging*.sql`, `staging_*.sql`, plus explicit `!database/schema.sql` and `!database/migration_complete.sql`. | **RESOLVED** |
| **2. Environment Loading** | **NEEDS CORRECTION** (`app.py#L59` -> `backup_restore.py#L13` ran before `app.py#L74`; `ENV_FILE`/`APP_ENV` absent) | Explicitly documented `ENV_FILE`/`APP_ENV` as unimplemented future additions. Added root-anchored `load_project_environment()` in standalone `database/db_config.py`, executed **before** `database/backup_restore` import (`app.py#L59`) and startup security reads (`app.py#L106-L134`), failing closed if explicit `ENV_FILE` is missing while preserving `.env` dev behavior when unset. | **RESOLVED** |
| **3. Database Isolation** | **NEEDS CORRECTION** (`backup_restore.py` bypass, circular import risk, ambiguous dev check) | Extracted shared standalone `database/db_config.py` (zero `app`/`backup_restore` imports -> zero circular dependency). Applied identical `FORBIDDEN_DB_NAMES` (`practice_db`, `mysql`, `information_schema`, `performance_schema`, `sys`), `INVALID_DB_PASSWORD_PLACEHOLDERS`, unknown-`APP_ENV` fail-closed check, and cross-targeting rejection (`staging` rejects `hubli_smart_waste_ai`; `development` rejects `*_staging`). Preserves unset `APP_ENV` -> `"development"` and `hubli_smart_waste_ai` dev default for existing isolated tests. | **RESOLVED** |
| **4. SQL Script Safety** | **NEEDS CORRECTION** (Removing `USE` breaks `mysql < schema.sql` and makes `DATABASE()` `NULL` at `migration_complete.sql#L55`) | Preserved `CREATE DATABASE ...` and `USE hubli_smart_waste_ai;` intact in source [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) and [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql). Added staging-only sanitized execution stream that selects `--database=hubli_smart_waste_ai_staging`, checks `SELECT DATABASE() = 'hubli_smart_waste_ai_staging'`, rejects `practice_db`/dev/unexpected targets, strips only leading dev schema directives in-stream, and preserves `@dbname = DATABASE()`. | **RESOLVED** |
| **5. Test Scope** | **NEEDS CORRECTION** (`test_full_suite.py` edit unnecessary for isolation; `SHOW TABLES` alone hides target DB) | Removed `tests/test_full_suite.py` from initial `Step A` isolation work. Kept isolated suites (`tests/test_*_isolated.py`, `get_db()` blocked) strictly separate from live tests. Scoped future `test_full_suite.py` updates strictly to staging integration prep, requiring `SELECT DATABASE() == app.get_db_config()["database"]` verification (blocking `practice_db` and wrong-target writes in `test_08`). | **RESOLVED** |
| **6. Backup Safety** | **NEEDS CORRECTION** (PowerShell `>` UTF-16LE corruption, BOM `.cnf`, `--databases` ambiguity, 1-sec overwrite risk, unguarded `DROP DATABASE`) | Replaced PowerShell `>` with `mysqldump.exe --result-file="..."` and positional `hubli_smart_waste_ai_staging` (no `--databases`). Mandated BOM-free ASCII/UTF-8 `[client]` `.cnf` in `%TEMP%` with restricted user ACL, first-arg `--defaults-extra-file="..."`, and `try/finally` deletion (zero CLI passwords). Enforced collision-free filenames + `"x"` creation (`database/backups/<app_env>/`), pre-restore integrity/SHA-256/`testzip()` verification, and explicit target + dump checks before any rollback `DROP DATABASE`. | **RESOLVED** |

---

## 2. Exact Proposed Files to Create / Modify (Future Approved Implementation Only)

> [!NOTE]
> **Zero files have been edited or created beyond documentation reports.** All file changes below await explicit approval gates in Section 5.

| Step | Action | Exact File Path | Scope of Proposed Change |
|---|---|---|---|
| **Step A** | **Create** | [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py) | Standalone project-root-anchored `load_project_environment()`, `get_app_env()`, `get_db_config()`, `FORBIDDEN_DB_NAMES`, `INVALID_DB_PASSWORD_PLACEHOLDERS`, and `DatabaseConfigurationError`. |
| **Step A** | **Modify** | [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py) | Import & invoke `load_project_environment()` **before** `from database.backup_restore import ...` (`#L59`) and before `#L106-L134` startup config; delegate `get_db_config()` cleanly while re-exporting `DatabaseConfigurationError` / `get_db_config`; emit sanitized non-secret startup target log (`env`, `host`, `database`). |
| **Step A** | **Modify** | [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py) | Replace bare `load_dotenv()` (`#L13`) and raw `get_db()` (`#L23-L29`) with `database.db_config`; record dynamic `cfg["database"]` & `cfg["app_env"]` (`#L53`); write collision-safe exclusive JSON backups under `database/backups/<app_env>/` (`#L87-L95`). |
| **Step A** | **Create** | [`.gitignore`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.gitignore) | Narrowly ignore `.env`, `.env.*` (`!.env.example`), `*.cnf`, `database/backups/`, `scratch/staging_dumps/`, `pre_*_staging*.sql`, `staging_*.sql`, `__pycache__/`, while preserving `database/schema.sql` and `database/migration_complete.sql`. |
| **Step A** | **Modify** | [`.env.example`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/.env.example) | Document `APP_ENV=development` and non-secret placeholder staging variables (`ENV_FILE=.env.staging`, `DB_NAME=hubli_smart_waste_ai_staging`). |
| **Step A** | **Modify** | [`tests/test_database_backup_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py) & [`tests/test_webauthn_and_auth_security_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py) | Add isolated tests for `practice_db` rejection, cross-env blocking, missing `ENV_FILE` fail-closed, BOM/overwrite-free backup path formatting, and import-order precedence (mocking `mysql.connector.connect`). |
| **Step B** | **Manual (Operator)** | `.env.staging` *(gitignored, outside tracking)* | Operator creates staging credentials file (`APP_ENV=staging`, `DB_NAME=hubli_smart_waste_ai_staging`, `FLASK_STRICT_SECURITY=true`); **existing `.env` left untouched**. |
| **Step D** *(Conditional)* | **Modify** | [`tests/test_full_suite.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_full_suite.py) | Deferred until live staging verification (`Step D`): assert `SELECT DATABASE() == app.get_db_config()["database"]` and reject `practice_db` before `SHOW TABLES` (`#L30`) or live writes (`test_08`). |
| **Unchanged** | **Preserve** | [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql), [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) | Untouched by staging isolation Step A (`P2-01D` migration DDL edits remain separated under `P2-01D` Task 2 approvals). |

---

## 3. Safe Implementation Sequence & Verification Tests per Change

### Step A — Runtime Isolation, `.gitignore` & Backup Hardening (**Zero Live DB / Zero Redis**)
1. **Pre-Edit Snapshot:** Create code ZIP backup of `app.py`, `database/`, `.env.example`, and `tests/` and verify `zipfile.ZipFile.testzip() is None`.
2. **Apply Code & Config Hardening:** Implement `database/db_config.py`, wire `app.py` (pre-import env load + `get_db_config`), update `database/backup_restore.py`, create narrowly scoped `.gitignore`, and update `.env.example`.
3. **Tests Required for Step A (Isolated Only — `get_db()` Blocked):**
   - `tests/test_webauthn_and_auth_security_isolated.py`:
     - Verify `clear=True` default (`DB_NAME=hubli_smart_waste_ai`, `APP_ENV` unset) still passes cleanly.
     - Verify `DB_NAME=practice_db`, `mysql`, `information_schema`, `performance_schema`, `sys` all raise `DatabaseConfigurationError`.
     - Verify `APP_ENV=staging` rejects `DB_NAME=hubli_smart_waste_ai`; `APP_ENV=development` rejects `DB_NAME=hubli_smart_waste_ai_staging`; invalid `APP_ENV` typo fails closed; explicit missing `ENV_FILE` fails closed.
     - Verify `load_project_environment()` runs before `backup_restore` import in `app.py` (preventing `.env` poisoning `.env.staging`).
   - `tests/test_database_backup_isolated.py`:
     - Verify existing tests (`test_01`–`test_07`) remain green.
     - Verify `backup_restore.get_db()` enforces `DatabaseConfigurationError` (no empty password bypass, blocks `practice_db`), outputs dynamic `database`/`app_env` JSON metadata, and produces non-colliding filenames under `database/backups/<app_env>/`.
   - Full Phase 1–2 isolated suite regression check (`get_db()` patched to raise `AssertionError`).

### Step B — Staging Environment & Empty Database Provisioning (**Operator + DBA**)
1. Operator provisions gitignored `.env.staging` manually.
2. DBA provisions empty local schema `hubli_smart_waste_ai_staging` (`hubli_smart_waste_ai` untouched).
3. **Tests Required for Step B:**
   - Launch dry config verification / app startup under `ENV_FILE=.env.staging` confirming sanitized log shows `env=staging database=hubli_smart_waste_ai_staging` (zero secrets printed).

### Step C — Staging Baseline Load & Windows Backup/Restore Verification (**DBA**)
1. Load baseline `schema.sql` -> `migration_complete.sql` into `hubli_smart_waste_ai_staging` using the staging-verified SQL stream (pre-checking `SELECT DATABASE() = 'hubli_smart_waste_ai_staging'`, stripping only dev `CREATE DATABASE`/`USE` lines in-stream, confirming zero `hubli_smart_waste_ai;` or `practice_db` occurrences).
2. Run `"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe" --defaults-extra-file="%TEMP%\..." --single-transaction --routines --triggers --hex-blob --result-file="scratch/staging_dumps/..." hubli_smart_waste_ai_staging` (BOM-free `.cnf`, `try/finally` cleanup).
3. **Tests Required for Step C:**
   - Verify dump UTF-8 encoding, `-- MySQL dump` header, `-- Dump completed on` footer, zero `USE \`hubli_smart_waste_ai\``/`practice_db`, and SHA-256 hash.
   - Verify gated staging rollback/restore into `hubli_smart_waste_ai_staging` restores exact table list (`SHOW TABLES;`) and row counts (`SELECT DATABASE() = 'hubli_smart_waste_ai_staging'` asserted before `DROP DATABASE`).

### Step D — Execute `P2-01D` Migrations & Target-Guarded Live Staging Suite
1. Execute `P2-01D` Tasks 1–5 strictly against `hubli_smart_waste_ai_staging`.
2. **Tests Required for Step D:**
   - Optional update of `tests/test_full_suite.py` (`SELECT DATABASE() == app.get_db_config()["database"]` guard before `SHOW TABLES` and `test_08` writes), then run `tests/test_full_suite.py` and `tests/test_phase1_ml.py` strictly against `ENV_FILE=.env.staging`.

---

## 4. Remaining Risks & Mitigations

| Remaining Risk | Severity | Operational Mitigation / Guard |
|---|---|---|
| Local MySQL `hubli_smart_waste_ai_staging` does not exist yet until DBA creates it | Medium (Expected) | Explicitly documented in Step B; `APP_ENV=staging` cleanly fails DB connection instead of writing to dev DB. |
| Operator invokes `app.py` without `ENV_FILE=.env.staging` while intending staging | Medium | Default `.env` keeps `APP_ENV=development` -> targets only dev `hubli_smart_waste_ai`; setting `APP_ENV=staging` without `DB_NAME=hubli_smart_waste_ai_staging` fails closed. |
| Live `tests/test_full_suite.py` unmodified prior to Step D fails on `SHOW TABLES FROM hubli_smart_waste_ai` if pointed at staging | Low | Isolated cleanly in Step D and prevented from touching dev unless `.env` is intentionally used; `SELECT DATABASE()` assertion closes false-pass risk once Step D applies. |
| External process/user runs `mysql.exe < database/schema.sql` manually bypassing the staging runner | High (Human Error) | Add clear warning header when Step D/P2-01D documents SQL runs; Step B/C staging setup restricts `mysql.exe` runs to DBA-reviewed commands with explicit target confirmation. |

---

## 5. Approval Gates Summary

1. **Gate 1 (Before Step A):** **Project Owner / Engineering Review** approves code changes in `database/db_config.py`, `app.py`, `database/backup_restore.py`, `.gitignore`, `.env.example`, and isolated unit tests (zero live DB/env modifications yet).
2. **Gate 2 (Before Steps B & C):** **DBA + Staging Owner** authorizes manual creation of gitignored `.env.staging`, creation of empty `hubli_smart_waste_ai_staging`, baseline schema stream execution, and Windows `mysqldump.exe` restore drill.
3. **Gate 3 (Before Step D):** Confirmed Step C restore drill + `P2-01D` approval gates (`Gate 1`–`Gate 3` of `P2-01D`) before applying `P2-01D` DDL/Python fixes or running live `tests/test_full_suite.py` on `hubli_smart_waste_ai_staging`.

---

## 6. Final Verdict

**`READY FOR IMPLEMENTATION`** — All six safety review defects identified in [`docs/P2_01F_INDEPENDENT_SAFETY_REVIEW.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01F_INDEPENDENT_SAFETY_REVIEW.md) have been resolved in the revised [`docs/P2_01F_STAGING_ISOLATION_PREPARATION_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01F_STAGING_ISOLATION_PREPARATION_PLAN.md). Implementation may begin strictly at **Step A** only after explicit **Gate 1 approval**.
