# Hubballi Smart Waste AI — P2-01A MySQL Migration Compatibility Audit

**Audit ID:** `P2-01A`  
**Audit Date:** 2026-12-05 (`23:10 IST`)  
**Mode:** Strictly Read-Only (Zero MySQL connections, zero SQL execution, zero `practice_db` access, zero Redis connections, zero code/SQL edits)  
**Target Documentation Path:** [`docs/P2_01A_MYSQL_MIGRATION_COMPATIBILITY_AUDIT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01A_MYSQL_MIGRATION_COMPATIBILITY_AUDIT.md)

> [!CAUTION]
> **STAGING READINESS VERDICT: NOT READY AS-IS (Corrections Required Before Staging Execution).**  
> Static cross-verification discovered **two CONFIRMED HIGH-risk schema-to-application mismatches** in [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) and [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) (missing ML columns on `garbage_reports` required by `POST /report` and missing `'In Progress'` value in `garbage_reports.status` `ENUM` required by `/staff/update/<task_id>`), plus **non-idempotent duplicate seed inserts** on `drainage_reports`, **case-insensitive `_ci` collation** on case-sensitive WebAuthn keys, and **missing `users.is_active`** column.

---

## 1. Files Inspected

| File | Purpose / Scope Inspected |
|---|---|
| [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) | Base 5-table schema (`garbage_reports`, `shops`, `residential_streets`, `violation_records`, `green_spaces`) and synthetic seed inserts |
| [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) | Dynamic `INFORMATION_SCHEMA` `ALTER TABLE` blocks, 7 additional operational tables + 2 WebAuthn tables, `INSERT IGNORE` seeds, tracking-code backfill |
| [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py) | `get_db()`, `backup_database()`, JSON serialization, error sanitization (no automated restore function present) |
| [`app.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py) | `get_db_config()`, `get_db()`, `execute_in_transaction()`, `query_all()`, `query_one()`, `execute()`, and all SQL `SELECT`/`INSERT`/`UPDATE` statements |
| [`services/webauthn_auth.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py) | `MySqlWebAuthnRepository` (`find_user_*`, `save_challenge`, atomic `consume_challenge`, `create_credential`, `update_sign_count_and_last_used`, `revoke_credential`, `remove_credential`) |
| [`docs/PHASE_1_CONSOLIDATED_AUDIT_REPORT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/PHASE_1_CONSOLIDATED_AUDIT_REPORT.md) | Phase 1 audit closure status and schema non-modification baseline |
| [`docs/PHASE_2_IMPLEMENTATION_PLAN.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/PHASE_2_IMPLEMENTATION_PLAN.md) | Phase 2 task sequence and checkpoints |
| [`docs/ADMIN_USER_BIOMETRIC_LOGIN_SECURITY_AUDIT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/ADMIN_USER_BIOMETRIC_LOGIN_SECURITY_AUDIT.md) | Prior security audit findings (Requirements 1, 2, 4, 5, 11, 12, 13, 14) |
| [`docs/ADMIN_USER_BIOMETRIC_HIGH_RISK_FIX_REPORT.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/ADMIN_USER_BIOMETRIC_HIGH_RISK_FIX_REPORT.md) | Confirmed HIGH remediations (`FIX 1`–`FIX 3`) |
| [`docs/DRAINAGE_MODULE_SCHEMA_PROPOSAL.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/DRAINAGE_MODULE_SCHEMA_PROPOSAL.md) | Unexecuted future drainage DDL proposal & baseline column workaround |

---

## 2. Current Schema and Migration Overview

### 2.1 Tables Created by [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) (5 Base Tables)
1. `garbage_reports` (`report_id` PK, `reporter_name`, `location`, `waste_category` ENUM, `description`, `priority` ENUM, `status` ENUM(`'Reported'`, `'Under Review'`, `'Cleaning Assigned'`, `'Resolved'`), `data_label`, `created_at`)
2. `shops` (`shop_id` PK)
3. `residential_streets` (`street_id` PK)
4. `violation_records` (`violation_id` PK)
5. `green_spaces` (`green_id` PK)

