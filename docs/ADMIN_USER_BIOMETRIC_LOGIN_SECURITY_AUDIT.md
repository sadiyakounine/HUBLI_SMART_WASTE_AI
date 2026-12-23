# Hubballi Smart Waste AI — Independent Security Audit Report: Stage 1 Auth Hardening & Stage 2 WebAuthn Biometric / Passkey Login

**Audit Date:** 2026-11-25  
**Scope:** Independent, read-only security audit of Stage 1 authentication/session/CSRF hardening and Stage 2 WebAuthn/Passkey biometric login across all 20 designated files in `HUBLI_SMART_WASTE_AI_ANTIGRAVITY`.  
**Database / Hardware Boundaries:** Strictly zero live MySQL connections, zero SQL/migration execution, zero `practice_db` access, zero external network calls, zero package changes, zero source-code edits, and zero physical Windows Hello / browser runs.

---

## 1. Evidence & Verification Scope Separation

| Verification Tier | Executed in This Audit? | Coverage & Limitations |
| :--- | :--- | :--- |
| **Static Code & Template Inspection** | **Yes** | Line-by-line review of all 20 files listed in scope (`app.py`, `services/webauthn_auth.py`, `static/webauthn_client.js`, `static/app.js`, all HTML templates in scope, `requirements.txt`, `.env.example`, `database/migration_complete.sql`, and `tests/test_webauthn_and_auth_security_isolated.py`). |
| **Isolated In-Memory Unit & Route Tests** | **Yes** | Executed all 48 existing `*_isolated.py` tests (including all 9 tests in `tests/test_webauthn_and_auth_security_isolated.py` using virtual ECDSA P-256 FIDO2 authenticators against `InMemoryWebAuthnRepository`, with `get_db()` explicitly forbidden) plus 7 adversarial isolated probes (`audit_security_stage2_probes.py` in Antigravity scratch, with `get_db()` blocked via `AssertionError`). |
| **Live MySQL Schema & Transaction Execution** | **No (Not Verified)** | Real MySQL execution, collation behavior, foreign-key actions, and transaction isolation on live `hubli_smart_waste_ai` tables were not executed. Mocked multi-connection concurrency (`test_probe_01`) was used to test `MySqlWebAuthnRepository` SQL flow. |
| **Real Browser & Windows Hello Hardware** | **No (Not Verified)** | Live `navigator.credentials.create()` / `navigator.credentials.get()` in Edge/Chrome against `http://localhost:5000` (or HTTPS) and physical Windows Hello TPM/biometric prompts were not tested. |

> **Non-Production Disclaimer:** Passing isolated in-memory tests does **not** establish production readiness. High-severity findings exist in the wired MySQL challenge-consumption path, default credential fallback, and non-admin workflow endpoint access control, alongside unverified live browser and database execution.

---

## 2. Requirements Audit Matrix (15 Security Requirements)

