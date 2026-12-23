# Hubballi Smart Waste AI — P2-01B Proposed MySQL DDL & Repository Correction Specification

**Specification ID:** `P2-01B`  
**Date:** 2026-12-05 (`23:14 IST`)  
**Source Audit:** [`docs/P2_01A_MYSQL_MIGRATION_COMPATIBILITY_AUDIT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01A_MYSQL_MIGRATION_COMPATIBILITY_AUDIT.md)  
**Mode:** Strictly Read-Only Specification (No files modified; zero MySQL/Redis connections; zero SQL or test execution)  
**Target Documentation Path:** [`docs/P2_01B_DDL_CORRECTION_SPECIFICATION.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01B_DDL_CORRECTION_SPECIFICATION.md)

> [!IMPORTANT]
> **DESIGN & REVIEW SPECIFICATION ONLY:**  
> All SQL statements and Python snippets below are **review proposals** and have **NOT** been applied to `database/schema.sql`, `database/migration_complete.sql`, `app.py`, `services/webauthn_auth.py`, or any database (`hubli_smart_waste_ai` / `practice_db`). Implementation requires explicit DBA and project-owner sign-off.

---

## 1. Correction Summary Matrix (SQL/DDL vs. Python Separation)

| Finding | Layer(s) Affected | Severity | Requires DBA Approval? | Execution Window |
|---|---|---|---|---|
| **A-01** Missing 4 ML columns on `garbage_reports` | **SQL / DDL** | **HIGH** | Yes | Stage 1 Pre-Staging SQL |
| **A-02** Missing `'In Progress'` in `garbage_reports.status` `ENUM` | **SQL / DDL** (+ existing row pre-check) | **HIGH** | Yes | Stage 1 Pre-Staging SQL |
| **A-03** Non-idempotent `INSERT IGNORE INTO drainage_reports` seed | **SQL / Seed DML** | **MEDIUM** | Yes | Stage 1 Pre-Staging SQL |
| **A-04** `_ci` collation & 2,048B key on `credential_id` / `challenge_id` | **SQL / DDL** (+ collision pre-check) | **MEDIUM** | Yes | Stage 1 Pre-Staging SQL |
| **A-05** Missing `users.is_active` + auth query/enforcement updates | **SQL / DDL + Python Application** | **MEDIUM** | Yes (for DDL) | Stage 2 Coupled App + SQL |
| **A-06** Missing `CREATE DATABASE IF NOT EXISTS` / fresh-init guard | **SQL / DDL** | **MEDIUM** | Yes | Stage 1 Pre-Staging SQL |
| **A-07** Missing `IntegrityError -> 409` & atomic/monotonic `sign_count` update | **Python Application** (+ optional tx ordering) | **MEDIUM** | No (App logic only) | Stage 2 Coupled App |
| **A-08** Missing FKs (`assigned_staff_id`, `duplicate_of_report_id`) & `backup_restore.py` alignment | **SQL / DDL (Optional Stage 3)** + **Python Utility** | **MEDIUM** | Yes (for FKs) | Separate Hygiene Pass |
| **A-09** Legacy coordinate column `DEFAULT`s & predictable `HBL-2026-00<id>` backfill | **SQL / DDL + Seed/Backfill** | **LOW** | Yes | Stage 1 / Hygiene |
| **A-10** `TIMESTAMP` vs `DATETIME` UTC drift & unpruned expired challenges | **SQL / DDL + Python Session TZ / Cleanup** | **LOW** | Yes (if changing DDL) | Separate Hygiene Pass |
| **A-11** Shared `Password@123` hash across 6 demo accounts | **SQL / Seed Operational Hygiene** | **LOW** | Yes | Staging Security Hygiene |
| **A-12** Existing dirty/duplicate `tracking_code` collision on `ADD UNIQUE` | **SQL Pre-Check** | **MEDIUM** | Yes | Pre-Migration Check |
| **A-13** Live MySQL 8.0 strict mode, InnoDB locking & schema drift | **Live Verification Protocol** | **HIGH** | Yes (DBA access) | Stage 4 Live Staging Verification |

---

## 2. Detailed Correction Specifications (`A-01` through `A-13`)

