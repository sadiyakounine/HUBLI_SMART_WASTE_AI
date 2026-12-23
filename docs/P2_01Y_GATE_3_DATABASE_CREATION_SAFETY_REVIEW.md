# P2-01Y — Gate 3 Database Creation Safety Review

**Review ID:** `P2-01Y`  
**Audit Date:** `2026-12-06` (`17:24 IST`)  
**Mode:** Strictly Read-Only Pre-Authorization Safety Review (Zero databases or DB users created; zero MySQL/Redis/`practice_db` connections; zero SQL, migrations, backups, or restores executed; zero edits to code, tests, `.env`, `.env.staging`, `.gitignore`, ACLs, SQL files, or prior reports)  
**Target Report:** `docs/P2_01Y_GATE_3_DATABASE_CREATION_SAFETY_REVIEW.md`

> [!IMPORTANT]
> **FINAL RECOMMENDATION: `READY FOR GATE 3 APPROVAL REVIEW`**  
> Core database isolation guards, least-privilege `SHOW GRANTS` verification rules, ephemeral `.cnf` credential safeguards, SQL `SIGNAL` / no-`--force` guards, and backup/rollback recovery designs are verified sound. **Gates 3 through 7 remain explicitly `NOT APPROVED`**; Gate 3 authorization should explicitly confirm the concrete `<staging_db_user>@'127.0.0.1'` account name and exact `hubli_smart_waste_ai_staging.*` grant list prior to execution.

---

## 1. Individual Review Findings (`PASS` / `FAIL` / `NEEDS REVIEW`)

| # | Review Area | Verdict | Directly Observed Evidence & Notes |
|---|---|---|---|
| **1** | **Proposed staging database name** | **`PASS`** | Confirmed `hubli_smart_waste_ai_staging` (`utf8mb4` / `utf8mb4_unicode_ci`) in `P2_01M#L72` and `.env.staging` (`P2_01X`). Enforced fail-closed by `db_config.py#L146-L150` (`endswith("_staging")`, rejects `hubli_smart_waste_ai` and `FORBIDDEN_DB_NAMES`). |
| **2** | **Proposed dedicated staging database user & `SHOW GRANTS` verification** | **`NEEDS REVIEW`** *(Account & Host Specifier to Pin at Approval)* | `P2_01M#L76` requires an independent `<staging_db_user>` with **zero** global `*.*` privileges, **zero** dev/prod/`practice_db` grants, and mandatory `SHOW GRANTS` verification. **Detail to pin:** explicitly bind the MySQL host specifier to `@'127.0.0.1'` (matching `.env.staging` `DB_HOST=127.0.0.1`, since `@'localhost'` does not automatically match IPv4 TCP `127.0.0.1` in MySQL 8.0) and finalize exact non-`GRANT OPTION` privileges on `hubli_smart_waste_ai_staging.*`. |
| **3** | **Database creation commands safety** | **`PASS`** | Pre-creation `SHOW DATABASES;` + dev `hubli_smart_waste_ai` table/row snapshot, `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai_staging CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;`, ephemeral `.cnf` credential delivery (no `-p<pw>` or `MYSQL_PWD`), and post-creation dev immutability check (`P2_01M#L73-L76`). |
| **4** | **Schema initialization order (Gate 5)** | **`PASS`** *(With `A-03` Retry Caveat Noted)* | Verified clean linear order (`P2_01M#L79-L102`): identity preflight (`SELECT DATABASE()`) -> cross-DB regex scan stripping ONLY `schema.sql#L1-L2` & `migration_complete.sql#L6` -> SQL `SIGNAL SQLSTATE '45000'` (`--force` off) -> `schema.sql` -> `migration_complete.sql` -> `P2-01D` additive DDL (`A-01`–`A-06`). **Caveat:** `migration_complete.sql#L203-L205` (`A-03`) is non-idempotent on raw re-runs, so failed runs must taint & recreate empty DB rather than retrying `migration_complete.sql` blindly. |
| **5** | **Development database non-modification guarantee** | **`PASS`** | Combined enforcement: `db_config.py#L146-L156` rejects `hubli_smart_waste_ai` under `APP_ENV=staging`; `<staging_db_user>` lacks any grants on `hubli_smart_waste_ai.*`; before/after dev row-count verification required at Gate 3. Live `test_full_suite.py#L30` hardcoded `hubli_smart_waste_ai` stays blocked behind Gate 6 (`P2_01M#L191`). |
| **6** | **Protection against 7 operational threat vectors** | **`PASS`** | Verified strong defenses across wrong DB selection, dev/prod write prevention, cross-DB SQL scan (`Select-String` confirmed zero other DB names in `schema.sql`/`migration_complete.sql`), partial schema init, unsafe retries, `--force` prohibition, and credential leakage (Section 5). |
| **7** | **Backup, rollback, and failure recovery procedures** | **`PASS`** | Pre-existence check before `mysqldump.exe --result-file`, `"x"` exclusive JSON backups (`backup_restore.py`), `.sha256` + trailer verification pre-restore, `.incomplete` quarantine, tainted partial restore clean drop/recreate (`target_db == 'hubli_smart_waste_ai_staging'`), and `.cnf` unlink check (`P2_01M#L146-L161`). |
| **8** | **Unresolved prerequisites, blockers & approvals** | **`NEEDS REVIEW`** *(Pending Gate 3 User Approval & Minor Pins)* | Gates 3–7 remain `NOT APPROVED`; live MySQL 8.0 daemon & DBA privileges unverified (cannot connect before Gate 3); Gate 3 user string/host & Gate 5 standalone DDL stream (`A-01`–`A-05`) require explicit confirmation at their respective gates (Section 7). |

