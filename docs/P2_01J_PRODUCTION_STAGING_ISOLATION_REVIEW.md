# Hubballi Smart Waste AI — P2-01J Production-to-Staging Isolation Review

**Review ID:** `P2-01J`  
**Date:** 2026-12-06 (`16:00 IST`)  
**Triggering Observation:** Non-blocking `NEEDS REVIEW` item in [`docs/P2_01I_INDEPENDENT_GATE_1_VERIFICATION.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01I_INDEPENDENT_GATE_1_VERIFICATION.md#L40)  
**Mode:** Strictly Read-Only Inspection & Planning (Zero code, SQL, or test edits; zero MySQL/Redis/`practice_db` access; zero SQL/migrations run; zero `.env.staging` created; auth & WebAuthn preserved)  
**Target Report Path:** [`docs/P2_01J_PRODUCTION_STAGING_ISOLATION_REVIEW.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01J_PRODUCTION_STAGING_ISOLATION_REVIEW.md)

> [!NOTE]
> **RECOMMENDATION: YES — `APP_ENV=production` SHOULD EXPLICITLY REJECT STAGING DATABASE TARGETS.**  
> This is a symmetric 3-line fail-closed guard inside [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py) with zero changes needed in `app.py` or `database/backup_restore.py`. **Awaiting explicit approval before modifying any file.**

---

## 1. Files Inspected

- [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py) (`lines 1–163`)
- [`tests/test_database_backup_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py) (`lines 170–240`)
- [`tests/test_webauthn_and_auth_security_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py) (`lines 1500–1597`)
- [`docs/P2_01I_INDEPENDENT_GATE_1_VERIFICATION.md`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/docs/P2_01I_INDEPENDENT_GATE_1_VERIFICATION.md) (`lines 1–99`)

---

## 2. Existing Protection Behavior

In [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py):
1. `ALLOWED_APP_ENVS` (`#L16`) accepts `"development"`, `"staging"`, and `"production"`. Unset/blank `APP_ENV` defaults to `"development"` (`#L86-L87`).
2. `get_db_config()` (`#L96-L163`) enforces:
   - Required `DB_HOST`, `DB_USER`, non-placeholder `DB_PASSWORD`, and `DB_NAME` (`#L108-L133` — when `APP_ENV=production`, `DB_NAME` has no fallback and must be explicitly provided).
   - Valid SQL identifier format `^[A-Za-z0-9_]+$` (`#L135-L138`) and `FORBIDDEN_DB_NAMES` denylist (`practice_db`, `mysql`, `information_schema`, `performance_schema`, `sys`) (`#L140-L144`).
   - Staging vs. development guards (`#L146-L155`):
     - `APP_ENV == "staging"` rejects `hubli_smart_waste_ai` and requires `*_staging`.
     - `APP_ENV == "development"` rejects `*_staging`.
3. Both [`app.py#L328-L335`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L328-L335) and [`database/backup_restore.py#L30-L37`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L30-L37) call `get_db_config()` directly for every MySQL connection.

---

## 3. Identified Gap

- [`database/db_config.py#L146-L155`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py#L146-L155) contains **no guard when `APP_ENV == "production"`**.
- Consequently:
  1. If a production deployment sets `APP_ENV=production` in shell/process env while inheriting `DB_NAME=hubli_smart_waste_ai_staging` (e.g., from a copied `.env.staging` or stale variable), `get_db_config()` **allows production traffic to connect to and mutate the staging database**.
  2. [`database/backup_restore.py#L58-L117`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py#L58-L117) would write staging table data into `database/backups/production/backup_production_hubli_smart_waste_ai_staging_*.json`, mislabeling staging data as a production backup.
  3. By contrast, [`tests/test_webauthn_and_auth_security_isolated.py#L1553-L1593`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py#L1553-L1593) and [`tests/test_database_backup_isolated.py#L181-L210`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py#L181-L210) currently test `"development"` and `"staging"`, with **zero assertions covering `APP_ENV=production`**.

---

## 4. Proposed Minimal Correction (Review Proposal — Not Applied)

Extend lines `151–155` of [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py#L151-L155) cleanly without affecting `hubli_smart_waste_ai`, `app.py`, or `backup_restore.py`:

```python
    elif app_env in ("development", "production"):
        if db_lower.endswith("_staging") or db_lower.startswith("staging_") or "_staging_" in db_lower:
            env_label = "Production" if app_env == "production" else "Development"
            raise DatabaseConfigurationError(
                f"{env_label} isolation guard blocked staging schema '{database}' while APP_ENV={app_env}."
            )
```

*(Note: Valid production DB names such as `hubli_smart_waste_ai` or `hubli_smart_waste_ai_prod` remain permitted under `APP_ENV=production`.)*

---

## 5. Required Regression Tests (Zero DB / Mocked `mysql.connector.connect`)

1. **[`tests/test_webauthn_and_auth_security_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py) (`test_14` or new case):**
   - `APP_ENV=production` + `DB_NAME=hubli_smart_waste_ai_staging` (plus case variant `HUBLI_SMART_WASTE_AI_STAGING` and `staging_hubli`) -> raises `DatabaseConfigurationError` without leaking `DB_PASSWORD`.
   - `APP_ENV=production` + missing `DB_NAME` -> raises `DatabaseConfigurationError`.
   - `APP_ENV=production` + `practice_db` -> raises `DatabaseConfigurationError`.
   - `APP_ENV=production` + valid non-staging `DB_NAME` (`hubli_smart_waste_ai` and `hubli_smart_waste_ai_prod`) -> succeeds with `cfg["app_env"] == "production"`.
2. **[`tests/test_database_backup_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py) (`test_08`):**
   - `backup_restore.get_db()` under `APP_ENV=production` + `DB_NAME=hubli_smart_waste_ai_staging` -> raises `DatabaseConfigurationError` before `mysql.connector.connect`.
3. Re-run all `18` isolated suites (`*_isolated.py`, `219+` tests) with zero live MySQL or Redis access.

---

## 6. Potential Compatibility Risks

1. **Production Deployments Reusing Default Schema Name (`LOW / HANDLED`):** Minimal fix intentionally blocks only staging markers (`*_staging`, `staging_*`, `*_staging_*`), leaving `DB_NAME=hubli_smart_waste_ai` fully allowed when `APP_ENV=production`.
2. **Naming Constraint (`NEGLIGIBLE`):** A real production schema must not use `_staging` / `staging_` tokens in its name (standard operational convention).
3. **Authentication, WebAuthn & Gate 2 Compatibility (`ZERO RISK`):** Auth handlers, CSRF, CAPTCHA, WebAuthn (`0 -> 0` Windows Hello compatibility), `clear=True` unit tests, and Gate 2 (`APP_ENV=staging`) behavior are completely unaffected.
4. **Error Propagation in [`database/backup_restore.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/backup_restore.py):** Since `backup_database()` already re-raises `DatabaseConfigurationError` (`#L51-L52`), no changes are needed there.

---

## 7. Exact Files That Would Require Modification (Only If Approved)

1. [`database/db_config.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/db_config.py) (`#L151-L155`)
2. [`tests/test_webauthn_and_auth_security_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py) (`test_14` / new regression assertions)
3. [`tests/test_database_backup_isolated.py`](file:///c:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_database_backup_isolated.py) (`test_08` regression assertion)

*(Zero edits needed in `app.py`, `database/backup_restore.py`, `.gitignore`, `.env`, `.env.example`, or `.sql` files.)*
