"""
Isolated Stage 1 Auth Hardening & Stage 2 WebAuthn/Passkey Security Tests.
Uses real FIDO2 ECDSA P-256 (ES256) cryptography via `webauthn` + `cryptography` + `cbor2`
against in-memory repositories ONLY.
Zero database connections, zero SQL execution, zero `practice_db` access.
"""

from __future__ import annotations

import hashlib
import inspect
import io
import json
import os
import secrets
import struct
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from werkzeug.security import generate_password_hash

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.auth_captcha import get_server_challenge_text  # noqa: E402
from services.webauthn_auth import (  # noqa: E402
    InMemoryWebAuthnRepository,
    MySqlWebAuthnRepository,
    PendingChallenge,
    UserAccount,
    WebAuthnService,
    WebAuthnServiceError,
)


class _VirtualFido2Authenticator:
    """
    Software FIDO2 CTAP2 P-256 authenticator simulator strictly for isolated testing.
    Produces standards-compliant WebAuthn `none`-attestation creation and signed assertion payloads.
    """

    def __init__(self, rp_id: str = "localhost", origin: str = "http://localhost:5000") -> None:
        self.rp_id = rp_id
        self.origin = origin
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id_bytes = secrets.token_bytes(32)
        self.credential_id_b64 = bytes_to_base64url(self.credential_id_bytes)
        self.sign_count = 0
        self.aaguid = b"\x00" * 16

    def _cose_public_key(self) -> bytes:
        nums = self.private_key.public_key().public_numbers()
        x_bytes = nums.x.to_bytes(32, "big")
        y_bytes = nums.y.to_bytes(32, "big")
        # COSE Key: kty=2 (EC2), alg=-7 (ES256), crv=1 (P-256), x=-2, y=-3
        cose_map = {1: 2, 3: -7, -1: 1, -2: x_bytes, -3: y_bytes}
        return cbor2.dumps(cose_map)

    def create_credential_payload(
        self,
        public_key_json_str: str,
        *,
        origin_override: str | None = None,
        rp_id_override: str | None = None,
        user_verified: bool = True,
    ) -> dict:
        opts = json.loads(public_key_json_str)
        rp_hash = hashlib.sha256((rp_id_override or self.rp_id).encode("utf-8")).digest()
        flags = 0x01 | (0x04 if user_verified else 0x00) | 0x40  # UP | UV | AT
        cose_pub = self._cose_public_key()
        auth_data = (
            rp_hash
            + struct.pack(">BI", flags, self.sign_count)
            + self.aaguid
            + struct.pack(">H", len(self.credential_id_bytes))
            + self.credential_id_bytes
            + cose_pub
        )
        attestation_obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        client_data = json.dumps({
            "type": "webauthn.create",
            "challenge": opts["challenge"],
            "origin": origin_override or self.origin,
            "crossOrigin": False,
        }).encode("utf-8")

        return {
            "id": self.credential_id_b64,
            "rawId": self.credential_id_b64,
            "type": "public-key",
            "authenticatorAttachment": "platform",
            "response": {
                "attestationObject": bytes_to_base64url(attestation_obj),
                "clientDataJSON": bytes_to_base64url(client_data),
                "transports": ["internal"],
            },
        }

    def get_assertion_payload(
        self,
        public_key_json_str: str,
        *,
        origin_override: str | None = None,
        rp_id_override: str | None = None,
        user_verified: bool = True,
        bump_sign_count: int = 1,
        corrupt_signature: bool = False,
    ) -> dict:
        opts = json.loads(public_key_json_str)
        self.sign_count += bump_sign_count
        rp_hash = hashlib.sha256((rp_id_override or self.rp_id).encode("utf-8")).digest()
        flags = 0x01 | (0x04 if user_verified else 0x00)  # UP | UV
        auth_data = rp_hash + struct.pack(">BI", flags, max(0, self.sign_count))

        client_data = json.dumps({
            "type": "webauthn.get",
            "challenge": opts["challenge"],
            "origin": origin_override or self.origin,
            "crossOrigin": False,
        }).encode("utf-8")
        client_data_hash = hashlib.sha256(client_data).digest()
        sig = self.private_key.sign(auth_data + client_data_hash, ec.ECDSA(hashes.SHA256()))
        if corrupt_signature:
            sig = bytes([sig[0] ^ 0xFF]) + sig[1:]

        return {
            "id": self.credential_id_b64,
            "rawId": self.credential_id_b64,
            "type": "public-key",
            "authenticatorAttachment": "platform",
            "response": {
                "authenticatorData": bytes_to_base64url(auth_data),
                "clientDataJSON": bytes_to_base64url(client_data),
                "signature": bytes_to_base64url(sig),
                "userHandle": None,
            },
        }


