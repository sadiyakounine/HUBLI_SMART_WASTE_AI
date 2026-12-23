# P2-01AC — Gate 5 Staging Schema Initialization & Verification Report

**Report ID:** `P2-01AC`  
**Date:** `2026-12-06` (`19:37 IST`)  
**Predecessor Documents:** `docs/P2_01M_STAGING_ENVIRONMENT_SAFETY_READINESS_PLAN.md` (`P2-01Z`), `docs/P2_01AA_GATE_3_DATABASE_IMPLEMENTATION_REPORT.md`, `docs/P2_01AB_GATE_4_CONNECTION_VERIFICATION_REPORT.md`  
**Gate Status:** **Gate 1 = `APPROVED`** (`P2-01U`); **Gate 2 = `APPROVED / VERIFIED`** (`P2-01W`, `P2-01X`); **Gate 3 = `APPROVED / COMPLETED`** (`P2-01AA`); **Gate 4 = `APPROVED / COMPLETED`** (`P2-01AB`); **Gate 5 = `BLOCKED / HALTED AT PREFLIGHT`**; **Gate 6 = `NOT APPROVED`**; **Gate 7 = `NOT APPROVED`**

> [!CAUTION]
> **FAIL-CLOSED PREFLIGHT HALT — ZERO DDL EXECUTED:**  
> Gate 5 halted cleanly during **Section 1 Mandatory Preflight (`SHOW GRANTS;` Privilege Check)** before running any schema creation, migration, or additive DDL statement.  
> **`'hubli_staging_app'@'127.0.0.1'`** intentionally holds strictly DML privileges (`SELECT, INSERT, UPDATE, DELETE` on `` `hubli_smart_waste_ai_staging`.* `` per Gate 3 / `P2-01Z`) and lacks the DDL/routine privileges (`CREATE`, `ALTER`, `INDEX`, `REFERENCES`, `DROP`, `CREATE ROUTINE`, `ALTER ROUTINE`) required to execute the `SIGNAL` stored procedure guard, `database/schema.sql`, `database/migration_complete.sql`, and `P2-01D` additive DDL.  
> Per Section 5 failure-handling rules, execution **stopped immediately** without using `--force`, without silently substituting DBA privileges for staging-user execution, without unauthorized privilege escalation, and without partial schema state (`staging_table_count = 0`).

---

## 1. Mandatory Preflight Verification Results

| # | Preflight Check | Verdict | Observed Evidence |
|---|---|---|---|
| **PF-01** | MySQL 8.0 availability & `.env.staging` load | **`PASS`** | Connected via ephemeral BOM-free `.cnf` (`CNFS_REMOVED= True`, zero secrets logged): `version = 8.0.46`, `sql_mode = ONLY_FULL_GROUP_BY,STRICT_TRANS_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION`. |
| **PF-02** | Staging session & target database identity | **`PASS`** | `CURRENT_USER() = hubli_staging_app@127.0.0.1`, `SELECT DATABASE() = hubli_smart_waste_ai_staging` (`STG_PREFLIGHT_RC= 0`). |
| **PF-03** | Staging emptiness baseline | **`PASS`** | `SHOW TABLES;` returned empty (`staging_table_count = 0`, `staging_routine_count = 0`). Zero pre-existing or partial objects. |
| **PF-04** | Canonical SQL cross-database scan | **`PASS`** | Static scan of canonical `database/schema.sql` (after stripping `#L1-L2`) and `database/migration_complete.sql` (after stripping `#L6`) returned `hits:[]` (zero `practice_db`, `_prod`, unstripped `hubli_smart_waste_ai`, `DROP DATABASE`, `DROP TABLE`, or `TRUNCATE` directives). Source files remain untouched. |
| **PF-05** | Development database baseline snapshot | **`PASS`** | Captured read-only `INFORMATION_SCHEMA.TABLES` baseline across all `12` tables in `hubli_smart_waste_ai` (`DBA_BASELINE_RC= 0`, Section 4). |
| **PF-06** | Staging account DDL/routine privilege check | **`FAIL (BLOCKED)`** | `SHOW GRANTS;` returned strictly:<br>1. ``GRANT USAGE ON *.* TO `hubli_staging_app`@`127.0.0.1` ``<br>2. ``GRANT SELECT, INSERT, UPDATE, DELETE ON `hubli_smart_waste_ai_staging`.* TO `hubli_staging_app`@`127.0.0.1` ``<br>`STG_HAS_DDL_PRIVS= False`, `STG_HAS_ROUTINE_PRIVS= False`. |

