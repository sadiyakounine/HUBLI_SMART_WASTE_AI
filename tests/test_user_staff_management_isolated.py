# ==============================================================================
# Isolated User & Staff Management Tests (Phase 4)
# Verifies schema-safe user/staff governance, Super Admin & Field Ops RBAC,
# MySQL ENUM schema blockers (409, zero workarounds), legacy admin & dept-admin
# isolation, self-role-edit blocking, CSRF & session enforcement, zero PII
# leakage, duplicate/invalid input rejection, staff task assignment & IDOR,
# and unchanged login/register flows.
# Zero live MySQL, Redis, or server execution.
# ==============================================================================

from __future__ import annotations

import os
import sys
import time
import unittest

from werkzeug.security import check_password_hash, generate_password_hash

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.auth_captcha import get_server_challenge_text  # noqa: E402
from services.login_rate_limiter import login_rate_limiter  # noqa: E402
from services.rbac_permissions import (  # noqa: E402
    ROLE_CITIZEN,
    ROLE_COMPLAINT_ADMIN,
    ROLE_FIELD_OPS_ADMIN,
    ROLE_FLEET_ADMIN,
    ROLE_LEGACY_ADMIN,
    ROLE_RESIDENT,
    ROLE_SHOPKEEPER,
    ROLE_STAFF,
    ROLE_SUPER_ADMIN,
    ROLE_WASTE_ADMIN,
)
from services.webauthn_auth import InMemoryWebAuthnRepository, WebAuthnService  # noqa: E402

_MISSING = object()


