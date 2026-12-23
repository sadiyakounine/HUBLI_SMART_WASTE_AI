# ==============================================================================
# Isolated Tests: Seeded Demo Account Production Security Safeguard
# Verifies:
#   - Local development (`APP_ENV=development`, `FLASK_STRICT_SECURITY=false`)
#     preserves login for all 6 seeded demo accounts.
#   - Production (`APP_ENV=production`) and strict mode (`FLASK_STRICT_SECURITY=true`)
#     reject seeded demo accounts still using the known default credential
#     (independent of salt or hash algorithm), returning HTTP 403 and clear
#     administrator credential provisioning error across password login,
#     quick-login, step-up password, and WebAuthn passkey verification.
#   - Wrong password attempts on seeded accounts still return 401 (no oracle).
#   - Provisioned (rotated) credentials on seeded accounts and normal user
#     accounts authenticate normally in production.
# Zero live MySQL, Redis, SQL, or external network access.
# ==============================================================================

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock
from urllib.parse import urlparse
from werkzeug.security import generate_password_hash

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.auth_captcha import get_server_challenge_text  # noqa: E402
from services.demo_credential_guard import (  # noqa: E402
    DEMO_PROVISIONING_REQUIRED_MESSAGE,
    SEEDED_DEMO_USERNAMES,
    check_demo_account_login_allowed,
)
from services.webauthn_auth import (  # noqa: E402
    InMemoryWebAuthnRepository,
    UserAccount,
    WebAuthnService,
)
from tests.test_webauthn_and_auth_security_isolated import _VirtualFido2Authenticator  # noqa: E402

_MISSING = object()