---

## 2. Planned SQL Execution Order & Exit Codes

Because **PF-06 failed cleanly during preflight**, no SQL initialization stage was started (`0` partial DDL failures, `0` non-idempotent `A-03` re-runs):

| Stage | Target Script / Spec | Execution Status | Notes |
|---|---|---|---|
| **Guard** | Target preflight + SQL `SIGNAL SQLSTATE '45000'` (`_verify_staging_target_or_abort`) | **Not Executed (Halted at PF-06)** | Requires `CREATE ROUTINE` / `ALTER ROUTINE` / `EXECUTE` if run as `hubli_staging_app`. |
| **Stage 1** | `database/schema.sql` | **Not Executed (`N/A`)** | Requires `CREATE` privilege on `hubli_smart_waste_ai_staging.*`. |
| **Stage 2** | `database/migration_complete.sql` | **Not Executed (`N/A`)** | Requires `CREATE`, `ALTER`, `INDEX`, `REFERENCES` privileges (plus non-idempotent `A-03` once-only rule). |
| **Stage 3** | `P2-01D` approved additive DDL (`A-01`, `A-02`, `A-04`, `A-05`) | **Not Executed (`N/A`)** | Requires `ALTER` privilege on `garbage_reports`, `users`, `user_webauthn_credentials`, `webauthn_challenges`. |

---

## 3. Structural Verification Results

- **Observed State on `hubli_smart_waste_ai_staging`:**
  - `staging_table_count`: **`0`** (`[]`)
  - `staging_routine_count`: **`0`**
  - Views / triggers / procedures / primary keys / foreign keys / indexes / synthetic seed data: **None created (`0` objects)** because execution stopped cleanly prior to Stage 1.
- **Compliance Note:** No schema objects were invented, fabricated, or partially created; the staging database remains identically empty as provisioned in Gate 3.

---

## 4. Development & Isolation Verification

- **Development Database (`hubli_smart_waste_ai`) Integrity (`12/12` Tables Unchanged vs. `P2-01AB` Baseline):**

| Table Name | Prior Gate 4 State (`P2-01AB`) | Gate 5 Preflight Observed (`TABLE_ROWS`) | Status |
|---|---|---|---|
| `audit_logs` | `135` | `135` | **Unchanged** |
| `cleanup_tasks` | `0` | `0` | **Unchanged** |
| `collection_vehicles` | `4` | `4` | **Unchanged** |
| `complaint_feedback` | `0` | `0` | **Unchanged** |
| `drainage_reports` | `2` | `2` | **Unchanged** |
| `garbage_reports` | `60` | `60` | **Unchanged** |
| `green_spaces` | `1` | `1` | **Unchanged** |
| `residential_streets` | `2` | `2` | **Unchanged** |
| `shops` | `2` | `2` | **Unchanged** |
| `smart_bins` | `6` | `6` | **Unchanged** |
| `users` | `6` | `6` | **Unchanged** |
| `violation_records` | `1` | `1` | **Unchanged** |