### 2.2 Tables & Alterations in [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql)
- **Target Schema Selection:** `USE hubli_smart_waste_ai;` (assumes database already exists — must run after `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai;`).
- **Tables Created (9 Tables via `CREATE TABLE IF NOT EXISTS`):**
  1. `users` (`user_id` PK, `username` `UNIQUE`, `password_hash`, `full_name`, `email` `UNIQUE`, `phone`, `role` ENUM(`'citizen'`, `'shopkeeper'`, `'resident'`, `'staff'`, `'admin'`), `locality`, `created_at`)
  2. `smart_bins` (`bin_id` PK, `bin_code` `UNIQUE`)
  3. `collection_vehicles` (`vehicle_id` PK, `vehicle_number` `UNIQUE`)
  4. `cleanup_tasks` (`task_id` PK, `report_id` FK -> `garbage_reports(report_id)` `ON DELETE CASCADE`)
  5. `drainage_reports` (`drainage_id` PK — no `UNIQUE` key, no FKs)
  6. `complaint_feedback` (`feedback_id` PK, `report_id` FK -> `garbage_reports(report_id)` `ON DELETE CASCADE`, `CHECK(rating >= 1 AND rating <= 5)`)
  7. `audit_logs` (`log_id` PK — no FKs)
  8. `user_webauthn_credentials` (`cred_pk_id` PK, `user_id` FK -> `users(user_id)` `ON DELETE CASCADE`, `credential_id VARCHAR(512) UNIQUE`)
  9. `webauthn_challenges` (`challenge_id VARCHAR(64)` PK)
- **Columns Conditionally Added to `garbage_reports` via `INFORMATION_SCHEMA` + Dynamic SQL (`lines 58–112`):**
  - `tracking_code VARCHAR(40) UNIQUE AFTER report_id`
  - `area VARCHAR(100) DEFAULT 'Hubballi Central' AFTER location`
  - `latitude DECIMAL(10, 7) DEFAULT 15.3533 AFTER area`
  - `longitude DECIMAL(10, 7) DEFAULT 75.1384 AFTER latitude`
  - `image_path VARCHAR(255) DEFAULT NULL AFTER description`
  - `assigned_staff_id INT DEFAULT NULL AFTER status`
  - `verified_by VARCHAR(50) DEFAULT NULL AFTER assigned_staff_id`
- **Post-DDL Data Statements (`lines 172–208`):**
  - `INSERT IGNORE` for 6 `users`, 6 `smart_bins`, 4 `collection_vehicles`, and 2 `drainage_reports`.
  - `UPDATE garbage_reports SET tracking_code = CONCAT('HBL-2026-00', report_id) WHERE tracking_code IS NULL;`

---

## 3. Classification Summary of Audit Findings