---

## 2. Proposed Database & Dedicated User Privilege Specification

### Target Database
- **Name:** `hubli_smart_waste_ai_staging`
- **Charset / Collation:** `utf8mb4` / `utf8mb4_unicode_ci`
- **Isolation Rules (`database/db_config.py#L135-L156`):**
  - Matches `^[A-Za-z0-9_]+$`, absent from `FORBIDDEN_DB_NAMES`, ends with `_staging`, and `!= 'hubli_smart_waste_ai'`.
  - Rejected fail-closed when `APP_ENV=development` or `APP_ENV=production`.

### Dedicated Staging Database User Specification
- **Credential Independence:** Newly generated username and CSPRNG password; **zero** reuse of development `.env` or production credentials.
- **Host Binding:** Bind explicitly to **`'127.0.0.1'`** (`'<staging_db_user>'@'127.0.0.1'`) to match `.env.staging` (`DB_HOST=127.0.0.1`) cleanly via loopback IPv4 TCP without granting remote `'%'` wildcard access.
- **Allowed Schema-Scoped Privileges (`hubli_smart_waste_ai_staging.*` ONLY):**
  - **Application + Gate 5 Schema Init / Backup Scope:** `SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES, CREATE VIEW, SHOW VIEW, CREATE ROUTINE, ALTER ROUTINE, EXECUTE, TRIGGER, LOCK TABLES` on `` `hubli_smart_waste_ai_staging`.* `` *(or schema-scoped `ALL PRIVILEGES` on `` `hubli_smart_waste_ai_staging`.* `` without `GRANT OPTION`; optionally narrow after Gate 5 if separating DBA init from runtime DML)*.
- **Explicitly Prohibited Privileges:**
  - Zero global privileges beyond implicit `USAGE ON *.*` (never `ALL PRIVILEGES ON *.*`, `SUPER`, `GRANT OPTION`, `CREATE USER`, `FILE`, `PROCESS`, `RELOAD`, or `SHUTDOWN`).
  - Zero grants on `hubli_smart_waste_ai.*`, `practice_db.*`, `mysql.*`, `information_schema` write paths, or any `*_prod.*` database.

### Independent `SHOW GRANTS` Verification Protocol
1. As DBA session (immediately post-`GRANT`):
   ```sql
   SHOW GRANTS FOR '<staging_db_user>'@'127.0.0.1';
   ```
   Confirm **only** `GRANT USAGE ON *.*` and `GRANT ... ON `hubli_smart_waste_ai_staging`.*` appear, with zero `WITH GRANT OPTION` and zero other database targets.
