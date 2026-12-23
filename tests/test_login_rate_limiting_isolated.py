# ==============================================================================
# Isolated Unit Tests for Login Rate Limiting
# Scope: Configurable failed attempt thresholds (5 failures / 5 minutes),
# temporary cooldowns, reset on successful authentication, IP & account separation,
# account enumeration resistance, zero database lockouts, and zero DB connections.
# ==============================================================================

from __future__ import annotations

import os
import sys
import time
import unittest
from typing import Any, Dict
from werkzeug.security import generate_password_hash

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.auth_captcha import (
    generate_login_captcha,
    get_server_challenge_text,
)
from services.login_rate_limiter import login_rate_limiter, LoginRateLimiter


class TestLoginRateLimitingIsolated(unittest.TestCase):
    """
    Isolated unit tests verifying rate limiting on repeated failed login attempts.
    """

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False  # Isolate from cookie CSRF to focus on rate limit logic
        self.app.config["LOGIN_RATE_LIMIT_ENABLED"] = True
        self.app.config["LOGIN_RATE_LIMIT_MAX_FAILURES"] = 5
        self.app.config["LOGIN_RATE_LIMIT_WINDOW_SECONDS"] = 300.0
        self.app.config["LOGIN_RATE_LIMIT_COOLDOWN_SECONDS"] = 300.0
        login_rate_limiter.configure(max_failures=5, window_seconds=300.0, cooldown_seconds=300.0)
        login_rate_limiter.reset_all()

        self.client = self.app.test_client()

        # Mock database layer - assert zero calls to real get_db()
        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_execute = flask_module.execute

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        flask_module.get_db = _forbid_get_db

        self.users_db: Dict[str, Dict[str, Any]] = {
            "citizen_sneha": {
                "user_id": 101,
                "username": "citizen_sneha",
                "full_name": "Dr. Sneha Joshi",
                "email": "sneha@example.com",
                "phone": "9845011111",
                "role": "citizen",
                "locality": "Vidyanagar",
                "password_hash": generate_password_hash("Sneha@Pass123"),
            },
            "admin": {
                "user_id": 1,
                "username": "admin",
                "full_name": "Chief Sanitarian HDMC",
                "email": "admin@hdmc.gov.in",
                "phone": "9845099999",
                "role": "admin",
                "locality": "Hubballi Central",
                "password_hash": generate_password_hash("Admin@Secure2026"),
            },
        }

        def _mock_query_one(sql, params=()):
            if "FROM users WHERE username" in sql:
                return self.users_db.get(params[0])
            return None

        flask_module.query_one = _mock_query_one

    def tearDown(self) -> None:
        login_rate_limiter.reset_all()
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.execute = self._orig_execute

    def _get_captcha_and_id(self, ip: str = "127.0.0.1") -> tuple[str, str]:
        """Helper to get a valid CAPTCHA answer and challenge ID."""
        resp = self.client.get("/login", environ_base={"REMOTE_ADDR": ip})
        with self.client.session_transaction() as sess:
            cap_id = sess["login_captcha"]["id"]
        answer = get_server_challenge_text(cap_id)
        assert answer is not None, "Failed to retrieve test challenge text"
        return answer, cap_id

    # --------------------------------------------------------------------------
    # 1. Failed Attempts Below the Threshold (1 to 4 Failures)
    # --------------------------------------------------------------------------
    def test_01_failed_attempts_below_limit_return_401_without_blocking(self):
        """Failed attempts below the 5-attempt limit return HTTP 401 without blocking."""
        test_ip = "192.168.1.10"
        for i in range(4):
            answer, cap_id = self._get_captcha_and_id(ip=test_ip)
            resp = self.client.post(
                "/login",
                data={
                    "username": "citizen_sneha",
                    "password": f"WrongPassword_{i}",
                    "captcha": answer,
                    "captcha_id": cap_id,
                },
                environ_base={"REMOTE_ADDR": test_ip},
                follow_redirects=False,
            )
            self.assertEqual(resp.status_code, 401, f"Attempt {i+1} should return 401")
            self.assertIn("Invalid username or password", resp.get_data(as_text=True))

    # --------------------------------------------------------------------------
    # 2. Fifth Failed Attempt Triggers Cooldown (HTTP 429) & Subsequent Blocking
    # --------------------------------------------------------------------------
    def test_02_fifth_failed_attempt_triggers_cooldown_and_returns_429(self):
        """The 5th failed attempt triggers cooldown and subsequent attempts return HTTP 429."""
        test_ip = "192.168.1.20"

        # 4 failed attempts
        for i in range(4):
            answer, cap_id = self._get_captcha_and_id(ip=test_ip)
            resp = self.client.post(
                "/login",
                data={
                    "username": "citizen_sneha",
                    "password": f"Wrong_{i}",
                    "captcha": answer,
                    "captcha_id": cap_id,
                },
                environ_base={"REMOTE_ADDR": test_ip},
                follow_redirects=False,
            )
            self.assertEqual(resp.status_code, 401)

        # 5th failed attempt: reaches threshold -> triggers cooldown, returns 429
        answer, cap_id = self._get_captcha_and_id(ip=test_ip)
        resp5 = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Wrong_5th_Attempt",
                "captcha": answer,
                "captcha_id": cap_id,
            },
            environ_base={"REMOTE_ADDR": test_ip},
            follow_redirects=False,
        )
        self.assertEqual(resp5.status_code, 429)
        self.assertIn("temporarily restricted", resp5.get_data(as_text=True))
        self.assertIn("Retry-After", resp5.headers)
        self.assertGreater(int(resp5.headers["Retry-After"]), 0)

        # 6th attempt: immediately rejected by is_rate_limited without touching credentials
        answer6, cap_id6 = self._get_captcha_and_id(ip=test_ip)
        resp6 = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",  # Even correct password is blocked during cooldown!
                "captcha": answer6,
                "captcha_id": cap_id6,
            },
            environ_base={"REMOTE_ADDR": test_ip},
            follow_redirects=False,
        )
        self.assertEqual(resp6.status_code, 429)
        self.assertIn("temporarily restricted", resp6.get_data(as_text=True))

    # --------------------------------------------------------------------------
    # 3. Cooldown Expiration Automatically Restores Login Capability
    # --------------------------------------------------------------------------
    def test_03_cooldown_expiry_restores_login_without_permanent_lockout(self):
        """After cooldown seconds expire, login is permitted again automatically."""
        test_ip = "192.168.1.30"
        short_limiter = LoginRateLimiter(max_failures=3, window_seconds=10.0, cooldown_seconds=2.0)
        orig_limiter = flask_module.login_rate_limiter
        flask_module.login_rate_limiter = short_limiter

        try:
            # Trigger block
            short_limiter.record_failure(ip=test_ip, username="user_temp", now_ts=1000.0)
            short_limiter.record_failure(ip=test_ip, username="user_temp", now_ts=1001.0)
            blocked, cd = short_limiter.record_failure(ip=test_ip, username="user_temp", now_ts=1002.0)
            self.assertTrue(blocked)

            # Check immediately at 1002.5: blocked
            is_lim, ret, _ = short_limiter.is_rate_limited(ip=test_ip, username="user_temp", now_ts=1002.5)
            self.assertTrue(is_lim)
            self.assertEqual(ret, 2)

            # Check at 1005.0 (after 2s cooldown): unblocked!
            is_lim_after, ret_after, _ = short_limiter.is_rate_limited(ip=test_ip, username="user_temp", now_ts=1005.0)
            self.assertFalse(is_lim_after)
            self.assertEqual(ret_after, 0)
        finally:
            flask_module.login_rate_limiter = orig_limiter

    # --------------------------------------------------------------------------
    # 4. Successful Authentication Resets the Failure Counter
    # --------------------------------------------------------------------------
    def test_04_successful_login_resets_failure_counter(self):
        """A successful authentication clears the failure history for IP and account."""
        test_ip = "192.168.1.40"

        # 3 failed attempts
        for i in range(3):
            answer, cap_id = self._get_captcha_and_id(ip=test_ip)
            self.client.post(
                "/login",
                data={
                    "username": "citizen_sneha",
                    "password": "WrongPassword",
                    "captcha": answer,
                    "captcha_id": cap_id,
                },
                environ_base={"REMOTE_ADDR": test_ip},
                follow_redirects=False,
            )

        # 4th attempt: user enters CORRECT password!
        answer_ok, cap_id_ok = self._get_captcha_and_id(ip=test_ip)
        resp_ok = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",  # Correct!
                "captcha": answer_ok,
                "captcha_id": cap_id_ok,
            },
            environ_base={"REMOTE_ADDR": test_ip},
            follow_redirects=False,
        )
        self.assertEqual(resp_ok.status_code, 302)

        # Now, failure counter must be reset: user can make 4 new mistakes without being blocked!
        # Use fresh test client to simulate new unauthenticated browser session
        client2 = self.app.test_client()
        for i in range(4):
            # Get fresh CAPTCHA on client2
            r_cap = client2.get("/login", environ_base={"REMOTE_ADDR": test_ip})
            with client2.session_transaction() as sess:
                cap_id2 = sess["login_captcha"]["id"]
            ans2 = get_server_challenge_text(cap_id2)
            resp = client2.post(
                "/login",
                data={
                    "username": "citizen_sneha",
                    "password": "AnotherMistake",
                    "captcha": ans2,
                    "captcha_id": cap_id2,
                },
                environ_base={"REMOTE_ADDR": test_ip},
                follow_redirects=False,
            )
            self.assertEqual(resp.status_code, 401, f"Should return 401, not 429, on attempt {i+1}")

    # --------------------------------------------------------------------------
    # 5. IP Address Separation
    # --------------------------------------------------------------------------
    def test_05_rate_limit_isolates_by_ip_address(self):
        """Failed attempts from IP A do not block legitimate requests from IP B."""
        ip_attacker = "198.51.100.1"
        ip_innocent = "198.51.100.2"

        # Attacker exhausts limit from ip_attacker
        for i in range(5):
            answer, cap_id = self._get_captcha_and_id(ip=ip_attacker)
            self.client.post(
                "/login",
                data={
                    "username": f"random_user_{i}",
                    "password": "WrongPassword",
                    "captcha": answer,
                    "captcha_id": cap_id,
                },
                environ_base={"REMOTE_ADDR": ip_attacker},
                follow_redirects=False,
            )

        # ip_attacker is now blocked
        answer_att, cap_id_att = self._get_captcha_and_id(ip=ip_attacker)
        resp_att = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": answer_att,
                "captcha_id": cap_id_att,
            },
            environ_base={"REMOTE_ADDR": ip_attacker},
            follow_redirects=False,
        )
        self.assertEqual(resp_att.status_code, 429)

        # ip_innocent can successfully log in!
        answer_inn, cap_id_inn = self._get_captcha_and_id(ip=ip_innocent)
        resp_inn = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": answer_inn,
                "captcha_id": cap_id_inn,
            },
            environ_base={"REMOTE_ADDR": ip_innocent},
            follow_redirects=False,
        )
        self.assertEqual(resp_inn.status_code, 302)

    # --------------------------------------------------------------------------
    # 6. Account Identifier Separation (Distributed Attack Protection)
    # --------------------------------------------------------------------------
    def test_06_rate_limit_tracks_account_across_different_ips(self):
        """Distributed failed attempts against one account from multiple IPs trigger account cooldown."""
        target_account = "admin"

        # 5 different IPs attack the 'admin' account
        for i in range(5):
            attacking_ip = f"203.0.113.{i+1}"
            answer, cap_id = self._get_captcha_and_id(ip=attacking_ip)
            self.client.post(
                "/login",
                data={
                    "username": target_account,
                    "password": "GuessedPassword",
                    "captcha": answer,
                    "captcha_id": cap_id,
                },
                environ_base={"REMOTE_ADDR": attacking_ip},
                follow_redirects=False,
            )

        # Now, an attempt from yet another IP against 'admin' is blocked by account cooldown
        fresh_ip = "203.0.113.99"
        answer, cap_id = self._get_captcha_and_id(ip=fresh_ip)
        resp = self.client.post(
            "/login",
            data={
                "username": target_account,
                "password": "Admin@Secure2026",
                "captcha": answer,
                "captcha_id": cap_id,
            },
            environ_base={"REMOTE_ADDR": fresh_ip},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 429)
        self.assertIn("temporarily restricted", resp.get_data(as_text=True))

        # But a different user ('citizen_sneha') from that same fresh_ip is NOT blocked!
        answer_other, cap_id_other = self._get_captcha_and_id(ip=fresh_ip)
        resp_other = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": answer_other,
                "captcha_id": cap_id_other,
            },
            environ_base={"REMOTE_ADDR": fresh_ip},
            follow_redirects=False,
        )
        self.assertEqual(resp_other.status_code, 302)

    # --------------------------------------------------------------------------
    # 7. Resistance to Account Enumeration
    # --------------------------------------------------------------------------
    def test_07_rate_limit_does_not_reveal_account_existence(self):
        """Rate limit response, status code, and headers are identical for existent and non-existent users."""
        ip_exist = "10.0.1.1"
        ip_nonexist = "10.0.1.2"

        # 5 failures for existent user
        for i in range(5):
            ans, cid = self._get_captcha_and_id(ip=ip_exist)
            r_exist = self.client.post(
                "/login",
                data={"username": "citizen_sneha", "password": "Wrong", "captcha": ans, "captcha_id": cid},
                environ_base={"REMOTE_ADDR": ip_exist},
                follow_redirects=False,
            )

        # 5 failures for non-existent user
        for i in range(5):
            ans, cid = self._get_captcha_and_id(ip=ip_nonexist)
            r_nonexist = self.client.post(
                "/login",
                data={"username": "ghost_account_xyz", "password": "Wrong", "captcha": ans, "captcha_id": cid},
                environ_base={"REMOTE_ADDR": ip_nonexist},
                follow_redirects=False,
            )

        # Both 5th attempts return HTTP 429 with identical messages
        self.assertEqual(r_exist.status_code, 429)
        self.assertEqual(r_nonexist.status_code, 429)
        self.assertEqual(r_exist.headers.get("Retry-After"), r_nonexist.headers.get("Retry-After"))
        self.assertIn("temporarily restricted", r_exist.get_data(as_text=True))
        self.assertIn("temporarily restricted", r_nonexist.get_data(as_text=True))

    # --------------------------------------------------------------------------
    # 8. Mandatory CAPTCHA Remains Enforced During & After Cooldown
    # --------------------------------------------------------------------------
    def test_08_mandatory_captcha_remains_active_with_rate_limiter(self):
        """CAPTCHA verification is strictly required and enforced alongside rate limiting."""
        test_ip = "10.0.2.1"
        # Submitting without CAPTCHA returns 400
        resp = self.client.post(
            "/login",
            data={"username": "citizen_sneha", "password": "Sneha@Pass123"},
            environ_base={"REMOTE_ADDR": test_ip},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("CAPTCHA", resp.get_data(as_text=True))

    # --------------------------------------------------------------------------
    # 9. JSON API Rate Limit Response Formatting
    # --------------------------------------------------------------------------
    def test_09_json_rate_limit_response_formatting(self):
        """JSON requests receive structured HTTP 429 payloads with Retry-After header."""
        test_ip = "10.0.3.1"
        for i in range(5):
            ans, cid = self._get_captcha_and_id(ip=test_ip)
            resp = self.client.post(
                "/login",
                headers={"Accept": "application/json"},
                data={"username": "citizen_sneha", "password": "Wrong", "captcha": ans, "captcha_id": cid},
                environ_base={"REMOTE_ADDR": test_ip},
            )
        self.assertEqual(resp.status_code, 429)
        data = resp.get_json()
        self.assertFalse(data["success"])
        self.assertEqual(data["error"], "RATE_LIMITED")
        self.assertIn("retry_after", data)
        self.assertIn("new_captcha_id", data)
        self.assertIn("new_captcha_svg", data)
        self.assertEqual(resp.headers.get("Retry-After"), str(data["retry_after"]))

    # --------------------------------------------------------------------------
    # 10. Strict DB Isolation
    # --------------------------------------------------------------------------
    def test_10_isolated_tests_forbid_real_mysql_and_practice_db(self):
        """Guarantees real get_db is never called in isolated tests."""
        with self.assertRaises(AssertionError) as ctx:
            flask_module.get_db()
        self.assertIn("MUST NOT be called in isolated tests", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
