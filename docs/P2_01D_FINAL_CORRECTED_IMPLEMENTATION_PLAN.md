# Hubballi Smart Waste AI — P2-01D Final Corrected MySQL Migration & Application Fix Plan

**Plan ID:** `P2-01D`  
**Date:** 2026-12-05 (`23:21 IST`)  
**Source Documents Consolidated:**
1. [`docs/P2_01A_MYSQL_MIGRATION_COMPATIBILITY_AUDIT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01A_MYSQL_MIGRATION_COMPATIBILITY_AUDIT.md)
2. [`docs/P2_01B_DDL_CORRECTION_SPECIFICATION.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01B_DDL_CORRECTION_SPECIFICATION.md)
3. [`docs/P2_01C_CORRECTION_SPECIFICATION_VALIDATION.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01C_CORRECTION_SPECIFICATION_VALIDATION.md)

**Mode:** Strictly Read-Only Specification (Zero code, SQL, config, or test edits; zero database/`practice_db`/Redis connections; zero SQL, test, or migration executions)  
**Target Documentation Path:** [`docs/P2_01D_FINAL_CORRECTED_IMPLEMENTATION_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01D_FINAL_CORRECTED_IMPLEMENTATION_PLAN.md)

> [!IMPORTANT]
> **EXECUTION HOLD — EXPLICIT APPROVAL REQUIRED BEFORE TASK 1:**  
> This document is the final reviewed specification baseline. **No SQL script, Python module, user credential, or database has been modified.** Execution must follow the separated SQL-first, Python-second order below and wait at each approval gate. Never touch `practice_db`.

---

## 1. Synthesis of `P2-01A`, `P2-01B`, and `P2-01C`