class TestWebAuthnAndAuthSecurityIsolated(unittest.TestCase):
    """Comprehensive isolated tests for Stage 1 security hardening + Stage 2 WebAuthn passkeys."""

    def setUp(self) -> None:
        self.admin_pw = "AdminPass#2026"
        self.citizen_pw = "CitizenPass#2026"
        self.staff_pw = "StaffPass#2026"

        self.admin_user = UserAccount(
            user_id=1,
            username="admin",
            full_name="HDMC Chief Sanitarian Officer",
            role="admin",
            locality="HDMC Central Office, Hubballi",
            password_hash=generate_password_hash(self.admin_pw),
        )
        self.citizen_user = UserAccount(
            user_id=4,
            username="citizen_sneha",
            full_name="Dr. Sneha Joshi",
            role="citizen",
            locality="Vidyanagar, Hubballi",
            password_hash=generate_password_hash(self.citizen_pw),
        )
        self.staff_user = UserAccount(
            user_id=2,
            username="staff_ramesh",
            full_name="Ramesh Patil",
            role="staff",
            locality="Vidyanagar Ward 12",
            password_hash=generate_password_hash(self.staff_pw),
        )

        self.users_by_name = {
            "admin": {
                "user_id": self.admin_user.user_id,
                "username": self.admin_user.username,
                "full_name": self.admin_user.full_name,
                "role": self.admin_user.role,
                "locality": self.admin_user.locality,
                "password_hash": self.admin_user.password_hash,
            },
            "citizen_sneha": {
                "user_id": self.citizen_user.user_id,
                "username": self.citizen_user.username,
                "full_name": self.citizen_user.full_name,
                "role": self.citizen_user.role,
                "locality": self.citizen_user.locality,
                "password_hash": self.citizen_user.password_hash,
            },
            "staff_ramesh": {
                "user_id": self.staff_user.user_id,
                "username": self.staff_user.username,
                "full_name": self.staff_user.full_name,
                "role": self.staff_user.role,
                "locality": self.staff_user.locality,
                "password_hash": self.staff_user.password_hash,
            },
        }

        self.wa_repo = InMemoryWebAuthnRepository([self.admin_user, self.citizen_user, self.staff_user])
        self.wa_service = WebAuthnService(
            repository=self.wa_repo,
            rp_id="localhost",
            rp_name="Hubballi Smart Waste AI",
            allowed_origins=["http://localhost:5000"],
            challenge_ttl_seconds=120,
        )

        # Save original Flask globals cleanly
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
        self._orig_idle = flask_module.app.config.get("SESSION_IDLE_TIMEOUT_SECONDS")
        self._orig_max_age = flask_module.app.config.get("SESSION_MAX_AGE_SECONDS")
        self._orig_cookie_sec = flask_module.app.config.get("SESSION_COOKIE_SECURE")

        self.audit_events = []
        self.db_writes = []
        self.cleanup_tasks = {}

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        def _mock_query_one(sql, params=()):
            if "FROM users WHERE username" in sql:
                return self.users_by_name.get(params[0])
            if "FROM users WHERE user_id" in sql:
                uid = int(params[0])
                for u in self.users_by_name.values():
                    if u["user_id"] == uid:
                        return u
            if "FROM cleanup_tasks WHERE task_id" in sql:
                return self.cleanup_tasks.get(int(params[0]))
            return None

        def _mock_query_all(sql, params=()):
            if "FROM garbage_reports" in sql:
                return []
            if "FROM users WHERE role = 'staff'" in sql:
                return [{"user_id": 2, "full_name": "Ramesh Patil", "locality": "Vidyanagar Ward 12"}]
            if "FROM cleanup_tasks" in sql:
                items = list(self.cleanup_tasks.values())
                if "WHERE t.assigned_staff_id = %s" in sql and params:
                    items = [t for t in items if t.get("assigned_staff_id") == int(params[0])]
                return items
            if "FROM audit_logs" in sql:
                return list(self.audit_events)
            return []

        def _mock_execute(sql, params=()):
            if "INSERT INTO audit_logs" in sql:
                self.audit_events.append(params)
                return len(self.audit_events)
            self.db_writes.append((sql, params))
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
        flask_module.app.config["SESSION_IDLE_TIMEOUT_SECONDS"] = 1800
        flask_module.app.config["SESSION_MAX_AGE_SECONDS"] = 28800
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
        flask_module.app.config["SESSION_IDLE_TIMEOUT_SECONDS"] = self._orig_idle
        flask_module.app.config["SESSION_MAX_AGE_SECONDS"] = self._orig_max_age
        flask_module.app.config["SESSION_COOKIE_SECURE"] = self._orig_cookie_sec
        if self._orig_wa_service is None:
            flask_module.app.config.pop("WEBAUTHN_SERVICE", None)
        else:
            flask_module.app.config["WEBAUTHN_SERVICE"] = self._orig_wa_service

    def _get_session_csrf(self) -> str:
        # Touch GET /login to ensure Flask initializes a CSRF cookie in this test client
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            return sess["_csrf_token"]

    def _password_login(self, username: str, password: str, captcha: str | None = None):
        csrf = self._get_session_csrf()
        with self.client.session_transaction() as sess:
            cap_id = sess.get("login_captcha", {}).get("id")
        if not cap_id:
            self.client.get("/login")
            with self.client.session_transaction() as sess:
                cap_id = sess.get("login_captcha", {}).get("id")
        c_text = get_server_challenge_text(cap_id) if cap_id else None
        data = {"csrf_token": csrf, "username": username, "password": password, "captcha_id": cap_id}
        if captcha is not None:
            data["captcha"] = captcha
        elif c_text:
            data["captcha"] = c_text
        return self.client.post(
            "/login",
            data=data,
            follow_redirects=False,
        )

    def _register_passkey_via_http(self, auth: _VirtualFido2Authenticator, label: str, csrf: str, stepup_pw: str | None = None):
        if stepup_pw is not None:
            r_su = self.client.post(
                "/api/auth/step-up-password",
                headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
                json={"password": stepup_pw},
            )
            self.assertEqual(r_su.status_code, 200)
        r_opt = self.client.post(
            "/api/webauthn/register/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={},
        )
        self.assertEqual(r_opt.status_code, 200, r_opt.get_json())
        opt_body = r_opt.get_json()
        cred_payload = auth.create_credential_payload(opt_body["publicKey"])
        r_ver = self.client.post(
            "/api/webauthn/register/verify",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"challenge_id": opt_body["challenge_id"], "device_label": label, "credential": cred_payload},
        )
        return r_ver

    # 1. Ordinary user registration (multiple devices), biometric data exclusion, login, and role lock
    def test_01_user_biometric_registration_multi_device_and_login(self) -> None:
        resp_login = self._password_login("citizen_sneha", self.citizen_pw)
        self.assertEqual(resp_login.status_code, 302)

        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        # Security UI renders cleanly for authenticated citizen
        r_sec = self.client.get("/account/security")
        self.assertEqual(r_sec.status_code, 200)
        self.assertIn(b"Account Security & Passkey Management", r_sec.data)

        # Register 2 separate biometric devices for same citizen user
        auth1 = _VirtualFido2Authenticator()
        auth2 = _VirtualFido2Authenticator()
        r_reg1 = self._register_passkey_via_http(auth1, "Sneha Laptop Fingerprint", csrf)
        self.assertEqual(r_reg1.status_code, 201)
        r_reg2 = self._register_passkey_via_http(auth2, "Sneha Phone Passkey", csrf)
        self.assertEqual(r_reg2.status_code, 201)

        creds_res = self.client.get("/api/webauthn/credentials").get_json()["credentials"]
        self.assertEqual(len(creds_res), 2)
        # Strict schema allowlist: zero biometric template fields or raw private material in stored/API records
        allowed_keys = {
            "aaguid",
            "created_at",
            "credential_device_type",
            "credential_id",
            "device_label",
            "is_active",
            "last_used_at",
            "owner_role",
            "owner_username",
            "registered_role",
            "revoked_at",
            "revoked_reason",
            "sign_count",
            "transports",
            "user_id",
        }
        for item in creds_res:
            self.assertEqual(set(item.keys()), allowed_keys)

        # Reject payload attempting to inject raw biometric data
        r_opt_raw = self.client.post(
            "/api/webauthn/register/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={},
        ).get_json()
        r_bad_bio = self.client.post(
            "/api/webauthn/register/verify",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={
                "challenge_id": r_opt_raw["challenge_id"],
                "device_label": "Bad Bio",
                "credential": {"fingerprint_image": "base64-scan-data"},
            },
        )
        self.assertEqual(r_bad_bio.status_code, 400)
        self.assertEqual(r_bad_bio.get_json()["error"], "FORBIDDEN_BIOMETRIC_DATA")

        # Sign out and log back in with Device #2 biometric assertion
        r_out = self.client.post("/logout", data={"csrf_token": csrf}, follow_redirects=False)
        self.assertEqual(r_out.status_code, 302)

        csrf = self._get_session_csrf()
        r_lopt = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"username": "citizen_sneha", "login_scope": "standard"},
        )
        self.assertEqual(r_lopt.status_code, 200)
        lopt = r_lopt.get_json()
        assertion = auth2.get_assertion_payload(lopt["publicKey"])
        r_lver = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "login_scope": "standard", "credential": assertion},
        )
        self.assertEqual(r_lver.status_code, 200)
        vbody = r_lver.get_json()
        self.assertEqual(vbody["auth_method"], "webauthn")
        self.assertEqual(vbody["user"]["role"], "citizen")
        self.assertEqual(vbody["redirect_url"], "/")

        # Sign count & last_used_at recorded
        stored = self.wa_repo.get_credential_by_id(auth2.credential_id_b64)
        self.assertEqual(stored.sign_count, 1)
        self.assertIsNotNone(stored.last_used_at)

        # Authenticated citizen STILL cannot reach Admin Portal
        r_admin_block = self.client.get("/admin/portal", follow_redirects=False)
        self.assertEqual(r_admin_block.status_code, 302)

    # 2. Admin registration requires extra password step-up; admin biometric login succeeds
    def test_02_admin_biometric_registration_stepup_and_login(self) -> None:
        r_login = self._password_login("admin", self.admin_pw)
        self.assertEqual(r_login.status_code, 302)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]

        # Admin enrollment without explicit admin step-up confirmation MUST be blocked
        r_no_stepup = self.client.post(
            "/api/webauthn/register/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={},
        )
        self.assertEqual(r_no_stepup.status_code, 403)
        self.assertEqual(r_no_stepup.get_json()["error"], "ADMIN_STEPUP_REQUIRED")

        # Wrong step-up password returns 401
        r_bad_pw = self.client.post(
            "/api/auth/step-up-password",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"password": "WrongPassword!"},
        )
        self.assertEqual(r_bad_pw.status_code, 401)

        # Correct admin step-up confirmation enables admin credential enrollment
        admin_auth = _VirtualFido2Authenticator()
        r_reg = self._register_passkey_via_http(admin_auth, "HDMC Chief Laptop Hello", csrf, stepup_pw=self.admin_pw)
        self.assertEqual(r_reg.status_code, 201)
        self.assertEqual(r_reg.get_json()["credential"]["registered_role"], "admin")

        self.client.post("/logout", data={"csrf_token": csrf})
        csrf = self._get_session_csrf()

        # Authenticate in admin scope via WebAuthn
        lopt = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"username": "admin", "login_scope": "admin"},
        ).get_json()
        assertion = admin_auth.get_assertion_payload(lopt["publicKey"])
        r_ver = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "login_scope": "admin", "credential": assertion},
        )
        self.assertEqual(r_ver.status_code, 200)
        self.assertEqual(r_ver.get_json()["redirect_url"], "/admin/portal")

        # Admin Portal Security Settings section displays registered device & last auth timestamp
        r_portal = self.client.get("/admin/portal")
        self.assertEqual(r_portal.status_code, 200)
        self.assertIn(b"HDMC Chief Laptop Hello", r_portal.data)

    # 3. Cross-account credential rejection & ownership protections
    def test_03_cross_account_credential_rejection(self) -> None:
        # Enroll citizen & staff passkeys directly via service using real authenticator payloads
        citizen_auth = _VirtualFido2Authenticator()
        staff_auth = _VirtualFido2Authenticator()

        self._password_login("citizen_sneha", self.citizen_pw)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        self._register_passkey_via_http(citizen_auth, "Citizen Key", csrf)
        self.client.post("/logout", data={"csrf_token": csrf})

        self._password_login("staff_ramesh", self.staff_pw)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        self._register_passkey_via_http(staff_auth, "Staff Key", csrf)

        # Staff tries to delete/revoke Citizen's credential -> rejected 403
        r_revoke_other = self.client.post(
            f"/api/webauthn/credentials/{citizen_auth.credential_id_b64}/revoke",
            headers={"X-CSRF-Token": csrf},
            json={"reason": "malicious attempt"},
        )
        self.assertEqual(r_revoke_other.status_code, 403)
        self.assertEqual(r_revoke_other.get_json()["error"], "CREDENTIAL_OWNERSHIP_REQUIRED")

        self.client.post("/logout", data={"csrf_token": csrf})
        csrf = self._get_session_csrf()

        # Start login as citizen_sneha, submit assertion signed by staff_ramesh's key -> rejected 403
        lopt = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"username": "citizen_sneha", "login_scope": "standard"},
        ).get_json()
        wrong_assertion = staff_auth.get_assertion_payload(lopt["publicKey"])
        r_cross = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "credential": wrong_assertion},
        )
        self.assertEqual(r_cross.status_code, 403)
        self.assertEqual(r_cross.get_json()["error"], "CROSS_ACCOUNT_CREDENTIAL_REJECTED")

    # 4. User-to-admin privilege escalation rejection
    def test_04_user_to_admin_privilege_escalation_blocked(self) -> None:
        citizen_auth = _VirtualFido2Authenticator()
        self._password_login("citizen_sneha", self.citizen_pw)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        self._register_passkey_via_http(citizen_auth, "Citizen Laptop", csrf)
        self.client.post("/logout", data={"csrf_token": csrf})

        csrf = self._get_session_csrf()

        # A. Cannot initiate admin login challenge using ordinary user account
        r_opt_esc = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"username": "citizen_sneha", "login_scope": "admin"},
        )
        self.assertEqual(r_opt_esc.status_code, 403)
        self.assertEqual(r_opt_esc.get_json()["error"], "ADMIN_ROLE_REQUIRED")

        # B. Even initiating standard challenge then submitting login_scope="admin" on verify is blocked
        lopt = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"username": "citizen_sneha", "login_scope": "standard"},
        ).get_json()
        assertion = citizen_auth.get_assertion_payload(lopt["publicKey"])
        r_ver_esc = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "login_scope": "admin", "credential": assertion},
        )
        self.assertEqual(r_ver_esc.status_code, 403)
        self.assertEqual(r_ver_esc.get_json()["error"], "ADMIN_ROLE_REQUIRED")

        # C. Credential enrolled as citizen remains barred from admin login even if user account later becomes admin
        promoted = UserAccount(4, "citizen_sneha", "Dr. Sneha Joshi", "admin", "Vidyanagar", self.citizen_user.password_hash)
        self.wa_repo.add_user(promoted)
        self.users_by_name["citizen_sneha"]["role"] = "admin"
        r_no_creds = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"username": "citizen_sneha", "login_scope": "admin"},
        )
        self.assertEqual(r_no_creds.status_code, 404)
        self.assertEqual(r_no_creds.get_json()["error"], "NO_ACTIVE_PASSKEYS")

    # 5. Invalid signatures, wrong origin, wrong RP ID, missing UV, sign_count rollback
    def test_05_invalid_signatures_origin_rpid_uv_and_counter_checks(self) -> None:
        citizen_auth = _VirtualFido2Authenticator()
        self._password_login("citizen_sneha", self.citizen_pw)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        self._register_passkey_via_http(citizen_auth, "Strict Checks Device", csrf)
        self.client.post("/logout", data={"csrf_token": csrf})

        def _start_login():
            c = self._get_session_csrf()
            res = self.client.post(
                "/api/webauthn/login/options",
                headers={"X-CSRF-Token": c, "Origin": "http://localhost:5000"},
                json={"username": "citizen_sneha", "login_scope": "standard"},
            ).get_json()
            return c, res

        # 1. Corrupted signature
        c, lopt = _start_login()
        r1 = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": c, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "credential": citizen_auth.get_assertion_payload(lopt["publicKey"], corrupt_signature=True)},
        )
        self.assertEqual(r1.status_code, 401)
        self.assertEqual(r1.get_json()["error"], "WEBAUTHN_AUTHENTICATION_FAILED")

        # 2. Untrusted HTTP Origin header
        r2 = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": c, "Origin": "https://evil-phish.example"},
            json={"username": "citizen_sneha"},
        )
        self.assertEqual(r2.status_code, 403)
        self.assertEqual(r2.get_json()["error"], "ORIGIN_NOT_ALLOWED")

        # 3. Signed clientDataJSON origin mismatch
        c, lopt = _start_login()
        r3 = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": c, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "credential": citizen_auth.get_assertion_payload(lopt["publicKey"], origin_override="http://127.0.0.1:5000")},
        )
        self.assertEqual(r3.status_code, 401)

        # 4. Wrong RP ID hash
        c, lopt = _start_login()
        r4 = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": c, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "credential": citizen_auth.get_assertion_payload(lopt["publicKey"], rp_id_override="evil.localhost")},
        )
        self.assertEqual(r4.status_code, 401)

        # 5. Missing User Verification (UV=False)
        c, lopt = _start_login()
        r5 = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": c, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "credential": citizen_auth.get_assertion_payload(lopt["publicKey"], user_verified=False)},
        )
        self.assertEqual(r5.status_code, 401)

        # 6. Cloned authenticator / sign_count rollback detection
        c, lopt = _start_login()
        good_sig = citizen_auth.get_assertion_payload(lopt["publicKey"], bump_sign_count=5)
        self.assertEqual(
            self.client.post(
                "/api/webauthn/login/verify",
                headers={"X-CSRF-Token": c, "Origin": "http://localhost:5000"},
                json={"challenge_id": lopt["challenge_id"], "credential": good_sig},
            ).status_code,
            200,
        )
        self.client.post("/logout", data={"csrf_token": self._get_session_csrf()})
        c, lopt = _start_login()
        # Submit non-incrementing/rolled-back counter (bump=0 when stored > 0)
        cloned_sig = citizen_auth.get_assertion_payload(lopt["publicKey"], bump_sign_count=-2)
        r6 = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": c, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "credential": cloned_sig},
        )
        self.assertEqual(r6.status_code, 401)

    # 6. Expired and replayed challenges
    def test_06_expired_and_replayed_challenges_rejected(self) -> None:
        citizen_auth = _VirtualFido2Authenticator()
        self._password_login("citizen_sneha", self.citizen_pw)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        self._register_passkey_via_http(citizen_auth, "Replay Test Key", csrf)
        self.client.post("/logout", data={"csrf_token": csrf})

        # Replay same authentication assertion twice
        csrf = self._get_session_csrf()
        lopt = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"username": "citizen_sneha"},
        ).get_json()
        assertion = citizen_auth.get_assertion_payload(lopt["publicKey"])
        first = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "credential": assertion},
        )
        self.assertEqual(first.status_code, 200)

        with self.client.session_transaction() as sess:
            new_csrf = sess["_csrf_token"]
        replay = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": new_csrf, "Origin": "http://localhost:5000"},
            json={"challenge_id": lopt["challenge_id"], "credential": assertion},
        )
        self.assertEqual(replay.status_code, 400)
        self.assertEqual(replay.get_json()["error"], "INVALID_OR_EXPIRED_CHALLENGE")

        # Expired challenge rejected
        past_time = datetime.now(timezone.utc) - timedelta(minutes=10)
        expired_opts = self.wa_service.begin_authentication("citizen_sneha", now_utc=past_time)
        expired_assertion = citizen_auth.get_assertion_payload(expired_opts["publicKey"])
        r_exp = self.client.post(
            "/api/webauthn/login/verify",
            headers={"X-CSRF-Token": new_csrf, "Origin": "http://localhost:5000"},
            json={"challenge_id": expired_opts["challenge_id"], "credential": expired_assertion},
        )
        self.assertEqual(r_exp.status_code, 400)
        self.assertEqual(r_exp.get_json()["error"], "INVALID_OR_EXPIRED_CHALLENGE")

    # 7. Revocation, removal & password fallback recovery
    def test_07_credential_revocation_removal_and_password_fallback(self) -> None:
        citizen_auth = _VirtualFido2Authenticator()
        self._password_login("citizen_sneha", self.citizen_pw)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
        self._register_passkey_via_http(citizen_auth, "Compromisable Key", csrf)

        # Ordinary user cannot access admin passkey registry
        self.assertEqual(self.client.get("/api/admin/webauthn/credentials").status_code, 403)
        self.client.post("/logout", data={"csrf_token": csrf})

        # Admin logs in and revokes citizen's compromised credential
        self._password_login("admin", self.admin_pw)
        with self.client.session_transaction() as sess:
            admin_csrf = sess["_csrf_token"]

        all_list = self.client.get("/api/admin/webauthn/credentials").get_json()["credentials"]
        self.assertEqual(len(all_list), 1)
        r_rev = self.client.post(
            f"/api/admin/webauthn/credentials/{citizen_auth.credential_id_b64}/revoke",
            headers={"X-CSRF-Token": admin_csrf},
            json={"reason": "Reported stolen phone"},
        )
        self.assertEqual(r_rev.status_code, 200)
        self.assertFalse(r_rev.get_json()["credential"]["is_active"])

        # Attempting biometric login with revoked credential fails
        self.client.post("/logout", data={"csrf_token": admin_csrf})
        csrf = self._get_session_csrf()
        r_no_active = self.client.post(
            "/api/webauthn/login/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={"username": "citizen_sneha"},
        )
        self.assertEqual(r_no_active.status_code, 404)

        # Direct service verification against revoked cred fails 403 CREDENTIAL_REVOKED
        from services.webauthn_auth import PendingChallenge, WebAuthnServiceError
        ch = PendingChallenge("manual-ch", "authentication", bytes_to_base64url(b"c" * 32), 4, "citizen", "standard", "localhost", datetime.now(timezone.utc) + timedelta(minutes=2))
        self.wa_repo.save_challenge(ch)
        with self.assertRaises(WebAuthnServiceError) as ctx:
            self.wa_service.complete_authentication("manual-ch", {"id": citizen_auth.credential_id_b64})
        self.assertEqual(ctx.exception.error_code, "CREDENTIAL_REVOKED")

        # Password login fallback remains fully operational for account recovery
        r_fallback = self._password_login("citizen_sneha", self.citizen_pw)
        self.assertEqual(r_fallback.status_code, 302)
        with self.client.session_transaction() as sess:
            c_csrf = sess["_csrf_token"]
        r_rem = self.client.post(
            f"/api/webauthn/credentials/{citizen_auth.credential_id_b64}/remove",
            headers={"X-CSRF-Token": c_csrf},
        )
        self.assertEqual(r_rem.status_code, 200)
        self.assertEqual(self.wa_repo.list_credentials_for_user(4), [])

    # 8. Unauthorized enrollment & stale password rejection
    def test_08_unauthorized_enrollment_and_stale_password_rejected(self) -> None:
        csrf = self._get_session_csrf()
        # Unauthenticated registration attempts fail 401
        self.assertEqual(
            self.client.post("/api/webauthn/register/options", headers={"X-CSRF-Token": csrf}, json={}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/api/auth/step-up-password", headers={"X-CSRF-Token": csrf}, json={"password": "x"}).status_code,
            401,
        )
        self.assertEqual(self.client.get("/account/security", follow_redirects=False).status_code, 302)

        # User signed in with expired password window (> 300s) cannot enroll until re-confirming password
        self._password_login("citizen_sneha", self.citizen_pw)
        with self.client.session_transaction() as sess:
            csrf = sess["_csrf_token"]
            sess["last_password_auth_at"] = time.time() - 600

        r_stale = self.client.post(
            "/api/webauthn/register/options",
            headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5000"},
            json={},
        )
        self.assertEqual(r_stale.status_code, 403)
        self.assertEqual(r_stale.get_json()["error"], "RECENT_PASSWORD_REQUIRED")

        # Re-confirming password unlocks enrollment immediately
        r_ok = self._register_passkey_via_http(_VirtualFido2Authenticator(), "Recovered Device", csrf, stepup_pw=self.citizen_pw)
        self.assertEqual(r_ok.status_code, 201)

    # 9. Stage 1 security controls: quick-login blocked, SECRET_KEY, session regen, expiry, CSRF
    def test_09_stage1_auth_hardening_bypass_session_expiry_regen_and_csrf(self) -> None:
        # 1. Quick-login disabled by default
        r_ql = self.client.get("/quick-login/admin")
        self.assertEqual(r_ql.status_code, 403)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user", sess)

        # Even when non-admin demo quick-login enabled, admin shortcut remains blocked (403)
        flask_module.app.config["ENABLE_DEMO_QUICK_LOGIN"] = True
        self.assertEqual(self.client.get("/quick-login/admin").status_code, 403)
        r_cit_demo = self.client.get("/quick-login/citizen_sneha", follow_redirects=False)
        self.assertEqual(r_cit_demo.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess["user"]["role"], "citizen")
            self.assertNotIn("last_password_auth_at", sess)
            csrf = sess["_csrf_token"]
        self.client.post("/logout", data={"csrf_token": csrf})

        # 2. Static SECRET_KEY check & startup strictness
        self.assertNotEqual(flask_module.app.secret_key, "hubli-smart-waste-ai-super-secret-key-2026")
        with self.assertRaises(RuntimeError):
            flask_module.validate_secret_key_for_startup(None, strict=True)
        with self.assertRaises(RuntimeError):
            flask_module.validate_secret_key_for_startup("hubli-smart-waste-ai-super-secret-key-2026", strict=True)

        # 3. Session regeneration on login (wipes pre-login keys & rotates CSRF token)
        pre_csrf = self._get_session_csrf()
        with self.client.session_transaction() as sess:
            sess["pre_login_fixation_marker"] = "attacker_value"
            cap_id = sess.get("login_captcha", {}).get("id")
        if not cap_id:
            self.client.get("/login")
            with self.client.session_transaction() as sess:
                cap_id = sess.get("login_captcha", {}).get("id")
        c_text = get_server_challenge_text(cap_id) if cap_id else None
        r_login = self.client.post(
            "/login",
            data={
                "csrf_token": pre_csrf,
                "username": "admin",
                "password": self.admin_pw,
                "captcha": c_text,
                "captcha_id": cap_id,
            },
            follow_redirects=False,
        )
        self.assertEqual(r_login.status_code, 302)
        set_cookie_hdr = "\n".join(r_login.headers.getlist("Set-Cookie"))
        self.assertIn("HttpOnly", set_cookie_hdr)
        self.assertIn("SameSite=Lax", set_cookie_hdr)

        with self.client.session_transaction() as sess:
            self.assertNotIn("pre_login_fixation_marker", sess)
            self.assertNotEqual(sess["_csrf_token"], pre_csrf)
            admin_csrf = sess["_csrf_token"]

        # 4. CSRF rejection on admin & auth POSTs + GET /admin/backup blocked (405)
        self.assertEqual(self.client.get("/admin/backup").status_code, 405)
        self.assertEqual(self.client.post("/admin/backup", data={}).status_code, 403)
        self.assertEqual(self.client.post("/admin/verify/1", data={"csrf_token": "wrong"}).status_code, 403)
        self.assertEqual(self.client.post("/admin/assign/1", data={"staff_id": "2"}).status_code, 403)
        self.assertEqual(self.db_writes, [])

        # Valid CSRF POST to /admin/backup succeeds cleanly
        r_bak = self.client.post("/admin/backup", data={"csrf_token": admin_csrf}, follow_redirects=False)
        self.assertEqual(r_bak.status_code, 302)

        # 5. Session idle expiry invalidates active admin session
        with self.client.session_transaction() as sess:
            sess["last_activity_at"] = time.time() - 5000
        r_expired = self.client.get("/api/admin/webauthn/credentials")
        self.assertEqual(r_expired.status_code, 401)
        self.assertEqual(r_expired.get_json()["error"], "SESSION_EXPIRED")

    # 10. FIX 1: Atomic MySqlWebAuthnRepository.consume_challenge() concurrency & rowcount guarantees
    def test_10_mysql_consume_challenge_atomic_concurrency_and_rowcount(self) -> None:
        """
        Controlled transactional fake proving MySqlWebAuthnRepository.consume_challenge():
        - Allows exactly ONE concurrent request to consume a single-use challenge (even at sign_count=0).
        - Validates affected rowcount == 1 strictly.
        - Burns invalid ceremony/user/expired attempts and preserves binding checks.
        - Fails closed when neither transaction_fn nor execute_rowcount_fn is configured.
        """
        db_lock = threading.Lock()
        challenges_tbl = {}
        creds_tbl = {}

        class _FakeTxCursor:
            def __init__(self) -> None:
                self.rowcount = 0
                self._one = None

            def execute(self, sql, params=()):
                with db_lock:
                    if sql.startswith("UPDATE webauthn_challenges SET consumed = TRUE"):
                        cid = params[0]
                        row = challenges_tbl.get(cid)
                        if row is not None and not row["consumed"]:
                            row["consumed"] = True
                            self.rowcount = 1
                        else:
                            self.rowcount = 0
                        self._one = None
                    elif sql.startswith("SELECT * FROM webauthn_challenges WHERE challenge_id"):
                        cid = params[0]
                        row = challenges_tbl.get(cid)
                        self._one = dict(row) if row is not None else None
                        self.rowcount = 1 if row is not None else 0
                    else:
                        raise AssertionError(f"Unexpected SQL in transaction: {sql}")

            def fetchone(self):
                return self._one

        def _fake_transaction(work_fn):
            cur = _FakeTxCursor()
            return work_fn(cur)

        def _fake_q1(sql, params=()):
            with db_lock:
                if "FROM users WHERE username" in sql:
                    return self.users_by_name.get(params[0])
                if "FROM users WHERE user_id" in sql:
                    uid = int(params[0])
                    for u in self.users_by_name.values():
                        if u["user_id"] == uid:
                            return u
                    return None
                if "FROM webauthn_challenges WHERE challenge_id" in sql:
                    row = challenges_tbl.get(params[0])
                    return dict(row) if row else None
                if "FROM user_webauthn_credentials c" in sql and "WHERE c.credential_id" in sql:
                    c = creds_tbl.get(params[0])
                    return dict(c) if c else None
            return None

        def _fake_qa(sql, params=()):
            with db_lock:
                if "FROM user_webauthn_credentials c" in sql and "WHERE c.user_id" in sql:
                    return [dict(c) for c in creds_tbl.values() if c["user_id"] == int(params[0])]
            return []

        def _fake_ex(sql, params=()):
            with db_lock:
                if "INSERT INTO webauthn_challenges" in sql:
                    cid, ctype, cb64, uid, erole, lscope, rpid, exp, cons = params
                    challenges_tbl[cid] = {
                        "challenge_id": cid,
                        "ceremony_type": ctype,
                        "challenge_b64": cb64,
                        "user_id": uid,
                        "expected_role": erole,
                        "login_scope": lscope,
                        "rp_id": rpid,
                        "expires_at": exp,
                        "consumed": bool(cons),
                    }
                    return 0
                if "INSERT INTO user_webauthn_credentials" in sql:
                    uid, cred_id, pk_b64, sc, tr, aa, lbl, dtype, rrole, act = params
                    creds_tbl[cred_id] = {
                        "cred_pk_id": len(creds_tbl) + 1,
                        "user_id": uid,
                        "credential_id": cred_id,
                        "public_key_b64": pk_b64,
                        "sign_count": sc,
                        "transports": tr,
                        "aaguid": aa,
                        "device_label": lbl,
                        "credential_device_type": dtype,
                        "registered_role": rrole,
                        "is_active": bool(act),
                        "created_at": datetime.now(timezone.utc),
                        "username": "admin",
                        "owner_role": "admin",
                    }
                    return 1
                if "UPDATE user_webauthn_credentials SET sign_count" in sql:
                    sc, used_at, cred_id = params
                    if cred_id in creds_tbl:
                        creds_tbl[cred_id]["sign_count"] = sc
                        creds_tbl[cred_id]["last_used_at"] = used_at
                    return 0
            return 0

        mysql_repo = MySqlWebAuthnRepository(
            query_one_fn=_fake_q1,
            query_all_fn=_fake_qa,
            execute_fn=_fake_ex,
            transaction_fn=_fake_transaction,
        )
        mysql_svc = WebAuthnService(mysql_repo, rp_id="localhost", allowed_origins=["http://localhost:5000"])

        # A. Direct repository concurrency race: strictly 1 winner out of 2 threads
        now = datetime.now(timezone.utc)
        mysql_repo.save_challenge(
            PendingChallenge(
                challenge_id="race-ch-direct",
                ceremony_type="authentication",
                challenge_b64=bytes_to_base64url(b"a" * 32),
                user_id=1,
                expected_role="admin",
                login_scope="admin",
                rp_id="localhost",
                expires_at=now + timedelta(seconds=120),
            )
        )
        barrier_a = threading.Barrier(2)
        results_a = []

        def _consume_worker() -> None:
            barrier_a.wait(timeout=3.0)
            res = mysql_repo.consume_challenge("race-ch-direct", "authentication", 1, now)
            results_a.append(res)

        t1 = threading.Thread(target=_consume_worker)
        t2 = threading.Thread(target=_consume_worker)
        t1.start()
        t2.start()
        t1.join(timeout=3.0)
        t2.join(timeout=3.0)
        winners_a = [r for r in results_a if r is not None]
        self.assertEqual(len(winners_a), 1)
        self.assertEqual(results_a.count(None), 1)
        self.assertIsNone(mysql_repo.consume_challenge("race-ch-direct", "authentication", 1, now))

        # B. Full WebAuthnService.complete_authentication() concurrency race even at sign_count=0
        now_ts = time.time()
        auth = _VirtualFido2Authenticator()
        reg_opts = mysql_svc.begin_registration(1, last_password_auth_at=now_ts, admin_stepup_verified_at=now_ts)
        mysql_svc.complete_registration(
            1,
            reg_opts["challenge_id"],
            auth.create_credential_payload(reg_opts["publicKey"]),
            device_label="Hello Race Test",
            last_password_auth_at=now_ts,
            admin_stepup_verified_at=now_ts,
        )
        auth_opts = mysql_svc.begin_authentication("admin", login_scope="admin")
        # Fixed sign_count=0 assertion (bump_sign_count=0 mimics Windows Hello / synced passkeys)
        assertion = auth.get_assertion_payload(auth_opts["publicKey"], bump_sign_count=0)

        barrier_b = threading.Barrier(2)
        auth_successes = []
        auth_errors = []

        def _auth_worker() -> None:
            barrier_b.wait(timeout=3.0)
            try:
                ok = mysql_svc.complete_authentication(auth_opts["challenge_id"], assertion, requested_login_scope="admin")
                auth_successes.append(ok.user.username)
            except WebAuthnServiceError as exc:
                auth_errors.append(exc.error_code)

        ta = threading.Thread(target=_auth_worker)
        tb = threading.Thread(target=_auth_worker)
        ta.start()
        tb.start()
        ta.join(timeout=3.0)
        tb.join(timeout=3.0)
        self.assertEqual(auth_successes, ["admin"])
        self.assertEqual(auth_errors, ["INVALID_OR_EXPIRED_CHALLENGE"])

        # C. Wrong ceremony, wrong user, and expired challenges burn on first attempt
        for bad_id, call_args in [
            ("burn-ceremony", ("registration", 1, now)),
            ("burn-user", ("authentication", 4, now)),
            ("burn-expired", ("authentication", 1, now + timedelta(minutes=10))),
        ]:
            mysql_repo.save_challenge(
                PendingChallenge(
                    challenge_id=bad_id,
                    ceremony_type="authentication",
                    challenge_b64=bytes_to_base64url(b"b" * 32),
                    user_id=1,
                    expected_role="admin",
                    login_scope="admin",
                    rp_id="localhost",
                    expires_at=now + timedelta(seconds=60),
                )
            )
            self.assertIsNone(mysql_repo.consume_challenge(bad_id, *call_args))
            # Cannot be replayed even with valid parameters afterward
            self.assertIsNone(mysql_repo.consume_challenge(bad_id, "authentication", 1, now))

        # D. execute_rowcount_fn rejects if rowcount != 1 (0 or 2 rows affected)
        for bad_rowcount in (0, 2):
            rc_repo = MySqlWebAuthnRepository(
                query_one_fn=_fake_q1,
                query_all_fn=_fake_qa,
                execute_fn=_fake_ex,
                execute_rowcount_fn=lambda _sql, _params, rc=bad_rowcount: rc,
            )
            self.assertIsNone(rc_repo.consume_challenge("anything", "authentication", 1, now))

        # E. Missing atomic mechanism fails closed instead of falling back to SELECT-then-UPDATE
        unsafe_repo = MySqlWebAuthnRepository(query_one_fn=_fake_q1, query_all_fn=_fake_qa, execute_fn=_fake_ex)
        with self.assertRaises(WebAuthnServiceError) as ctx:
            unsafe_repo.consume_challenge("anything", "authentication", 1, now)
        self.assertEqual(ctx.exception.error_code, "ATOMIC_CONSUME_UNSUPPORTED")

        # F. app.py default WebAuthn wiring binds execute_in_transaction
        flask_module.app.config.pop("WEBAUTHN_SERVICE", None)
        wired = flask_module._get_webauthn_service()
        self.assertIsInstance(wired.repository, MySqlWebAuthnRepository)
        self.assertIs(wired.repository._transaction_fn, flask_module.execute_in_transaction)

        # G. execute_in_transaction commits on success and rolls back on exception (mock connection)
        tx_events = []

        class _FakeConn:
            in_transaction = False

            def start_transaction(self):
                tx_events.append("start")
                self.in_transaction = True

            def cursor(self, dictionary=False):
                tx_events.append(f"cursor:{dictionary}")
                cur = _FakeTxCursor()
                cur.close = lambda: tx_events.append("cur_close")
                return cur

            def commit(self):
                tx_events.append("commit")

            def rollback(self):
                tx_events.append("rollback")

            def close(self):
                tx_events.append("conn_close")

        orig_get_db = flask_module.get_db
        flask_module.get_db = lambda: _FakeConn()
        try:
            res = flask_module.execute_in_transaction(lambda _c: "ok")
            self.assertEqual(res, "ok")
            self.assertEqual(tx_events, ["start", "cursor:True", "commit", "cur_close", "conn_close"])

            tx_events.clear()
            with self.assertRaises(RuntimeError):
                flask_module.execute_in_transaction(lambda _c: (_ for _ in ()).throw(RuntimeError("boom")))
            self.assertEqual(tx_events, ["start", "cursor:True", "rollback", "cur_close", "conn_close"])
        finally:
            flask_module.get_db = orig_get_db

        # H. InMemoryWebAuthnRepository keeps consistent 1-winner concurrency guarantee
        mem_repo = InMemoryWebAuthnRepository()
        mem_repo.save_challenge(
            PendingChallenge(
                challenge_id="mem-race",
                ceremony_type="authentication",
                challenge_b64=bytes_to_base64url(b"m" * 32),
                user_id=1,
                expected_role="admin",
                login_scope="admin",
                rp_id="localhost",
                expires_at=now + timedelta(seconds=60),
            )
        )
        barrier_mem = threading.Barrier(2)
        mem_res = []
        mt1 = threading.Thread(target=lambda: (barrier_mem.wait(3.0), mem_res.append(mem_repo.consume_challenge("mem-race", "authentication", 1, now))))
        mt2 = threading.Thread(target=lambda: (barrier_mem.wait(3.0), mem_res.append(mem_repo.consume_challenge("mem-race", "authentication", 1, now))))
        mt1.start()
        mt2.start()
        mt1.join(timeout=3.0)
        mt2.join(timeout=3.0)
        self.assertEqual(len([x for x in mem_res if x is not None]), 1)
        self.assertEqual(mem_res.count(None), 1)

    # 11. FIX 2: No hardcoded DB password fallback; fails safely when credentials missing
    def test_11_database_password_requires_env_without_hardcoded_fallback(self) -> None:
        flask_module.get_db = self._orig_get_db
        src_get_db = inspect.getsource(flask_module.get_db)
        src_get_cfg = inspect.getsource(flask_module.get_db_config)
        self.assertNotIn("Sadiya", src_get_db)
        self.assertNotIn("Sadiya", src_get_cfg)

        with mock.patch("mysql.connector.connect", side_effect=AssertionError("No real MySQL connection allowed")):
            # Missing DB_PASSWORD
            with mock.patch.dict(os.environ, {"DB_USER": "root", "DB_HOST": "127.0.0.1", "DB_NAME": "hubli_smart_waste_ai"}, clear=True):
                with self.assertRaises(flask_module.DatabaseConfigurationError) as ctx:
                    flask_module.get_db()
                self.assertIn("DB_PASSWORD", str(ctx.exception))

            # Empty / placeholder DB_PASSWORD
            for bad_pw in ("", "YOUR_MYSQL_PASSWORD", "replace_me", "changeme"):
                with mock.patch.dict(os.environ, {"DB_USER": "root", "DB_PASSWORD": bad_pw}, clear=True):
                    with self.assertRaises(flask_module.DatabaseConfigurationError) as ctx:
                        flask_module.get_db()
                    self.assertIn("DB_PASSWORD", str(ctx.exception))
                    self.assertNotIn("YOUR_MYSQL_PASSWORD", str(ctx.exception))

            # Missing DB_USER
            secret_sentinel = "TestSentinelPass#9876"
            with mock.patch.dict(os.environ, {"DB_PASSWORD": secret_sentinel}, clear=True):
                with self.assertRaises(flask_module.DatabaseConfigurationError) as ctx:
                    flask_module.get_db()
                self.assertIn("DB_USER", str(ctx.exception))
                self.assertNotIn(secret_sentinel, str(ctx.exception))

            # Valid env configuration passes get_db_config without leaking credentials
            with mock.patch.dict(
                os.environ,
                {"DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": secret_sentinel, "DB_NAME": "hubli_smart_waste_ai"},
                clear=True,
            ):
                cfg = flask_module.get_db_config()
                self.assertEqual(cfg["host"], "127.0.0.1")
                self.assertEqual(cfg["user"], "root")
                self.assertEqual(cfg["password"], secret_sentinel)
                self.assertEqual(cfg["database"], "hubli_smart_waste_ai")

            # Verify real query_one -> get_db() failure hits Flask errorhandler cleanly with zero secret leakage
            flask_module.query_one = self._orig_query_one
            orig_prop = flask_module.app.config.get("PROPAGATE_EXCEPTIONS")
            flask_module.app.config["PROPAGATE_EXCEPTIONS"] = False
            try:
                with mock.patch.dict(os.environ, {"DB_USER": "root"}, clear=True):
                    with self.client.session_transaction() as sess:
                        sess["user"] = {"user_id": 4, "username": "citizen_sneha", "full_name": "Sneha", "role": "citizen", "locality": "Vidyanagar"}
                        sess["auth_issued_at"] = time.time()
                        sess["last_activity_at"] = time.time()
                        sess["_csrf_token"] = "csrf-db-cfg-test-token-123456"
                    flask_module.app.config["WEBAUTHN_SERVICE"] = WebAuthnService(
                        MySqlWebAuthnRepository(
                            flask_module.query_one,
                            flask_module.query_all,
                            flask_module.execute,
                            flask_module.execute_in_transaction,
                        )
                    )
                    r_err = self.client.post(
                        "/api/auth/step-up-password",
                        headers={"X-CSRF-Token": "csrf-db-cfg-test-token-123456"},
                        json={"password": "any-password"},
                    )
                    self.assertEqual(r_err.status_code, 500)
                    self.assertEqual(r_err.get_json()["error"], "DATABASE_CONFIGURATION_ERROR")
            finally:
                if orig_prop is None:
                    flask_module.app.config.pop("PROPAGATE_EXCEPTIONS", None)
                else:
                    flask_module.app.config["PROPAGATE_EXCEPTIONS"] = orig_prop

    # 12. FIX 3: Staff cleanup endpoints require staff/admin role and assigned_staff_id ownership
    def test_12_staff_cleanup_role_and_ownership_enforcement(self) -> None:
        other_staff_pw = "OtherStaff#2026"
        shop_pw = "ShopPass#2026"
        resident_pw = "ResPass#2026"
        self.users_by_name.update({
            "staff_manjunath": {
                "user_id": 3,
                "username": "staff_manjunath",
                "full_name": "Manjunath Bellad",
                "role": "staff",
                "locality": "Chennamma Circle",
                "password_hash": generate_password_hash(other_staff_pw),
            },
            "shop_ravi": {
                "user_id": 5,
                "username": "shop_ravi",
                "full_name": "Ravi Stores",
                "role": "shopkeeper",
                "locality": "Old Hubli",
                "password_hash": generate_password_hash(shop_pw),
            },
            "resident_kumar": {
                "user_id": 6,
                "username": "resident_kumar",
                "full_name": "Kumaraswamy",
                "role": "resident",
                "locality": "Keshwapur",
                "password_hash": generate_password_hash(resident_pw),
            },
        })
        self.cleanup_tasks = {
            10: {
                "task_id": 10,
                "report_id": 101,
                "assigned_staff_id": 2,  # Assigned strictly to staff_ramesh (user_id=2)
                "status": "Assigned",
                "task_status": "Assigned",
                "before_image": None,
                "after_image": None,
                "tracking_code": "HBL-2026-101",
                "location": "KLE Tech Main Gate",
                "area": "Vidyanagar",
                "description": "Overflowing bin",
                "waste_category": "Dry",
                "priority": "High",
            },
            11: {
                "task_id": 11,
                "report_id": 102,
                "assigned_staff_id": 3,  # Assigned to staff_manjunath (user_id=3)
                "status": "Assigned",
                "task_status": "Assigned",
                "before_image": None,
                "after_image": None,
                "tracking_code": "HBL-2026-102",
                "location": "Chennamma Circle",
                "area": "Chennamma Circle",
                "description": "Roadside litter",
                "waste_category": "Wet",
                "priority": "Medium",
            },
        }

        # 1. Unauthenticated requests denied cleanly
        unauth_csrf = self._get_session_csrf()
        self.assertEqual(self.client.get("/staff/tasks", follow_redirects=False).status_code, 302)
        self.assertEqual(
            self.client.post("/staff/update/10", data={"csrf_token": unauth_csrf, "status": "In Progress"}, follow_redirects=False).status_code,
            302,
        )
        self.assertEqual(
            self.client.post("/staff/complete/10", data={"csrf_token": unauth_csrf, "notes": "anon"}, follow_redirects=False).status_code,
            302,
        )
        self.assertEqual(self.db_writes, [])

        # 2. Citizen, shopkeeper, and resident roles are ALL denied access to /staff/*
        for uname, upw in [
            ("citizen_sneha", self.citizen_pw),
            ("shop_ravi", shop_pw),
            ("resident_kumar", resident_pw),
        ]:
            self.assertEqual(self._password_login(uname, upw).status_code, 302)
            with self.client.session_transaction() as sess:
                u_csrf = sess["_csrf_token"]
            r_list = self.client.get("/staff/tasks", follow_redirects=False)
            self.assertEqual(r_list.status_code, 302)
            self.assertEqual(r_list.headers["Location"], "/")
            r_upd = self.client.post(
                "/staff/update/10",
                data={"csrf_token": u_csrf, "status": "In Progress"},
                follow_redirects=False,
            )
            self.assertEqual(r_upd.status_code, 302)
            self.assertEqual(r_upd.headers["Location"], "/")
            r_cmp = self.client.post(
                "/staff/complete/10",
                data={"csrf_token": u_csrf, "notes": "forged"},
                follow_redirects=False,
            )
            self.assertEqual(r_cmp.status_code, 302)
            self.assertEqual(r_cmp.headers["Location"], "/")
            self.assertEqual(self.db_writes, [])
            self.client.post("/logout", data={"csrf_token": u_csrf})

        # 3. Other staff (staff_manjunath, user_id=3) sees only task 11 and gets 403 on task 10
        self._password_login("staff_manjunath", other_staff_pw)
        with self.client.session_transaction() as sess:
            other_csrf = sess["_csrf_token"]
        r_my = self.client.get("/staff/tasks")
        self.assertEqual(r_my.status_code, 200)
        self.assertIn(b"#TASK-11", r_my.data)
        self.assertNotIn(b"#TASK-10", r_my.data)

        r_other_upd = self.client.post(
            "/staff/update/10",
            data={"csrf_token": other_csrf, "status": "In Progress"},
            follow_redirects=False,
        )
        self.assertEqual(r_other_upd.status_code, 403)
        self.assertEqual(self.db_writes, [])

        # Ownership rejection must happen BEFORE any uploaded file touches UPLOAD_FOLDER
        before_uploads = set(os.listdir(flask_module.UPLOAD_FOLDER))
        r_other_cmp = self.client.post(
            "/staff/complete/10",
            data={
                "csrf_token": other_csrf,
                "notes": "Cross-staff overwrite attempt",
                "after_image": (io.BytesIO(b"fake-image-bytes"), "stolen_upload.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(r_other_cmp.status_code, 403)
        self.assertEqual(self.db_writes, [])
        self.assertEqual(set(os.listdir(flask_module.UPLOAD_FOLDER)), before_uploads)
        self.client.post("/logout", data={"csrf_token": other_csrf})

        # 4. Assigned staff (staff_ramesh, user_id=2): missing task -> 404; invalid status -> 400; valid task 10 -> 302
        self._password_login("staff_ramesh", self.staff_pw)
        with self.client.session_transaction() as sess:
            staff_csrf = sess["_csrf_token"]

        self.assertEqual(
            self.client.post("/staff/update/9999", data={"csrf_token": staff_csrf, "status": "In Progress"}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/staff/update/10", data={"csrf_token": staff_csrf, "status": "Verified"}).status_code,
            400,
        )
        self.assertEqual(self.db_writes, [])

        r_own_upd = self.client.post(
            "/staff/update/10",
            data={"csrf_token": staff_csrf, "status": "In Progress"},
            follow_redirects=False,
        )
        self.assertEqual(r_own_upd.status_code, 302)
        self.assertTrue(any("AND assigned_staff_id = %s" in sql and params[-1] == 2 for sql, params in self.db_writes))

        self.db_writes.clear()
        r_own_cmp = self.client.post(
            "/staff/complete/10",
            data={"csrf_token": staff_csrf, "notes": "Cleared Vidyanagar hotspot"},
            follow_redirects=False,
        )
        self.assertEqual(r_own_cmp.status_code, 302)
        self.assertTrue(any("AND assigned_staff_id = %s" in sql and params[-1] == 2 for sql, params in self.db_writes))
        self.client.post("/logout", data={"csrf_token": staff_csrf})

        # 5. Admin retains full authorized access across all tasks
        self.db_writes.clear()
        self._password_login("admin", self.admin_pw)
        with self.client.session_transaction() as sess:
            admin_csrf = sess["_csrf_token"]
        r_admin_list = self.client.get("/staff/tasks")
        self.assertEqual(r_admin_list.status_code, 200)
        self.assertIn(b"#TASK-10", r_admin_list.data)
        self.assertIn(b"#TASK-11", r_admin_list.data)
        self.assertEqual(
            self.client.post(
                "/staff/update/10",
                data={"csrf_token": admin_csrf, "status": "In Progress"},
                follow_redirects=False,
            ).status_code,
            302,
        )
        self.assertEqual(
            self.client.post(
                "/staff/complete/10",
                data={"csrf_token": admin_csrf, "notes": "Admin override verified"},
                follow_redirects=False,
            ).status_code,
            302,
        )

    # 13. Project Documentation section rename & progress report routes (Zero DB)
    def test_13_project_docs_rename_and_navigation_labels(self) -> None:
        orig_qa = flask_module.query_all

        def _dash_query_all(sql, params=()):
            if "GROUP BY waste_category" in sql:
                return []
            if "COUNT(*) AS n" in sql:
                return [{"n": 0}]
            return orig_qa(sql, params)

        flask_module.query_all = _dash_query_all
        try:
            r_unauth_root = self.client.get("/", follow_redirects=False)
            self.assertEqual(r_unauth_root.status_code, 200)
            self.assertIn(b'id="dashboardLoginSection"', r_unauth_root.data)

            for route in ("/project-docs", "/academic-docs", "/about", "/ai"):
                resp = self.client.get(route)
                self.assertEqual(resp.status_code, 200, f"Route {route} failed")
                html = resp.data.decode("utf-8")
                self.assertIn("Hubballi Smart Waste AI \u2013 Project Documentation", html)
                self.assertNotIn("Academic MCA Docs", html)
                self.assertNotIn("Academic MCA Documents", html)
                self.assertNotIn("Academic & HDMC Evaluation", html)

            resp_login = self._password_login("citizen_sneha", self.citizen_pw)
            self.assertEqual(resp_login.status_code, 302)
            resp_root = self.client.get("/")
            self.assertEqual(resp_root.status_code, 200, "Authenticated route / failed")
            root_html = resp_root.data.decode("utf-8")
            self.assertIn("Hubballi Smart Waste AI \u2013 Project Documentation", root_html)
            self.assertNotIn("Academic MCA Docs", root_html)
            self.assertNotIn("Academic MCA Documents", root_html)
            self.assertNotIn("Academic & HDMC Evaluation", root_html)

            docs_html = self.client.get("/project-docs").data.decode("utf-8")
            self.assertIn("Hubballi Smart Waste AI \u2013 Project Implementation &amp; Progress Report", docs_html)
            self.assertIn("11. CCTV Phase 6A Design Status and Limitations", docs_html)
            self.assertIn("15. Overall Project Completion Assessment", docs_html)
            self.assertIn("EXCLUDE_FROM_HUBBALLI", docs_html)
            self.assertIn("UNRESOLVED", docs_html)
            self.assertIn("DESIGN ONLY", docs_html)
            self.assertIn("SIMULATED", docs_html)
            self.assertIn("PENDING", docs_html)
        finally:
            flask_module.query_all = orig_qa

    # 14. Gate 1 DB Isolation: ENV_FILE loading order, forbidden schemas & dev/staging guards
    def test_14_environment_isolation_and_db_config_safeguards(self) -> None:
        import pathlib
        import tempfile
        from database import db_config, backup_restore

        # Shared identity & zero circular import
        self.assertIs(flask_module.DatabaseConfigurationError, db_config.DatabaseConfigurationError)
        self.assertIs(flask_module.get_db_config, db_config.get_db_config)
        self.assertIs(backup_restore.DatabaseConfigurationError, db_config.DatabaseConfigurationError)

        # Verify app.py loads project environment before importing database.backup_restore
        app_src = pathlib.Path(flask_module.__file__).read_text(encoding="utf-8")
        idx_load_env = app_src.find("load_project_environment()")
        idx_import_backup = app_src.find("from database.backup_restore import")
        self.assertGreater(idx_load_env, 0)
        self.assertGreater(idx_import_backup, idx_load_env)

        # a. Root-anchored ENV_FILE selection (ephemeral temp files; real .env untouched)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = pathlib.Path(tmpdir)
            (tmp_root / ".env").write_text("APP_ENV=development\nDB_NAME=hubli_smart_waste_ai\n", encoding="utf-8")
            (tmp_root / ".env.staging").write_text("APP_ENV=staging\nDB_NAME=hubli_smart_waste_ai_staging\n", encoding="utf-8")

            with mock.patch.dict(os.environ, {}, clear=True):
                loaded_dev = db_config.load_project_environment(project_root=tmp_root)
                self.assertEqual(loaded_dev, tmp_root / ".env")
                self.assertEqual(os.environ.get("DB_NAME"), "hubli_smart_waste_ai")

            with mock.patch.dict(os.environ, {"ENV_FILE": ".env.staging"}, clear=True):
                loaded_stg = db_config.load_project_environment(project_root=tmp_root)
                self.assertEqual(loaded_stg, tmp_root / ".env.staging")
                self.assertEqual(os.environ.get("APP_ENV"), "staging")
                self.assertEqual(os.environ.get("DB_NAME"), "hubli_smart_waste_ai_staging")

            # b. Explicit missing ENV_FILE must fail closed
            with mock.patch.dict(os.environ, {"ENV_FILE": ".env.nonexistent"}, clear=True):
                with self.assertRaises(db_config.DatabaseConfigurationError):
                    db_config.load_project_environment(project_root=tmp_root)

        sentinel_pw = "IsoTestPass#2026"
        with mock.patch("mysql.connector.connect", side_effect=AssertionError("No real MySQL connection allowed")):
            # c. Forbidden schemas blocked (practice_db & MySQL system schemas) + invalid identifier chars
            for bad_db in ("practice_db", "PRACTICE_DB", "mysql", "information_schema", "performance_schema", "sys", "bad;db"):
                with mock.patch.dict(
                    os.environ,
                    {"DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": bad_db},
                    clear=True,
                ):
                    with self.assertRaises(db_config.DatabaseConfigurationError) as ctx:
                        db_config.get_db_config()
                    self.assertNotIn(sentinel_pw, str(ctx.exception))

            # d. Staging cross-targeting blocked; invalid APP_ENV blocked; staging schema passes under APP_ENV=staging
            with mock.patch.dict(
                os.environ,
                {"APP_ENV": "staging", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": "hubli_smart_waste_ai"},
                clear=True,
            ):
                with self.assertRaises(db_config.DatabaseConfigurationError):
                    db_config.get_db_config()

            with mock.patch.dict(
                os.environ,
                {"APP_ENV": "staging", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw},
                clear=True,
            ):
                with self.assertRaises(db_config.DatabaseConfigurationError):
                    db_config.get_db_config()

            with mock.patch.dict(
                os.environ,
                {"APP_ENV": "development", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": "hubli_smart_waste_ai_staging"},
                clear=True,
            ):
                with self.assertRaises(db_config.DatabaseConfigurationError):
                    db_config.get_db_config()

            for dev_bad_stg in ("staging_hubli", "hubli_staging_db", "STAGING_TEST"):
                with mock.patch.dict(
                    os.environ,
                    {"APP_ENV": "development", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": dev_bad_stg},
                    clear=True,
                ):
                    with self.assertRaises(db_config.DatabaseConfigurationError):
                        db_config.get_db_config()

            # Production rejects all staging schema naming patterns (*_staging, staging_*, *_staging_*)
            for prod_bad_stg in (
                "hubli_smart_waste_ai_staging",
                "HUBLI_SMART_WASTE_AI_STAGING",
                "staging_hubli",
                "hubli_staging_db",
            ):
                with mock.patch.dict(
                    os.environ,
                    {"APP_ENV": "production", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": prod_bad_stg},
                    clear=True,
                ):
                    with self.assertRaises(db_config.DatabaseConfigurationError) as ctx:
                        db_config.get_db_config()
                    self.assertNotIn(sentinel_pw, str(ctx.exception))

            # Production rejects missing DB_NAME and forbidden practice_db
            with mock.patch.dict(
                os.environ,
                {"APP_ENV": "production", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw},
                clear=True,
            ):
                with self.assertRaises(db_config.DatabaseConfigurationError):
                    db_config.get_db_config()

            with mock.patch.dict(
                os.environ,
                {"APP_ENV": "production", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": "practice_db"},
                clear=True,
            ):
                with self.assertRaises(db_config.DatabaseConfigurationError):
                    db_config.get_db_config()

            # Production preserves valid non-staging production database names
            for valid_prod_db in ("hubli_smart_waste_ai", "hubli_smart_waste_ai_prod"):
                with mock.patch.dict(
                    os.environ,
                    {"APP_ENV": "production", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": valid_prod_db},
                    clear=True,
                ):
                    prod_cfg = flask_module.get_db_config()
                    self.assertEqual(prod_cfg["app_env"], "production")
                    self.assertEqual(prod_cfg["database"], valid_prod_db)

            with mock.patch.dict(
                os.environ,
                {"APP_ENV": "stagng", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": "hubli_smart_waste_ai"},
                clear=True,
            ):
                with self.assertRaises(db_config.DatabaseConfigurationError):
                    db_config.get_db_config()

            with mock.patch.dict(
                os.environ,
                {"APP_ENV": "staging", "DB_HOST": "127.0.0.1", "DB_USER": "root", "DB_PASSWORD": sentinel_pw, "DB_NAME": "hubli_smart_waste_ai_staging"},
                clear=True,
            ):
                stg_cfg = flask_module.get_db_config()
                self.assertEqual(stg_cfg["app_env"], "staging")
                self.assertEqual(stg_cfg["database"], "hubli_smart_waste_ai_staging")


if __name__ == "__main__":
    unittest.main()