| ID | Finding | Status Classification | Severity | Primary Location |
|---|---|---|---|---|
| **A-01** | `garbage_reports` lacks 4 ML columns inserted by `POST /report` (`category_confidence`, `priority_confidence`, `duplicate_of_report_id`, `duplicate_similarity_score`) | **CONFIRMED** | **HIGH** | [`app.py#L840-L850`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L840-L850), [`migration_complete.sql#L58-L112`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L58-L112) |
| **A-02** | `garbage_reports.status` `ENUM` lacks `'In Progress'` executed by `/staff/update/<task_id>` | **CONFIRMED** | **HIGH** | [`app.py#L1313`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1313), [`schema.sql#L11`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql#L11) |
| **A-03** | `INSERT IGNORE INTO drainage_reports` is **not idempotent** (duplicates demo rows on every re-run) | **CONFIRMED** | **MEDIUM** | [`migration_complete.sql#L203-L205`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L203-L205) |
| **A-04** | Case-insensitive `_ci` collation & 2,048-byte index on `user_webauthn_credentials.credential_id` and `webauthn_challenges.challenge_id` | **CONFIRMED** | **MEDIUM** | [`migration_complete.sql#L216, L234`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L216) |
| **A-05** | `users.is_active` column referenced by WebAuthn/step-up Python code is absent from `users` table DDL | **CONFIRMED** | **MEDIUM** | [`migration_complete.sql#L9-L19`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L9-L19), [`webauthn_auth.py#L458-L468`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L458-L468) |
| **A-06** | `migration_complete.sql` uses `USE hubli_smart_waste_ai;` without creating DB, fails if executed directly on empty MySQL without running `schema.sql` first | **CONFIRMED** | **MEDIUM** | [`migration_complete.sql#L6`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L6) |
| **A-07** | `create_credential()` does not catch `IntegrityError`; `update_sign_count_and_last_used()` runs outside atomic challenge TX without monotonic SQL guard | **CONFIRMED** | **MEDIUM** | [`webauthn_auth.py#L550-L572, L605-L609`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L550-L572) |
| **A-08** | Missing foreign keys for `assigned_staff_id` (`garbage_reports`, `cleanup_tasks`) & self-FK `duplicate_of_report_id`; `backup_restore.py` defaults empty `DB_PASSWORD` instead of `get_db_config()` and lacks automated restore function | **CONFIRMED** | **MEDIUM** | [`migration_complete.sql#L102, L118`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L102), [`backup_restore.py#L23-L29`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L23-L29) |
| **A-09** | `garbage_reports` / `drainage_reports` column `DEFAULT` fallbacks assign legacy coordinates (`15.3533, 75.1384` / `15.3647, 75.1240`) if SQL inserts ever omit `latitude`/`longitude`; sequential `tracking_code` backfill generates 3-char `HBL-2026-00<id>` codes | **CONFIRMED** | **LOW** | [`migration_complete.sql#L78-L87, L135-L136, L208`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L78-L87) |
| **A-10** | `TIMESTAMP` (`last_used_at`, `revoked_at`) vs `DATETIME` (`expires_at`) naive UTC timezone sensitivity if MySQL `time_zone != '+00:00'` (`+05:30` IST); no expired challenge pruning | **CONFIRMED** | **LOW** | [`migration_complete.sql#L226-L241`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L226-L241) |
| **A-11** | All 6 seeded demo accounts share identical `Password@123` scrypt hash | **CONFIRMED** | **LOW** | [`migration_complete.sql#L172-L178`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L172-L178) |
| **A-12** | Concurrent duplicate-`tracking_code` or existing dirty-row failure during `ADD COLUMN tracking_code VARCHAR(40) UNIQUE` on an already populated DB | **POTENTIAL RISK** | **MEDIUM** | [`migration_complete.sql#L62, L208`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L62) |
| **A-13** | MySQL 8.0 strict SQL mode behavior (`STRICT_TRANS_TABLES`, `NO_ZERO_DATE`), InnoDB row-level lock contention on `consume_challenge()`, and actual existing staging table drift | **NOT VERIFIED (requires live database)** | **HIGH** | Target MySQL instance |

---

## 4. Detailed Migration Dependency & Compatibility Analysis

### 4.1 Migration Dependency Chain
- **`schema.sql` MUST run before `migration_complete.sql` on a fresh DB** because `migration_complete.sql` starts with `USE hubli_smart_waste_ai;` without creating the schema, and `migration_complete.sql` references `garbage_reports(report_id)` in `ALTER TABLE` (`lines 58–112`) and `FOREIGN KEY` constraints (`cleanup_tasks` line `126`, `complaint_feedback` line `153`) without defining `CREATE TABLE garbage_reports`.
- **`users` MUST exist before `user_webauthn_credentials`** (`migration_complete.sql:229`: `FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE`). Order within `migration_complete.sql` satisfies this (`users` at line 9, `user_webauthn_credentials` at line 213).
- **`execute_in_transaction()` & WebAuthn (`app.py:365-382`):** `MySqlWebAuthnRepository.consume_challenge()` assumes `webauthn_challenges` is InnoDB (supports row locks and rollback). Explicit `ENGINE=InnoDB` is absent from all `CREATE TABLE` statements in both `.sql` scripts, relying on MySQL 8.0's default `default_storage_engine=InnoDB` (**CONFIRMED**, low risk on standard MySQL 8.0, **POTENTIAL RISK** if non-InnoDB default configured).

### 4.2 Code-to-Schema Compatibility Checks (**CRITICAL / HIGH** Bugs Found)
1. **A-01 (`CONFIRMED — HIGH`): Missing Phase-1 ML Columns in `garbage_reports`:**
   - [`app.py#L840-L850`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L840-L850) (`submit_report`) executes:
     ```sql
     INSERT INTO garbage_reports
       (tracking_code, reporter_name, location, area, latitude, longitude,
        waste_category, description, image_path, priority, status, data_label,
        category_confidence, priority_confidence, duplicate_of_report_id, duplicate_similarity_score)
     VALUES (...)
     ```
   - `public_track()` (`app.py:1048`) also reads `report.get("duplicate_of_report_id")` to query the original duplicate report.
   - **Mismatch:** Neither `database/schema.sql` nor `database/migration_complete.sql` declares `category_confidence` (`DECIMAL(5,2)` / `FLOAT`), `priority_confidence` (`DECIMAL(5,2)` / `FLOAT`), `duplicate_of_report_id` (`INT NULL`), or `duplicate_similarity_score` (`DECIMAL(5,4)` / `FLOAT NULL`). Submitting `/report` against a fresh `schema.sql` + `migration_complete.sql` database will raise MySQL Error `1054` (`Unknown column`).

2. **A-02 (`CONFIRMED — HIGH`): Missing `'In Progress'` Value in `garbage_reports.status` `ENUM`:**
   - [`app.py#L1313`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1313) (`staff_update_task`) executes:
     `UPDATE garbage_reports SET status = 'In Progress' WHERE report_id = %s`
   - `database/schema.sql:11` restricts `garbage_reports.status` to `ENUM('Reported','Under Review','Cleaning Assigned','Resolved')`, omitting `'In Progress'`, and `migration_complete.sql` never alters `garbage_reports.status`. Under MySQL 8.0 strict SQL mode, starting a cleanup task raises Error `1265` (`Data truncated for column 'status'`).

3. **All Other Checked SQL Statements (`CONFIRMED — COMPATIBLE`):**
   - `complaint_feedback`, `audit_logs`, `cleanup_tasks`, `smart_bins`, `collection_vehicles`, `shops`, `residential_streets`, `violation_records`, `green_spaces`, and `drainage_reports` queries in `app.py` match baseline columns defined in `schema.sql` and `migration_complete.sql`.
   - `drainage_reports` avoids missing schema columns (`pin_code`, `tracking_code`, `issue_type`, `observation_datetime`, `reporter_contact`) via baseline compatibility encoding (`data_label[:60]`, prefixed `description`), consistent with `docs/DRAINAGE_MODULE_SCHEMA_PROPOSAL.md`.
   - Note on coordinate `DEFAULT`s (`A-09`): `garbage_reports` (`15.3533, 75.1384`) and `drainage_reports` (`15.3647, 75.1240`) define non-`NULL` defaults if omitted, though both columns are nullable and accept explicit `NULL` passed by Python (`(None, None)`). Removing misleading coordinate defaults from DDL is safer to align with Issue 2's anti-fallback rule.

### 4.3 MySQL 8.0 Compatibility Details
- `CHECK(rating >= 1 AND rating <= 5)` (`migration_complete.sql:150`) is actively enforced starting in MySQL 8.0.16+. (`[CONFIRMED]`)
- `INFORMATION_SCHEMA.COLUMNS` prepared-statement `ALTER` blocks (`lines 55–112`) are standard MySQL 8.0 syntax when `DATABASE()` is non-null (`USE hubli_smart_waste_ai;` sets it). (`[CONFIRMED]`)
- **Key/Collation Compatibility (`A-04`):** MySQL 8.0 defaults to `utf8mb4` (`4 bytes/char`, `utf8mb4_0900_ai_ci`). `credential_id VARCHAR(512)` yields a `2048`-byte `UNIQUE` index (valid under MySQL 8.0 InnoDB `LARGE_PREFIX` 3072-byte limit, **POTENTIAL RISK** on legacy `767`-byte Antelope configurations), and critically uses `_ci` case-insensitive comparisons for case-sensitive Base64URL WebAuthn identifiers. (`[CONFIRMED]`)

---

## 5. Security Review of Database & Repository Layer

- **Parameterized Queries (`CONFIRMED — SECURE`):**
  - Every SQL statement in `app.py` (`query_all`, `query_one`, `execute`, `execute_in_transaction`) and `services/webauthn_auth.py` uses `%s` bind parameters.
  - Only `database/backup_restore.py:59` interpolates `{table}` from `SHOW TABLES` (`SELECT * FROM \`{table}\``); acceptable for internal admin export if table names contain no backticks, though explicit backtick escaping or table allowlisting is stronger.
- **WebAuthn Atomic Challenge Consumption (`CONFIRMED — SECURE AT CODE LEVEL; NOT VERIFIED LIVE`):**
  - [`services/webauthn_auth.py#L488-L548`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L488-L548) runs inside a single connection transaction (`app.execute_in_transaction()`), issuing `UPDATE webauthn_challenges SET consumed = TRUE WHERE challenge_id = %s AND consumed = FALSE` checking `cur.rowcount == 1`, then reading challenge metadata and rolling back on exceptions. Fails closed if transactional executor is missing (`ATOMIC_CONSUME_UNSUPPORTED`). Live InnoDB concurrency behavior remains `NOT VERIFIED`.
- **Credential Uniqueness & Replay Protection (`A-07` `CONFIRMED — MEDIUM`):**
  - `user_webauthn_credentials.credential_id` has a SQL `UNIQUE` index, preventing duplicate storage, **but** `_ci` collation can cause false collisions across distinct Base64URL strings differing by case, `create_credential()` lacks an `IntegrityError -> 409` translation, and `update_sign_count_and_last_used()` does not include a SQL `WHERE sign_count < %s` check for non-zero counters.
- **User Active/Inactive Status (`A-05` `CONFIRMED — MEDIUM`):**
  - Python checks `user.is_active` (`app.py:3401`, `webauthn_auth.py:678, 880, 998`), yet `users` DDL omits `is_active`, and `MySqlWebAuthnRepository` (`L458, L465`) and `login()`/`quick_login()` do not select an explicit `is_active` column from MySQL.
- **Database Credentials Isolation (`CONFIRMED — SECURE IN APP; GAP IN BACKUP SCRIPT`):**
  - `app.get_db_config()` enforces non-empty env credentials without hardcoded fallback (`FIX 2`). However, standalone CLI [`database/backup_restore.py#L23-L29`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L23-L29) retains `password=os.getenv("DB_PASSWORD", "")`. Zero references to `practice_db` execute anywhere.

---

## 6. Idempotency Assessment (`migration_complete.sql`)

| Statement Group | Re-Run Safe? | Finding & Explanation |
|---|---|---|
| `CREATE TABLE IF NOT EXISTS` (`lines 9–49, 115–167, 213–244`) | **Yes** (`CONFIRMED`) | Safe to re-run, though pre-existing table schemas with mismatched columns are left unchanged (`IF NOT EXISTS` is a no-op). |
| `INFORMATION_SCHEMA` dynamic `ALTER TABLE garbage_reports` (`lines 55–112`) | **Conditional Yes** (`CONFIRMED` / `POTENTIAL RISK`) | Checks `INFORMATION_SCHEMA.COLUMNS` before adding each column. Risk if a previously created `garbage_reports` table has duplicate non-null values before `tracking_code UNIQUE` is added. |
| `INSERT IGNORE INTO users / smart_bins / collection_vehicles` (`lines 172–198`) | **Yes** (`CONFIRMED`) | Deduplicated by `UNIQUE` keys (`username`/`email`, `bin_code`, `vehicle_number`). Caveat: `INSERT IGNORE` masks other constraint errors cleanly only when schemas match. |
| `INSERT IGNORE INTO drainage_reports` (`lines 203–205`) | **NO** (`CONFIRMED — BUG A-03`) | `drainage_reports` has **no `UNIQUE` constraint** besides `AUTO_INCREMENT PK`. Every re-execution inserts duplicate `'Prakash Angadi'` and `'Sunita Bidari'` rows. |
| `UPDATE garbage_reports SET tracking_code = CONCAT('HBL-2026-00', report_id) WHERE tracking_code IS NULL` (`line 208`) | **Yes** (`CONFIRMED`) | Only fills rows where `tracking_code IS NULL`, though `report_id` format is predictable (`HBL-2026-001`, etc.) rather than CSPRNG-random. |

---

## 7. Potential Data-Loss and Existing-Data Conflict Risks

1. **Duplicate Demo Rows (`CONFIRMED`):** Re-running `migration_complete.sql` corrupts `drainage_reports` counts with repeated synthetic seed entries (`A-03`).
2. **Enum Truncation / Failed Updates (`CONFIRMED`):** Setting `'In Progress'` on `garbage_reports.status` fails in strict mode or truncates to `''` in non-strict mode (`A-02`).
3. **Collation Index Key Collision (`CONFIRMED` / `POTENTIAL RISK`):** Two Base64URL WebAuthn credentials differing only in casing trigger a false duplicate rejection under `_ci` collation (`A-04`).
4. **Cascade Deletion Impact (`POTENTIAL RISK`):** `cleanup_tasks` and `complaint_feedback` specify `ON DELETE CASCADE` on `garbage_reports(report_id)`, and `user_webauthn_credentials` cascades on `users(user_id)`. Deleting a parent report/user permanently removes child audit/evidence links unless soft-deleted (`is_active = FALSE` for users).
5. **Unverified Live State Drift (`NOT VERIFIED`):** Do **not** assume any existing local/staging MySQL instance matches `schema.sql`; if staging already has manually altered columns or conflicting indexes (`tracking_code`, `email`), re-running DDL without inspecting `SHOW COLUMNS` / `SHOW CREATE TABLE` risks `ERROR 1060`/`1061`/`1062`.

---

## 8. Recommended Corrections (Do NOT Execute Without DBA Approval)

Create/review targeted corrections **before** running staging migrations (`P2-01` + `P2-02`):

1. **Fix `A-01` (Missing `garbage_reports` ML Columns):** Add guarded `INFORMATION_SCHEMA` `ALTER TABLE` blocks to `migration_complete.sql` (or pre-staging patch script) for:
   - `category_confidence DECIMAL(5,2) NULL`
   - `priority_confidence DECIMAL(5,2) NULL`
   - `duplicate_of_report_id INT NULL` (with `FOREIGN KEY` / `ON DELETE SET NULL` or index)
   - `duplicate_similarity_score DECIMAL(5,4) NULL`
2. **Fix `A-02` (`garbage_reports.status` `ENUM`):** Add guarded `ALTER TABLE garbage_reports MODIFY COLUMN status ENUM('Reported','Under Review','Cleaning Assigned','In Progress','Resolved') DEFAULT 'Reported';`.
3. **Fix `A-03` (Idempotent `drainage_reports` Seed):** Guard the seed inserts (`INSERT INTO drainage_reports ... SELECT ... WHERE NOT EXISTS (SELECT 1 FROM drainage_reports WHERE location = ... AND reporter_name = ...)`), or run seeds only on an empty table.
4. **Fix `A-04` & `A-05` (WebAuthn Collation & `users.is_active`):** Update `user_webauthn_credentials.credential_id` and `webauthn_challenges.challenge_id` to `VARCHAR(255) CHARACTER SET ascii COLLATE ascii_bin`; add guarded `ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE AFTER role;`, and select `is_active` in `find_user_by_username`, `find_user_by_id`, and `login()`.
5. **Fix `A-07` & `A-08` (Integrity & Backup Safety):** Catch `mysql.connector.IntegrityError` in `MySqlWebAuthnRepository.create_credential()` -> `409`; align `database/backup_restore.py` with `get_db_config()`; remove hardcoded coordinate `DEFAULT`s on `garbage_reports`/`drainage_reports` (`A-09`); add explicit `ENGINE=InnoDB` on `CREATE TABLE` definitions.

---

## 9. Pre-Migration Checklist & Backup / Rollback Requirements

### Pre-Migration Checklist
- [ ] **DBA Approval Granted:** Corrections `A-01` through `A-05` approved and staged in SQL review.
- [ ] **Environment Verified:** Target schema confirmed strictly as isolated staging `hubli_smart_waste_ai` (**NEVER `practice_db`**), `.env` configured with non-placeholder `DB_PASSWORD`, MySQL 8.0 SQL mode confirmed (`STRICT_TRANS_TABLES`).
- [ ] **Current Live Inspection First:** Run read-only `SHOW TABLES`, `SHOW CREATE TABLE` on any existing staging tables before applying DDL.
- [ ] **Pre-Migration Backup Complete:**
  1. Logical SQL dump (`mysqldump --single-transaction --routines --triggers hubli_smart_waste_ai > pre_p201_staging_dump.sql`).
  2. Application code ZIP snapshot verified with `zipfile.ZipFile.testzip() is None`.
- [ ] **Post-Migration Smoke Verification:** Inspect `SHOW COLUMNS FROM garbage_reports`, `SHOW COLUMNS FROM users`, `SHOW CREATE TABLE user_webauthn_credentials`, execute `test_full_suite.py` against staging DB, and test WebAuthn `consume_challenge()` lock concurrency.

### Rollback Strategy
- Maintain a paired rollback script/dump restoration plan (`mysql hubli_smart_waste_ai < pre_p201_staging_dump.sql`) prior to any `MODIFY COLUMN` or `ALTER TABLE`, and keep additive columns nullable so reverting `app.py` from the pre-edit ZIP archive leaves database reads backward-compatible.

---

## 10. Summary of Items Requiring DBA Approval

1. Approval to fix `A-01` (add `category_confidence`, `priority_confidence`, `duplicate_of_report_id`, `duplicate_similarity_score`) and `A-02` (extend `garbage_reports.status` `ENUM` to include `'In Progress'`).
2. Approval to enforce `ascii_bin` collations (`A-04`) and add `users.is_active BOOLEAN NOT NULL DEFAULT TRUE` (`A-05`).
3. Approval to replace non-idempotent `INSERT IGNORE INTO drainage_reports` (`A-03`) and rotate/disable seeded `Password@123` accounts (`A-11`) in any shared staging environment.
4. Explicit sign-off on `ENGINE=InnoDB` defaults, foreign-key deletion behavior (`ON DELETE CASCADE` vs `SET NULL`), UTC session timezone standardization (`A-10`), and staging execution timing (separate from `DRAINAGE_MODULE_SCHEMA_PROPOSAL.md` / `MONITORING_PERSISTENCE_ARCHITECTURE_REDIS_MYSQL.md` DDL unless explicitly bundled).
