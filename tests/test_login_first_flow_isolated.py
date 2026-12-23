# ==============================================================================
# Isolated Tests for Login-First Website Flow & Protected Route Redirection
# Scope: Unauthenticated '/' -> '/login', standalone login rendering, role-based
# post-login redirects, invalid login error retention, direct unauthenticated
# dashboard protection, authenticated '/login' redirect, refresh stability,
# logout session clearing + redirect to '/login', Cache-Control no-store headers,
# WebAuthn passkey login compatibility, and strict zero-DB isolation.
# ==============================================================================

from __future__ import annotations

import os
import sys
import unittest
from urllib.parse import urlparse
from werkzeug.security import generate_password_hash

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.auth_captcha import get_server_challenge_text
from services.webauthn_auth import (
    InMemoryWebAuthnRepository,
    UserAccount,
    WebAuthnService,
)
from tests.test_webauthn_and_auth_security_isolated import _VirtualFido2Authenticator


class TestLoginFirstFlowIsolated(unittest.TestCase):
    """Isolated verification of login-first routing and dashboard protection."""

    def setUp(self) -> None:
        self.test_passwords = {
            "citizen_test": "CitizenFlow#2026",
            "shopkeeper_test": "ShopFlow#2026",
            "resident_test": "ResidentFlow#2026",
            "staff_test": "StaffFlow#2026",
            "admin_test": "AdminFlow#2026",
        }

        self.users_by_name = {
            "citizen_test": {
                "user_id": 101,
                "username": "citizen_test",
                "full_name": "Asha Kulkarni",
                "role": "citizen",
                "locality": "Vidyanagar",
                "password_hash": generate_password_hash(self.test_passwords["citizen_test"]),
            },
            "shopkeeper_test": {
                "user_id": 102,
                "username": "shopkeeper_test",
                "full_name": "Mahesh Shetty",
                "role": "shopkeeper",
                "locality": "Gokul Road",
                "password_hash": generate_password_hash(self.test_passwords["shopkeeper_test"]),
            },
            "resident_test": {
                "user_id": 103,
                "username": "resident_test",
                "full_name": "Kavita Desai",
                "role": "resident",
                "locality": "Keshwapur",
                "password_hash": generate_password_hash(self.test_passwords["resident_test"]),
            },
            "staff_test": {
                "user_id": 104,
                "username": "staff_test",
                "full_name": "Ramesh Patil",
                "role": "staff",
                "locality": "Vidyanagar",
                "password_hash": generate_password_hash(self.test_passwords["staff_test"]),
            },
            "admin_test": {
                "user_id": 105,
                "username": "admin_test",
                "full_name": "Hubballi Legacy Admin",
                "role": "admin",
                "locality": "Station Road",
                "password_hash": generate_password_hash(self.test_passwords["admin_test"]),
            },
        }

        user_accounts = [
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
        self.wa_repo = InMemoryWebAuthnRepository(user_accounts)
        self.wa_service = WebAuthnService(
            repository=self.wa_repo,
            rp_id="localhost",
            rp_name="Hubballi Smart Waste AI",
            allowed_origins=["http://localhost:5000"],
            challenge_ttl_seconds=120,
        )

        # Preserve original globals and config
        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        self._orig_backup = flask_module.backup_database
        self._orig_wa_service = flask_module.app.config.get("WEBAUTHN_SERVICE")
        self._orig_testing = flask_module.app.config.get("TESTING")
        self._orig_csrf = flask_module.app.config.get("WTF_CSRF_ENABLED")
        self._orig_demo_quick = flask_module.app.config.get("ENABLE_DEMO_QUICK_LOGIN")
        self._orig_admin_quick = flask_module.app.config.get("ALLOW_ADMIN_DEMO_QUICK_LOGIN")

        self.audit_events = []

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        def _mock_query_one(sql, params=()):
            sql_lower = sql.lower()
            if "from users where username" in sql_lower and params:
                return self.users_by_name.get(params[0])
            if "from users where user_id" in sql_lower and params:
                uid = int(params[0])
                for u in self.users_by_name.values():
                    if u["user_id"] == uid:
                        return u
            if "count(*)" in sql_lower:
                return {"cnt": 0, "c": 0, "total": 0}
            return None

        def _mock_query_all(sql, params=()):
            sql_lower = sql.lower()
            if "from users where role = 'staff'" in sql_lower:
                staff = self.users_by_name["staff_test"]
                return [{
                    "user_id": staff["user_id"],
                    "full_name": staff["full_name"],
                    "locality": staff["locality"],
                }]
            if "from users" in sql_lower:
                return list(self.users_by_name.values())
            return []

        def _mock_execute(sql, params=()):
            if "insert into audit_logs" in sql.lower():
                self.audit_events.append(params)
                return len(self.audit_events)
            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute
        flask_module.backup_database = lambda: "mock_backup.json"

        flask_module.app.config["WEBAUTHN_SERVICE"] = self.wa_service
        flask_module.app.config["TESTING"] = True
        flask_module.app.config["WTF_CSRF_ENABLED"] = True
        flask_module.app.config["ENABLE_DEMO_QUICK_LOGIN"] = False
        flask_module.app.config["ALLOW_ADMIN_DEMO_QUICK_LOGIN"] = False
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
        flask_module.backup_database = self._orig_backup
        flask_module.app.config["TESTING"] = self._orig_testing
        flask_module.app.config["WTF_CSRF_ENABLED"] = self._orig_csrf
        flask_module.app.config["ENABLE_DEMO_QUICK_LOGIN"] = self._orig_demo_quick
        flask_module.app.config["ALLOW_ADMIN_DEMO_QUICK_LOGIN"] = self._orig_admin_quick
        if self._orig_wa_service is None:
            flask_module.app.config.pop("WEBAUTHN_SERVICE", None)
        else:
            flask_module.app.config["WEBAUTHN_SERVICE"] = self._orig_wa_service

    def _login_as(self, username: str, password: str | None = None, captcha: str | None = None):
        resp_get = self.client.get("/login", follow_redirects=False)
        self.assertEqual(resp_get.status_code, 200)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
            cap_id = sess.get("login_captcha", {}).get("id")
        c_text = get_server_challenge_text(cap_id) if cap_id else ""
        return self.client.post(
            "/login",
            data={
                "csrf_token": csrf,
                "username": username,
                "password": password if password is not None else self.test_passwords[username],
                "captcha_id": cap_id,
                "captcha": captcha if captcha is not None else c_text,
            },
            follow_redirects=False,
        )

    def _assert_redirects_to_login(self, resp) -> None:
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(urlparse(resp.headers.get("Location", "")).path, "/login")

    def _assert_no_cache_headers(self, resp) -> None:
        cc = resp.headers.get("Cache-Control", "")
        self.assertIn("no-store", cc)
        self.assertIn("no-cache", cc)
        self.assertIn("must-revalidate", cc)
        self.assertEqual(resp.headers.get("Pragma"), "no-cache")
        self.assertEqual(resp.headers.get("Expires"), "0")

    def test_01_unauthenticated_root_renders_dashboard_with_login_section(self) -> None:
        resp = self.client.get("/", follow_redirects=False)
        self.assertEqual(resp.status_code, 200)
        self._assert_no_cache_headers(resp)
        self.assertIn(b"Welcome to Hubballi Smart Waste AI", resp.data)
        self.assertIn(b'id="dashboardLoginSection"', resp.data)
        self.assertIn(b'action="/login"', resp.data)
        self.assertIn(b'id="captchaInput"', resp.data)
        self.assertIn(b'id="webauthnLoginBtn"', resp.data)

        # Guest can authenticate directly using the CAPTCHA/CSRF rendered on '/'
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
            cap_id = sess.get("login_captcha", {}).get("id")
        c_text = get_server_challenge_text(cap_id)
        login_resp = self.client.post(
            "/login",
            data={
                "csrf_token": csrf,
                "username": "citizen_test",
                "password": self.test_passwords["citizen_test"],
                "captcha_id": cap_id,
                "captcha": c_text,
            },
            follow_redirects=False,
        )
        self._assert_no_cache_headers(login_resp)
        self.assertEqual(login_resp.status_code, 302)
        self.assertEqual(urlparse(login_resp.headers["Location"]).path, "/")

        # Logged-in dashboard hides the guest login section (no unnecessary duplication)
        dash_auth = self.client.get("/", follow_redirects=False)
        self.assertEqual(dash_auth.status_code, 200)
        self.assertIn(b"Welcome to Hubballi Smart Waste AI", dash_auth.data)
        self.assertNotIn(b'id="dashboardLoginSection"', dash_auth.data)

    def test_02_unauthenticated_login_page_renders_independently(self) -> None:
        resp = self.client.get("/login", follow_redirects=False)
        self.assertEqual(resp.status_code, 200)
        self._assert_no_cache_headers(resp)
        self.assertIn(b'action="/login"', resp.data)
        self.assertIn(b"Sign In | Hubli Smart Waste AI", resp.data)
        self.assertIn(b"Municipal & Citizen Authentication", resp.data)
        self.assertNotIn(b"Welcome to Hubballi Smart Waste AI", resp.data)
        self.assertNotIn(b"Municipal Audit Log & Action History", resp.data)

    def test_03_role_based_login_redirects_all_five_roles(self) -> None:
        expected_targets = {
            "citizen_test": ("/", b"Welcome to Hubballi Smart Waste AI"),
            "shopkeeper_test": ("/", b"Welcome to Hubballi Smart Waste AI"),
            "resident_test": ("/", b"Welcome to Hubballi Smart Waste AI"),
            "staff_test": ("/staff/tasks", b"Staff Tasks"),
            "admin_test": ("/admin/portal", b"Municipal Audit Log & Action History"),
        }
        for username, (expected_path, expected_marker) in expected_targets.items():
            with self.subTest(username=username):
                client = flask_module.app.test_client()
                self.client = client
                resp_post = self._login_as(username)
                self.assertEqual(resp_post.status_code, 302)
                self.assertEqual(urlparse(resp_post.headers["Location"]).path, expected_path)

                resp_dash = client.get(expected_path, follow_redirects=False)
                self.assertEqual(resp_dash.status_code, 200)
                self._assert_no_cache_headers(resp_dash)
                self.assertIn(expected_marker, resp_dash.data)

    def test_04_invalid_login_stays_on_login_with_safe_error(self) -> None:
        resp_bad_pw = self._login_as("citizen_test", password="WrongPassword!99")
        self.assertEqual(resp_bad_pw.status_code, 401)
        self._assert_no_cache_headers(resp_bad_pw)
        self.assertIn(b"Invalid username or password", resp_bad_pw.data)
        self.assertIn(b'action="/login"', resp_bad_pw.data)

        resp_bad_cap = self._login_as("citizen_test", captcha="WRONG0")
        self.assertEqual(resp_bad_cap.status_code, 400)
        self.assertIn(b"CAPTCHA", resp_bad_cap.data)

        with self.client.session_transaction() as sess:
            self.assertNotIn("user", sess)

    def test_05_unauthenticated_protected_dashboards_redirect_to_login(self) -> None:
        protected_routes = [
            "/staff/tasks",
            "/driver/schedules",
            "/schedules",
            "/admin/portal",
            "/admin/super",
            "/admin/waste",
            "/admin/field",
            "/admin/fleet",
            "/admin/fleet/schedules",
            "/admin/complaints",
            "/admin/users",
            "/admin/staff",
            "/account/security",
        ]
        for route in protected_routes:
            with self.subTest(route=route):
                resp = self.client.get(route, follow_redirects=False)
                self._assert_redirects_to_login(resp)

    def test_06_authenticated_get_login_redirects_to_role_dashboard(self) -> None:
        expected_targets = {
            "citizen_test": "/",
            "shopkeeper_test": "/",
            "resident_test": "/",
            "staff_test": "/staff/tasks",
            "admin_test": "/admin/portal",
        }
        for username, expected_path in expected_targets.items():
            with self.subTest(username=username):
                self.client = flask_module.app.test_client()
                resp_login = self._login_as(username)
                self.assertEqual(resp_login.status_code, 302)

                resp_get_login = self.client.get("/login", follow_redirects=False)
                self.assertEqual(resp_get_login.status_code, 302)
                self.assertEqual(urlparse(resp_get_login.headers["Location"]).path, expected_path)

    def test_07_authenticated_dashboard_refresh_remains_authorized(self) -> None:
        for username, path in (
            ("citizen_test", "/"),
            ("staff_test", "/staff/tasks"),
            ("admin_test", "/admin/portal"),
        ):
            with self.subTest(username=username):
                self.client = flask_module.app.test_client()
                self._login_as(username)
                first = self.client.get(path, follow_redirects=False)
                second = self.client.get(path, follow_redirects=False)
                self.assertEqual(first.status_code, 200)
                self.assertEqual(second.status_code, 200)
                self._assert_no_cache_headers(second)

    def test_08_logout_clears_session_redirects_to_login_and_blocks_reaccess(self) -> None:
        for username, dashboard_path in (
            ("citizen_test", "/"),
            ("staff_test", "/staff/tasks"),
            ("admin_test", "/admin/portal"),
        ):
            with self.subTest(username=username):
                self.client = flask_module.app.test_client()
                self._login_as(username)
                self.assertEqual(self.client.get(dashboard_path, follow_redirects=False).status_code, 200)

                with self.client.session_transaction() as sess:
                    csrf = sess["_csrf_token"]

                resp_logout = self.client.post(
                    "/logout",
                    data={"csrf_token": csrf},
                    follow_redirects=False,
                )
                self._assert_redirects_to_login(resp_logout)
                self._assert_no_cache_headers(resp_logout)

                with self.client.session_transaction() as sess:
                    self.assertNotIn("user", sess)

                # Direct re-access after logout must block protected dashboards and restore guest login on '/'
                for path in ("/staff/tasks", "/admin/portal", "/account/security"):
                    after_resp = self.client.get(path, follow_redirects=False)
                    self._assert_redirects_to_login(after_resp)
                after_root = self.client.get("/", follow_redirects=False)
                self.assertEqual(after_root.status_code, 200)
                self.assertIn(b'id="dashboardLoginSection"', after_root.data)

    def test_09_webauthn_login_flow_compatible_and_preserves_role_redirects(self) -> None:
        for username, expected_redirect in (
            ("citizen_test", "/"),
            ("admin_test", "/admin/portal"),
        ):
            with self.subTest(username=username):
                self.client = flask_module.app.test_client()
                resp_pw = self._login_as(username)
                self.assertEqual(resp_pw.status_code, 302)

                with self.client.session_transaction() as sess:
                    csrf = sess["_csrf_token"]

                # Step-up + passkey registration
                r_su = self.client.post(
                    "/api/auth/step-up-password",
                    headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
                    json={"password": self.test_passwords[username]},
                )
                self.assertEqual(r_su.status_code, 200)

                auth = _VirtualFido2Authenticator()
                r_opt = self.client.post(
                    "/api/webauthn/register/options",
                    headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
                    json={},
                )
                self.assertEqual(r_opt.status_code, 200)
                opt_body = r_opt.get_json()
                r_ver = self.client.post(
                    "/api/webauthn/register/verify",
                    headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
                    json={
                        "challenge_id": opt_body["challenge_id"],
                        "device_label": f"{username}-device",
                        "credential": auth.create_credential_payload(opt_body["publicKey"]),
                    },
                )
                self.assertEqual(r_ver.status_code, 201)

                # Logout back to login screen
                resp_out = self.client.post(
                    "/logout",
                    data={"csrf_token": csrf},
                    follow_redirects=False,
                )
                self._assert_redirects_to_login(resp_out)

                # Refresh CSRF on clean login session and sign in via WebAuthn
                self.client.get("/login", follow_redirects=False)
                with self.client.session_transaction() as sess:
                    login_csrf = sess["_csrf_token"]

                r_lopt = self.client.post(
                    "/api/webauthn/login/options",
                    headers={"X-CSRF-Token": login_csrf, "Origin": "http://localhost:5000"},
                    json={"username": username},
                )
                self.assertEqual(r_lopt.status_code, 200)
                lopt_body = r_lopt.get_json()
                assertion = auth.get_assertion_payload(lopt_body["publicKey"])

                r_lver = self.client.post(
                    "/api/webauthn/login/verify",
                    headers={"X-CSRF-Token": login_csrf, "Origin": "http://localhost:5000"},
                    json={"challenge_id": lopt_body["challenge_id"], "credential": assertion},
                )
                self.assertEqual(r_lver.status_code, 200)
                body = r_lver.get_json()
                self.assertEqual(body.get("redirect_url"), expected_redirect)

                # Authenticated GET /login must redirect to the user's dashboard
                r_relogin = self.client.get("/login", follow_redirects=False)
                self.assertEqual(r_relogin.status_code, 302)
                self.assertEqual(urlparse(r_relogin.headers["Location"]).path, expected_redirect)

                # Target dashboard opens with 200 and no-cache headers
                r_dash = self.client.get(expected_redirect, follow_redirects=False)
                self.assertEqual(r_dash.status_code, 200)
                self._assert_no_cache_headers(r_dash)

                # Logout clears session again
                with self.client.session_transaction() as sess:
                    post_csrf = sess["_csrf_token"]
                r_out2 = self.client.post(
                    "/logout",
                    data={"csrf_token": post_csrf},
                    follow_redirects=False,
                )
                self._assert_redirects_to_login(r_out2)
                if expected_redirect == "/":
                    post_root = self.client.get("/", follow_redirects=False)
                    self.assertEqual(post_root.status_code, 200)
                    self.assertIn(b'id="dashboardLoginSection"', post_root.data)
                else:
                    self._assert_redirects_to_login(self.client.get(expected_redirect, follow_redirects=False))


if __name__ == "__main__":
    unittest.main()