| # | Requirement | Status | Highest Finding Severity | Primary File & Line References |
| :- | :--- | :--- | :--- | :--- |
| 1 | Random, single-use, TTL-bound, user- & operation-bound WebAuthn challenges | **FAIL** | **HIGH** | [webauthn_auth.py#L482-L518](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L482-L518), [app.py#L201-L220](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L201-L220) |
| 2 | Registration cannot attach a passkey to another user's account | **PASS** | **LOW** | [app.py#L1356-L1388](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1356-L1388), [webauthn_auth.py#L736-L834](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L736-L834) |
| 3 | Ordinary-user credentials cannot authenticate as administrators | **PASS** | **LOW** | [webauthn_auth.py#L857-L867](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L857-L867), [webauthn_auth.py#L949-L995](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L949-L995) |
| 4 | User roles are always retrieved and verified server-side | **PASS** | **MEDIUM** | [app.py#L72-L114](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L72-L114), [app.py#L367-L387](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L367-L387), [webauthn_auth.py#L149-L159](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L149-L159) |
| 5 | Signature, origin, RP ID, UV, ownership, and sign-counter checks | **PASS** | **MEDIUM** | [webauthn_auth.py#L625-L640](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L625-L640), [webauthn_auth.py#L778-L800](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L778-L800), [webauthn_auth.py#L996-L1025](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L996-L1025) |
| 6 | Password fallback functional and cannot bypass admin security | **PASS** | **MEDIUM** | [app.py#L1207-L1222](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1207-L1222), [app.py#L1324-L1353](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1324-L1353) |
| 7 | Session regeneration, idle/absolute timeouts, cookie flags, and logout | **PASS** | **MEDIUM** | [app.py#L92-L108](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L92-L108), [app.py#L266-L335](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L266-L335), [app.py#L1283-L1290](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1283-L1290) |
| 8 | CSRF coverage across state-changing routes, forms, and JS fetch | **PASS** | **LOW** | [app.py#L296-L352](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L296-L352), [webauthn_client.js#L10-L63](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/static/webauthn_client.js#L10-L63), [app.py#L1225](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1225) |
| 9 | Passwordless quick-login cannot bypass admin authentication | **PASS** | **LOW** | [app.py#L105-L106](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L105-L106), [app.py#L1225-L1248](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1225-L1248), [login.html#L63-L94](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/templates/login.html#L63-L94) |
| 10 | Passkey removal, revocation, and recovery protected from unauthorized access | **PASS** | **MEDIUM** | [app.py#L1456-L1556](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1456-L1556), [webauthn_auth.py#L1041-L1083](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L1041-L1083) |
| 11 | No biometric images/templates, passwords, private keys, or raw tokens stored/logged | **FAIL** | **HIGH** | [app.py#L183-L189](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L183-L189), [migration_complete.sql#L170-L178](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L170-L178), [webauthn_auth.py#L61-L106](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L61-L106) |
| 12 | Database migration definitions match repository implementation | **PASS** | **MEDIUM** | [migration_complete.sql#L9-L19](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L9-L19), [migration_complete.sql#L213-L244](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/database/migration_complete.sql#L213-L244), [webauthn_auth.py#L427-L592](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/services/webauthn_auth.py#L427-L592) |
| 13 | No authentication or administrative endpoint bypasses security controls | **FAIL** | **HIGH** | [app.py#L723-L786](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L723-L786), [app.py#L1589-L1590](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1589-L1590) |
| 14 | Real MySQL persistence wired without silent fallback to in-memory storage | **PASS** | **MEDIUM** | [app.py#L149-L171](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L149-L171), [app.py#L630-L638](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L630-L638), [app.py#L1301-L1305](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1301-L1305), [app.py#L1585-L1587](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1585-L1587) |
| 15 | Login page supports passkey auth for both ordinary users and administrators | **PASS** *(Code / Isolated)* | **LOW** *(Browser Not Verified)* | [login.html#L32-L61](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/templates/login.html#L32-L61), [webauthn_client.js#L77-L203](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/static/webauthn_client.js#L77-L203), [app.py#L1401-L1454](file:///C:/Users/hp/Downloads/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/HUBLI_SMART_WASTE_AI_ANTIGRAVITY/app.py#L1401-L1454) |

---

## 3. Detailed Requirement-by-Requirement Security Evaluation

### Requirement 1: Random, Single-Use, TTL-Bound, User- and Operation-Bound Challenges
- **Result:** **FAIL**
- **Severity:** **HIGH**
- **File & Line References:**
  - `services/webauthn_auth.py#L55, L623, L696-L727, L760-L771` (`begin_registration` / `complete_registration`)
  - `services/webauthn_auth.py#L886-L909, L932-L943, L960-L976` (`begin_authentication` / `complete_authentication`)
  - `services/webauthn_auth.py#L316-L335` (`InMemoryWebAuthnRepository.consume_challenge`)
  - `services/webauthn_auth.py#L482-L518` (`MySqlWebAuthnRepository.consume_challenge`)
  - `app.py#L201-L220` (`query_one`, `execute`)
  - `database/migration_complete.sql#L233-L244` (`webauthn_challenges`)
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_06`):* Challenge generation (`secrets.token_bytes(32)`, `secrets.token_hex(24)`), TTL (`120s`, minimum floor `30s`), ceremony type (`"registration"` vs `"authentication"`), and user/role binding pass in `WebAuthnService`. `InMemoryWebAuthnRepository.consume_challenge` is atomic under `threading.Lock` (`L323-L335`).
  - *Adversarial Finding (`test_probe_01` + Code Inspection):* `MySqlWebAuthnRepository.consume_challenge()` (`L489-L497`) executes `SELECT * FROM webauthn_challenges WHERE challenge_id = %s AND consumed = FALSE` (`query_one`) followed by `UPDATE webauthn_challenges SET consumed = TRUE WHERE challenge_id = %s AND consumed = FALSE` (`execute`) on **two separate database connections** (`app.py#L201-L220`), without `SELECT ... FOR UPDATE`, transaction wrapping, or checking `cursor.rowcount == 1` (`execute` returns `cur.lastrowid` only). Under concurrent requests presenting the same `challenge_id` and a `sign_count == 0` assertion (permitted by WebAuthn for Windows Hello / synced passkeys), both requests read `consumed = FALSE` and both succeed in authenticating from a single challenge (`test_probe_01`: 2 concurrent completions succeeded, 0 rejected). Additionally, expired or consumed rows in `webauthn_challenges` are never purged.
- **Recommended Correction:** Wrap challenge consumption inside one MySQL transaction (`START TRANSACTION` -> `SELECT ... FOR UPDATE` or atomic `UPDATE webauthn_challenges SET consumed = TRUE WHERE challenge_id = %s AND consumed = FALSE AND ceremony_type = %s AND expires_at > UTC_TIMESTAMP()` checking `cursor.rowcount == 1`) and periodically prune expired/consumed rows.

---

### Requirement 2: Registration Cannot Attach a Passkey to Another User's Account
- **Result:** **PASS**
- **Severity:** **LOW** (minor race-condition error handling gap)
- **File & Line References:**
  - `app.py#L1356-L1388` (`api_webauthn_register_options`, `api_webauthn_register_verify`)
  - `services/webauthn_auth.py#L641-L667, L669-L734, L736-L834, L520-L542`
  - `database/migration_complete.sql#L216` (`credential_id VARCHAR(512) NOT NULL UNIQUE`)
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_01`, `test_02`, `test_08`):* Both registration routes require `@login_required`, extract `uid = int(session["user"]["user_id"])` strictly from the signed server session, ignore any caller-supplied `user_id`/`username`, pass `expected_user_id=user.user_id` to `consume_challenge()`, re-verify enrollment step-up/password freshness at completion (`L755`), and reject globally duplicate `credential_id` values (`409 CREDENTIAL_ALREADY_REGISTERED`, backed by SQL `UNIQUE`).
  - *Minor Finding (**LOW**):* `MySqlWebAuthnRepository.create_credential()` (`L521-L542`) checks `get_credential_by_id()` before `INSERT` without catching `mysql.connector.IntegrityError`; SQL still prevents cross-account overwrite, but a concurrent duplicate insert raises an unhandled `Error` handled as HTML 500 instead of JSON `409`.
- **Recommended Correction:** Catch MySQL duplicate-key `IntegrityError` in `MySqlWebAuthnRepository.create_credential()` and translate to `WebAuthnServiceError("CREDENTIAL_ALREADY_REGISTERED", 409, ...)`.

---

### Requirement 3: Ordinary-User Credentials Cannot Authenticate as Administrators
- **Result:** **PASS**
- **Severity:** **LOW** (defense-in-depth verified)
- **File & Line References:**
  - `services/webauthn_auth.py#L857-L867, L949-L995`
  - `app.py#L367-L387, L1427-L1438, L1504-L1556`
  - `tests/test_webauthn_and_auth_security_isolated.py#L477-L566` (`test_03`, `test_04`)
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_03`, `test_04`):* Five independent controls prevent ordinary-user credentials from authenticating as admin: (1) `begin_authentication` rejects `login_scope="admin"` for non-admins (`403 ADMIN_ROLE_REQUIRED`); (2) `begin_authentication` restricts `allow_credentials` for admin accounts to `registered_role == "admin"`; (3) `complete_authentication` rejects cross-account credentials (`pending.user_id != stored.user_id` -> `403`) and role changes since challenge creation (`403 ROLE_MISMATCH_REJECTED`); (4) `complete_authentication` rejects `effective_scope == "admin"` if `user.role != "admin"` and rejects non-admin `registered_role` credentials even if the account was subsequently promoted (`403 ROLE_ESCALATION_BLOCKED`); (5) `/api/webauthn/login/verify` sets `session["user"]["role"]` from verified `auth_res.user.role`, and admin endpoints enforce `@role_required("admin")`.
- **Recommended Correction:** No defect identified in WebAuthn role isolation; address non-atomic MySQL challenge consumption (Req 1) and `/staff/*` route authorization (Req 13) to maintain overall platform privilege isolation.

---

### Requirement 4: User Roles Are Always Retrieved and Verified Server-Side
- **Result:** **PASS**
- **Severity:** **MEDIUM** (role staleness in stateless cookies; `users.is_active` absent; weak-secret fail-open default)
- **File & Line References:**
  - `app.py#L72-L114, L266-L285, L367-L387, L1212-L1214, L1271-L1275, L1427-L1438`
  - `services/webauthn_auth.py#L149-L159, L450-L462, L830, L967-L994`
  - `database/migration_complete.sql#L9-L19`
  - `.env.example#L10-L11`
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_04`, `test_09`):* Client payloads never control user roles: `/register` hardcodes `'citizen'`, `/login` and `WebAuthnService` fetch `role` from DB `users`, `stored.registered_role` is assigned from `user.role` during registration, and `@role_required` validates `session["user"].get("role")` stored in Flask's HMAC-signed session cookie.
  - *Findings:*
    1. **MEDIUM:** Because Flask sessions are client-side signed cookies, an administrator demoting or revoking a user's role in MySQL does not invalidate existing active sessions (valid up to `SESSION_MAX_AGE_SECONDS` = 8 hours), and `users` (`migration_complete.sql#L9-L19`) lacks the `is_active` column assumed by `UserAccount.from_row` (`L158`).
    2. **MEDIUM:** `FLASK_STRICT_SECURITY` defaults to `"false"` (`app.py#L87`, `.env.example#L11`), silently falling back to an ephemeral runtime `SECRET_KEY` rather than failing closed when `SECRET_KEY` is weak/absent (causing cross-worker session/CSRF breakage in multi-worker deployments). Also `ALLOW_EPHEMERAL_DEV_SECRET=false` in `.env.example#L10` is unused in `app.py`.
- **Recommended Correction:** Re-validate current `role` and `is_active` from DB on sensitive admin actions (or store a server-side session version), add `is_active` to `users`, enforce `FLASK_STRICT_SECURITY=true` outside local dev, and either implement or remove `ALLOW_EPHEMERAL_DEV_SECRET`.

---

### Requirement 5: Signature, Origin, RP ID, User Verification, Credential Ownership, and Sign-Counter Validation
- **Result:** **PASS**
- **Severity:** **MEDIUM** (tied to non-transactional `sign_count` / challenge update + absent `Origin` header allowance)
- **File & Line References:**
  - `services/webauthn_auth.py#L625-L640, L778-L800, L875-L896, L960-L1025, L575-L579`
  - `requirements.txt#L4` (`webauthn>=2.1,<3.0`; `2.8.0` installed)
  - `tests/test_webauthn_and_auth_security_isolated.py#L568-L652` (`test_05`)
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_05`):* `verify_registration_response` and `verify_authentication_response` enforce ECDSA/COSE cryptographic signatures against stored `public_key_b64`, `expected_rp_id=self.rp_id`, `expected_origin=list(self.allowed_origins)` (verified inside signed `clientDataJSON`), `require_user_presence=True` / `require_user_verification=True` (plus explicit `verified.user_verified` assertions), cross-account ownership (`stored.user_id != pending.user_id`), and `sign_count` rollback rejection when `stored.sign_count > 0`.
  - *Findings:*
    1. **MEDIUM:** `MySqlWebAuthnRepository.update_sign_count_and_last_used()` (`L575-L579`) updates `sign_count` outside the challenge-consumption transaction without checking `sign_count < new_sign_count` (and authenticators with `sign_count == 0` do not block concurrent replays when combined with Req 1).
    2. **LOW:** `validate_request_origin()` (`L631`) returns silently when the HTTP `Origin` header is `None` (though `clientDataJSON.origin` is still verified cryptographically at `L783`/`L1001`).
- **Recommended Correction:** Perform `sign_count` update monotonically inside the same atomic transaction or guarded update where `new_sign_count` is verified, and reject missing `Origin` headers on WebAuthn `POST` endpoints when not running unit tests.

---

### Requirement 6: Password Fallback Remains Functional and Cannot Bypass Administrator Security
- **Result:** **PASS**
- **Severity:** **MEDIUM** (missing brute-force rate limiting)
- **File & Line References:**
  - `app.py#L266-L294, L1207-L1222, L1251-L1280, L1324-L1353`
  - `templates/login.html#L15-L30, L58-L60`, `templates/account_security.html#L30-L47`, `templates/admin_portal.html#L119-L132`
  - `tests/test_webauthn_and_auth_security_isolated.py#L424-L452, L744-L787`
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_02`, `test_07`, `test_08`):* Password login uses Werkzeug `scrypt` password hashes, succeeds for ordinary users and administrators even if passkeys are revoked or unsupported, sets `last_password_auth_at` (5-min enrollment window), and keeps `admin_stepup` `False` on initial `/login` so administrators still must explicitly re-confirm password at `/api/auth/step-up-password` (3-min window) before enrolling an admin passkey. Ordinary users cannot reach `/admin/*` using password login (`@role_required("admin")`).
  - *Findings:*
    1. **MEDIUM:** Neither `POST /login` nor `POST /api/auth/step-up-password` implements rate limiting or account lockout against online password brute-force attacks.
    2. **LOW:** `app.py#L1211, L1259, L1339` call `.strip()` on password strings, silently trimming leading/trailing spaces; `POST /login` queries `users` directly without inspecting `is_active`.
- **Recommended Correction:** Add per-IP and per-username rate limiting / backoff on `/login`, `/api/auth/step-up-password`, and `/api/webauthn/login/*`; remove `.strip()` on password values; check `is_active` consistently once added to schema.

---

### Requirement 7: Session Regeneration, Idle Timeout, Absolute Timeout, Cookie Flags, and Logout
- **Result:** **PASS**
- **Severity:** **MEDIUM** (stateless cookie non-revocation on logout; `HTTPS_ENABLED=false` default; `debug=True`)
- **File & Line References:**
  - `app.py#L92-L108, L266-L294, L296-L335, L1283-L1290, L1589-L1590`
  - `templates/base.html#L65-L68`
  - `tests/test_webauthn_and_auth_security_isolated.py#L814-L850` (`test_09`)
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_09`, `test_probe_06`):* `_establish_authenticated_session()` calls `session.clear()`, sets `session.permanent = True`, records `auth_issued_at` and `last_activity_at`, and rotates `_csrf_token`. `enforce_session_expiry_and_csrf()` enforces idle timeout (default 1800s) and absolute lifetime (default 28800s), returning `SESSION_EXPIRED` JSON `401` on `/api/*` or login redirect on HTML routes. Cookie attributes set `SESSION_COOKIE_NAME="hdmc_session"`, `HttpOnly=True`, `SameSite="Lax"`, and `Secure` driven by `HTTPS_ENABLED`. Logout accepts `POST` only (`GET /logout` returns `405`) with CSRF verification and calls `session.clear()`.
  - *Findings:*
    1. **MEDIUM:** Stateless signed session cookies (`hdmc_session`) remain cryptographically valid until TTL expiration if captured prior to logout, because no server-side session revocation list/nonce exists.
    2. **LOW/MEDIUM:** `HTTPS_ENABLED` defaults to `"false"` (`SESSION_COOKIE_SECURE=False`), which is necessary for local `http://localhost:5000` dev/tests but unsafe if left `false` in production; `app.py#L1590` also starts Flask with hardcoded `debug=True`.
- **Recommended Correction:** Enforce `HTTPS_ENABLED=true` and `debug=False` outside local dev (via WSGI server), and consider server-side session ID tracking for immediate logout invalidation of admin sessions.

---

### Requirement 8: CSRF Protection Across State-Changing Routes, Forms, and JavaScript Fetch Requests
- **Result:** **PASS**
- **Severity:** **LOW** (`GET /quick-login/<username>` lacks CSRF when demo mode is enabled)
- **File & Line References:**
  - `app.py#L249-L263, L296-L352, L1225-L1248`
  - `templates/base.html#L6, L65-L68`, `login.html#L15-L16`, `register.html#L14-L15`, `admin_portal.html#L16-L17, L70-L71, L85-L86`, `staff_tasks.html#L48-L49, L55-L56`, `report_form.html#L19-L20`, `reports.html#L3`, `drainage_reports.html#L20-L21`, `track_complaint.html#L124-L125`, `routes.html#L93-L94`, `ai.html#L104-L105, L188-L196`
  - `static/webauthn_client.js#L10-L13, L54-L63`, `static/app.js#L80-L83, L590-L597, L670-L674`
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_09`, `test_probe_06`):* `enforce_session_expiry_and_csrf()` requires a valid `_csrf_token` (`hmac.compare_digest`) on every `POST`/`PUT`/`PATCH`/`DELETE` request except static files and Bearer-authenticated `/api/gps/v1/*`. Automated scan across all templates confirmed every `POST` form renders hidden `csrf_token`, and every JS `fetch()` call (`webauthn_client.js`, `app.js`, `ai.html`) sends `X-CSRF-Token` from `<meta name="csrf-token">`.
  - *Low-Severity Finding (`test_probe_06`):* If `ENABLE_DEMO_QUICK_LOGIN=true` is explicitly turned on for local demo, `/quick-login/<username>` (`app.py#L1225`) performs login state transition over **`GET`** without CSRF protection, allowing cross-site `GET` session switching during demo mode.
- **Recommended Correction:** Convert `/quick-login/<username>` to `methods=["POST"]` with CSRF-protected form buttons in `login.html`.

---

### Requirement 9: Passwordless Quick-Login Cannot Bypass Administrator Authentication
- **Result:** **PASS**
- **Severity:** **LOW**
- **File & Line References:**
  - `app.py#L105-L106, L261-L262, L1225-L1248`
  - `templates/login.html#L63-L94`
  - `.env.example#L8-L9`
  - `tests/test_webauthn_and_auth_security_isolated.py#L789-L806` (`test_09`)
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_09`):* `ENABLE_DEMO_QUICK_LOGIN` and `ALLOW_ADMIN_DEMO_QUICK_LOGIN` both default to `False`. By default, `/quick-login/<username>` returns `403`, writes `QUICK_LOGIN_BLOCKED` to audit logs, and hides quick-login links. Even when `ENABLE_DEMO_QUICK_LOGIN=True`, `/quick-login/admin` and any user with `role == "admin"` remain blocked (`403 ADMIN_QUICK_LOGIN_BLOCKED`), and demo non-admin logins leave `last_password_auth_at` unset (`password_verified=False`).
  - *Low-Severity Finding:* Retaining the `ALLOW_ADMIN_DEMO_QUICK_LOGIN` feature flag (`app.py#L106, L1239`) introduces configuration risk if accidentally enabled in `.env`.
- **Recommended Correction:** Remove `ALLOW_ADMIN_DEMO_QUICK_LOGIN` entirely so administrator accounts can never be accessed through `quick_login()`.

---

### Requirement 10: Passkey Removal, Revocation, and Account Recovery Protection
- **Result:** **PASS**
- **Severity:** **MEDIUM** (no step-up re-authentication for destructive passkey revoke/remove; inline `onclick` interpolation)
- **File & Line References:**
  - `app.py#L1456-L1556`
  - `services/webauthn_auth.py#L953-L958, L1033-L1083`
  - `templates/account_security.html#L103, L108`, `templates/admin_portal.html#L180, L185, L229`
  - `static/webauthn_client.js#L297-L317`
  - `tests/test_webauthn_and_auth_security_isolated.py#L493-L501, L700-L755` (`test_03`, `test_07`)
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_03`, `test_07`):* User endpoints require `@login_required` and `allow_admin_override=False` (`403 CREDENTIAL_OWNERSHIP_REQUIRED` across users). Admin registry/revoke/remove require `@role_required("admin")`. Revoked credentials immediately fail challenge issuance (`404`) and verification (`403 CREDENTIAL_REVOKED`). Account recovery via password login works cleanly.
  - *Findings:*
    1. **MEDIUM (`test_probe_03`):** Unlike enrollment, user and admin `revoke`/`remove` APIs do **not** require recent password/step-up confirmation (`last_password_auth_at` / `admin_stepup_verified_at`), allowing a briefly unattended logged-in browser to revoke or permanently delete passkeys without re-authentication; additionally, `removePasskey` (`webauthn_client.js#L297-L307`) deletes immediately without a confirmation dialog.
    2. **LOW:** `account_security.html` (`L103, L108`) and `admin_portal.html` (`L180, L185, L229`) interpolate `'{{ c.credential_id }}'` inside inline `onclick` JS string arguments rather than binding `data-credential-id` attributes via JS event listeners (mitigated today because registration outputs Base64URL `[A-Za-z0-9_-]`, yet brittle if DB rows are malformed).
- **Recommended Correction:** Enforce recent password or WebAuthn step-up on `revoke`/`remove` endpoints, prompt user confirmation prior to removal, validate Base64URL regex strictly on stored/retrieved `credential_id`, and replace inline `onclick` interpolation with `data-*` attributes + delegated click handlers.

---

### Requirement 11: No Biometric Images, Biometric Templates, Passwords, Private Keys, or Raw Tokens Stored or Logged
- **Result:** **FAIL**
- **Severity:** **HIGH**
- **File & Line References:**
  - `app.py#L183-L189` (`get_db()` hardcoded non-empty default `DB_PASSWORD` literal)
  - `database/migration_complete.sql#L170-L178` (shared seed password hashes across all initial accounts)
  - `services/webauthn_auth.py#L61-L74, L91-L106, L162-L200, L746, L926`
  - `app.py#L1389-L1398, L1439-L1453`, `static/webauthn_client.js#L224`
- **Evidence:**
  - *WebAuthn Hygiene (Verified Clean — `test_01`):* `_assert_no_biometric_payload()` recursively blocks forbidden raw biometric keys (`fingerprint*`, `face*`, `iris_scan`, `palm_print`, `biometric_*`, `template_bytes`) with `400 FORBIDDEN_BIOMETRIC_DATA`. Database/API credential models store only COSE public keys and FIDO2 metadata; private keys stay in the authenticator; user account passwords use `scrypt` hashes and are cleared from DOM after step-up (`webauthn_client.js#L224`); audit and server logs emit metadata only without passwords, secret keys, or session/CSRF tokens.
  - *Credential Storage Defect (FAIL — **HIGH**):* **`app.py#L187`** contains a hardcoded non-empty default database password literal in `os.getenv("DB_PASSWORD", <hardcoded-default>)` inside `get_db()` (CWE-798). Additionally, **`database/migration_complete.sql#L170-L178`** seeds all 6 initial accounts (including `admin`) using identical password hashes tied to a documented default demo password.
- **Recommended Correction:** Remove the hardcoded `DB_PASSWORD` fallback string from `app.py#L187` and fail startup/connection if `DB_PASSWORD` is unset; remove or randomize seed account passwords prior to any non-demo deployment.

---

### Requirement 12: Database Migration Definitions Match the Repository Implementation
- **Result:** **PASS** *(with MEDIUM collation, index portability, timestamp, and `users.is_active` schema alignment gaps)*
- **Severity:** **MEDIUM**
- **File & Line References:**
  - `database/migration_complete.sql#L9-L19, L157-L167, L213-L244`
  - `services/webauthn_auth.py#L143, L158, L427-L592`
- **Evidence:**
  - *Code Inspection:* All table names and columns accessed by `MySqlWebAuthnRepository` (`user_webauthn_credentials`, `webauthn_challenges`, and selected `users` columns) match `database/migration_complete.sql#L9-L19, L213-L244`. `UserAccount.from_row` uses `row.get("is_active", True)` safely without referencing a non-existent SQL column in `SELECT`.
  - *Findings:*
    1. **MEDIUM:** `user_webauthn_credentials.credential_id VARCHAR(512) NOT NULL UNIQUE` (`migration_complete.sql#L216`) relies on MySQL's default `utf8mb4` **case-insensitive (`_ci`) collation** and creates a `2048`-byte index key. Base64URL credential IDs are **case-sensitive** (whereas `InMemoryWebAuthnRepository` uses case-sensitive dict lookups), creating semantic divergence and `767`-byte index compatibility risk on older InnoDB defaults. Same case-sensitivity divergence applies to `webauthn_challenges.challenge_id` (`L234`).
    2. **MEDIUM:** `users` (`L9-L19`) lacks an `is_active` column even though `UserAccount.is_active` is checked across registration, login, and step-up (`services/webauthn_auth.py#L648, L850, L968`; `app.py#L1339`).
    3. **LOW:** `user_webauthn_credentials` uses `TIMESTAMP` for `last_used_at`/`revoked_at` while `webauthn_challenges.expires_at` uses `DATETIME` and Python passes naive UTC timestamps (`L477, L578, L586`); if MySQL connection `time_zone` differs from UTC (e.g., `+05:30`), `TIMESTAMP` columns will reflect session timezone offsets when read back into Python.
- **Recommended Correction:** Alter `credential_id` to `VARCHAR(255) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE` and `challenge_id` to `ascii_bin`; add `is_active BOOLEAN NOT NULL DEFAULT TRUE` to `users` and select it in repository/login queries; standardize UTC `DATETIME` or explicit UTC session `time_zone`.

---

### Requirement 13: No Authentication or Administrative Endpoint Bypasses Security Controls
- **Result:** **FAIL**
- **Severity:** **HIGH**
- **File & Line References:**
  - `app.py#L723-L786` (`/staff/tasks`, `/staff/update/<int:task_id>`, `/staff/complete/<int:task_id>`)
  - `app.py#L1589-L1590` (`app.run(debug=True, port=5000)`)
  - `app.py#L1174-L1183` (`/api/map-data`), `services/webauthn_auth.py#L849-L873` (`/api/webauthn/login/options`)
  - `app.py#L621-L718, L1504-L1556` (Admin routes cleanly gated by `@role_required("admin")`)
- **Evidence:**
  - *Admin Endpoints:* Code inspection and `test_08`/`test_09` confirm `/admin/portal`, `/admin/verify/<id>`, `/admin/assign/<id>`, `/admin/backup`, `/admin/export-csv`, and `/api/admin/webauthn/*` enforce `@role_required("admin")`, and POST routes enforce CSRF checks.
  - *Broken Access Control Defect (`test_probe_02` — **HIGH**):* `/staff/tasks`, `POST /staff/update/<int:task_id>`, and `POST /staff/complete/<int:task_id>` (`app.py#L723-L786`) enforce only `@login_required` — missing both `@role_required("staff", "admin")` and ownership verification against `cleanup_tasks.assigned_staff_id`. Any publicly self-registered `citizen` (`/register`) can view `/staff/tasks` (HTTP `200`) and execute `UPDATE cleanup_tasks` / `UPDATE garbage_reports` / upload `after_image` files for arbitrary `task_id` values (`test_probe_02` verified citizen `citizen_sneha` mutating `task_id=999`).
  - *Additional Findings:*
    1. **MEDIUM:** `app.py#L1590` hardcodes `debug=True`, exposing the Werkzeug debugger on runtime exceptions if run directly.
    2. **LOW (`test_probe_05`):** `POST /api/webauthn/login/options` returns distinct status/error codes (`404 BIOMETRIC_UNAVAILABLE_FOR_ACCOUNT` vs `403 ADMIN_ROLE_REQUIRED` vs `404 NO_ACTIVE_PASSKEYS`), allowing unauthenticated enumeration of registered usernames and which accounts have `role == "admin"`.
    3. **LOW:** `GET /api/map-data` (`app.py#L1178`) returns `driver_name` and `driver_phone` without `@login_required`.
- **Recommended Correction:** Restrict `/staff/tasks`, `/staff/update/<task_id>`, and `/staff/complete/<task_id>` with `@role_required("staff", "admin")` plus `assigned_staff_id == session["user"]["user_id"]` enforcement for non-admins; remove hardcoded `debug=True`; return uniform generic errors on `/api/webauthn/login/options` unless authenticated; redact phone numbers or gate sensitive telemetry.

---

### Requirement 14: Real MySQL Persistence Wiring vs Silent In-Memory Fallback
- **Result:** **PASS**
- **Severity:** **MEDIUM** (HTML 500 on JSON API DB errors; silent UI empty-list masking)
- **File & Line References:**
  - `app.py#L149-L171` (`_get_webauthn_service()` default `MySqlWebAuthnRepository` wiring)
  - `app.py#L630-L638, L1301-L1305` (`try/except` swallowing passkey list exceptions in HTML views)
  - `app.py#L1585-L1587` (`@app.errorhandler(Error)` returning HTML `setup_error.html`)
  - `services/webauthn_auth.py#L408-L592`
- **Evidence:**
  - *Code Inspection & Isolated Probes (`test_probe_07`, `test_probe_04`):* `_get_webauthn_service()` (`app.py#L149-L171`) ALWAYS constructs `MySqlWebAuthnRepository(query_one_fn=query_one, query_all_fn=query_all, execute_fn=execute)` unless `app.config["WEBAUTHN_SERVICE"]` is explicitly populated (done only by isolated tests). It never silently falls back to `InMemoryWebAuthnRepository` (`test_probe_07` verified `storage_mode == "mysql_hubli_smart_waste_ai"`).
  - *Operational Caveats (`test_probe_04`):*
    1. **MEDIUM:** When `mysql.connector.Error` occurs during `/api/webauthn/*` or `/api/auth/step-up-password`, `@app.errorhandler(Error)` (`app.py#L1585-L1587`) returns HTTP `500` HTML (`setup_error.html`) instead of structured JSON error output.
    2. **LOW:** `/admin/portal` (`L632-L638`) and `/account/security` (`L1302-L1305`) catch `Exception` around passkey listing and render `0` passkeys silently in the UI without alerting admins that migration tables may be missing.
- **Recommended Correction:** Update `@app.errorhandler(Error)` to return JSON `500` when `request.path.startswith("/api/")`, and display an explicit warning banner in `/admin/portal` and `/account/security` if WebAuthn schema queries fail.

---

### Requirement 15: Login Page Support for Ordinary-User and Administrator Passkey Authentication
- **Result:** **PASS** *(verified at code & isolated-route level; live browser & Windows Hello **NOT VERIFIED**)*
- **Severity:** **LOW** (verification boundary pending hardware/browser run)
- **File & Line References:**
  - `templates/login.html#L32-L61, L102-L108`
  - `static/webauthn_client.js#L77-L203`
  - `app.py#L1199-L1205, L1401-L1454`
  - `tests/test_webauthn_and_auth_security_isolated.py#L329-L475` (`test_01`, `test_02`)
- **Evidence:**
  - *Code Inspection & Isolated Suite (`test_01`, `test_02`):* `templates/login.html` renders the username input, portal mode selector (`standard` vs `admin`), WebAuthn capability banner (`#webauthnCapBanner`), status feedback container, and passkey sign-in trigger calling `HdmcWebAuthn.startPasskeyLogin(...)` alongside the password recovery fallback form. `static/webauthn_client.js` checks secure context / `127.0.0.1` RP ID restrictions, invokes `navigator.credentials.get()`, converts array buffers cleanly to Base64URL, and navigates to the role-appropriate `redirect_url` (`/` for citizen/shopkeeper/resident, `/staff/tasks` for staff, `/admin/portal` for admin).
  - *Runtime Verification Gap:* Live DOM execution in Microsoft Edge / Chrome and physical Windows Hello hardware interaction were not tested in this audit.
- **Recommended Correction:** Perform manual browser QA on `http://localhost:5000` (Edge/Chrome) and HTTPS staging with real Windows Hello registration, authentication, revocation, and fallback recovery once code findings and migration approval are complete.

---

## 4. Test Execution Summary (Isolated In-Memory Only)

All tests were executed in-memory with zero database connections (`get_db()` blocked) and zero source modifications:

| Test Suite Command | Total Cases | Passed | Failed / Errors | Notes |
| :--- | :---: | :---: | :---: | :--- |
| `python -m unittest discover -s HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests -p "*_isolated.py" -v` | 48 | 48 | 0 | Covers Stage 1/2 WebAuthn (`9`), GPS Telemetry (`24`), Route Optimizer (`15`). Uses `InMemoryWebAuthnRepository` + virtual P-256 FIDO2 authenticator. |
| `python -m unittest HUBLI_SMART_WASTE_AI_ANTIGRAVITY/tests/test_webauthn_and_auth_security_isolated.py -v` | 9 | 9 | 0 | Standalone run of all Stage 1 hardening & Stage 2 WebAuthn tests (`test_01`..`test_09`). |
| `python ...\scratch\audit_security_stage2_probes.py -v` (temporary adversarial audit probes in scratch) | 7 | 7 *(findings empirically confirmed)* | 0 | Empirically proved `MySqlWebAuthnRepository.consume_challenge` TOCTOU concurrency replay (`test_probe_01`), citizen access/mutation of `/staff/*` (`test_probe_02`), revoke without step-up (`test_probe_03`), MySQL HTML 500 on `/api/*` (`test_probe_04`), admin enumeration (`test_probe_05`), `GET /quick-login` CSRF exposure in demo mode (`test_probe_06`), and default MySQL wiring (`test_probe_07`). |

---

## 5. Mandatory Concluding Audit Summary

1. **Total Checks Passed, Failed, and Not Verified:**
   - **Passed (Static Inspection + Isolated Tests):** **12 / 15** (Requirements `2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15` — with `MEDIUM`/`LOW` hardening observations documented per requirement, and Requirement `15`'s live browser UI flow verified at static/HTTP-contract level only).
   - **Failed:** **3 / 15** (Requirements `1`, `11`, and `13`).
   - **Not Verified (Static Requirement Count / Live Execution Scope):** **0 / 15** left unassessed at static/isolated code level; however, **Live MySQL Execution**, **Real Browser JS DOM Execution**, and **Physical Windows Hello Biometric Hardware Prompting** remain **NOT VERIFIED** under the strict audit rules.

2. **Critical and High-Risk Findings:**
   - **CRITICAL:** None (`0`).
   - **HIGH (3 Actionable Findings):**
     1. **Non-Atomic WebAuthn Challenge Consumption Race (Req 1 — `services/webauthn_auth.py#L482-L518`, `app.py#L201-L220`):** `MySqlWebAuthnRepository.consume_challenge()` executes separate `SELECT` and `UPDATE` queries across separate MySQL connections without row locking, single-transaction atomicity, or `rowcount == 1` checks, permitting concurrent replay of a single-use challenge (empirically demonstrated via `test_probe_01` with a `sign_count=0` authenticator).
     2. **Hardcoded Fallback Database Credential Literal (Req 11 — `app.py#L183-L189`):** `get_db()` retains a hardcoded non-empty default `DB_PASSWORD` fallback string in source code (CWE-798), alongside shared identical seed account password hashes in `database/migration_complete.sql#L170-L178`.
     3. **Broken Access Control / IDOR on Authenticated Staff Cleanup Endpoints (Req 13 — `app.py#L723-L786`):** `/staff/tasks`, `/staff/update/<task_id>`, and `/staff/complete/<task_id>` enforce `@login_required` without `@role_required("staff", "admin")` or `assigned_staff_id` ownership verification, enabling any self-registered citizen to modify municipal cleanup tasks (empirically demonstrated via `test_probe_02`).

3. **Are Ordinary-User and Administrator Passkey Login Secure at Code Level?**
   - **Not fully — Conditional NO until the HIGH findings above are resolved.** Core WebAuthn cryptographic verification (`webauthn==2.8.0`), user/admin role separation, anti-escalation `registered_role` binding, recent password + admin step-up enrollment gates, quick-login admin restrictions, CSRF enforcement across forms/JS, and zero biometric template/private-key storage are solidly implemented in `services/webauthn_auth.py`, `templates/`, and `static/webauthn_client.js`. However, **before trusting user or administrator passkey login in any live environment**, the **HIGH** non-atomic challenge consumption race in `MySqlWebAuthnRepository` (`Req 1`), hardcoded DB password default (`Req 11`), `/staff/*` authorization bypass (`Req 13`), and **MEDIUM** items (`users.is_active` column + `ascii_bin` collation on `credential_id`/`challenge_id`, step-up requirement for credential revocation/removal, brute-force rate limiting, `FLASK_STRICT_SECURITY` / `debug=True` hardening, JSON DB error responses) must be corrected.

4. **Is Real Browser and Windows Hello Testing Still Required?**
   - **Yes — Mandatory.** Isolated tests use a software virtual P-256 FIDO2 authenticator in Python and do not execute `static/webauthn_client.js`, browser `PublicKeyCredential` APIs, `Uint8Array`/Base64URL handling, `localhost` vs `127.0.0.1` security context checks, or Windows Hello user-verification prompts on real browsers (Edge/Chrome) and Windows hardware.

5. **Is Database Migration Approval Still Required?**
   - **Yes — Mandatory.** `database/migration_complete.sql` has not been executed or verified against a live MySQL instance. Furthermore, explicit review and DBA approval are recommended **alongside** updating `user_webauthn_credentials.credential_id` and `webauthn_challenges.challenge_id` to case-sensitive `ascii_bin` collation (`VARCHAR(255)`) and adding `users.is_active` before executing the migration against target databases.