- **Access & File Protection Confirmations:**
  - Zero access to `practice_db` or any production schema.
  - Zero Redis connections; zero backups, restores, or application-wide tests run; zero edits to canonical SQL files or `.env.staging`.
  - `.env.staging` ACL intact (`Owner: DESKTOP-55BALGA\hp`, `AreAccessRulesProtected: True`, `DESKTOP-55BALGA\hp Allow  Write, Read, Synchronize`).
  - All `11` protected files match their identical 16-char SHA-256 prefixes: `db_config.py` (`83c3064f8328bd6c`), `app.py` (`8fe32f577fab64f0`), `backup_restore.py` (`0369483a51be3f8d`), `schema.sql` (`670d53ecf5c49c67`), `migration_complete.sql` (`30834345d84a16f3`), `.env` (`c82d6e41ea4914c7`), `.env.example` (`65ccb89eb4563473`), `.gitignore` (`ad054466f147f6d5`), `tests/test_full_suite.py` (`0541f1f18e1e3964`), `tests/test_database_backup_isolated.py` (`ac480d796e5e9d5b`), `tests/test_webauthn_and_auth_security_isolated.py` (`d8bd172aff1f68ec`).

---

## 5. Failure Stage Analysis & Safe Recovery Recommendation

- **Exact Failure Stage:** **Gate 5 — Mandatory Preflight `PF-06` (`SHOW GRANTS;` Privilege Check)**.
- **Root Cause:** Architectural separation implemented in Gate 3 (`P2-01Z` / `P2-01AA` / `P2-01M#L85`) intentionally grants `'hubli_staging_app'@'127.0.0.1'` runtime DML-only privileges (`SELECT, INSERT, UPDATE, DELETE`) while assigning Gate 5 DDL initialization to a DBA session — whereas the Gate 5 execution request required performing all operations exclusively using the `'hubli_staging_app'@'127.0.0.1'` staging account.
- **Database Cleanup Needed:** **None** (`hubli_smart_waste_ai_staging` has `0` tables and `0` routines; no database drop or rollback is required).
- **Safe Recovery Options (Explicit Authorization Required Before Retrying Gate 5):**
  1. **Option A (Recommended — Preserves Strict Least Privilege per `P2-01M#L85`):** Explicitly authorize DBA execution (`root@localhost` / DBA `.cnf` targeting strictly `--database=hubli_smart_waste_ai_staging` with SQL `SIGNAL` guard and no `--force`) for the Gate 5 DDL initialization stages (`schema.sql` -> `migration_complete.sql` -> `P2-01D` DDL), then run all structural & functional verification queries as `'hubli_staging_app'@'127.0.0.1'`. `'hubli_staging_app'@'127.0.0.1'` never acquires `CREATE`/`ALTER`/`DROP`.
  2. **Option B (Scoped Temporary DDL Window on Staging User):** Explicitly authorize temporary Gate 5 DDL grant (``GRANT CREATE, ALTER, INDEX, REFERENCES, DROP, CREATE ROUTINE, ALTER ROUTINE, EXECUTE ON `hubli_smart_waste_ai_staging`.* TO 'hubli_staging_app'@'127.0.0.1';``), execute Gate 5 completely as `'hubli_staging_app'@'127.0.0.1'`, and immediately `REVOKE` those DDL/routine privileges back down to `SELECT, INSERT, UPDATE, DELETE` at Gate 5 closure (re-verifying `SHOW GRANTS`).

---

## 6. Exact Gate Status

- **Gate 1:** `APPROVED` (`P2-01U`)
- **Gate 2:** `APPROVED / VERIFIED` (`P2-01W`, `P2-01X`)
- **Gate 3:** `APPROVED / COMPLETED` (`P2-01AA`)
- **Gate 4:** `APPROVED / COMPLETED` (`P2-01AB`)
- **Gate 5:** **`BLOCKED / HALTED AT PREFLIGHT`** *(Zero partial DDL applied; awaiting explicit authorization of Option A or Option B)*
- **Gate 6:** **`NOT APPROVED`**
- **Gate 7:** **`NOT APPROVED`**
