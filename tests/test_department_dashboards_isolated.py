# ==============================================================================
# Isolated Department Dashboards & Phase 3 UI Integration Tests
# Verifies role-scoped access, cross-department denial, legacy admin isolation,
# super_admin cross-department visibility, degraded DB "Data unavailable"
# resilience, provenance/simulated labels, zero PII leaks, sidebar links,
# complaint_admin verify/assign redirects, and preserved legacy/staff flows.
# Zero live MySQL, Redis, or server execution.
# ==============================================================================

from __future__ import annotations

import os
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


class TestDepartmentDashboardsIsolated(unittest.TestCase):
    """Isolated verification of Phase 3 department dashboards & templates."""

    DASHBOARD_ROUTES = {
        "/admin/super": {ROLE_SUPER_ADMIN},
        "/admin/waste": {ROLE_WASTE_ADMIN, ROLE_SUPER_ADMIN},
        "/admin/field": {ROLE_FIELD_OPS_ADMIN, ROLE_SUPER_ADMIN},
        "/admin/fleet": {ROLE_FLEET_ADMIN, ROLE_SUPER_ADMIN},
        "/admin/complaints": {ROLE_COMPLAINT_ADMIN, ROLE_SUPER_ADMIN},
    }

    ALL_TEST_ROLES = (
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
        self._orig_mops = flask_module.app.config.get("MUNICIPAL_OPERATIONS_SERVICE", _MISSING)
        self._orig_fleet = flask_module.app.config.get("FLEET_AREA_MANAGER", _MISSING)
        self._orig_mon = flask_module.app.config.get("LIVE_MONITORING_SERVICE", _MISSING)
        self._orig_wa = flask_module.app.config.get("WEBAUTHN_SERVICE", _MISSING)

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated dashboard tests.")

        self.db_writes = []
        self.mock_reports = [
            {
                "report_id": 101,
                "tracking_code": "HBL-2026-CMP101",
                "reporter_name": "PII_HIDDEN_CITIZEN_NAME",
                "reporter_contact": "9845999000",
                "location": "Unkal Cross Main Road",
                "area": "Unkal",
                "latitude": 15.3790,
                "longitude": 75.1150,
                "waste_category": "Wet",
                "priority": "Urgent",
                "status": "Reported",
                "created_at": "2026-12-08 09:30:00",
                "assigned_staff_id": None,
                "duplicate_of_report_id": None,
                "duplicate_similarity_score": None,
            }
        ]
        self.mock_tasks = {
            10: {
                "task_id": 10,
                "task_status": "Assigned",
                "status": "Assigned",
                "report_id": 101,
                "tracking_code": "HBL-2026-CMP101",
                "location": "Unkal Cross Main Road",
                "area": "Unkal",
                "description": "Wet market waste clearance",
                "waste_category": "Wet",
                "priority": "Urgent",
                "assigned_staff_id": 2,
                "assigned_staff_name": "Ramesh Patil",
                "before_image": None,
                "after_image": None,
            },
            11: {
                "task_id": 11,
                "task_status": "In Progress",
                "status": "In Progress",
                "report_id": 102,
                "tracking_code": "HBL-2026-CMP102",
                "location": "Vidya Nagar Sector 4",
                "area": "Vidya Nagar",
                "description": "Plastic pile cleanup",
                "waste_category": "Dry",
                "priority": "High",
                "assigned_staff_id": 3,
                "assigned_staff_name": "Suresh Gowda",
                "before_image": None,
                "after_image": None,
            },
        }
        self.mock_bins = [
            {
                "bin_code": "BIN-HBL-001",
                "location_name": "Chennamma Circle East",
                "area": "Chennamma Circle",
                "capacity_liters": 240,
                "fill_level_percent": 92,
                "status": "Overflowing",
                "waste_type": "Mixed Municipal",
                "data_label": "Simulated IoT Telemetry (Demonstration Data)",
            }
        ]
        self.mock_green_spaces = [
            {
                "site_name": "Tolankere Lake Park",
                "area": "Vidya Nagar",
                "activity": "Sapling Drip Irrigation",
                "trees_planned": 150,
                "trees_planted": 120,
                "maintenance_status": "Active",
            }
        ]
        self.mock_drainage = [
            {
                "drainage_id": 51,
                "location": "Gokul Road Underpass",
                "area": "Gokul Road",
                "severity": "High",
                "status": "Reported",
                "data_label": "Field Report",
                "created_at": "2026-12-08 08:15:00",
            }
        ]
        self.mock_vehicles = [
            {
                "vehicle_id": 1,
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Basavaraj Hiremath",
                "driver_phone": "9845112233",
                "assigned_area": "Vidya Nagar",
                "current_lat": 15.3687,
                "current_lng": 75.1226,
                "capacity_tons": 4.5,
                "load_status_percent": 65,
                "vehicle_status": "On Route",
                "data_label": "Simulated Fleet Telemetry (Demonstration Data)",
            }
        ]
        self.mock_audit_logs = [
            {
                "created_at": "2026-12-08 10:15:00",
                "user_name": "HDMC Super Admin",
                "role": "super_admin",
                "action_name": "Complaint Verified",
                "details": "Verified HBL-2026-CMP101",
            }
        ]
        self.mock_feedback = [
            {
                "feedback_id": 1,
                "rating": 5,
                "comments": "Prompt clearance near Unkal Circle.",
                "created_at": "2026-12-08 11:00:00",
                "tracking_code": "HBL-2026-CMP101",
            }
        ]

        def _mock_query_one(sql, params=()):
            if "FROM cleanup_tasks WHERE task_id" in sql:
                return self.mock_tasks.get(int(params[0]))
            if "FROM users WHERE user_id" in sql:
                return {"user_id": params[0], "full_name": "Ramesh Patil"}
            return None

        def _mock_query_all(sql, params=()):
            if "GROUP BY role" in sql:
                return [
                    {"role": "super_admin", "count": 1},
                    {"role": "admin", "count": 1},
                    {"role": "waste_admin", "count": 1},
                    {"role": "staff", "count": 2},
                ]
            if "SELECT status, COUNT(*) AS count FROM garbage_reports" in sql:
                return [{"status": "Reported", "count": 1}, {"status": "Resolved", "count": 2}]
            if "SELECT priority, COUNT(*) AS count FROM garbage_reports" in sql:
                return [{"priority": "Urgent", "count": 1}, {"priority": "Medium", "count": 2}]
            if "SELECT waste_category, COUNT(*) AS count FROM garbage_reports" in sql:
                return [{"waste_category": "Wet", "count": 2}, {"waste_category": "Dry", "count": 1}]
            if "SELECT status, COUNT(*) AS count FROM drainage_reports" in sql:
                return [{"status": "Reported", "count": 1}]
            if "SELECT status, COUNT(*) AS count FROM cleanup_tasks" in sql:
                return [{"status": "Assigned", "count": 1}, {"status": "In Progress", "count": 1}]
            if "FROM audit_logs" in sql:
                return list(self.mock_audit_logs)
            if "FROM smart_bins" in sql:
                return list(self.mock_bins)
            if "FROM green_spaces" in sql:
                return list(self.mock_green_spaces)
            if "FROM drainage_reports" in sql:
                return list(self.mock_drainage)
            if "FROM cleanup_tasks" in sql:
                if "WHERE t.assigned_staff_id = %s" in sql:
                    sid = int(params[0])
                    return [t for t in self.mock_tasks.values() if t["assigned_staff_id"] == sid]
                return list(self.mock_tasks.values())
            if "FROM collection_vehicles" in sql:
                return list(self.mock_vehicles)
            if "FROM users WHERE role = 'staff'" in sql:
                return [{"user_id": 2, "full_name": "Ramesh Patil", "locality": "Vidya Nagar"}]
            if "FROM complaint_feedback" in sql:
                return list(self.mock_feedback)
            if "FROM garbage_reports" in sql:
                return list(self.mock_reports)
            return []

        def _mock_execute(sql, params=()):
            self.db_writes.append((sql, params))
            return len(self.db_writes) + 100

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute
        flask_module.log_audit = lambda *a, **kw: None

        flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = MunicipalOperationsService()
        fleet_mgr = FleetAreaManager()
        ok, _, _ = fleet_mgr.add_area(
            name="Keshwapur New Extension",
            description="New residential cluster near Hubballi east perimeter",
            location_details="Near Kusugal Ring Junction",
            submitted_by="resident_user",
            is_admin=False,
        )
        self.assertTrue(ok)
        flask_module.app.config["FLEET_AREA_MANAGER"] = fleet_mgr
        monitoring = LiveMonitoringService(
            data_provider=lambda: {
                "reports": list(self.mock_reports),
                "drainage": list(self.mock_drainage),
                "bins": list(self.mock_bins),
                "vehicles": list(self.mock_vehicles),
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

    def _client_for_role(self, role: str, user_id: int = 2, name: str = "Test Municipal Officer"):
        client = flask_module.app.test_client()
        now_ts = time.time()
        with client.session_transaction() as sess:
            sess.clear()
            sess["user"] = {
                "user_id": user_id,
                "username": f"{role}_user",
                "full_name": name,
                "role": role,
                "locality": "Vidya Nagar",
            }
            sess["auth_method"] = "password"
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
            sess["_csrf_token"] = "csrf_test_token_value_1234567890"
        return client

    def test_01_unauthenticated_access_rejected(self) -> None:
        client = flask_module.app.test_client()
        for path in self.DASHBOARD_ROUTES:
            resp = client.get(path, follow_redirects=False)
            self.assertEqual(resp.status_code, 302, f"{path} should redirect unauthenticated users")
            self.assertIn("/login", resp.headers.get("Location", ""), f"{path} should redirect to /login")

    def test_02_role_access_matrix_enforced(self) -> None:
        for path, allowed_roles in self.DASHBOARD_ROUTES.items():
            for role in self.ALL_TEST_ROLES:
                client = self._client_for_role(role)
                resp = client.get(path, follow_redirects=False)
                if role in allowed_roles:
                    self.assertEqual(resp.status_code, 200, f"{role} should access {path}")
                else:
                    self.assertEqual(
                        resp.status_code,
                        302,
                        f"{role} must be denied access to {path}",
                    )
                    self.assertFalse(
                        resp.headers.get("Location", "").endswith(path),
                        f"{role} should redirect away from {path}",
                    )

    def test_03_legacy_admin_denied_new_dashboards_but_keeps_portal(self) -> None:
        client = self._client_for_role(ROLE_LEGACY_ADMIN, user_id=1, name="Legacy Admin")
        for path in self.DASHBOARD_ROUTES:
            resp = client.get(path, follow_redirects=False)
            self.assertEqual(resp.status_code, 302, f"Legacy admin must NOT access {path}")

        portal = client.get("/admin/portal", follow_redirects=False)
        self.assertEqual(portal.status_code, 200)
        body = portal.get_data(as_text=True)
        self.assertIn('href="/admin/portal"', body)
        for path in self.DASHBOARD_ROUTES:
            self.assertNotIn(f'href="{path}"', body, f"Legacy admin sidebar must not show {path}")

    def test_04_super_admin_sees_cross_dept_links_and_read_only_governance(self) -> None:
        client = self._client_for_role(ROLE_SUPER_ADMIN, user_id=9, name="Chief Commissioner")
        resp = client.get("/admin/super")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)

        for path in self.DASHBOARD_ROUTES:
            self.assertIn(f'href="{path}"', body)
        self.assertIn("PROPOSED", body)
        self.assertIn("Simulated Weighbridge Telemetry", body)
        self.assertIn("HBL-2026-CMP101", body)
        self.assertNotIn("Create User", body)
        self.assertNotIn("Create Staff", body)
        self.assertNotIn("Change Role", body)

    def test_05_department_contents_provenance_and_zero_pii_leaks(self) -> None:
        role_to_path_and_markers = [
            (ROLE_WASTE_ADMIN, "/admin/waste", ("BIN-HBL-001", "Prototype RFID Collection Verification", "Simulated Weighbridge Telemetry", "DISCONNECTED")),
            (ROLE_FIELD_OPS_ADMIN, "/admin/field", ("#DRN-51", "PROPOSED_NOT_CONNECTED", "Ramesh Patil", "HBL-2026-CMP101")),
            (ROLE_FLEET_ADMIN, "/admin/fleet", ("KA-25-G-4401", "Simulated Fleet Telemetry", "Keshwapur New Extension", "/fleet/areas/")),
            (ROLE_COMPLAINT_ADMIN, "/admin/complaints", ("HBL-2026-CMP101", "Unkal Cross Main Road", "/admin/export-csv", "Prompt clearance near Unkal Circle.")),
        ]
        for role, path, markers in role_to_path_and_markers:
            client = self._client_for_role(role)
            resp = client.get(path)
            self.assertEqual(resp.status_code, 200, f"{role} failed loading {path}")
            body = resp.get_data(as_text=True)
            for marker in markers:
                self.assertIn(marker, body, f"Missing expected marker {marker!r} on {path}")
            for forbidden in ("password_hash", "reporter_contact", "9845112233", "9845999000", "PII_HIDDEN_CITIZEN_NAME", "Create User", "Create Staff"):
                self.assertNotIn(forbidden, body, f"Forbidden token {forbidden!r} leaked on {path}")

    def test_06_degraded_db_renders_data_unavailable_safely(self) -> None:
        def _failing_query_all(sql, params=()):
            raise RuntimeError("Simulated MySQL outage secret-string")

        flask_module.query_all = _failing_query_all
        client = self._client_for_role(ROLE_SUPER_ADMIN, user_id=9, name="Chief Commissioner")
        for path in self.DASHBOARD_ROUTES:
            resp = client.get(path)
            self.assertEqual(resp.status_code, 200, f"{path} crashed on degraded DB")
            body = resp.get_data(as_text=True)
            self.assertIn("Data unavailable", body, f"{path} should render 'Data unavailable' on DB failure")
            self.assertNotIn("Simulated MySQL outage secret-string", body)

    def test_07_complaint_admin_verify_and_assign_redirect_correctly(self) -> None:
        cmp_client = self._client_for_role(ROLE_COMPLAINT_ADMIN, user_id=14, name="Complaint Officer")
        verify_resp = cmp_client.post("/admin/verify/101", data={"next": "complaints"}, follow_redirects=False)
        self.assertEqual(verify_resp.status_code, 302)
        self.assertTrue(verify_resp.headers.get("Location", "").endswith("/admin/complaints"))

        assign_resp = cmp_client.post(
            "/admin/assign/101",
            data={"staff_id": "2", "next": "complaints"},
            follow_redirects=False,
        )
        self.assertEqual(assign_resp.status_code, 302)
        self.assertTrue(assign_resp.headers.get("Location", "").endswith("/admin/complaints"))

        legacy_client = self._client_for_role(ROLE_LEGACY_ADMIN, user_id=1, name="Legacy Admin")
        legacy_verify = legacy_client.post("/admin/verify/101", data={"next": "complaints"}, follow_redirects=False)
        self.assertEqual(legacy_verify.status_code, 302)
        self.assertTrue(legacy_verify.headers.get("Location", "").endswith("/admin/portal"))

    def test_08_staff_tasks_ownership_idor_intact(self) -> None:
        staff_client = self._client_for_role(ROLE_STAFF, user_id=2, name="Ramesh Patil")
        tasks_page = staff_client.get("/staff/tasks")
        self.assertEqual(tasks_page.status_code, 200)
        body = tasks_page.get_data(as_text=True)
        self.assertIn("HBL-2026-CMP101", body)
        self.assertNotIn("HBL-2026-CMP102", body)

        idor_resp = staff_client.post(
            "/staff/update/11",
            data={"status": "In Progress"},
            follow_redirects=False,
        )
        self.assertEqual(idor_resp.status_code, 403)


if __name__ == "__main__":
    unittest.main()