### Finding `A-01`: Missing Phase-1 ML Columns on `garbage_reports` (**HIGH — SQL/DDL**)
1. **Existing SQL / Python Behavior:** [`submit_report()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L840-L850) inserts `category_confidence`, `priority_confidence`, `duplicate_of_report_id`, and `duplicate_similarity_score` into `garbage_reports`, and `public_track()` (`app.py#L1048`) reads `duplicate_of_report_id`. Neither [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) nor [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) defines any of these 4 columns.
2. **Exact Problem:** Executing `POST /report` against a migrated database triggers MySQL Error `1054 (42S22): Unknown column 'category_confidence' in 'field list'` (`HTTP 500`).
3. **Proposed Correction:** Add four idempotent `INFORMATION_SCHEMA.COLUMNS`-guarded `ALTER TABLE garbage_reports ADD COLUMN ...` blocks in `migration_complete.sql` (or an additive pre-staging migration script).
4. **Proposed SQL Review Example:**
```sql
-- REVIEW PROPOSAL ONLY — DO NOT EXECUTE WITHOUT DBA APPROVAL
SET @dbname = DATABASE();
SET @tablename = 'garbage_reports';

SET @stmt = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=@dbname AND TABLE_NAME=@tablename AND COLUMN_NAME='category_confidence') > 0,
  'SELECT 1',
  'ALTER TABLE garbage_reports ADD COLUMN category_confidence DECIMAL(5,2) NULL DEFAULT NULL AFTER data_label'
));
PREPARE s FROM @stmt; EXECUTE s; DEALLOCATE PREPARE s;

SET @stmt = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=@dbname AND TABLE_NAME=@tablename AND COLUMN_NAME='priority_confidence') > 0,
  'SELECT 1',
  'ALTER TABLE garbage_reports ADD COLUMN priority_confidence DECIMAL(5,2) NULL DEFAULT NULL AFTER category_confidence'
));
PREPARE s FROM @stmt; EXECUTE s; DEALLOCATE PREPARE s;

SET @stmt = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=@dbname AND TABLE_NAME=@tablename AND COLUMN_NAME='duplicate_of_report_id') > 0,
  'SELECT 1',
  'ALTER TABLE garbage_reports ADD COLUMN duplicate_of_report_id INT NULL DEFAULT NULL AFTER priority_confidence'
));
PREPARE s FROM @stmt; EXECUTE s; DEALLOCATE PREPARE s;

SET @stmt = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=@dbname AND TABLE_NAME=@tablename AND COLUMN_NAME='duplicate_similarity_score') > 0,
  'SELECT 1',
  'ALTER TABLE garbage_reports ADD COLUMN duplicate_similarity_score DECIMAL(5,4) NULL DEFAULT NULL AFTER duplicate_of_report_id'
));
PREPARE s FROM @stmt; EXECUTE s; DEALLOCATE PREPARE s;
```
5. **Dependencies:** Requires `garbage_reports` to already exist (`schema.sql` executed or pre-existing table) and `A-06` active database (`DATABASE() IS NOT NULL`).
6. **Data-Loss & Compatibility Risks:** Low; purely additive nullable columns (`DECIMAL(5,2)` safely holds `0.00`–`100.00` percentage values from `ml/predictor.py`, and `DECIMAL(5,4)` safely holds `0.0000`–`1.0000` cosine scores).
7. **DBA Approval Required:** **Yes.**
8. **Safe Testing:** Verify existing [`test_phase1_ml.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_phase1_ml.py) isolated suite passes, then on approved staging run `SHOW COLUMNS FROM garbage_reports;` and `test_full_suite.py` (`test_05`/`test_06` report insertion & duplicate detection).

---

### Finding `A-02`: Missing `'In Progress'` Value in `garbage_reports.status` `ENUM` (**HIGH — SQL/DDL**)
1. **Existing SQL / Python Behavior:** `schema.sql#L11` creates `garbage_reports.status` as `ENUM('Reported','Under Review','Cleaning Assigned','Resolved') DEFAULT 'Reported'`. `migration_complete.sql` does not alter `status`. Meanwhile, [`staff_update_task()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1313) executes `UPDATE garbage_reports SET status = 'In Progress' WHERE report_id = %s`, and [`app.js`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/static/app.js#L1199) counts `'In Progress'`.
2. **Exact Problem:** Under MySQL 8.0 strict SQL mode, updating `garbage_reports.status` to `'In Progress'` throws MySQL Error `1265` (`Data truncated for column 'status'`), crashing staff cleanup task progression (`HTTP 500`).
3. **Proposed Correction:** Before modifying the `ENUM`, inspect distinct existing values in live `garbage_reports.status` so no unexpected legacy string is truncated or rejected; then append `'In Progress'` safely without removing or renaming any existing `ENUM` member.
4. **Proposed SQL Review Example:**
```sql
-- STEP 1 (Read-Only Pre-Check on Staging):
SELECT DISTINCT status FROM garbage_reports;

-- STEP 2 (REVIEW PROPOSAL ONLY — Guarded ENUM Expansion):
SET @has_in_progress = (
  SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'garbage_reports'
    AND COLUMN_NAME = 'status'
    AND COLUMN_TYPE LIKE '%''In Progress''%'
);
SET @stmt = IF(
  @has_in_progress > 0,
  'SELECT 1',
  'ALTER TABLE garbage_reports MODIFY COLUMN status ENUM(''Reported'',''Under Review'',''Cleaning Assigned'',''In Progress'',''Resolved'') DEFAULT ''Reported'''
);
PREPARE s FROM @stmt; EXECUTE s; DEALLOCATE PREPARE s;
```
5. **Dependencies:** Must verify existing `garbage_reports.status` values first; coordinate if any custom status values exist in live staging.
6. **Data-Loss & Compatibility Risks:** **HIGH if executed blindly on drifted data** — modifying an `ENUM` to exclude an unknown existing value triggers truncation/error in MySQL 8.0. Appending `'In Progress'` to the canonical 4 values while preserving order protects existing rows once pre-check confirms zero unexpected values.
7. **DBA Approval Required:** **Yes.**
8. **Safe Testing:** On staging DB post-migration, run `SHOW COLUMNS FROM garbage_reports LIKE 'status';` and execute `POST /staff/update/<task_id>` with `'In Progress'`, confirming status updates cleanly.

---

### Finding `A-03`: Non-Idempotent `INSERT IGNORE INTO drainage_reports` Seeding (**MEDIUM — SQL/DML**)
1. **Existing SQL Behavior:** [`migration_complete.sql#L203-L205`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L203-L205) uses `INSERT IGNORE INTO drainage_reports (...) VALUES ('Prakash Angadi', ...), ('Sunita Bidari', ...);` on a table whose only key is `AUTO_INCREMENT` PK `drainage_id`.
2. **Exact Problem:** Because `drainage_reports` has no `UNIQUE` key matching those fields, `INSERT IGNORE` ignores nothing and inserts 2 duplicate demonstration rows on every re-run.
3. **Proposed Correction:** Guard demo seed inserts with `WHERE NOT EXISTS (...)` (or only seed when `COUNT(*) = 0`), checking stable identifying attributes without adding invasive unique constraints to citizen reports (`drainage_reports` legitimately allows multiple citizens to report separate incidents in the same area).
4. **Proposed SQL Review Example:**
```sql
-- REVIEW PROPOSAL ONLY — Idempotent Demo Seed Pattern
INSERT INTO drainage_reports (reporter_name, location, area, latitude, longitude, severity, description, status)
SELECT 'Prakash Angadi', 'Underpass near Court Circle', 'Court Circle', 15.3510000, 75.1340000, 'Critical',
       'Heavy waterlogging due to plastic bags and debris clogging the stormwater drain.', 'Inspection Scheduled'
WHERE NOT EXISTS (
    SELECT 1 FROM drainage_reports
    WHERE reporter_name = 'Prakash Angadi' AND location = 'Underpass near Court Circle' AND area = 'Court Circle'
);

INSERT INTO drainage_reports (reporter_name, location, area, latitude, longitude, severity, description, status)
SELECT 'Sunita Bidari', 'Gokul Road near 3rd Cross Drain', 'Gokul Road', 15.3590000, 75.0980000, 'High',
       'Commercial packaging waste overflowing into municipal storm drain.', 'Reported'
WHERE NOT EXISTS (
    SELECT 1 FROM drainage_reports
    WHERE reporter_name = 'Sunita Bidari' AND location = 'Gokul Road near 3rd Cross Drain' AND area = 'Gokul Road'
);
```
5. **Dependencies:** Requires `drainage_reports` table creation (`migration_complete.sql#L130-L143`).
6. **Data-Loss & Compatibility Risks:** Zero data loss; prevents duplicate seed pollution upon re-running migrations.
7. **DBA Approval Required:** **Yes** (DML change on seed script).
8. **Safe Testing:** Execute script twice on disposable staging DB and verify `SELECT COUNT(*) FROM drainage_reports` stays constant (`2`) without duplicates.

---

### Finding `A-04`: Case-Insensitive Collation & Index Width on WebAuthn `credential_id` and `challenge_id` (**MEDIUM — SQL/DDL**)
1. **Existing SQL / Python Behavior:** `user_webauthn_credentials.credential_id VARCHAR(512) NOT NULL UNIQUE` (`migration_complete.sql#L216`) and `webauthn_challenges.challenge_id VARCHAR(64) PRIMARY KEY` (`line 234`) use schema default `utf8mb4` `_ci` collation (`utf8mb4_0900_ai_ci`), whereas [`InMemoryWebAuthnRepository`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py) uses Python exact case-sensitive string lookup.
2. **Exact Problem:** Base64URL WebAuthn credential IDs and challenge IDs are case-sensitive. Under `_ci` collation, MySQL equates `'AbC'` and `'aBc'` during `UNIQUE` checks and `WHERE` lookups, creating potential collision errors and a `2,048`-byte index footprint (`VARCHAR(512)` in `utf8mb4`).
3. **Proposed Correction:** Define both columns explicitly as `CHARACTER SET ascii COLLATE ascii_bin` (narrowing `credential_id` to `VARCHAR(255)` cleanly inside all InnoDB key-length limits — or `VARCHAR(512)` in `ascii` which is only `512` bytes vs `2048` bytes, safely supporting unusually long hardware authenticator IDs too while staying `<= 767` bytes!). If tables already contain rows on staging, pre-check `MAX(CHAR_LENGTH(credential_id))` and exact-vs-case-insensitive duplicates BEFORE running `MODIFY COLUMN`!
4. **Proposed SQL Review Example:**
```sql
-- Pre-Check on Existing Staging Rows (Required if table already exists and has data):
SELECT COUNT(*) AS total, COUNT(DISTINCT BINARY credential_id) AS bin_distinct,
       COUNT(DISTINCT credential_id) AS ci_distinct, MAX(CHAR_LENGTH(credential_id)) AS max_len
FROM user_webauthn_credentials;

-- REVIEW PROPOSAL (Fresh Table Definition in migration_complete.sql):
-- credential_id VARCHAR(512) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE
-- challenge_id VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY

-- REVIEW PROPOSAL (Safe Upgrade on Pre-Existing Staging Tables if max_len <= 512):
ALTER TABLE user_webauthn_credentials
    MODIFY COLUMN credential_id VARCHAR(512) CHARACTER SET ascii COLLATE ascii_bin NOT NULL;
ALTER TABLE webauthn_challenges
    MODIFY COLUMN challenge_id VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL;
```
5. **Dependencies:** Must verify `credential_id` strings contain strictly ASCII Base64URL characters (`[A-Za-z0-9_-=]`) and no pre-existing non-ASCII bytes before altering to `CHARACTER SET ascii`.
6. **Data-Loss & Compatibility Risks:** `MODIFY COLUMN ... CHARACTER SET ascii` on non-ASCII values raises Error `1366` / truncates corrupted data; pre-check ensures 100% Base64URL ASCII data first. Changing `challenge_id` preserves PK automatically. (`512 * 1 = 512 bytes < 767 bytes` — compatible across ALL MySQL 5.7/8.0 InnoDB row formats!).
7. **DBA Approval Required:** **Yes.**
8. **Safe Testing:** Verify two credentials differing only in case (`"credAbCd"` vs `"credaBcD"`) can both register/lookup independently in staging MySQL; confirm `SHOW FULL COLUMNS FROM user_webauthn_credentials` shows `ascii_bin`.

---

### Finding `A-05`: Missing `users.is_active` Column & Incomplete Auth Behavior Checks (**MEDIUM — Coupled SQL/DDL + Python**)
1. **Existing SQL / Python Behavior:**
   - **SQL DDL (`migration_complete.sql#L9-L19`):** `users` table has `user_id`, `username`, `password_hash`, `full_name`, `email`, `phone`, `role`, `locality`, `created_at` — **no `is_active` column**.
   - **WebAuthn (`services/webauthn_auth.py#L458, L465`):** `find_user_by_username()` and `find_user_by_id()` SELECT only `(user_id, username, full_name, role, locality, password_hash)` without `is_active`, so `UserAccount.from_row()` defaults `row.get("is_active", True)` to `True`. WebAuthn checks `user.is_active` at lines `678`, `880`, and `998`, and `api_step_up_password()` (`app.py#L3401`) checks `user.is_active`.
   - **Password & Quick Login (`app.py#L3176-L3183`, `L3277-L3293`):** `login()` and `quick_login()` execute `SELECT * FROM users WHERE username = %s` and **do NOT check `user.get("is_active", True)`**! `register()` (`app.py#L3334`) inserts without specifying `is_active`.
   - **Existing Session Dispatch (`app.py#L500-L533`):** Flask signed cookie sessions store `{user_id, username, full_name, role, locality}` without DB re-checking `is_active` mid-session.
2. **Exact Problem:** Adding `is_active` in SQL alone will NOT deactivate password logins (`login()`), quick logins (`quick_login()`), or even WebAuthn (`find_user_by_username`/`find_user_by_id` omit `is_active` from `SELECT`!). Conversely, updating Python queries to `SELECT ..., is_active` **before** adding the DB column will trigger SQL Error `1054 (Unknown column 'is_active')`!
3. **Proposed Correction (Coupled Order — SQL First, Backfill/Default `TRUE`, Then Python):**
   - **SQL DDL (`migration_complete.sql`):** Add guarded `is_active BOOLEAN NOT NULL DEFAULT TRUE AFTER role` (preserves all existing/newly registered users as active by default).
   - **Python App (`app.py` + `services/webauthn_auth.py`):**
     1. Update `find_user_by_username` and `find_user_by_id` SELECTs to include `is_active` (with defensive `row.get("is_active", True)` retained).
     2. In `login()` (`app.py#L3177`) and `quick_login()` (`app.py#L3278`), verify `bool(user.get("is_active", True))` (returning generic `"Invalid username or password"` or `403` without enumerating account status differences on failed login!).
     3. In `register()` (`app.py#L3334`), keep explicit `DEFAULT TRUE` (or insert `is_active = TRUE`).
     4. Evaluate mid-session deactivation check (`enforce_session_expiry_and_csrf` or `role_required`) as a paired follow-up (`P2-09`) so isolated tests mocking `query_one` safely remain backward-compatible.
4. **Proposed SQL & Python Review Examples:**
```sql
-- SQL REVIEW PROPOSAL (Run BEFORE deploying Python query changes referencing is_active):
SET @stmt = (SELECT IF(
  (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
   WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='is_active') > 0,
  'SELECT 1',
  'ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE AFTER role'
));
PREPARE s FROM @stmt; EXECUTE s; DEALLOCATE PREPARE s;
```
```python
# PYTHON REVIEW PROPOSAL (Apply ONLY AFTER SQL column exists):
# 1. services/webauthn_auth.py (MySqlWebAuthnRepository.find_user_by_username / find_user_by_id):
"SELECT user_id, username, full_name, role, locality, password_hash, is_active FROM users WHERE username = %s"

# 2. app.py (login): Keep anti-enumeration generic failure message for inactive accounts
is_active = bool(user.get("is_active", True)) if user else False
if user and is_active and check_password_hash(user["password_hash"], password):
    ...
```
5. **Dependencies:** **Strict Ordering Dependency:** SQL `ALTER TABLE users ADD COLUMN is_active ...` MUST run BEFORE updated Python `SELECT ..., is_active` queries deploy (or Python queries selecting explicit `is_active` will crash against un-migrated tables). Keep isolated test mocks returning dict fixtures (`row.get("is_active", True)` handles legacy test dicts).
6. **Data-Loss & Compatibility Risks:** `NOT NULL DEFAULT TRUE` ensures zero existing accounts are accidentally locked out on migration. Risk of leaking account existence if `login()` returns a distinct error message for inactive users vs wrong passwords — preserve uniform `401 Invalid username or password` messaging.
7. **DBA Approval Required:** **Yes** (SQL `ALTER`), plus coordinated app release.
8. **Safe Testing:** Add isolated unit tests in `test_webauthn_and_auth_security_isolated.py` proving `is_active=False` rejects password login (anti-enumeration 401), step-up, and WebAuthn login, while `is_active` missing or `True` keeps all existing tests green.

---

### Finding `A-06`: Missing `CREATE DATABASE` Guard in `migration_complete.sql` (**MEDIUM — SQL/DDL**)
1. **Existing SQL Behavior:** `schema.sql#L1-L2` runs `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai; USE hubli_smart_waste_ai;`, whereas `migration_complete.sql#L6` starts directly with `USE hubli_smart_waste_ai;`.
2. **Exact Problem:** Executing `migration_complete.sql` alone on a clean MySQL server raises Error `1049 (42000): Unknown database 'hubli_smart_waste_ai'`. Furthermore, `migration_complete.sql` assumes `garbage_reports` was already created by `schema.sql`.
3. **Proposed Correction:** Add `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;` before `USE hubli_smart_waste_ai;`, AND document clearly in header comments that baseline `schema.sql` must run first on fresh environments (or add guarded `CREATE TABLE IF NOT EXISTS garbage_reports` baseline fallback if standalone execution is desired).
4. **Proposed SQL Review Example:**
```sql
CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE hubli_smart_waste_ai;
```
5. **Dependencies:** Requires MySQL user executing migrations to hold `CREATE` privilege if database doesn't yet exist (otherwise DBA pre-creates empty `hubli_smart_waste_ai`).
6. **Data-Loss & Compatibility Risks:** None (`IF NOT EXISTS` is safe). Standalone `garbage_reports` fallback table definition requires coordination so schema matches `schema.sql` verbatim.
7. **DBA Approval Required:** **Yes.**
8. **Safe Testing:** Test fresh execution order (`schema.sql` -> corrected `migration_complete.sql`) on disposable staging instance.

---

### Finding `A-07`: `MySqlWebAuthnRepository` Error Handling & `sign_count` Update Guard (**MEDIUM — Python Application Logic**)
1. **Existing Python Behavior:**
   - [`create_credential()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L550-L572) checks `get_credential_by_id()` first, then calls `self._execute("INSERT INTO user_webauthn_credentials ...")` without handling `mysql.connector.IntegrityError`.
   - [`update_sign_count_and_last_used()`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L605-L609) runs `UPDATE user_webauthn_credentials SET sign_count = %s, last_used_at = %s WHERE credential_id = %s` via `self._execute(...)` in a separate connection after `consume_challenge()`, without enforcing a non-decreasing SQL counter condition when `sign_count > 0`.
2. **Exact Problem (Application Layer — NOT a DDL-Only Fix):**
   - Under concurrent registration of the exact same `credential_id`, the time-of-check/time-of-use window between `get_credential_by_id()` and `INSERT` hits MySQL Error `1062` (`Duplicate entry`), escaping as `mysql.connector.Error` (sanitized HTTP `500` HTML/DB-error) instead of HTTP `409 CREDENTIAL_ALREADY_REGISTERED`.
   - Updating `sign_count` without checking monotonic progression in SQL risks race overwrites if concurrent assertions with non-zero counters bypass memory ordering. *(Note: platform authenticators such as Windows Hello commonly report `sign_count == 0` permanently, so `0 -> 0` MUST stay permitted!)*
3. **Proposed Correction (Python Repository Layer):**
   - In `create_credential()`: catch `mysql.connector.IntegrityError` (checking `getattr(exc, "errno", None) == 1062` cleanly without importing MySQL-only runtime hard dependencies on failure paths) and raise `WebAuthnServiceError("CREDENTIAL_ALREADY_REGISTERED", 409, "Credential ID already registered.")`.
   - In `update_sign_count_and_last_used()`: use conditional SQL `WHERE credential_id = %s AND (%s = 0 OR sign_count = 0 OR sign_count < %s)` (or execute via `execute_rowcount` / transaction if `new_sign_count > 0`) so a lower stale counter cannot overwrite a higher counter while `0 -> 0` continues working cleanly.
4. **Proposed Python Review Example:**
```python
# REVIEW PROPOSAL ONLY (services/webauthn_auth.py):
def create_credential(self, credential: StoredWebAuthnCredential) -> StoredWebAuthnCredential:
    if self.get_credential_by_id(credential.credential_id) is not None:
        raise WebAuthnServiceError("CREDENTIAL_ALREADY_REGISTERED", 409, "Credential ID already registered.")
    try:
        pk = self._execute(
            """INSERT INTO user_webauthn_credentials (...) VALUES (...)""",
            (...),
        )
    except Exception as exc:
        if getattr(exc, "errno", None) == 1062 or "Duplicate entry" in str(exc):
            raise WebAuthnServiceError("CREDENTIAL_ALREADY_REGISTERED", 409, "Credential ID already registered.") from None
        raise
    credential.cred_pk_id = pk
    return credential

def update_sign_count_and_last_used(self, credential_id: str, new_sign_count: int, used_at: datetime) -> None:
    cnt = int(new_sign_count)
    used_utc = used_at.astimezone(timezone.utc).replace(tzinfo=None)
    sql = (
        "UPDATE user_webauthn_credentials "
        "SET sign_count = %s, last_used_at = %s "
        "WHERE credential_id = %s AND (sign_count = 0 OR %s = 0 OR sign_count < %s)"
    )
    if self._execute_rowcount is not None:
        updated = int(self._execute_rowcount(sql, (cnt, used_utc, credential_id, cnt, cnt)))
        if updated != 1 and cnt > 0:
            raise WebAuthnServiceError("SIGN_COUNTER_ROLLBACK", 401, "WebAuthn sign counter concurrency mismatch.")
    else:
        self._execute(sql, (cnt, used_utc, credential_id, cnt, cnt))
```
5. **Dependencies:** Requires no SQL DDL changes (`UNIQUE(credential_id)` already exists in `migration_complete.sql#L216`), though pairs directly with `A-04` (`ascii_bin` collation) for exact uniqueness accuracy.
6. **Data-Loss & Compatibility Risks:** Careful attention needed for `0 -> 0` authenticators (explicitly handled above via `sign_count = 0 OR %s = 0`). Zero risk of breaking `InMemoryWebAuthnRepository`.
7. **DBA Approval Required:** **No** (application repository code change only).
8. **Safe Testing:** Add isolated unit tests mocking `mysql.connector.IntegrityError(errno=1062)` in `create_credential()` asserting HTTP `409`, and asserting `0 -> 0` stays accepted while `5 -> 3` stale counter update fails safely.

---

### Finding `A-08`: Missing Foreign Keys & `backup_restore.py` Alignment (**MEDIUM — Separate Hygiene DDL + Python Utility**)
1. **Existing Behavior:** `garbage_reports.assigned_staff_id`, `garbage_reports.duplicate_of_report_id`, and `cleanup_tasks.assigned_staff_id` lack `FOREIGN KEY` constraints (`ON DELETE SET NULL`). Separately, [`database/backup_restore.py#L23-L29`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L23-L29) uses `password=os.getenv("DB_PASSWORD", "")` instead of `get_db_config()`, builds `SELECT * FROM \`{table}\`` dynamically, and contains no programmatic restore validation utility.
2. **Proposed Correction:**
   - **SQL (Separate Phase 2 Hygiene Migration):** Pre-check for orphan `assigned_staff_id` values (`LEFT JOIN users` IS NULL -> clean to `NULL`), then add `CONSTRAINT fk_garbage_staff FOREIGN KEY (assigned_staff_id) REFERENCES users(user_id) ON DELETE SET NULL`, `fk_garbage_dup` (self-FK `ON DELETE SET NULL`), and `fk_cleanup_staff` (`ON DELETE SET NULL`). Add `ENGINE=InnoDB` explicitly to `CREATE TABLE` blocks.
   - **Python (`backup_restore.py`):** Require non-empty non-placeholder `DB_PASSWORD` (reusing `get_db_config` logic) and sanitize table names cleanly.
3. **Dependencies & Risks:** **POTENTIAL RISK** if adding FKs to an already-populated DB containing orphaned test `assigned_staff_id` IDs (`Error 1452: Cannot add foreign key constraint`). Always run orphan `SELECT` audit first. Requires **DBA approval**.
4. **Safe Testing:** Run `test_database_backup_isolated.py` (`7/7`) after `backup_restore.py` alignment; test FK constraints only in staging SQL pass after orphan check.

---

### Findings `A-09`, `A-10`, `A-11`, `A-12`, `A-13` (Low / Environmental & Live Runtime)
- **`A-09` (Coordinate Column `DEFAULT`s & Tracking Backfill):**
  - *Problem:* `migration_complete.sql#L78-L87` (`15.3533, 75.1384`) and `#L135-L136` (`15.3647, 75.1240`) set static coordinate defaults if omitted; line `208` generates sequential `HBL-2026-00<id>`.
  - *Proposal:* Drop misleading DDL coordinate defaults (`DEFAULT NULL`) so unresolvable locations can never silently inherit Chennamma Circle/Vidyanagar coordinates at the DB layer; backfill `tracking_code IS NULL` with `UPPER(CONCAT('HBL-2026-', LEFT(REPLACE(UUID(), '-', ''), 6)))` on non-seeded rows (keep existing rows untouched). **DBA approval required.**
- **`A-10` (UTC Timezone & Expired Challenge Pruning):**
  - *Problem:* `user_webauthn_credentials.last_used_at`/`revoked_at` use `TIMESTAMP` while Python passes naive UTC datetimes alongside `webauthn_challenges.expires_at DATETIME`. If MySQL session timezone is `+05:30` (IST), `TIMESTAMP` conversions shift by 5.5 hours relative to `DATETIME`. Expired challenges also accumulate indefinitely.
  - *Proposal:* Execute `SET time_zone = '+00:00'` upon `get_db()` connection or standardize `DATETIME` in clean migrations + add scheduled/batched `DELETE FROM webauthn_challenges WHERE expires_at < DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 DAY)`.
- **`A-11` (Shared Seed Hash):** Document pre-staging/pre-prod operational rule: disable or rotate `Password@123` accounts before multi-user staging exposure; do not embed production passwords in `.sql` files.
- **`A-12` (Pre-Existing Dirty Data Check):** Mandatory read-only SQL probe prior to `ADD COLUMN tracking_code VARCHAR(40) UNIQUE` checking for pre-existing duplicate tracking codes or malformed values.
- **`A-13` (Live Staging Runtime & InnoDB Locking Verification):** Can **ONLY** be verified on live MySQL 8.0 staging once Stages 1–3 above are approved (`STRICT_TRANS_TABLES`, multi-thread `consume_challenge()` InnoDB contention test).

---

## 3. Proposed Safe Migration & Implementation Sequence

Execute strictly in four separated stages behind DBA & owner approval (never mix DDL + unmigrated Python SELECTs in out-of-order steps):

1. **Stage 1 — Base Schema Hygiene & Critical Fixes (SQL Only, Staging Pre-Check First)**
   - Run read-only staging inspection (`SHOW TABLES`, `SHOW VARIABLES LIKE 'sql_mode'`, `SHOW COLUMNS FROM garbage_reports`, `SELECT DISTINCT status FROM garbage_reports`, orphan/collation probes).
   - Take full `mysqldump` snapshot + code ZIP backup.
   - Apply DBA-approved pre-staging DDL/seed corrections: **`A-06`** (`CREATE DATABASE IF NOT EXISTS`), **`A-01`** (4 ML columns on `garbage_reports`), **`A-02`** (add `'In Progress'` to `garbage_reports.status`), **`A-03`** (idempotent `drainage_reports` seeds), **`A-04`** (`ascii_bin` collations on `credential_id`/`challenge_id`), **`A-09`** (`NULL` coordinate defaults + explicit `ENGINE=InnoDB`), and add **`A-05` DDL half** (`ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE AFTER role`).
2. **Stage 2 — Coupled Python Application & Repository Corrections (App + Isolated Tests)**
   - After confirming `A-05` column exists in target DDL, update:
     - **`A-05` Python half:** `find_user_by_username`, `find_user_by_id`, `login()`, `quick_login()` to select and enforce `is_active` uniformly without user enumeration.
     - **`A-07`:** `MySqlWebAuthnRepository.create_credential()` (`IntegrityError` -> `409`) and monotonic `update_sign_count_and_last_used()` (preserving `0 -> 0`).
     - **`A-08` Python half:** align `backup_restore.py` env credential enforcement.
   - Run full 19 isolated test suites (`get_db()` blocked) including newly added isolated unit tests for `A-05` and `A-07`.
3. **Stage 3 — Optional Structural Foreign Keys & UTC Hygiene (Separate Maintenance Migration)**
   - Separate from Stage 1 to isolate constraint risk: orphan-check `assigned_staff_id`/`duplicate_of_report_id` -> add `A-08` `ON DELETE SET NULL` foreign keys, standardize `A-10` UTC `time_zone` / challenge pruning, and rotate `A-11` demo passwords.
4. **Stage 4 — Live Staging Verification Gate (`A-13`)**
   - Execute `test_full_suite.py`, `test_phase1_ml.py` against staging DB (`hubli_smart_waste_ai` ONLY), multi-threaded real MySQL InnoDB concurrency test for `consume_challenge()`, and verify `/report`, `/drainage`, `/staff/update`, and `/login` end-to-end.

---

## 4. Backup, Rollback & Verification Strategy

- **Pre-Edit Application Backup:** ZIP archive (`scratch/phase2_p201b_backup_<YYYYMMDD>.zip`) of `database/`, `app.py`, `services/webauthn_auth.py`, and test files verified via `zipfile.ZipFile.testzip() is None`.
- **Pre-Migration Database Backup:** `mysqldump --single-transaction --routines --triggers hubli_smart_waste_ai > pre_migration_staging.sql` prior to running Stage 1 or Stage 3 DDL.
- **Rollback Plan:**
  - Because `A-01`, `A-05`, and Stage 3 FKs are additive/nullable (`DEFAULT NULL` / `DEFAULT TRUE`), reverting `app.py` / `webauthn_auth.py` cleanly rolls back application logic while keeping DB rows intact.
  - Full schema rollback (if `A-02` `ENUM` or `A-04` collation alteration fails mid-run) restores immediately from `pre_migration_staging.sql`.

---

## 5. Pre-Staging Verification Checklist

- [ ] Project owner / DBA reviews and signs off on `P2-01B` specification (`A-01`–`A-12`).
- [ ] Staging target confirmed as isolated `hubli_smart_waste_ai` (**NEVER `practice_db`**).
- [ ] Staging read-only inspection queries executed (`SHOW TABLES`, `SELECT DISTINCT status`, WebAuthn Base64URL length/casing probe, orphan staff-ID probe).
- [ ] Full `mysqldump` snapshot and verified ZIP backup completed.
- [ ] Stage 1 DDL executed -> `SHOW COLUMNS` & `SHOW CREATE TABLE` verified -> Stage 2 Python updates & isolated tests pass -> Stage 4 live MySQL tests pass cleanly.