class TestDemoCredentialGuardIsolated(unittest.TestCase):
    """Isolated verification of development vs production seeded demo credential guard."""

    _KNOWN_DEMO_SECRET = "Password@123"
    _ROLE_MAP = {
        "admin": ("admin", "/admin/portal"),
        "staff_ramesh": ("staff", "/staff/tasks"),
        "staff_manjunath": ("staff", "/staff/tasks"),
        "citizen_sneha": ("citizen", "/"),
        "shop_ravi": ("shopkeeper", "/"),
        "resident_kumar": ("resident", "/"),
    }

    @classmethod
    def setUpClass(cls) -> None:
        cls._orig_cfg = {
            k: flask_module.app.config.get(k, _MISSING)
            for k in (
                "TESTING",
                "WTF_CSRF_ENABLED",
                "PROPAGATE_EXCEPTIONS",
                "ENABLE_DEMO_QUICK_LOGIN",
                "ALLOW_ADMIN_DEMO_QUICK_LOGIN",
                "FLASK_STRICT_SECURITY",
            )
        }
        flask_module.app.config["TESTING"] = True
        flask_module.app.config["WTF_CSRF_ENABLED"] = True
        flask_module.app.config["PROPAGATE_EXCEPTIONS"] = True

    @classmethod
    def tearDownClass(cls) -> None:
        for k, v in cls._orig_cfg.items():
            if v is _MISSING:
                flask_module.app.config.pop(k, None)
            else:
                flask_module.app.config[k] = v

    def setUp(self) -> None:
        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        self._orig_wa = flask_module.app.config.get("WEBAUTHN_SERVICE", _MISSING)

        self.audit_events = []
        # Use fresh salted hashes (including pbkdf2 + scrypt) to prove detection does
        # NOT rely on a single hardcoded static hash string.
        self.users_by_name = {}
        for idx, (uname, (role, _)) in enumerate(self._ROLE_MAP.items(), start=1):
            method = "pbkdf2:sha256" if idx % 2 == 0 else "scrypt"
            self.users_by_name[uname] = {
                "user_id": idx,
                "username": uname,
                "full_name": f"Demo {uname}",
                "role": role,
                "locality": "Vidyanagar",
                "password_hash": generate_password_hash(self._KNOWN_DEMO_SECRET, method=method),
            }

        self.users_by_name["citizen_regular"] = {
            "user_id": 50,
            "username": "citizen_regular",
            "full_name": "Ananya Deshpande",
            "role": "citizen",
            "locality": "Keshwapur",
            "password_hash": generate_password_hash("HubballiResident#9921"),
        }

        wa_accounts = [
            UserAccount(
                user_id=u["user_id"],
                username=u["username"],
                full_name=u["full_name"],
                role=u["role"],
                locality=u["locality"],
                password_hash=u["password_hash"],
            )
            for u in self.users_by_name.values()
        ]
        self.wa_repo = InMemoryWebAuthnRepository(wa_accounts)
        self.wa_service = WebAuthnService(
            repository=self.wa_repo,
            rp_id="localhost",
            rp_name="Hubballi Smart Waste AI",
            allowed_origins=["http://localhost:5000"],
        )

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated demo guard tests.")

        def _mock_query_one(sql, params=()):
            low = sql.lower()
            if "from users where username" in low and params:
                return self.users_by_name.get(params[0])
            if "from users where user_id" in low and params:
                uid = int(params[0])
                for u in self.users_by_name.values():
                    if u["user_id"] == uid:
                        return u
            return None

        def _mock_execute(sql, params=()):
            if "insert into audit_logs" in sql.lower():
                self.audit_events.append(params)
                return len(self.audit_events)
            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = lambda *a, **kw: []
        flask_module.execute = _mock_execute
        flask_module.app.config["WEBAUTHN_SERVICE"] = self.wa_service
        flask_module.app.config["FLASK_STRICT_SECURITY"] = False
        if hasattr(flask_module, "login_rate_limiter"):
            flask_module.login_rate_limiter.reset_all()

        self.client = flask_module.app.test_client()

    def tearDown(self) -> None:
        if hasattr(flask_module, "login_rate_limiter"):
            flask_module.login_rate_limiter.reset_all()
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute
        flask_module.app.config["FLASK_STRICT_SECURITY"] = False
        if self._orig_wa is _MISSING:
            flask_module.app.config.pop("WEBAUTHN_SERVICE", None)
        else:
            flask_module.app.config["WEBAUTHN_SERVICE"] = self._orig_wa

    def _submit_login(self, username: str, password: str, *, accept_json: bool = False):
        self.assertEqual(self.client.get("/login").status_code, 200)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
            cap_id = sess.get("login_captcha", {}).get("id")
        cap_txt = get_server_challenge_text(cap_id)
        headers = {"Accept": "application/json"} if accept_json else {}
        return self.client.post(
            "/login",
            headers=headers,
            data={
                "csrf_token": csrf,
                "username": username,
                "password": password,
                "captcha_id": cap_id,
                "captcha": cap_txt,
            },
            follow_redirects=False,
        )

    def test_01_all_six_seeded_accounts_present_in_canonical_set(self) -> None:
        self.assertEqual(SEEDED_DEMO_USERNAMES, frozenset(self._ROLE_MAP.keys()))
        self.assertEqual(len(SEEDED_DEMO_USERNAMES), 6)

    def test_02_development_mode_preserves_demo_logins(self) -> None:
        with mock.patch.dict(os.environ, {"APP_ENV": "development", "FLASK_STRICT_SECURITY": "false"}, clear=False):
            for uname, (_, expected_redirect) in self._ROLE_MAP.items():
                with self.subTest(username=uname):
                    self.client = flask_module.app.test_client()
                    resp = self._submit_login(uname, self._KNOWN_DEMO_SECRET)
                    self.assertEqual(resp.status_code, 302)
                    self.assertEqual(urlparse(resp.headers["Location"]).path, expected_redirect)
                    with self.client.session_transaction() as sess:
                        self.assertEqual(sess["user"]["username"], uname)

    def test_03_production_env_blocks_all_six_seeded_demo_accounts_with_clear_error(self) -> None:
        with mock.patch.dict(os.environ, {"APP_ENV": "production", "FLASK_STRICT_SECURITY": "false"}, clear=False):
            for uname in self._ROLE_MAP:
                with self.subTest(username=uname):
                    if hasattr(flask_module, "login_rate_limiter"):
                        flask_module.login_rate_limiter.reset_all()
                    self.client = flask_module.app.test_client()
                    resp = self._submit_login(uname, self._KNOWN_DEMO_SECRET)
                    self.assertEqual(resp.status_code, 403)
                    body = resp.get_data(as_text=True)
                    self.assertIn("administrator credential provisioning", body.lower())
                    with self.client.session_transaction() as sess:
                        self.assertNotIn("user", sess)

                    # JSON response check
                    resp_json = self._submit_login(uname, self._KNOWN_DEMO_SECRET, accept_json=True)
                    self.assertEqual(resp_json.status_code, 403)
                    payload = resp_json.get_json()
                    self.assertEqual(payload["error"], "DEMO_CREDENTIAL_PROVISIONING_REQUIRED")
                    self.assertEqual(payload["message"], DEMO_PROVISIONING_REQUIRED_MESSAGE)

    def test_04_strict_security_flag_blocks_demo_accounts_even_in_development(self) -> None:
        with mock.patch.dict(os.environ, {"APP_ENV": "development", "FLASK_STRICT_SECURITY": "true"}, clear=False):
            resp = self._submit_login("admin", self._KNOWN_DEMO_SECRET, accept_json=True)
            self.assertEqual(resp.status_code, 403)
            self.assertEqual(resp.get_json()["error"], "DEMO_CREDENTIAL_PROVISIONING_REQUIRED")

        # Also check Flask config boolean override
        flask_module.app.config["FLASK_STRICT_SECURITY"] = True
        with mock.patch.dict(os.environ, {"APP_ENV": "development", "FLASK_STRICT_SECURITY": "false"}, clear=False):
            self.client = flask_module.app.test_client()
            resp2 = self._submit_login("staff_ramesh", self._KNOWN_DEMO_SECRET, accept_json=True)
            self.assertEqual(resp2.status_code, 403)
            self.assertEqual(resp2.get_json()["error"], "DEMO_CREDENTIAL_PROVISIONING_REQUIRED")

    def test_05_wrong_password_on_seeded_account_still_returns_401_no_oracle(self) -> None:
        with mock.patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
            resp = self._submit_login("admin", "IncorrectGuess#123", accept_json=True)
            self.assertEqual(resp.status_code, 401)
            self.assertEqual(resp.get_json()["error"], "INVALID_CREDENTIALS")

    def test_06_quick_login_blocked_in_production_even_if_misconfigured_enabled(self) -> None:
        flask_module.app.config["ENABLE_DEMO_QUICK_LOGIN"] = True
        flask_module.app.config["ALLOW_ADMIN_DEMO_QUICK_LOGIN"] = True
        try:
            with mock.patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
                resp = self.client.get("/quick-login/citizen_sneha", follow_redirects=False)
                self.assertEqual(resp.status_code, 403)
                self.assertIn("administrator credential provisioning", resp.get_data(as_text=True).lower())
                with self.client.session_transaction() as sess:
                    self.assertNotIn("user", sess)
        finally:
            flask_module.app.config["ENABLE_DEMO_QUICK_LOGIN"] = False
            flask_module.app.config["ALLOW_ADMIN_DEMO_QUICK_LOGIN"] = False

    def test_07_provisioned_seeded_and_regular_accounts_authenticate_in_production(self) -> None:
        # Simulate an admin having provisioned non-default credentials for `admin`
        rotated_pw = "RotatedAdminTestSecret#2026"
        self.users_by_name["admin"]["password_hash"] = generate_password_hash(rotated_pw)

        with mock.patch.dict(os.environ, {"APP_ENV": "production", "FLASK_STRICT_SECURITY": "true"}, clear=False):
            # Provisioned admin succeeds
            resp_admin = self._submit_login("admin", rotated_pw)
            self.assertEqual(resp_admin.status_code, 302)
            self.assertEqual(urlparse(resp_admin.headers["Location"]).path, "/admin/portal")

            # Regular citizen succeeds
            self.client = flask_module.app.test_client()
            resp_cit = self._submit_login("citizen_regular", "HubballiResident#9921")
            self.assertEqual(resp_cit.status_code, 302)
            self.assertEqual(urlparse(resp_cit.headers["Location"]).path, "/")

    def test_08_webauthn_and_stepup_also_enforce_production_demo_guard(self) -> None:
        # Enroll a passkey in development for citizen_sneha
        with mock.patch.dict(os.environ, {"APP_ENV": "development", "FLASK_STRICT_SECURITY": "false"}, clear=False):
            self.assertEqual(self._submit_login("citizen_sneha", self._KNOWN_DEMO_SECRET).status_code, 302)
            with self.client.session_transaction() as sess:
                csrf = sess["_csrf_token"]
            r_su = self.client.post(
                "/api/auth/step-up-password",
                headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
                json={"password": self._KNOWN_DEMO_SECRET},
            )
            self.assertEqual(r_su.status_code, 200)
            auth = _VirtualFido2Authenticator()
            r_opt = self.client.post(
                "/api/webauthn/register/options",
                headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
                json={},
            ).get_json()
            r_ver = self.client.post(
                "/api/webauthn/register/verify",
                headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
                json={
                    "challenge_id": r_opt["challenge_id"],
                    "device_label": "dev-key",
                    "credential": auth.create_credential_payload(r_opt["publicKey"]),
                },
            )
            self.assertEqual(r_ver.status_code, 201)

        # Now switch to production: step-up AND WebAuthn assertion must block until credentials are provisioned
        with mock.patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
            with self.client.session_transaction() as sess:
                csrf = sess["_csrf_token"]
            r_su_prod = self.client.post(
                "/api/auth/step-up-password",
                headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
                json={"password": self._KNOWN_DEMO_SECRET},
            )
            self.assertEqual(r_su_prod.status_code, 403)
            self.assertEqual(r_su_prod.get_json()["error"], "DEMO_CREDENTIAL_PROVISIONING_REQUIRED")

            # Logout and test WebAuthn assertion block
            self.client.post("/logout", data={"csrf_token": csrf})
            self.client.get("/login")
            with self.client.session_transaction() as sess:
                login_csrf = sess["_csrf_token"]
            l_opt = self.client.post(
                "/api/webauthn/login/options",
                headers={"X-CSRF-Token": login_csrf, "Origin": "http://localhost:5000"},
                json={"username": "citizen_sneha"},
            ).get_json()
            assertion = auth.get_assertion_payload(l_opt["publicKey"])
            l_ver = self.client.post(
                "/api/webauthn/login/verify",
                headers={"X-CSRF-Token": login_csrf, "Origin": "http://localhost:5000"},
                json={"challenge_id": l_opt["challenge_id"], "credential": assertion},
            )
            self.assertEqual(l_ver.status_code, 403)
            self.assertEqual(l_ver.get_json()["error"], "DEMO_CREDENTIAL_PROVISIONING_REQUIRED")

    def test_09_helper_non_hash_literal_and_flag_checks(self) -> None:
        fresh_hash = generate_password_hash("Password@123", method="pbkdf2:sha256:10000")
        with mock.patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
            allowed, msg = check_demo_account_login_allowed(
                {"username": "staff_manjunath", "password_hash": fresh_hash}
            )
            self.assertFalse(allowed)
            self.assertIn("administrator credential provisioning", msg.lower())

            # Explicit must_rotate_password flag also blocks cleanly
            allowed_flag, msg_flag = check_demo_account_login_allowed(
                {"username": "custom_user", "password_hash": generate_password_hash("Unique#1"), "must_rotate_password": True}
            )
            self.assertFalse(allowed_flag)
            self.assertIn("administrator credential provisioning", msg_flag.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
