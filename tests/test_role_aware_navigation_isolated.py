# ==============================================================================
# Isolated Role-Aware Navigation Audit Tests (Phase 5)
# Verifies sidebar (templates/base.html) and landing dashboard (templates/dashboard.html)
# link visibility across all 10 canonical roles + unauthenticated guests, zero
# duplicate/broken sidebar links, preserved public & staff navigation, and
# backend route authorization enforcement.
# Zero live MySQL, Redis, or server execution.
# ==============================================================================

from __future__ import annotations

import os
import re
import sys
import time
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.fleet_area_manager import FleetAreaManager  # noqa: E402
from services.live_monitoring import LiveMonitoringService  # noqa: E402
from services.municipal_operations import MunicipalOperationsService  # noqa: E402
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
_SIDEBAR_RE = re.compile(r'<aside\s+class="sidebar"[^>]*>(.*?)</aside>', re.DOTALL | re.IGNORECASE)
_HREF_RE = re.compile(r'href="([^"]+)"')


class TestRoleAwareNavigationIsolated(unittest.TestCase):
    """Isolated verification of Phase 5 role-aware navigation visibility & route security."""

    PUBLIC_NAV_HREFS = (
        "/",
        "/report",
        "/track",
        "/smart-bins",
        "/vehicles",
        "/routes",
        "/segregation",
        "/drainage",
        "/monitoring",
        "/violations",
        "/green",
        "/shops",
        "/residential",
        "/project-docs",
        "/hdmc-presentation",
        "/ai",
        "/about",
    )

    PRIVILEGED_NAV_HREFS = (
        "/admin/super",
        "/admin/waste",
        "/admin/field",
        "/admin/fleet",
        "/admin/complaints",
        "/admin/users",
        "/admin/staff",
        "/admin/portal",
        "/staff/tasks",
        "/rfid/verification",
        "/waste-quantity",
    )

    EXPECTED_PRIVILEGED_BY_ROLE = {
        None: frozenset(),
        ROLE_CITIZEN: frozenset(),
        ROLE_SHOPKEEPER: frozenset(),
        ROLE_RESIDENT: frozenset(),
        ROLE_STAFF: frozenset({"/staff/tasks"}),
        ROLE_LEGACY_ADMIN: frozenset({"/admin/portal", "/staff/tasks"}),
        ROLE_WASTE_ADMIN: frozenset({"/admin/waste", "/rfid/verification", "/waste-quantity"}),
        ROLE_FIELD_OPS_ADMIN: frozenset({"/admin/field", "/admin/staff", "/staff/tasks"}),
        ROLE_FLEET_ADMIN: frozenset({"/admin/fleet"}),
        ROLE_COMPLAINT_ADMIN: frozenset({"/admin/complaints"}),
        ROLE_SUPER_ADMIN: frozenset(PRIVILEGED_NAV_HREFS),
    }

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
        self._orig_mops = flask_module.app.config.get("MUNICIPAL_OPERATIONS_SERVICE", _MISSING)
        self._orig_fleet = flask_module.app.config.get("FLEET_AREA_MANAGER", _MISSING)
        self._orig_mon = flask_module.app.config.get("LIVE_MONITORING_SERVICE", _MISSING)
        self._orig_wa = flask_module.app.config.get("WEBAUTHN_SERVICE", _MISSING)

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated navigation tests.")

        def _mock_query_one(sql, params=()):
            return None

        def _mock_query_all(sql, params=()):
            if "GROUP BY waste_category" in sql:
                return [
                    {"waste_category": "Wet", "n": 2, "count": 2},
                    {"waste_category": "Dry", "n": 1, "count": 1},
                ]
            if "SELECT COUNT(*) AS n FROM" in sql:
                return [{"n": 3}]
            if "GROUP BY location ORDER BY reports DESC" in sql:
                return [{"location": "Vidya Nagar", "reports": 2}]
            if "SELECT status, COUNT(*) as n FROM cleanup_tasks" in sql:
                return [{"status": "Assigned", "n": 1}, {"status": "Completed", "n": 2}]
            if "SELECT role, COUNT(*) AS count FROM users" in sql:
                return [{"role": "citizen", "count": 2}, {"role": "staff", "count": 1}]
            if "SELECT status, COUNT(*) AS count FROM garbage_reports" in sql:
                return [{"status": "Reported", "count": 1}]
            if "SELECT priority, COUNT(*) AS count FROM garbage_reports" in sql:
                return [{"priority": "Medium", "count": 1}]
            if "SELECT status, COUNT(*) AS count FROM drainage_reports" in sql:
                return [{"status": "Reported", "count": 1}]
            if "SELECT status, COUNT(*) AS count FROM cleanup_tasks" in sql:
                return [{"status": "Assigned", "count": 1}]
            if "FROM users ORDER BY user_id ASC" in sql:
                return [
                    {
                        "user_id": 2,
                        "username": "staff_ramesh",
                        "full_name": "Ramesh Patil",
                        "role": "staff",
                        "locality": "Vidya Nagar",
                        "created_at": "2026-12-08 10:00:00",
                    }
                ]
            if "FROM users WHERE role = 'staff'" in sql:
                return [
                    {
                        "user_id": 2,
                        "username": "staff_ramesh",
                        "full_name": "Ramesh Patil",
                        "role": "staff",
                        "locality": "Vidya Nagar",
                        "created_at": "2026-12-08 10:00:00",
                    }
                ]
            return []

        def _mock_execute(sql, params=()):
            return 101

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute
        flask_module.log_audit = lambda *a, **kw: None

        flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = MunicipalOperationsService()
        flask_module.app.config["FLEET_AREA_MANAGER"] = FleetAreaManager()
        monitoring = LiveMonitoringService(
            data_provider=lambda: {
                "reports": [],
                "drainage": [],
                "bins": [],
                "vehicles": [],
            }
        )
        monitoring.tick()
        flask_module.app.config["LIVE_MONITORING_SERVICE"] = monitoring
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
        for cfg_key, orig_val in (
            ("MUNICIPAL_OPERATIONS_SERVICE", self._orig_mops),
            ("FLEET_AREA_MANAGER", self._orig_fleet),
            ("LIVE_MONITORING_SERVICE", self._orig_mon),
            ("WEBAUTHN_SERVICE", self._orig_wa),
        ):
            if orig_val is _MISSING:
                flask_module.app.config.pop(cfg_key, None)
            else:
                flask_module.app.config[cfg_key] = orig_val

    def _client_for(self, role: str | None, user_id: int = 20):
        client = flask_module.app.test_client()
        if role is not None:
            now_ts = time.time()
            with client.session_transaction() as sess:
                sess.clear()
                sess["user"] = {
                    "user_id": user_id,
                    "username": f"nav_{role}",
                    "full_name": f"Nav {role}",
                    "role": role,
                    "locality": "Vidya Nagar",
                }
                sess["auth_method"] = "password"
                sess["auth_issued_at"] = now_ts
                sess["last_activity_at"] = now_ts
                sess["_csrf_token"] = "csrf_phase5_token_value_1234567890"
        return client

    @staticmethod
    def _extract_sidebar_hrefs(html: str) -> list[str]:
        m = _SIDEBAR_RE.search(html)
        if not m:
            raise AssertionError("Sidebar <aside class='sidebar'> not found in rendered HTML")
        return _HREF_RE.findall(m.group(1))

    def test_01_sidebar_navigation_matrix_all_roles_and_guest(self) -> None:
        for role, expected_priv in self.EXPECTED_PRIVILEGED_BY_ROLE.items():
            client = self._client_for(role)
            if role is None:
                resp = client.get("/", follow_redirects=False)
                self.assertEqual(resp.status_code, 200, "Guest dashboard / failed")
                self.assertIn('id="dashboardLoginSection"', resp.get_data(as_text=True))
            else:
                resp = client.get("/")
                self.assertEqual(resp.status_code, 200, f"Dashboard / failed for role={role}")
                self.assertNotIn('id="dashboardLoginSection"', resp.get_data(as_text=True))
            html = resp.get_data(as_text=True)
            hrefs = self._extract_sidebar_hrefs(html)
            href_set = set(hrefs)

            # No duplicate href links anywhere in sidebar
            self.assertEqual(len(hrefs), len(href_set), f"Duplicate sidebar links for role={role}: {hrefs}")

            # Every public nav link remains visible to every role and guest
            for pub in self.PUBLIC_NAV_HREFS:
                self.assertIn(pub, href_set, f"Public link {pub} missing for role={role}")

            # Strict privileged nav match
            for priv in self.PRIVILEGED_NAV_HREFS:
                if priv in expected_priv:
                    self.assertIn(priv, href_set, f"Expected link {priv} missing for role={role}")
                else:
                    self.assertNotIn(priv, href_set, f"Unauthorized sidebar link {priv} exposed for role={role}")

            # Auth footer links
            if role is None:
                self.assertIn("/login", href_set)
                self.assertIn("/register", href_set)
                self.assertNotIn("/account/security", href_set)
            else:
                self.assertIn("/account/security", href_set)
                self.assertNotIn("/login", href_set)
                self.assertNotIn("/register", href_set)

    def test_02_landing_dashboard_cards_gate_privileged_action_links(self) -> None:
        for role, expected_priv in self.EXPECTED_PRIVILEGED_BY_ROLE.items():
            client = self._client_for(role)
            resp = client.get("/", follow_redirects=False)
            self.assertEqual(resp.status_code, 200, f"Dashboard / failed for role={role}")
            html = resp.get_data(as_text=True)
            for gated_href in ("/staff/tasks", "/rfid/verification", "/waste-quantity"):
                token = f'href="{gated_href}"'
                if gated_href in expected_priv:
                    self.assertIn(token, html, f"Expected action link {gated_href} missing on / for {role}")
                else:
                    self.assertNotIn(token, html, f"Unauthorized action link {gated_href} leaked on / for {role}")

    def test_03_all_sidebar_links_resolve_without_broken_routes(self) -> None:
        sa_client = self._client_for(ROLE_SUPER_ADMIN, user_id=9)
        sa_hrefs = self._extract_sidebar_hrefs(sa_client.get("/").get_data(as_text=True))
        for path in sa_hrefs:
            r = sa_client.get(path, follow_redirects=False)
            self.assertEqual(r.status_code, 200, f"Sidebar link {path} returned {r.status_code} for super_admin")

        guest_client = self._client_for(None)
        guest_hrefs = self._extract_sidebar_hrefs(guest_client.get("/").get_data(as_text=True))
        for path in guest_hrefs:
            r = guest_client.get(path, follow_redirects=False)
            self.assertEqual(r.status_code, 200, f"Guest sidebar link {path} returned {r.status_code}")

    def test_04_direct_unauthorized_urls_remain_backend_blocked(self) -> None:
        for role, expected_priv in self.EXPECTED_PRIVILEGED_BY_ROLE.items():
            client = self._client_for(role)
            for priv in self.PRIVILEGED_NAV_HREFS:
                if priv in expected_priv:
                    continue
                r = client.get(priv, follow_redirects=False)
                self.assertEqual(
                    r.status_code,
                    302,
                    f"Direct request to {priv} as role={role} must redirect cleanly (got {r.status_code})",
                )
                target_loc = r.headers.get("Location", "")
                if role is None:
                    self.assertIn("/login", target_loc)
                else:
                    self.assertTrue(
                        target_loc == "/" or target_loc.endswith("/"),
                        f"Forbidden role={role} accessing {priv} should redirect to '/', got {target_loc}",
                    )

        # Direct API authorization checks remain intact
        citizen = self._client_for(ROLE_CITIZEN)
        self.assertEqual(citizen.get("/api/admin/users").status_code, 403)
        self.assertEqual(citizen.get("/api/admin/staff").status_code, 403)
        self.assertEqual(citizen.get("/api/rfid/records").status_code, 403)


if __name__ == "__main__":
    unittest.main()