class TestUserStaffManagementIsolated(unittest.TestCase):
    """Isolated verification of Phase 4 User & Staff Management."""

    ALL_ROLES = (
        ROLE_SUPER_ADMIN,
        ROLE_LEGACY_ADMIN,
        ROLE_WASTE_ADMIN,
        ROLE_FIELD_OPS_ADMIN,
        ROLE_FLEET_ADMIN,
        ROLE_COMPLAINT_ADMIN,
        ROLE_STAFF,
        ROLE_CITIZEN,
        ROLE_SHOPKEEPER,
        ROLE_RESIDENT,
    )

    @classmethod
    def setUpClass(cls) -> None:
        cls._orig_config = {
            k: flask_module.app.config.get(k, _MISSING)
            for k in ("TESTING", "WTF_CSRF_ENABLED", "PROPAGATE_EXCEPTIONS")
        }
        flask_module.app.config["TESTING"] = True
        flask_module.app.config["WTF_CSRF_ENABLED"] = False
        flask_module.app.config["PROPAGATE_EXCEPTIONS"] = True

    @classmethod
    def tearDownClass(cls) -> None:
        for k, v in cls._orig_config.items():
            if v is _MISSING:
                flask_module.app.config.pop(k, None)
            else:
                flask_module.app.config[k] = v

    def setUp(self) -> None:
        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        self._orig_log_audit = flask_module.log_audit
        self._orig_wa = flask_module.app.config.get("WEBAUTHN_SERVICE", _MISSING)

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated user-management tests.")

        pw_hash = generate_password_hash("Password@123")
        self.mock_users = [
            {
                "user_id": 1,
                "username": "admin",
                "password_hash": pw_hash,
                "full_name": "Legacy HDMC Admin",
                "email": "legacy.admin@hdmc.in",
                "phone": "0836-2213800",
                "role": "admin",
                "locality": "HDMC Central Office",
                "created_at": "2026-11-25 10:00:00",
            },
            {
                "user_id": 2,
                "username": "staff_ramesh",
                "password_hash": pw_hash,
                "full_name": "Ramesh Patil",
                "email": "ramesh.private@hdmc.in",
                "phone": "9845777888",
                "role": "staff",
                "locality": "Vidyanagar Ward 12",
                "created_at": "2026-11-25 10:05:00",
            },
            {
                "user_id": 4,
                "username": "citizen_sneha",
                "password_hash": pw_hash,
                "full_name": "Sneha Joshi",
                "email": "sneha.private@example.com",
                "phone": "9448011223",
                "role": "citizen",
                "locality": "Vidyanagar",
                "created_at": "2026-11-25 10:10:00",
            },
            {
                "user_id": 9,
                "username": "chief_commissioner",
                "password_hash": pw_hash,
                "full_name": "HDMC Super Admin",
                "email": "commissioner@hdmc.in",
                "phone": "9900011122",
                "role": "super_admin",
                "locality": "Hubballi",
                "created_at": "2026-12-08 09:00:00",
            },
        ]
        self.mock_tasks = {
            10: {
                "task_id": 10,
                "report_id": 101,
                "assigned_staff_id": 2,
                "status": "Assigned",
                "task_status": "Assigned",
                "before_image": None,
                "after_image": None,
                "tracking_code": "HBL-2026-101",
                "location": "Shirur Park Circle",
                "area": "Shirur Park",
                "description": "Organic waste pile",
                "waste_category": "Wet",
                "priority": "High",
            },
            11: {
                "task_id": 11,
                "report_id": 102,
                "assigned_staff_id": 3,
                "status": "Assigned",
                "task_status": "Assigned",
                "before_image": None,
                "after_image": None,
                "tracking_code": "HBL-2026-102",
                "location": "Keshwapur Main",
                "area": "Keshwapur",
                "description": "Plastic litter",
                "waste_category": "Dry",
                "priority": "Medium",
            },
        }
        self.db_writes = []
        self.audit_events = []
        self._next_user_id = 20

        def _mock_query_one(sql, params=()):
            if "FROM users WHERE username = %s" in sql:
                uname = str(params[0])
                return next((dict(u) for u in self.mock_users if u["username"] == uname), None)
            if "FROM users WHERE email = %s" in sql:
                mail = str(params[0]).lower()
                return next((dict(u) for u in self.mock_users if (u.get("email") or "").lower() == mail), None)
            if "FROM users WHERE user_id = %s" in sql:
                uid = int(params[0])
                return next((dict(u) for u in self.mock_users if u["user_id"] == uid), None)
            if "FROM cleanup_tasks WHERE task_id" in sql:
                return self.mock_tasks.get(int(params[0]))
            return None

        def _mock_query_all(sql, params=()):
            if "FROM users WHERE role = 'staff'" in sql:
                return [
                    {
                        "user_id": u["user_id"],
                        "username": u["username"],
                        "full_name": u["full_name"],
                        "role": u["role"],
                        "locality": u["locality"],
                        "created_at": u["created_at"],
                    }
                    for u in self.mock_users
                    if u["role"] == "staff"
                ]
            if "FROM users ORDER BY user_id ASC" in sql:
                return [
                    {
                        "user_id": u["user_id"],
                        "username": u["username"],
                        "full_name": u["full_name"],
                        "role": u["role"],
                        "locality": u["locality"],
                        "created_at": u["created_at"],
                    }
                    for u in self.mock_users
                ]
            if "GROUP BY assigned_staff_id" in sql:
                return [{"assigned_staff_id": 2, "active_tasks": 1}]
            if "FROM cleanup_tasks" in sql:
                if "WHERE t.assigned_staff_id = %s" in sql:
                    sid = int(params[0])
                    return [t for t in self.mock_tasks.values() if t["assigned_staff_id"] == sid]
                return list(self.mock_tasks.values())
            if "FROM garbage_reports" in sql:
                return []
            if "FROM audit_logs" in sql:
                return []
            return []

        def _mock_execute(sql, params=()):
            self.db_writes.append((sql, params))
            if sql.strip().startswith("INSERT INTO users"):
                uid = self._next_user_id
                self._next_user_id += 1
                is_register_citizen = len(params) == 6
                self.mock_users.append({
                    "user_id": uid,
                    "username": params[0],
                    "password_hash": params[1],
                    "full_name": params[2],
                    "email": params[3],
                    "phone": params[4],
                    "role": "citizen" if is_register_citizen else params[5],
                    "locality": params[5] if is_register_citizen else params[6],
                    "created_at": "2026-12-08 13:25:00",
                })
                return uid
            if sql.strip().startswith("UPDATE users SET role = %s WHERE user_id = %s"):
                new_role, uid = params[0], int(params[1])
                for u in self.mock_users:
                    if u["user_id"] == uid:
                        u["role"] = new_role
                        return uid
            return len(self.db_writes) + 100

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute
        flask_module.log_audit = lambda *a, **kw: self.audit_events.append((a, kw))
        flask_module.app.config["WEBAUTHN_SERVICE"] = WebAuthnService(
            repository=InMemoryWebAuthnRepository(),
            rp_id="localhost",
            rp_name="Hubli Test",
            allowed_origins=["http://localhost:5000"],
        )

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute
        flask_module.log_audit = self._orig_log_audit
        if self._orig_wa is _MISSING:
            flask_module.app.config.pop("WEBAUTHN_SERVICE", None)
        else:
            flask_module.app.config["WEBAUTHN_SERVICE"] = self._orig_wa

    def _client_for(self, role: str, user_id: int = 99, username: str | None = None):
        client = flask_module.app.test_client()
        now_ts = time.time()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user"] = {
                "user_id": user_id,
                "username": username or f"{role}_actor",
                "full_name": f"Test {role}",
                "role": role,
                "locality": "Vidya Nagar",
            }
            sess["auth_method"] = "password"
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
            sess["_csrf_token"] = "csrf_phase4_token_value_1234567890"
        return client

    def test_01_unauthenticated_access_rejected(self) -> None:
        client = flask_module.app.test_client()
        for url in ("/admin/users", "/admin/staff"):
            resp = client.get(url, follow_redirects=False)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/login", resp.headers.get("Location", ""))

        for url in ("/admin/users/create", "/admin/users/4/role", "/admin/staff/create"):
            resp = client.post(url, data={"role": "staff"}, follow_redirects=False)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/login", resp.headers.get("Location", ""))

        for method, url in (
            ("GET", "/api/admin/users"),
            ("POST", "/api/admin/users"),
            ("POST", "/api/admin/users/4/role"),
            ("GET", "/api/admin/staff"),
            ("POST", "/api/admin/staff"),
        ):
            resp = client.open(url, method=method, json={"role": "staff"})
            self.assertEqual(resp.status_code, 401, f"{method} {url} must reject unauthenticated requests with 401")

    def test_02_role_isolation_across_user_and_staff_endpoints(self) -> None:
        users_allowed = {ROLE_SUPER_ADMIN}
        staff_allowed = {ROLE_SUPER_ADMIN, ROLE_FIELD_OPS_ADMIN}

        for role in self.ALL_ROLES:
            client = self._client_for(role, user_id=50)

            r_users_html = client.get("/admin/users", follow_redirects=False)
            r_users_api = client.get("/api/admin/users")
            if role in users_allowed:
                self.assertEqual(r_users_html.status_code, 200)
                self.assertEqual(r_users_api.status_code, 200)
            else:
                self.assertEqual(r_users_html.status_code, 302, f"{role} denied /admin/users")
                self.assertEqual(r_users_api.status_code, 403, f"{role} denied GET /api/admin/users")
                self.assertEqual(
                    client.post("/api/admin/users", json={"role": "staff"}).status_code,
                    403,
                )
                self.assertEqual(
                    client.post("/api/admin/users/4/role", json={"role": "staff"}).status_code,
                    403,
                )

            r_staff_html = client.get("/admin/staff", follow_redirects=False)
            r_staff_api = client.get("/api/admin/staff")
            if role in staff_allowed:
                self.assertEqual(r_staff_html.status_code, 200)
                self.assertEqual(r_staff_api.status_code, 200)
            else:
                self.assertEqual(r_staff_html.status_code, 302, f"{role} denied /admin/staff")
                self.assertEqual(r_staff_api.status_code, 403, f"{role} denied GET /api/admin/staff")
                self.assertEqual(
                    client.post("/api/admin/staff", json={"username": "x123"}).status_code,
                    403,
                )

    def test_03_super_admin_user_view_zero_pii_and_legacy_admin_separation(self) -> None:
        sa = self._client_for(ROLE_SUPER_ADMIN, user_id=9, username="chief_commissioner")
        html = sa.get("/admin/users").get_data(as_text=True)
        for sensitive in ("scrypt:", "sneha.private@example.com", "9448011223", "9845777888", "password_hash"):
            self.assertNotIn(sensitive, html)
        self.assertIn("users.role ENUM", html)

        api_data = sa.get("/api/admin/users").get_json()
        self.assertTrue(api_data["success"])
        self.assertIn("blocked_db_roles", api_data["schema_limitations"])
        for u in api_data["users"]:
            self.assertNotIn("password_hash", u)
            self.assertNotIn("email", u)
            self.assertNotIn("phone", u)

        # Legacy admin keeps /admin/portal but cannot view/manage users or become super_admin
        legacy = self._client_for(ROLE_LEGACY_ADMIN, user_id=1, username="admin")
        self.assertEqual(legacy.get("/admin/portal").status_code, 200)
        self.assertEqual(legacy.get("/admin/users", follow_redirects=False).status_code, 302)
        self.assertEqual(legacy.get("/admin/staff", follow_redirects=False).status_code, 302)
        self.assertEqual(
            sa.post("/api/admin/users/1/role", json={"role": "super_admin"}).status_code,
            403,
        )

    def test_04_staff_creation_supported_and_password_hashed(self) -> None:
        foa = self._client_for(ROLE_FIELD_OPS_ADMIN, user_id=12, username="field_chief")
        res = foa.post(
            "/api/admin/staff",
            json={
                "username": "staff_unkal_09",
                "full_name": "Kiran Kulkarni",
                "password": "StrongPassword#99",
                "locality": "Unkal Ward 40",
                "email": "kiran.staff@hdmc.in",
                "phone": "9845099887",
            },
        )
        self.assertEqual(res.status_code, 201)
        payload = res.get_json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["staff"]["role"], "staff")

        created_row = next(u for u in self.mock_users if u["username"] == "staff_unkal_09")
        self.assertTrue(check_password_hash(created_row["password_hash"], "StrongPassword#99"))
        self.assertEqual(created_row["role"], "staff")
        self.assertTrue(any(a[0][0] == "STAFF_ACCOUNT_CREATED" for a in self.audit_events))

        # HTML creation flow with confirm_password also succeeds
        sa = self._client_for(ROLE_SUPER_ADMIN, user_id=9, username="chief_commissioner")
        html_res = sa.post(
            "/admin/users/create",
            data={
                "role": "staff",
                "username": "staff_bengeri_04",
                "full_name": "Prakash Shetty",
                "locality": "Bengeri Ward 55",
                "password": "StrongPassword#88",
                "confirm_password": "StrongPassword#88",
            },
            follow_redirects=False,
        )
        self.assertEqual(html_res.status_code, 302)
        self.assertTrue(html_res.headers.get("Location", "").endswith("/admin/users"))

    def test_05_schema_blocked_roles_rejected_without_workarounds(self) -> None:
        sa = self._client_for(ROLE_SUPER_ADMIN, user_id=9, username="chief_commissioner")
        initial_writes = len(self.db_writes)

        for blocked_role in ("waste_admin", "field_ops_admin", "fleet_admin", "complaint_admin"):
            res = sa.post(
                "/api/admin/users",
                json={
                    "role": blocked_role,
                    "username": f"new_{blocked_role}",
                    "full_name": "Dept Officer",
                    "password": "StrongPassword#77",
                    "locality": "Vidya Nagar",
                },
            )
            self.assertEqual(res.status_code, 409, f"{blocked_role} creation should fail with 409 schema blocker")
            self.assertEqual(res.get_json()["error"], "SCHEMA_ENUM_UNSUPPORTED")

            role_res = sa.post("/api/admin/users/4/role", json={"role": blocked_role})
            self.assertEqual(role_res.status_code, 409, f"Assigning {blocked_role} should fail with 409 schema blocker")
            self.assertEqual(role_res.get_json()["error"], "SCHEMA_ENUM_UNSUPPORTED")

        self.assertEqual(len(self.db_writes), initial_writes, "Blocked roles must not write fake rows to users table")

    def test_06_self_role_modification_and_escalation_rejected(self) -> None:
        sa = self._client_for(ROLE_SUPER_ADMIN, user_id=9, username="chief_commissioner")
        initial_writes = len(self.db_writes)

        # Self role change via JSON & HTML rejected with 403
        self.assertEqual(sa.post("/api/admin/users/9/role", json={"role": "staff"}).status_code, 403)
        self.assertEqual(sa.patch("/api/admin/users/9/role", json={"role": "waste_admin"}).status_code, 403)
        self.assertEqual(sa.post("/admin/users/9/role", data={"role": "staff"}).status_code, 403)

        # Non-super_admin role creation escalation on staff endpoint rejected
        foa = self._client_for(ROLE_FIELD_OPS_ADMIN, user_id=12, username="field_chief")
        for forbidden_role in ("admin", "super_admin", "waste_admin", "field_ops_admin", "citizen"):
            r = foa.post(
                "/api/admin/staff",
                json={
                    "role": forbidden_role,
                    "username": "escalate_user",
                    "full_name": "Escalation Attempt",
                    "password": "StrongPassword#11",
                    "locality": "Vidya Nagar",
                },
            )
            self.assertEqual(r.status_code, 403, f"field_ops_admin must not create {forbidden_role}")

        # Super admin also cannot create admin/super_admin/citizen via /api/admin/users
        for forbidden_role in ("super_admin", "admin", "citizen", "shopkeeper", "resident"):
            r = sa.post(
                "/api/admin/users",
                json={
                    "role": forbidden_role,
                    "username": "bad_role_create",
                    "full_name": "Invalid Role Target",
                    "password": "StrongPassword#11",
                    "locality": "Vidya Nagar",
                },
            )
            self.assertEqual(r.status_code, 403)

        self.assertEqual(len(self.db_writes), initial_writes)

    def test_07_invalid_and_duplicate_inputs_rejected(self) -> None:
        foa = self._client_for(ROLE_FIELD_OPS_ADMIN, user_id=12, username="field_chief")
        initial_writes = len(self.db_writes)

        invalid_cases = [
            {"username": "a", "full_name": "Valid Name", "password": "StrongPassword#1", "locality": "Vidya Nagar"},
            {"username": "bad user!", "full_name": "Valid Name", "password": "StrongPassword#1", "locality": "Vidya Nagar"},
            {"username": "valid_staff1", "full_name": "X", "password": "StrongPassword#1", "locality": "Vidya Nagar"},
            {"username": "valid_staff2", "full_name": "Valid Name", "password": "short", "locality": "Vidya Nagar"},
            {"username": "valid_staff3", "full_name": "Valid Name", "password": "StrongPassword#1", "confirm_password": "OtherPassword#2", "locality": "Vidya Nagar"},
            {"username": "valid_staff4", "full_name": "Valid Name", "password": "StrongPassword#1", "locality": "Dharwad Sattur"},
            {"username": "valid_staff5", "full_name": "Valid Name", "password": "StrongPassword#1", "locality": "Vidya Nagar", "email": "not-an-email"},
        ]
        for body in invalid_cases:
            r = foa.post("/api/admin/staff", json=body)
            self.assertEqual(r.status_code, 400, f"Expected 400 for invalid body: {body}")

        # Duplicate username & duplicate email return 409
        dup_u = foa.post(
            "/api/admin/staff",
            json={"username": "staff_ramesh", "full_name": "Dup User", "password": "StrongPassword#1", "locality": "Vidya Nagar"},
        )
        self.assertEqual(dup_u.status_code, 409)
        self.assertEqual(dup_u.get_json()["error"], "DUPLICATE_USERNAME")

        dup_e = foa.post(
            "/api/admin/staff",
            json={
                "username": "staff_unique_99",
                "full_name": "Dup Email",
                "password": "StrongPassword#1",
                "locality": "Vidya Nagar",
                "email": "RAMESH.PRIVATE@HDMC.IN",
            },
        )
        self.assertEqual(dup_e.status_code, 409)
        self.assertEqual(dup_e.get_json()["error"], "DUPLICATE_EMAIL")
        self.assertEqual(len(self.db_writes), initial_writes)

    def test_08_csrf_enforcement_and_degraded_db_resilience(self) -> None:
        sa = self._client_for(ROLE_SUPER_ADMIN, user_id=9, username="chief_commissioner")
        prev_csrf = flask_module.app.config.get("WTF_CSRF_ENABLED", _MISSING)
        flask_module.app.config["WTF_CSRF_ENABLED"] = True
        try:
            self.assertEqual(sa.post("/api/admin/users", json={"role": "staff"}).status_code, 403)
            self.assertEqual(sa.post("/api/admin/users/4/role", json={"role": "staff"}).status_code, 403)
            self.assertEqual(sa.post("/admin/staff/create", data={"username": "x"}).status_code, 403)
        finally:
            if prev_csrf is _MISSING:
                flask_module.app.config.pop("WTF_CSRF_ENABLED", None)
            else:
                flask_module.app.config["WTF_CSRF_ENABLED"] = prev_csrf

        def _failing_query_all(sql, params=()):
            raise RuntimeError("MySQL connection lost secret-detail")

        flask_module.query_all = _failing_query_all
        self.assertEqual(sa.get("/api/admin/users").status_code, 503)
        self.assertEqual(sa.get("/api/admin/staff").status_code, 503)
        html_u = sa.get("/admin/users")
        self.assertEqual(html_u.status_code, 200)
        self.assertIn("Data unavailable", html_u.get_data(as_text=True))
        self.assertNotIn("secret-detail", html_u.get_data(as_text=True))

    def test_09_staff_task_assignment_and_idor_remain_intact(self) -> None:
        cmp_admin = self._client_for(ROLE_COMPLAINT_ADMIN, user_id=14, username="cmp_officer")
        assign_res = cmp_admin.post(
            "/admin/assign/101",
            data={"staff_id": "2", "next": "complaints"},
            follow_redirects=False,
        )
        self.assertEqual(assign_res.status_code, 302)
        self.assertTrue(any("INSERT INTO cleanup_tasks" in w[0] for w in self.db_writes))

        staff_client = self._client_for(ROLE_STAFF, user_id=2, username="staff_ramesh")
        tasks_res = staff_client.get("/staff/tasks")
        self.assertEqual(tasks_res.status_code, 200)
        self.assertIn("HBL-2026-101", tasks_res.get_data(as_text=True))
        self.assertNotIn("HBL-2026-102", tasks_res.get_data(as_text=True))
        self.assertEqual(
            staff_client.post("/staff/update/11", data={"status": "In Progress"}).status_code,
            403,
        )

    def test_10_login_and_citizen_only_registration_preserved(self) -> None:
        client = flask_module.app.test_client()
        reg_res = client.post(
            "/register",
            data={
                "full_name": "Public User",
                "username": "public_new_01",
                "email": "pub01@example.com",
                "phone": "9845000011",
                "locality": "Vidyanagar",
                "password": "Password@123",
                "confirm_password": "Password@123",
                "role": "super_admin",
            },
            follow_redirects=False,
        )
        self.assertEqual(reg_res.status_code, 302)
        created = next(u for u in self.mock_users if u["username"] == "public_new_01")
        self.assertEqual(created["role"], "citizen")

        login_rate_limiter.reset_all()
        try:
            cap_res = client.get("/api/captcha/refresh")
            self.assertEqual(cap_res.status_code, 200)
            cap_id = cap_res.get_json()["captcha_id"]
            cap_text = get_server_challenge_text(cap_id)
            self.assertIsNotNone(cap_text)

            login_res = client.post(
                "/login",
                data={
                    "username": "staff_ramesh",
                    "password": "Password@123",
                    "captcha": cap_text,
                    "captcha_id": cap_id,
                },
                follow_redirects=False,
            )
            self.assertEqual(login_res.status_code, 302)
            self.assertTrue(login_res.headers.get("Location", "").endswith("/staff/tasks"))
        finally:
            login_rate_limiter.reset_all()


if __name__ == "__main__":
    unittest.main()