| Document | Core Contribution | Key Outcomes Incorporated into `P2-01D` |
|---|---|---|
| **`P2-01A` Compatibility Audit** | Audited [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql), [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql), [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py), [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py), and [`services/webauthn_auth.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py). | Identified 2 HIGH runtime schema mismatches (`A-01` missing ML columns, `A-02` missing `'In Progress'` status), idempotency bug (`A-03`), WebAuthn `_ci` collation (`A-04`), missing `users.is_active` (`A-05`), missing `CREATE DATABASE` guard (`A-06`), repository gaps (`A-07`, `A-08`), environmental/operational notes (`A-09`–`A-11`), and live staging uncertainties (`A-12`, `A-13`). |
| **`P2-01B` DDL & Repo Specification** | Drafted concrete SQL/Python review snippets, separated staging pass order, backup requirements, and rollback strategy. | Defined additive `INFORMATION_SCHEMA` DDL patterns (`A-01`, `A-02`, `A-05`), `WHERE NOT EXISTS` seed guards (`A-03`), `ascii_bin` key sizing (`A-04`), `IntegrityError -> 409` handling (`A-07`), and pre-migration snapshot checklist. |
| **`P2-01C` Independent Validation** | Cross-checked every `P2-01A`/`P2-01B` claim line-by-line against actual Python wiring, MySQL 8.0 rules, and project scope. | **Caught & corrected 5 items in `P2-01B`:** (1) `OR %s = 0` rollback bug + unwired `_execute_rowcount` in `A-07`; (2) missing `INFORMATION_SCHEMA` guards on upgrade `ALTER TABLE` in `A-04`; (3) clarified `schema.sql` dependency in `A-06`; (4) `'Resolved'` ENUM index-shift & numeric-ENUM pre-check in `A-02`; (5) excluded automated `A-11` password rotation/account deletion as out of scope. |

---

## 2. Validation Corrections Incorporated (`A-07`, `A-04`, `A-06`, `A-02`, `A-11`)

### 2.1 `A-07`: `update_sign_count_and_last_used()` Monotonic Guard & `_transaction_fn` Wiring
- **Flaws Eliminated from `P2-01B`:**
  1. Removed `OR %s = 0` from the `WHERE` clause (which allowed overwriting a positive stored `sign_count` back to `0`).
  2. Removed reliance on `self._execute_rowcount`, which is `None` in production wiring ([`app.py#L193-L198`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L193-L198) injects `query_one_fn`, `query_all_fn`, `execute_fn`, and `transaction_fn=execute_in_transaction`, leaving `execute_rowcount_fn=None`).
- **Validated Behavior:**
  - Use SQL condition:
    ```sql
    UPDATE user_webauthn_credentials
    SET sign_count = %s, last_used_at = %s
    WHERE credential_id = %s AND (sign_count = 0 OR sign_count < %s)
    ```
  - **Zero-Counter Compatibility (`0 -> 0`):** When stored `sign_count == 0` and authenticator (e.g., Windows Hello / platform authenticator) sends `new_sign_count == 0`, `(sign_count = 0 OR sign_count < 0)` evaluates to `TRUE`, permitting Windows Hello authentication cleanly.
  - **Positive-Counter Protection (`> 0 -> 0` or `k -> <= k`):** When stored `sign_count > 0` (e.g., `5`), `sign_count = 0` is `FALSE`, so both `5 -> 0` and `5 -> 3` evaluate to `FALSE` and update zero rows.
  - **Affected-Row Verification Architecture (Matching [`services/webauthn_auth.py#L418-L430`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L418-L430)):**
    1. When `self._transaction_fn is not None` (standard live wiring from [`app.py#L197`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L197)), execute inside `self._transaction_fn(_update_counter_tx)` which inspects `cur` inside [`execute_in_transaction()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L365-L382):
       - Issue `SELECT sign_count FROM user_webauthn_credentials WHERE credential_id = %s FOR UPDATE` first (or inspect `cur.rowcount` when `cnt > 0`) — crucially, if `stored_sign_count == 0 and cnt == 0` within the **same UTC second** (`TIMESTAMP` 1-second precision), MySQL `UPDATE` without `CLIENT_FOUND_ROWS` can report `cur.rowcount == 0` even when `0 -> 0` matched; locking/reading or gating rollback check with `cnt > 0` prevents false failures on rapid back-to-back Windows Hello assertions while strictly raising `WebAuthnServiceError("SIGN_COUNTER_ROLLBACK", 401, ...)` whenever a positive stored counter rollback occurs (`stored > 0 and (cnt == 0 or cnt <= stored)`).
    2. Else if `self._execute_rowcount is not None`, inspect returned rowcount for `cnt > 0`.
    3. Else fall back to `self._execute(update_sql, (cnt, used_utc, credential_id, cnt))` so unit tests that inject only `execute_fn` keep full SQL-level monotonic enforcement without failing.

### 2.2 `A-04`: Guarded `INFORMATION_SCHEMA` Collation Upgrade & Required Pre-Checks
- **Do NOT Assume `ALTER TABLE` Is Idempotent:** Running bare `ALTER TABLE ... MODIFY COLUMN ... CHARACTER SET ascii COLLATE ascii_bin` against already-migrated tables or nonexistent tables triggers unnecessary metadata/table locks or fails with `Error 1146`.
- **Mandatory Staging Read-Only Pre-Checks:**
  1. Non-ASCII byte check (`REGEXP '[^ -~]'` / byte inspection) on `credential_id` and `challenge_id` to prevent MySQL Error `1366`.
  2. Length check (`MAX(CHAR_LENGTH(credential_id)) <= 512`, `MAX(CHAR_LENGTH(challenge_id)) <= 64`).
  3. Binary vs case-insensitive distinctness check (`COUNT(DISTINCT BINARY credential_id)` vs `COUNT(DISTINCT credential_id)` and same for `challenge_id`) to characterize existing key uniqueness state before converting `_ci` to `ascii_bin`.
- **Mandatory Guard Conditions for Upgrade SQL:** Guard via `INFORMATION_SCHEMA.COLUMNS` verifying BOTH `TABLE_SCHEMA = DATABASE()`/`TABLE_NAME`/`COLUMN_NAME` existence AND `(CHARACTER_SET_NAME <> 'ascii' OR COLLATION_NAME <> 'ascii_bin')` before preparing `ALTER TABLE ... MODIFY COLUMN`.

### 2.3 `A-06`: `schema.sql` Prerequisite Relationship
- [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) is an **incremental upgrade/module migration**, NOT a standalone fresh-install script:
  - [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) defines the 5 base tables (`garbage_reports`, `shops`, `residential_streets`, `violation_records`, `green_spaces`).
  - `migration_complete.sql` alters `garbage_reports` (`lines 55–112`), seeds/updates `garbage_reports` (`line 208`), and declares `FOREIGN KEY (report_id) REFERENCES garbage_reports(report_id)` on `cleanup_tasks` (`line 126`) and `complaint_feedback` (`line 153`).
- Adding `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;` prevents Error `1049`, **but `schema.sql` MUST still execute before `migration_complete.sql`** on empty MySQL instances unless a canonical `CREATE TABLE IF NOT EXISTS garbage_reports (...)` baseline definition is also verified/present.

### 2.4 `A-02`: `ENUM` Pre-Inspection & `'Resolved'` Preservation
- Before executing `ALTER TABLE garbage_reports MODIFY COLUMN status ENUM(...)`:
  1. Run `SELECT DISTINCT status FROM garbage_reports;` on target DB to confirm zero unexpected/drifted strings exist (which would fail strict mode or truncate).
  2. Search SQL/ORM/reporting usage for numeric `ENUM` ordinal indexing (e.g., `ORDER BY status`, `status + 0`, `status = 4`) because inserting `'In Progress'` between `'Cleaning Assigned'` and `'Resolved'` (`ENUM('Reported','Under Review','Cleaning Assigned','In Progress','Resolved')`) shifts `'Resolved'` from ordinal index `4` to `5`.
  3. Confirm string-based `status = 'Resolved'` reads/updates across Python/JS remain 100% preserved and existing `'Resolved'` rows map cleanly by string value.

### 2.5 `A-11`: Exclusion of Automated Account/Password Modifications
- Automated demo-account password rotation or account deletion is **explicitly excluded** from all migration SQL and Python tasks to honor project constraints (*"No account/password changes"*, *"Existing user records and credentials preserved"*). Retained solely as an optional operator note for external production hardening outside this codebase change plan.

---

## 3. Final Work Classification Matrix

| Bucket | Finding IDs | Included Scope |
|---|---|---|
| **A. Confirmed Defects Requiring Correction** | **`A-01`**, **`A-02`**, **`A-03`**, **`A-04`**, **`A-05`**, **`A-06`**, **`A-07`**, **`A-08` (Part 1)** | • `A-01`: Add 4 missing ML columns to `garbage_reports` (`category_confidence`, `priority_confidence`, `duplicate_of_report_id`, `duplicate_similarity_score`).<br>• `A-02`: Add `'In Progress'` to `garbage_reports.status` `ENUM`.<br>• `A-03`: Replace non-idempotent `INSERT IGNORE INTO drainage_reports` with `WHERE NOT EXISTS` seed guard.<br>• `A-04`: Enforce `CHARACTER SET ascii COLLATE ascii_bin` on `credential_id` and `challenge_id` (both `CREATE TABLE IF NOT EXISTS` and guarded `INFORMATION_SCHEMA` `ALTER TABLE`).<br>• `A-05`: Add `users.is_active BOOLEAN NOT NULL DEFAULT TRUE` (SQL) + select/enforce `is_active` in `MySqlWebAuthnRepository`, `login()`, `quick_login()` (Python).<br>• `A-06`: Add `CREATE DATABASE IF NOT EXISTS` and explicit `schema.sql` prerequisite header to `migration_complete.sql`.<br>• `A-07`: Catch MySQL duplicate `IntegrityError` (`1062` -> `409`) in `create_credential()` + monotonic `(sign_count = 0 OR sign_count < %s)` guard via `_transaction_fn` in `update_sign_count_and_last_used()`.<br>• `A-08` (Part 1): Align `database/backup_restore.py` `get_db()` credential handling with `app.get_db_config()` (remove blank `DB_PASSWORD` default). |
| **B. Potential Improvements (Deferred — Separate Approval)** | **`A-08` (Part 2)**, **`A-09`**, **`A-10`** | • `A-08` (Part 2): Foreign keys (`assigned_staff_id` on `garbage_reports` & `cleanup_tasks`, self-FK `duplicate_of_report_id`) + explicit `ENGINE=InnoDB` clauses.<br>• `A-09`: Drop legacy coordinate `DEFAULT`s (`15.3533, 75.1384` / `15.3647, 75.1240`) and replace sequential `HBL-2026-00<id>` backfill with non-sequential format for remaining `tracking_code IS NULL` rows.<br>• `A-10` (Part 1): Standardize UTC session `time_zone = '+00:00'` / `DATETIME` alignment.<br>• `A-10` (Part 2 — Optional Maintenance): Periodic cleanup of expired `webauthn_challenges` / historical `audit_logs`. |
| **C. Live-Environment Verification (Staging Gate Only)** | **`A-12`**, **`A-13`** | • Live MySQL schema drift (`SHOW TABLES`, `SHOW CREATE TABLE`, `SHOW COLUMNS`).<br>• Strict SQL mode (`@@sql_mode` including `STRICT_TRANS_TABLES`).<br>• Actual data compatibility (`SELECT DISTINCT status`, `A-12` duplicate/dirty `tracking_code` check, `A-04` ASCII/length/casing probe, orphan staff-ID probe).<br>• InnoDB row-locking concurrency test for atomic `consume_challenge()`. |
| **D. Excluded (Out of Scope)** | **`A-11`**, Unapproved Scope | • Automated password rotation or deletion of seeded demo `users` accounts (`A-11`).<br>• Unapproved schema additions (`docs/DRAINAGE_MODULE_SCHEMA_PROPOSAL.md`, Redis persistence refactors).<br>• Any edits to auth/CSRF rules, WebAuthn ceremony policy, the 40 Hubballi localities, or Dharwad exclusions. |

---

## 4. Exact Implementation Order (SQL and Python Strictly Separated)

> [!NOTE]
> **Critical Ordering Rule:** SQL and Python tasks MUST stay cleanly separated in distinct commits/steps. In particular, **`Task 2` (`A-05` SQL DDL adding `users.is_active`) MUST complete and be verified before `Task 3` (`A-05` Python `SELECT ..., is_active`) executes**, otherwise `SELECT ... is_active` raises MySQL Error `1054` (`Unknown column 'is_active'`).

### Task 1 — Pre-Change Inspection & Backup Snapshot (**READ-ONLY Staging Checks + Local Backup Archive**)
- **Type:** Verification & Backup Prerequisite (No source/SQL edits).
- **Targets Inspected / Backed Up:**
  - Database: Staging `hubli_smart_waste_ai` (**NEVER `practice_db`**).
  - Workspace Files Archived: `database/schema.sql`, `database/migration_complete.sql`, `database/backup_restore.py`, `app.py`, `services/webauthn_auth.py`, `tests/`.
- **Actions Specified:**
  1. Execute read-only staging SQL probes (`SHOW TABLES;`, `SELECT @@sql_mode;`, `SHOW COLUMNS FROM garbage_reports;`, `SHOW FULL COLUMNS FROM user_webauthn_credentials;`, `SELECT DISTINCT status FROM garbage_reports;`, `A-12` `tracking_code` duplicate/null probe, `A-04` ASCII/length/distinctness probe).
  2. Export logical staging DB dump (`mysqldump --single-transaction --routines --triggers hubli_smart_waste_ai > pre_p201_staging.sql`).
  3. Create pre-edit source ZIP archive and verify `zipfile.ZipFile.testzip() is None`.
- **Dependencies:** None (**Recommended First Implementation Task**).
- **Backup Requirement:** This task *creates* the verified DB dump and source ZIP archive.
- **Regression Tests:** N/A (read-only snapshot).
- **Rollback Method:** N/A (zero changes applied).
- **Approval Required:** **Project Owner + DBA Approval** (read-only access to staging `hubli_smart_waste_ai`).

---

### Task 2 — SQL Schema & Seed Corrections (**SQL FILES ONLY — `A-06`, `A-01`, `A-02`, `A-03`, `A-04`, `A-05 SQL Half`**)
- **Type:** SQL / DDL & Seed DML Only (Zero Python changes).
- **Files Affected:**
  - [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) (optional baseline alignment if `schema.sql` is also run on greenfield setups; ensure `schema.sql` & `migration_complete.sql` stay mutually consistent)
  - [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql)
- **Exact SQL Objects & Proposed Changes:**
  1. **`A-06` (`migration_complete.sql#L1-L7`):** Prepend `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;` before `USE hubli_smart_waste_ai;` and document explicitly that `schema.sql` must run first on fresh databases (or guard missing base `garbage_reports` pre-check).
  2. **`A-01` (`garbage_reports`):** Add four `INFORMATION_SCHEMA.COLUMNS`-guarded `ALTER TABLE garbage_reports ADD COLUMN ...` statements for `category_confidence DECIMAL(5,2) NULL DEFAULT NULL`, `priority_confidence DECIMAL(5,2) NULL DEFAULT NULL`, `duplicate_of_report_id INT NULL DEFAULT NULL`, and `duplicate_similarity_score DECIMAL(5,4) NULL DEFAULT NULL`.
  3. **`A-02` (`garbage_reports.status`):** Guard via `INFORMATION_SCHEMA.COLUMNS` (`COLUMN_TYPE NOT LIKE '%''In Progress''%'`) to run `ALTER TABLE garbage_reports MODIFY COLUMN status ENUM('Reported','Under Review','Cleaning Assigned','In Progress','Resolved') DEFAULT 'Reported'`, strictly conditional on Task 1 confirming zero unlisted statuses and zero ordinal `status + 0` usage, preserving all existing `'Resolved'` rows.
  4. **`A-03` (`drainage_reports` seed lines `#L203-L205`):** Replace `INSERT IGNORE INTO drainage_reports ...` with `INSERT INTO drainage_reports (...) SELECT ... WHERE NOT EXISTS (SELECT 1 FROM drainage_reports WHERE reporter_name = ... AND location = ... AND area = ...);`.
  5. **`A-04` (`user_webauthn_credentials.credential_id`, `webauthn_challenges.challenge_id`):** Update `CREATE TABLE IF NOT EXISTS` columns (`#L216`, `#L234`) to `CHARACTER SET ascii COLLATE ascii_bin`, AND append `INFORMATION_SCHEMA.TABLES` + `INFORMATION_SCHEMA.COLUMNS` (`CHARACTER_SET_NAME <> 'ascii' OR COLLATION_NAME <> 'ascii_bin'`) guarded `ALTER TABLE ... MODIFY COLUMN` upgrade statements (conditional on Task 1 ASCII/length pre-check passing).
  6. **`A-05` SQL Half (`users` `#L9-L19`):** Include `is_active BOOLEAN NOT NULL DEFAULT TRUE` in `CREATE TABLE IF NOT EXISTS users` AND add `INFORMATION_SCHEMA.COLUMNS`-guarded `ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE AFTER role`.
- **Dependencies:** Depends strictly on **Task 1** completion (verified staging probes + verified `mysqldump` & ZIP backup).
- **Backup Requirement:** Task 1 verified `mysqldump` + ZIP archive of `database/`.
- **Regression Tests:** Static SQL inspection + staging schema checks (`SHOW COLUMNS FROM garbage_reports;`, `SHOW COLUMNS FROM users LIKE 'is_active';`, `SHOW FULL COLUMNS FROM user_webauthn_credentials;`, double-run idempotency count check on `drainage_reports`).
- **Rollback Method:** Restore staging database from Task 1 `pre_p201_staging.sql`; restore SQL files from Task 1 ZIP archive. (Additive nullable columns `A-01` and `is_active DEFAULT TRUE` `A-05` remain backward-compatible with pre-edit Python if only DB code rollback is needed.)
- **Approval Required:** **Explicit DBA Approval + Project Owner Approval**.

---

### Task 3 — Python Repository, Auth Active-Check & Backup Credential Fixes (**PYTHON FILES ONLY — `A-05 Python Half`, `A-07`, `A-08 Part 1`**)
- **Type:** Python Application Logic Only (Zero SQL edits; must remain separate from Task 2).
- **Files Affected:**
  - [`services/webauthn_auth.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py)
  - [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py)
  - [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py)
  - Targeted unit tests in [`tests/test_webauthn_and_auth_security_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py) and [`tests/test_database_backup_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py)
- **Exact Functions & Proposed Changes:**
  1. **`A-05` Python Half — [`MySqlWebAuthnRepository.find_user_by_username()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L456-L461) & [`find_user_by_id()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L463-L468):**
     - Extend `SELECT` field list to include `is_active` (`SELECT user_id, username, full_name, role, locality, password_hash, is_active FROM users WHERE ...`). Retain defensive `row.get("is_active", True)` in `UserAccount.from_row()`.
  2. **`A-05` Python Half — [`app.login()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L3176-L3240) & [`app.quick_login()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L3270-L3294):**
     - In `login()`, verify `bool(user.get("is_active", True))` alongside password check; failed checks fall into the exact existing rate-limited generic `"Invalid username or password"` (`401`) anti-enumeration path.
     - In `quick_login()`, when `ENABLE_DEMO_QUICK_LOGIN` is enabled, reject `not bool(user.get("is_active", True))` cleanly with `403` / login redirect while preserving default-off behavior and `admin` lockout.
  3. **`A-07` — [`MySqlWebAuthnRepository.create_credential()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L550-L572):**
     - Wrap `self._execute("INSERT INTO user_webauthn_credentials ...")` in `try/except`; if `getattr(exc, "errno", None) == 1062` (or `"Duplicate entry"` on integrity error), raise `WebAuthnServiceError("CREDENTIAL_ALREADY_REGISTERED", 409, "Credential ID already registered.") from None`.
  4. **`A-07` — [`MySqlWebAuthnRepository.update_sign_count_and_last_used()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L605-L609):**
     - Implement monotonic SQL `WHERE credential_id = %s AND (sign_count = 0 OR sign_count < %s)` executed through `self._transaction_fn` (when present, matching `app.py#L197`), validating stored vs incoming counter without breaking Windows Hello `0 -> 0` or `execute_fn`-only unit mocks (never depending on unwired `self._execute_rowcount`).
  5. **`A-08` Part 1 — [`database/backup_restore.py#L23-L29`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L23-L29) (`get_db()`):**
     - Fail closed when `DB_PASSWORD` is missing, whitespace-only, or placeholder, matching `app.get_db_config()` policy; preserve `DatabaseBackupError` sanitization in `backup_database()`.
- **Dependencies:** **`A-05` Python changes (`SELECT is_active`) strictly depend on Task 2 (`users.is_active` column) already existing in target MySQL.** (`A-07` and `A-08` Part 1 have no extra SQL prerequisite beyond existing `UNIQUE(credential_id)` and `.env` DB config.)
- **Backup Requirement:** Pre-edit ZIP backup of `app.py`, `services/webauthn_auth.py`, `database/backup_restore.py`, and modified tests verified with `zipfile.ZipFile.testzip() is None`.
- **Regression Tests:** Full isolated suite (Task 4), adding isolated tests covering: `is_active=False` on `login()`, `quick_login()`, `api_step_up_password()`, and WebAuthn login; `create_credential()` duplicate `1062 -> 409`; `update_sign_count_and_last_used()` `0 -> 0` pass, `5 -> 0` rollback reject, `5 -> 3` stale reject, `5 -> 6` advance; and `backup_restore.get_db()` blank-password failure.
- **Rollback Method:** Restore `app.py`, `services/webauthn_auth.py`, and `database/backup_restore.py` directly from pre-edit ZIP backup; Task 2 DDL (`DEFAULT TRUE`, nullable ML columns, expanded `ENUM`) stays compatible with rolled-back code.
- **Approval Required:** **Project Owner / Engineering Review Approval** (must follow DBA confirmation of Task 2 on target environments).

---

### Task 4 — Isolated Regression Verification Gate (**ZERO DB / ZERO REDIS**)
- **Type:** Automated Verification Gate (`get_db()` mocked/blocked).
- **Files Executed:**
  - [`tests/test_webauthn_and_auth_security_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py)
  - [`tests/test_auth_captcha_and_confirmation_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_auth_captcha_and_confirmation_isolated.py)
  - [`tests/test_login_rate_limiting_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_login_rate_limiting_isolated.py)
  - [`tests/test_database_backup_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py)
  - [`tests/test_phase1_ml.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_phase1_ml.py) (mocked/isolated checks)
  - All Phase 1–2 isolated suites (`test_phase1_data_integrity_isolated.py`, `test_tracking_enumeration_isolated.py`, `test_reporter_privacy_isolated.py`, `test_description_validation_isolated.py`, `test_upload_limit_413_isolated.py`, `test_error_sanitization_isolated.py`, `test_drainage_isolated.py`, `test_municipal_operations_isolated.py`, `test_fleet_areas_isolated.py`, `test_gps_telemetry_isolated.py`, `test_live_monitoring_isolated.py`, `test_driver_privacy_isolated.py`, `test_redis_persistence_isolated.py`).
- **Dependencies:** Task 3 Python edits complete.
- **Rollback Method:** Halt promotion to Task 5 if any test fails; revert Task 3 changes from ZIP snapshot if needed.
- **Approval Required:** **Project Owner Gate Check** before staging live execution.

---

### Task 5 — Live Staging Verification Gate (`A-13` on `hubli_smart_waste_ai` ONLY)
- **Type:** Live Staging Integration & Concurrency Verification (**NEVER `practice_db`**).
- **Actions Specified:**
  1. Confirm `.env` points exclusively to isolated staging `DB_NAME=hubli_smart_waste_ai`.
  2. Run [`tests/test_full_suite.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_full_suite.py) and live paths in [`tests/test_phase1_ml.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_phase1_ml.py) verifying `POST /report` ML columns (`A-01`), `POST /staff/update/<task_id>` with `'In Progress'` (`A-02`), and `backup_database()` (`A-08`).
  3. Execute multi-threaded InnoDB concurrency probe against `consume_challenge()` verifying exactly 1 winner and atomic rollback under strict SQL mode (`A-13`).
  4. Verify WebAuthn case-distinct credential IDs (`A-04`), duplicate `1062 -> 409`, Windows Hello `0 -> 0`, and positive counter rollback prevention (`A-07`).
- **Dependencies:** Tasks 1, 2, 3, and 4 all passed cleanly.
- **Rollback Method:** Restore staging DB from Task 1 `pre_p201_staging.sql`; restore code from Task 1/3 ZIP archive.
- **Approval Required:** **DBA + Staging Environment Owner Approval**.

---

### Task 6 — Optional / Deferred Hygiene Pass (`A-08 Part 2`, `A-09`, `A-10` — Separate Future Approval)
- **Type:** Deferred Improvements Only (Do NOT bundle into Tasks 2–5).
- **Scope:**
  - `A-08` Part 2: Orphan `assigned_staff_id` / `duplicate_of_report_id` audit -> `ON DELETE SET NULL` FKs + explicit `ENGINE=InnoDB`.
  - `A-09`: Replace legacy coordinate `DEFAULT`s (`15.3533, 75.1384` / `15.3647, 75.1240`) with `NULL`, and non-sequential `tracking_code` backfill (`WHERE tracking_code IS NULL`).
  - `A-10`: Standardize session `SET time_zone = '+00:00'` and schedule expired `webauthn_challenges` pruning.
- **Approval Required:** **Separate Future DBA + Project Owner Approval** after Task 5 passes cleanly.

---

## 5. Security & Functional Preservation Guarantees

Every change in Tasks 2–3 explicitly preserves the following baseline invariants verified in code:

1. **Login & Quick-Login Behavior ([`app.py#L3174-L3294`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L3174-L3294)):** CAPTCHA validation runs before credential checks; rate-limiting (`429` + `Retry-After`) remains unchanged; `quick_login` stays disabled (`403`) by default (`ENABLE_DEMO_QUICK_LOGIN=False`) with admin shortcut permanently prohibited (`ALLOW_ADMIN_DEMO_QUICK_LOGIN=False`).
2. **Uniform Anti-Enumeration Responses:** Inactive accounts (`is_active=False`) rejected in `login()` return the identical `401` `"Invalid username or password"` HTML/JSON response as unknown usernames or wrong passwords—never leaking account existence or deactivation status.
3. **CSRF Protection:** Cookie-bound session establishment (`_establish_authenticated_session()`), token rotation, and existing `@csrf`/before-request CSRF enforcement remain completely untouched.
4. **WebAuthn Challenge Atomic Consumption ([`services/webauthn_auth.py#L488-L548`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L488-L548)):** Single-connection transaction `UPDATE ... WHERE challenge_id = %s AND consumed = FALSE` (`cur.rowcount == 1`) + strict `ATOMIC_CONSUME_UNSUPPORTED` fail-closed design remains untouched. `ascii_bin` (`A-04`) eliminates `_ci` ambiguity on challenge lookups.
5. **Windows Hello Zero-Counter Compatibility:** Verified at both layers—[`verify_authentication_response()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L1027-L1035) and `(sign_count = 0 OR sign_count < %s)` SQL update—allowing repeated `0 -> 0` platform logins while rejecting any rollback from positive stored counters (`stored > 0 -> 0` or `stored >= new > 0`).
6. **Session & Authorization Behavior:** Session payload, RBAC decorators, Issue 3 tracking-code access protection, Issue 4 reporter-name masking, Issue 5 5-char description rule, Issue 6 16 MB `413` handling, Issue 7 sanitized error handlers, all **40 Hubballi localities**, and **Dharwad exclusions** are untouched.
7. **Existing User Records & Credentials:** `users.is_active` defaults to `TRUE`, preserving all existing citizen, shopkeeper, resident, staff, and admin user accounts, passkeys (`user_webauthn_credentials`), and password hashes (`A-11` automated password/account changes excluded).

---

## 6. Explicit Approval Gates Summary

| Gate | Trigger Point | Approvers Required | Must Be Satisfied Before Next Step |
|---|---|---|---|
| **Gate 0 (Current Hold)** | Before **Task 1** | **Project Owner + DBA** | Written sign-off on this `P2-01D` plan and authorization to inspect staging `hubli_smart_waste_ai` (read-only) and take snapshot backups. |
| **Gate 1 (SQL Release)** | After **Task 1**, before **Task 2** | **DBA + Project Owner** | Task 1 staging probe outputs reviewed (`DISTINCT status`, `A-12` uniqueness, `A-04` ASCII/length); `pre_p201_staging.sql` dump and `testzip()`-verified ZIP backup confirmed. |
| **Gate 2 (Python Release)** | After **Task 2**, before **Task 3** | **Project Owner / Reviewer** | Staging `SHOW COLUMNS` confirms `users.is_active`, 4 ML columns on `garbage_reports`, `'In Progress'` ENUM, and `ascii_bin` collations exist cleanly. |
| **Gate 3 (Staging Execution)** | After **Tasks 3 & 4**, before **Task 5** | **DBA + Staging Owner** | Task 4 isolated regression tests pass 100% with zero skipped assertions or DB leaks; pre-staging code ZIP verified. |
| **Gate 4 (Optional Hygiene)** | After **Task 5**, before **Task 6** | **Separate DBA + Project Owner Approval** | Task 5 live `hubli_smart_waste_ai` tests pass; separate orphan/FK impact sign-off granted. |

---

## 7. Items Deferred or Excluded

- **Deferred (`Task 6` — Separate Approval):** `A-08` Part 2 foreign keys & `ENGINE=InnoDB`, `A-09` `NULL` coordinate defaults & random backfill for `tracking_code IS NULL`, `A-10` UTC `time_zone` & expired challenge pruning.
- **Excluded Permanently from This Plan:** Automated demo-account removal or password modification (`A-11`), unapproved schema proposals (`DRAINAGE_MODULE_SCHEMA_PROPOSAL.md`, Redis architecture changes), `practice_db` access, and any change to Hubballi localities/Dharwad exclusion rules.