2. Independent verification logged in via ephemeral `.cnf` **as `<staging_db_user>@'127.0.0.1'`** (Gate 3 / pre-Gate 4 validation):
   ```sql
   SHOW GRANTS;
   SHOW DATABASES;
   ```
   Confirm `hubli_smart_waste_ai` and `practice_db` are neither listed nor accessible (`SELECT DATABASE()` / negative privilege boundary verified without touching dev data).

---

## 3. Exact Proposed Gate 3 Commands Reviewed *(Not Executed)*

> **Pre-Condition:** Execute ONLY after explicit Gate 3 authorization; keep all passwords out of CLI flags (`-p...`), environment (`MYSQL_PWD`), and logs using an ephemeral BOM-free `%TEMP%` `.cnf` file (`chmod` / user-only `icacls`) deleted inside `try/finally` with `assert not os.path.exists(cnf_path)`.

1. **Pre-Creation Baseline Snapshot (`mysql.exe --defaults-extra-file="<dba_cnf>"`, read-only):**
   ```sql
   SHOW DATABASES;
   SHOW DATABASES LIKE 'hubli_smart_waste_ai_staging';
   SELECT TABLE_NAME, TABLE_ROWS
   FROM INFORMATION_SCHEMA.TABLES
   WHERE TABLE_SCHEMA = 'hubli_smart_waste_ai'
   ORDER BY TABLE_NAME;
   ```
   Verify `hubli_smart_waste_ai_staging` returns `0` rows before creation and record exact baseline `hubli_smart_waste_ai` table inventory.

2. **Empty Staging Database & Dedicated User Creation (Non-destructive):**
   ```sql
   CREATE DATABASE hubli_smart_waste_ai_staging
     CHARACTER SET utf8mb4
     COLLATE utf8mb4_unicode_ci;

   CREATE USER '<staging_db_user>'@'127.0.0.1'
     IDENTIFIED BY '<generated_independent_password>';

   GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES,
         CREATE VIEW, SHOW VIEW, CREATE ROUTINE, ALTER ROUTINE, EXECUTE, TRIGGER, LOCK TABLES
     ON `hubli_smart_waste_ai_staging`.*
     TO '<staging_db_user>'@'127.0.0.1';

   SHOW GRANTS FOR '<staging_db_user>'@'127.0.0.1';
   ```
   *(Using `CREATE DATABASE` without `IF NOT EXISTS` after confirming `0` rows prevents silently adopting a leftover database; alternatively `IF NOT EXISTS` is safe once step 1 proves absence.)*

3. **`.env.staging` Credential Update & ACL Re-Verification:**
   - Update only `DB_USER` and `DB_PASSWORD` in `.env.staging` from `pending_gate3_staging_user` / `replace_me` to the verified `<staging_db_user>` and generated password without exposing secrets.
   - Re-verify `icacls.EXE` / `Get-Acl` keeps `AreAccessRulesProtected: True` and `DESKTOP-55BALGA\hp:(R,W)` exclusively.

4. **Post-Creation Development Non-Modification Re-Check:**
   - Re-run `INFORMATION_SCHEMA.TABLES` count check on `hubli_smart_waste_ai` confirming zero table or row changes, and assert temporary `.cnf` deletion (`not os.path.exists(cnf_path)`).

---

## 4. Schema Initialization Safety Assessment (Gate 5 Scope — Reviewed Read-Only)

