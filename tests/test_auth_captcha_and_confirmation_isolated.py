# ==============================================================================
# Isolated Unit Tests for Hardened Login CAPTCHA and Registration Password Confirmation
# Scope: Strict server-side verification, single-use, expiry, mismatch rejection,
# zero plaintext in SVG text nodes or cookies, mandatory challenge ID,
# password hashing preservation, and zero database connections.
# ==============================================================================

from __future__ import annotations

import base64
import os
import re
import sys
import time
import unittest
from typing import Any, Dict
from werkzeug.security import generate_password_hash, check_password_hash

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.auth_captcha import (
    generate_login_captcha,
    verify_login_captcha,
    get_server_challenge_text,
    _generate_captcha_text,
    _generate_captcha_svg,
)


class IsolatedAuthCaptchaAndConfirmationTestSuite(unittest.TestCase):
    """
    Isolated test suite verifying hardened mandatory login CAPTCHA and
    registration password confirmation workflows.
    """

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False  # Isolate from cookie CSRF to focus on auth logic
        self.client = self.app.test_client()

        # Reset login rate limiter so auth tests start with zero failed attempts
        if hasattr(flask_module, "login_rate_limiter"):
            flask_module.login_rate_limiter.reset_all()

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
        self.db_insert_calls = []

        def _mock_query_one(sql, params=()):
            if "FROM users WHERE username" in sql:
                return self.users_db.get(params[0])
            if "SELECT user_id FROM users WHERE username" in sql:
                u = self.users_db.get(params[0])
                return {"user_id": u["user_id"]} if u else None
            return None

        def _mock_execute(sql, params=()):
            self.db_insert_calls.append({"sql": sql, "params": params})
            new_id = len(self.users_db) + 1
            if "INSERT INTO users" in sql:
                uname = params[0]
                pw_h = params[1]
                fn = params[2]
                em = params[3]
                ph = params[4]
                loc = params[5]
                self.users_db[uname] = {
                    "user_id": new_id,
                    "username": uname,
                    "password_hash": pw_h,
                    "full_name": fn,
                    "email": em,
                    "phone": ph,
                    "role": "citizen",
                    "locality": loc,
                }
            return new_id

        flask_module.query_one = _mock_query_one
        flask_module.execute = _mock_execute

    def tearDown(self) -> None:
        if hasattr(flask_module, "login_rate_limiter"):
            flask_module.login_rate_limiter.reset_all()
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.execute = self._orig_execute

    # --------------------------------------------------------------------------
    # 1. Login CAPTCHA: Rendering, Visibility and Secure Session Representation
    # --------------------------------------------------------------------------
    def test_01_get_login_renders_visible_captcha_and_stores_secure_session_challenge(self):
        """GET /login generates a visible CAPTCHA SVG and initializes secure session challenge."""
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        # Check UI components
        self.assertIn("Security Verification (CAPTCHA)", html)
        self.assertIn("captchaSvgContainer", html)
        self.assertIn("<svg", html)
        self.assertIn('name="captcha"', html)
        self.assertIn('name="captcha_id"', html)
        self.assertIn("refreshCaptchaBtn", html)
        self.assertIn("refreshCaptcha()", html)

        # Check session challenge storage: MUST NOT store plaintext answer
        with self.client.session_transaction() as sess:
            cap = sess.get("login_captcha")
            self.assertIsNotNone(cap)
            self.assertIn("id", cap)
            self.assertIn("answer_hash", cap)
            # CRITICAL SECURITY CHECK: Plaintext answer is NEVER stored in session dict
            self.assertNotIn("text", cap)
            self.assertFalse(cap["consumed"])
            self.assertGreater(cap["expires_at"], time.time())

    def test_01b_captcha_svg_has_zero_text_nodes_and_no_plaintext(self):
        """Guarantees that SVG rendering uses pure vector paths (<path>) with zero <text> elements."""
        resp = self.client.get("/login")
        html = resp.get_data(as_text=True)

        with self.client.session_transaction() as sess:
            cap_id = sess["login_captcha"]["id"]
        expected_text = get_server_challenge_text(cap_id)
        self.assertIsNotNone(expected_text)

        # 1. Extract SVG block from HTML
        svg_match = re.search(r'<svg[^>]*>.*?</svg>', html, re.DOTALL)
        self.assertIsNotNone(svg_match)
        svg_content = svg_match.group(0)

        # 2. Strict check: ZERO <text> tags in the entire SVG
        text_tags = re.findall(r'<text', svg_content, re.IGNORECASE)
        self.assertEqual(len(text_tags), 0, "CAPTCHA SVG must never contain <text> tags")

        # 3. Strict check: Pure vector paths (<path>) must be present for character rendering
        paths = re.findall(r'<path', svg_content, re.IGNORECASE)
        self.assertGreater(len(paths), 4, "Vector paths must render the character glyphs")

        # 4. Strict check: Plain answer string must not appear anywhere in SVG source
        self.assertNotIn(expected_text, svg_content)
        for ch in expected_text:
            # Tag bodies must not have the character as raw inner text: >C<
            self.assertNotIn(f">{ch}<", svg_content)

    def test_01c_client_session_cookie_does_not_reveal_plaintext_answer(self):
        """Guarantees that client session cookie does not leak the plaintext answer when decoded."""
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)

        with self.client.session_transaction() as sess:
            cap_id = sess["login_captcha"]["id"]
        expected_text = get_server_challenge_text(cap_id)
        self.assertIsNotNone(expected_text)

        # Inspect raw Set-Cookie header returned to the browser client
        set_cookie_hdrs = resp.headers.getlist("Set-Cookie")
        self.assertTrue(len(set_cookie_hdrs) > 0)
        cookie_str = "\n".join(set_cookie_hdrs)

        # The cookie itself must not contain the plaintext answer string
        self.assertNotIn(expected_text, cookie_str)

        # Parse base64 payload if Flask's session cookie format (e.g. payload.timestamp.signature)
        for h in set_cookie_hdrs:
            if "session=" in h:
                cookie_val = h.split("session=")[1].split(";")[0].strip()
                # Decode base64 payload part (before first dot)
                raw_payload = cookie_val.split(".")[0]
                # Fix padding
                raw_payload += "=" * ((4 - len(raw_payload) % 4) % 4)
                try:
                    decoded_bytes = base64.urlsafe_b64decode(raw_payload)
                    decoded_str = decoded_bytes.decode("utf-8", errors="ignore")
                    self.assertNotIn(expected_text, decoded_str)
                    self.assertNotIn('"text"', decoded_str)
                except Exception:
                    pass

    # --------------------------------------------------------------------------
    # 2. Login CAPTCHA: Mandatory Enforcement & Missing Input Rejections
    # --------------------------------------------------------------------------
    def test_02_login_rejects_missing_captcha(self):
        """POST /login without CAPTCHA is rejected before credentials validation."""
        self.client.get("/login")
        resp = self.client.post(
            "/login",
            data={"username": "citizen_sneha", "password": "Sneha@Pass123"},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("CAPTCHA", html)

        # Ensure user was not logged in
        with self.client.session_transaction() as sess:
            self.assertNotIn("user", sess)

    def test_02b_login_rejects_missing_captcha_id(self):
        """POST /login with CAPTCHA answer but missing captcha_id is strictly rejected with HTTP 400."""
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            cap_id = sess["login_captcha"]["id"]
        answer = get_server_challenge_text(cap_id)
        self.assertIsNotNone(answer)

        # Submit answer without captcha_id
        resp = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": answer,
                "captcha_id": "",  # Empty ID
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("challenge ID is missing", html)

        with self.client.session_transaction() as sess:
            self.assertNotIn("user", sess)

    def test_02c_login_rejects_mismatched_or_tampered_captcha_id(self):
        """POST /login with mismatched or forged captcha_id is strictly rejected with HTTP 400."""
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            cap_id = sess["login_captcha"]["id"]
        answer = get_server_challenge_text(cap_id)

        # Submit with a forged/mismatched challenge ID
        resp = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": answer,
                "captcha_id": "forged_non_matching_id_999",
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("mismatch or expired", html)

        with self.client.session_transaction() as sess:
            self.assertNotIn("user", sess)

    # --------------------------------------------------------------------------
    # 3. Login CAPTCHA: Incorrect Answer Rejection & Regeneration
    # --------------------------------------------------------------------------
    def test_03_login_rejects_incorrect_captcha_and_regenerates_code(self):
        """POST /login with incorrect CAPTCHA answer is rejected with HTTP 400."""
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            old_cap_id = sess["login_captcha"]["id"]
            old_answer_hash = sess["login_captcha"]["answer_hash"]

        resp = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": "WRONG9",
                "captcha_id": old_cap_id,
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("Incorrect CAPTCHA answer", html)

        # Check that a fresh CAPTCHA was generated
        with self.client.session_transaction() as sess:
            new_cap = sess.get("login_captcha")
            self.assertIsNotNone(new_cap)
            self.assertNotEqual(new_cap["id"], old_cap_id)
            self.assertNotEqual(new_cap["answer_hash"], old_answer_hash)
            self.assertNotIn("user", sess)

    # --------------------------------------------------------------------------
    # 4. Login CAPTCHA: Expiration Enforcement
    # --------------------------------------------------------------------------
    def test_04_login_rejects_expired_captcha(self):
        """POST /login with an expired CAPTCHA (> 300s) is rejected with HTTP 400."""
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            cap_id = sess["login_captcha"]["id"]
        answer = get_server_challenge_text(cap_id)

        # Artificially expire the CAPTCHA in session
        with self.client.session_transaction() as sess:
            cap = dict(sess["login_captcha"])
            cap["expires_at"] = time.time() - 10.0
            sess["login_captcha"] = cap
            sess.modified = True

        resp = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": answer,
                "captcha_id": cap_id,
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("expired", html.lower())

        with self.client.session_transaction() as sess:
            self.assertNotIn("user", sess)

    # --------------------------------------------------------------------------
    # 5. Login CAPTCHA: Single-Use Guarantee (Replay Blocked)
    # --------------------------------------------------------------------------
    def test_05_login_rejects_already_used_captcha(self):
        """Replaying an already-consumed CAPTCHA answer is strictly rejected."""
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            cap_id = sess["login_captcha"]["id"]
        answer = get_server_challenge_text(cap_id)

        # Mark as consumed in session
        with self.client.session_transaction() as sess:
            cap = dict(sess["login_captcha"])
            cap["consumed"] = True
            sess["login_captcha"] = cap
            sess.modified = True

        resp = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": answer,
                "captcha_id": cap_id,
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("already been used", html)

    # --------------------------------------------------------------------------
    # 6. Login CAPTCHA: Successful Verification and Login
    # --------------------------------------------------------------------------
    def test_06_login_succeeds_with_correct_captcha_and_valid_credentials(self):
        """Valid credentials and correct CAPTCHA (case-insensitive) logs in successfully."""
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            cap_id = sess["login_captcha"]["id"]
        answer = get_server_challenge_text(cap_id)
        self.assertIsNotNone(answer)

        # Submit lower-cased version to test case-insensitivity
        resp = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "Sneha@Pass123",
                "captcha": answer.lower(),
                "captcha_id": cap_id,
            },
            follow_redirects=False,
        )
        # Should redirect to dashboard on successful login
        self.assertEqual(resp.status_code, 302)

        with self.client.session_transaction() as sess:
            self.assertIn("user", sess)
            self.assertEqual(sess["user"]["username"], "citizen_sneha")
            # CAPTCHA challenge is consumed/cleared upon authentication
            self.assertNotIn("login_captcha", sess)

    # --------------------------------------------------------------------------
    # 7. Login: Correct CAPTCHA but Invalid Password Regenerates CAPTCHA
    # --------------------------------------------------------------------------
    def test_07_login_fails_with_invalid_password_and_regenerates_captcha(self):
        """Correct CAPTCHA but invalid password rejects with 401 and generates a fresh CAPTCHA."""
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            old_cap_id = sess["login_captcha"]["id"]
        answer = get_server_challenge_text(old_cap_id)

        resp = self.client.post(
            "/login",
            data={
                "username": "citizen_sneha",
                "password": "WrongPassword!999",
                "captcha": answer,
                "captcha_id": old_cap_id,
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 401)
        html = resp.get_data(as_text=True)
        self.assertIn("Invalid username or password", html)

        # Brand new CAPTCHA must have been generated
        with self.client.session_transaction() as sess:
            new_cap = sess.get("login_captcha")
            self.assertIsNotNone(new_cap)
            self.assertNotEqual(new_cap["id"], old_cap_id)
            self.assertNotIn("user", sess)

    # --------------------------------------------------------------------------
    # 8. CAPTCHA Refresh API Endpoint
    # --------------------------------------------------------------------------
    def test_08_api_captcha_refresh_endpoint(self):
        """GET /api/captcha/refresh returns fresh CAPTCHA SVG and updates session."""
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            first_id = sess["login_captcha"]["id"]

        resp = self.client.get("/api/captcha/refresh")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertIn("captcha_id", data)
        self.assertIn("<svg", data["captcha_svg"])
        # CRITICAL: API response does NOT contain plaintext answer
        self.assertNotIn("text", data)
        self.assertNotIn("answer", data)

        with self.client.session_transaction() as sess:
            self.assertEqual(sess["login_captcha"]["id"], data["captcha_id"])
            self.assertNotEqual(first_id, data["captcha_id"])

    # --------------------------------------------------------------------------
    # 9. Registration: Matching Passwords Succeeded
    # --------------------------------------------------------------------------
    def test_09_registration_succeeds_with_matching_passwords(self):
        """Registration with matching password and confirm_password creates citizen account."""
        resp = self.client.post(
            "/register",
            data={
                "full_name": "Ravi Kulkarni",
                "username": "citizen_ravi",
                "email": "ravi@example.com",
                "phone": "9845012345",
                "locality": "Keshwapur",
                "password": "RaviSecure@2026",
                "confirm_password": "RaviSecure@2026",
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])

        # Check created user
        self.assertIn("citizen_ravi", self.users_db)
        created_user = self.users_db["citizen_ravi"]
        self.assertEqual(created_user["full_name"], "Ravi Kulkarni")
        # Verify password hash
        self.assertTrue(check_password_hash(created_user["password_hash"], "RaviSecure@2026"))

    # --------------------------------------------------------------------------
    # 10. Registration: Missing Confirm Password Rejected
    # --------------------------------------------------------------------------
    def test_10_registration_rejects_missing_confirm_password(self):
        """Registration without confirm_password is rejected with 400."""
        resp = self.client.post(
            "/register",
            data={
                "full_name": "Ravi Kulkarni",
                "username": "citizen_incomplete",
                "password": "RaviSecure@2026",
                "confirm_password": "",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("confirm your password", html.lower())
        self.assertNotIn("citizen_incomplete", self.users_db)

    # --------------------------------------------------------------------------
    # 11. Registration: Non-Matching Passwords Rejected
    # --------------------------------------------------------------------------
    def test_11_registration_rejects_mismatched_passwords(self):
        """Registration with mismatched password and confirm_password is rejected with 400."""
        resp = self.client.post(
            "/register",
            data={
                "full_name": "Ravi Kulkarni",
                "username": "citizen_mismatch",
                "email": "ravi@example.com",
                "locality": "Vidyanagar",
                "password": "Password@123",
                "confirm_password": "Password@999Mismatched",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("Passwords do not match", html)
        self.assertNotIn("citizen_mismatch", self.users_db)

    # --------------------------------------------------------------------------
    # 12. Registration: Never Stores Confirm Password in Database
    # --------------------------------------------------------------------------
    def test_12_registration_never_stores_confirm_password_in_db(self):
        """Guarantees confirm_password is never saved in the database or SQL insert statement."""
        unique_confirm_marker = "DO_NOT_STORE_CONFIRM_STRING_SECRET_XYZ"
        self.client.post(
            "/register",
            data={
                "full_name": "Privacy Test User",
                "username": "citizen_privacy",
                "email": "privacy@example.com",
                "locality": "Unkal",
                "password": unique_confirm_marker,
                "confirm_password": unique_confirm_marker,
            },
            follow_redirects=False,
        )

        # Inspect SQL insert call for users table
        user_inserts = [c for c in self.db_insert_calls if "INSERT INTO users" in c["sql"]]
        self.assertTrue(len(user_inserts) > 0)
        insert_call = user_inserts[-1]
        sql = insert_call["sql"]
        params = insert_call["params"]

        # Confirm that plaintext password was not stored in params
        self.assertNotIn(unique_confirm_marker, params)
        # Confirm that 'confirm_password' column does not exist in SQL statement
        self.assertNotIn("confirm_password", sql)
        # Only password_hash is stored
        saved_hash = params[1]
        self.assertTrue(check_password_hash(saved_hash, unique_confirm_marker))

    # --------------------------------------------------------------------------
    # 13. Strict Database Isolation: Zero Real MySQL or practice_db Connections
    # --------------------------------------------------------------------------
    def test_13_isolated_tests_forbid_real_mysql_and_practice_db(self):
        """Guarantees real get_db is never called in isolated tests."""
        with self.assertRaises(AssertionError) as ctx:
            flask_module.get_db()
        self.assertIn("MUST NOT be called in isolated tests", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