Direct inspection of [`database/schema.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/schema.sql) (`75` lines), [`database/migration_complete.sql`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql) (`244` lines), `P2-01A`, `P2-01B`, and `P2-01D` confirms:

1. **Cross-DB Reference Scan Result on Current Disk Files (`Select-String`):**
   - `database/schema.sql`: contains `CREATE DATABASE IF NOT EXISTS hubli_smart_waste_ai;` (`#L1`) and `USE hubli_smart_waste_ai;` (`#L2`) — zero other DB qualifiers in `#L4-L75`.
   - `database/migration_complete.sql`: contains `USE hubli_smart_waste_ai;` (`#L6`) and `SET @dbname = DATABASE();` (`#L55`, dynamically resolving to `'hubli_smart_waste_ai_staging'`) — zero other `USE`, zero `practice_db`, and zero `_prod` qualifiers.
2. **Deterministic Order & Guards (`P2_01M#L79-L102`):**
   - **Pre-flight:** Connected client checks `SELECT DATABASE() == 'hubli_smart_waste_ai_staging'`.
   - **Stream transform:** Original `.sql` files stay **unmodified** on disk; ephemeral staging stream strips ONLY `schema.sql#L1-L2` and `migration_complete.sql#L6`, prepends `USE hubli_smart_waste_ai_staging;` + `_verify_staging_target_or_abort()` `SIGNAL SQLSTATE '45000'`, and asserts fail-closed regex match returns zero hits for `\bpractice_db\b`, `\bhubli_smart_waste_ai\b(?!_staging)`, and `_prod\b`.
   - **Execution Sequence:** `schema.sql` (`5` base tables) -> `migration_complete.sql` (`9` operational/WebAuthn tables + `7` `ALTER` columns on `garbage_reports` + baseline seeds + backfill) -> `P2-01D` additive DDL (`A-01` 4 ML columns, `A-02` `'In Progress'` ENUM after status pre-check, `A-04` `ascii_bin` collations, `A-05` `users.is_active`, `A-03`/`A-06` notes) -> `SELECT @@sql_mode` verifying `STRICT_TRANS_TABLES`.
3. **Identified Schema Safety Nuance (`A-03`):**
   - Because `migration_complete.sql#L203-L205` uses `INSERT IGNORE INTO drainage_reports` without a `UNIQUE` key, unmodified `migration_complete.sql` must execute **once only** on a clean empty `hubli_smart_waste_ai_staging`. Any aborted run must drop/recreate the empty staging schema rather than re-running `migration_complete.sql`.

---

## 5. Development / Production Isolation & Threat Matrix

| Threat Vector | Guard Mechanism Verified | Assessment |
|---|---|---|
| **Wrong database selection** | Clean-shell rule (mitigating `load_dotenv(..., override=False)`), explicit `ENV_FILE=.env.staging`, `APP_ENV=staging` requirement (`db_config.py#L146-L150`), `SELECT DATABASE()` preflight, SQL `SIGNAL SQLSTATE '45000'`. | **Strong** |
| **Accidental prod/dev modification** | `db_config.py` blocks `hubli_smart_waste_ai` under `staging` and blocks `*_staging` / `staging_*` / `*_staging_*` under `development`/`production`; `FORBIDDEN_DB_NAMES` blocks `practice_db` and MySQL system schemas; least-privilege MySQL user holds zero dev/prod/`practice_db` grants. | **Strong** *(Note: `tests/test_full_suite.py#L30` still hardcodes `SHOW TABLES FROM hubli_smart_waste_ai` and remains gated behind Gate 6 fix)* |
| **Cross-database SQL references** | Stripping `schema.sql#L1-L2` & `migration_complete.sql#L6` in-stream + regex rejection of `\bpractice_db\b`, `\bhubli_smart_waste_ai\b(?!_staging)`, `_prod\b`; verified `0` hidden DB references in `#L4-L75` / `#L7-L244`. | **Strong** |
| **Partial schema initialization** | `--force` prohibited; non-zero exit aborts immediately; tainted schema requires explicit target-verified drop/recreate of empty `hubli_smart_waste_ai_staging`. | **Strong** |
| **Unsafe retries** | Never blind-retry `mysql.exe` on half-migrated state (prevents `A-03` `drainage_reports` duplicate rows and half-applied DDL drift). Requires clean drop/recreate or verified snapshot restore. | **Strong** |
| **Accidental `--force` execution** | Explicitly prohibited in `P2_01M#L97` and Section 8 Gate 5 (`#L233`). | **Strong** |
| **Credential leakage** | `.env.staging` protected by `.gitignore` + NTFS ACL (`DESKTOP-55BALGA\hp:(R,W)`); ephemeral BOM-free `.cnf` in `%TEMP%` with user ACL + `try/finally` unlink + `assert not os.path.exists(cnf_path)`; zero `-p<pw>` CLI args or `MYSQL_PWD`. | **Strong** |

---

## 6. Rollback and Failure-Recovery Assessment

Reviewed `P2_01M` Section 4 (`#L146-L161`) without running backups or restores:
- **Dump Safety:** `mysqldump.exe --result-file="<dump_path>"` requires `assert not os.path.exists(dump_path)` beforehand, uses collision-free `<YYYYMMDD_HHMMSS_ffffff>_<hex6>` filenames under gitignored `scratch/staging_dumps/`, passes positional `hubli_smart_waste_ai_staging` (no `--databases`, no PowerShell `>`), and emits `<dump>.sql.sha256`.
- **JSON Export Safety:** `database/backup_restore.py` routes to `database/backups/staging/` using `"x"` exclusive open mode, preserving existing dev `backup_hdmc_20261120_192735.json`.
- **Failure Recovery Rules:**
  - Failed or truncated dumps lacking `-- MySQL dump` / `-- Dump completed on` are quarantined to `.incomplete` without `.sha256` and cannot be restored.
  - Pre-restore checks require SHA-256 verification, trailer check, and zero `hubli_smart_waste_ai` / `practice_db` `USE` statements.
  - Mid-restore `mysql.exe` abort marks staging tainted and recovers **only** after verifying `target_db == 'hubli_smart_waste_ai_staging'` (`!= 'hubli_smart_waste_ai'` and `!= 'practice_db'`) before drop/recreate and clean restore.

---

## 7. Unresolved Prerequisites, Risks & Required Approvals

1. **Formal Gate 3 Authorization Required (`NOT APPROVED`):** DBA + Project Owner must explicitly approve Gate 3 before any MySQL connection, database creation, or user creation executes. (Gates 4–7 also remain `NOT APPROVED`.)
2. **Concrete Staging Username & `@'127.0.0.1'` Host Specifier:** Confirm the exact Gate 3 MySQL username (replacing `pending_gate3_staging_user`) and bind to `@'127.0.0.1'` (or `@'localhost'` ONLY if `.env.staging` `DB_HOST` were aligned; keeping `DB_HOST=127.0.0.1` + `'@127.0.0.1'` avoids socket vs TCP mismatch).
3. **Live MySQL 8.0 Reachability & DBA Credentials Unverified:** Because zero MySQL connections are permitted during Gate 2/P2-01Y, local MySQL 8.0 availability on `127.0.0.1:3306` and admin auth readiness will be confirmed only when Gate 3 executes.
4. **Gate 5 Standalone Additive DDL Script Prep (Downstream):** `P2-01D` SQL fixes (`A-01`, `A-02`, `A-04`, `A-05`) currently live in specification docs (`P2_01B`/`P2_01D`) because `schema.sql` and `migration_complete.sql` remain unmodified; Gate 5 will need an exact reviewed staging additive DDL script prior to Gate 5 execution.
5. **Gate 6 `test_full_suite.py#L30` Guard (Downstream):** `SHOW TABLES FROM hubli_smart_waste_ai` at `tests/test_full_suite.py#L30` remains unguarded until Gate 6 adds `SELECT DATABASE()` verification.
6. **`P2-01M`/`P2-01T` Doc-Sync Note:** Preserved unchanged per audit restrictions (Gate 2 stays recorded as `APPROVED / COMPLETED` in `P2-01W` and `PASS` in `P2-01X`).

---

## 8. Final Recommendation & Gate Status

- **Final Recommendation:** **`READY FOR GATE 3 APPROVAL REVIEW`** *(Explicitly confirm `<staging_db_user>@'127.0.0.1'` username and schema-only `hubli_smart_waste_ai_staging.*` privilege list as part of Gate 3 authorization).*
- **Current Gate Status:**
  - **Gate 1:** `APPROVED` (`P2-01U`)
  - **Gate 2:** `APPROVED / COMPLETED` (`P2-01W`, independently verified `PASS` in `P2-01X`; `P2-01M`/`P2-01T` tables left unchanged)
  - **Gates 3–7:** **`NOT APPROVED`**

Stopped here cleanly after creating `docs/P2_01Y_GATE_3_DATABASE_CREATION_SAFETY_REVIEW.md` and awaiting your review and explicit authorization.
