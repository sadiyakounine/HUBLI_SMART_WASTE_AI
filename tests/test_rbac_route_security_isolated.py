# ==============================================================================
# Isolated Route Security & Backend RBAC Integration Tests (Phase 2)
# Verifies department authorization, cross-department denial, legacy admin
# compatibility, super_admin cross-department scope, 401/403 API enforcement,
# RFID/weighbridge/fleet/complaint protections, staff IDOR, session checks,
# privacy boundaries, and citizen-only public registration.
# Zero live MySQL, Redis, or server execution.
# ==============================================================================

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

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
from services.webauthn_auth import InMemoryWebAuthnRepository, UserAccount, WebAuthnService  # noqa: E402


class TestRbacRouteSecurityIsolated(unittest.TestCase):
    """Isolated verification of Phase 2 Flask route & API RBAC enforcement."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._orig_config = {
            k: flask_module.app.config.get(k)
            for k in ("TESTING", "WTF_CSRF_ENABLED", "PROPAGATE_EXCEPTIONS")
        }
        flask_module.app.config["TESTING"] = True
        flask_module.app.config["WTF_CSRF_ENABLED"] = False
        flask_module.app.config["PROPAGATE_EXCEPTIONS"] = True

    @classmethod
    def tearDownClass(cls) -> None:
        for k, v in cls._orig_config.items():
            if v is None:
                flask_module.app.config.pop(k, None)
            else:
                flask_module.app.config[k] = v

    def setUp(self) -> None:
        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        self._orig_log_audit = flask_module.log_audit
        self._orig_mops = flask_module.app.config.get("MUNICIPAL_OPERATIONS_SERVICE")
        self._orig_fleet = flask_module.app.config.get("FLEET_AREA_MANAGER")
        self._orig_mon = flask_module.app.config.get("LIVE_MONITORING_SERVICE")
        self._orig_wa = flask_module.app.config.get("WEBAUTHN_SERVICE")

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated RBAC tests.")

        self.db_writes = []
        self.mock_reports = [
            {
                "report_id": 101,
                "tracking_code": "HBL-2026-AAA111",
                "reporter_name": "Raghavendra Kulkarni",
                "location": "Shirur Park Circle",
                "area": "Shirur Park",
                "latitude": 15.3740,
                "longitude": 75.1180,
                "waste_category": "Wet",
                "priority": "High",
                "status": "Reported",
                "created_at": "2026-12-08 10:00:00",
                "assigned_staff_id": None,
                "duplicate_of_report_id": None,
                "duplicate_similarity_score": None,
            }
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
                "tracking_code": "HBL-2026-AAA111",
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
                "tracking_code": "HBL-2026-BBB222",
                "location": "Keshwapur Main Road",
                "area": "Keshwapur",
                "description": "Dry plastic pile",
                "waste_category": "Dry",
                "priority": "Medium",
            },
        }
        self.mock_vehicles = [
            {
                "vehicle_id": 1,
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Basavaraj Hiremath",
                "driver_phone": "9845112233",
                "assigned_area": "Vidya Nagar",
                "current_lat": 15.3687,
                "current_lng": 75.1226,
                "load_status_percent": 50,
                "vehicle_status": "On Route",
                "data_label": "Simulated Fleet GPS",
            }
        ]

        self.mock_drainage = {
            1: {"drainage_id": 1, "status": "Reported"},
        }

        def _mock_query_one(sql, params=()):
            if "FROM cleanup_tasks WHERE task_id" in sql:
                tid = int(params[0])
                return self.mock_tasks.get(tid)
            if "FROM drainage_reports WHERE drainage_id" in sql:
                did = int(params[0])
                rec = self.mock_drainage.get(did)
                return dict(rec) if rec else None
            if "FROM users WHERE user_id" in sql:
                return {"user_id": params[0], "full_name": "Ramesh Patil"}
            if "FROM users WHERE username" in sql:
                return None
            return None

        def _mock_query_all(sql, params=()):
            if "GROUP BY waste_category" in sql:
                return [{"waste_category": "Wet", "n": 1}]
            if "COUNT(*) AS n" in sql:
                return [{"n": 1}]
            if "GROUP BY location ORDER BY reports DESC" in sql:
                return [{"location": "Shirur Park Circle", "reports": 1}]
            if "SELECT status, COUNT(*) as n FROM cleanup_tasks" in sql:
                return [{"status": "Assigned", "n": 2}]
            if "FROM cleanup_tasks" in sql:
                if "WHERE t.assigned_staff_id = %s" in sql:
                    sid = int(params[0])
                    return [t for t in self.mock_tasks.values() if t["assigned_staff_id"] == sid]
                return list(self.mock_tasks.values())
            if "FROM garbage_reports" in sql:
                return list(self.mock_reports)
            if "FROM collection_vehicles" in sql:
                return list(self.mock_vehicles)
            if "FROM users WHERE role = 'staff'" in sql:
                return [{"user_id": 2, "full_name": "Ramesh Patil", "locality": "Vidya Nagar"}]
            if "FROM audit_logs" in sql:
                return []
            if "FROM drainage_reports" in sql:
                return []
            if "FROM smart_bins" in sql:
                return []
            return []

        def _mock_execute(sql, params=()):
            self.db_writes.append((sql, params))
            return len(self.db_writes) + 500

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute
        flask_module.log_audit = lambda *a, **kw: None

        self.mops = MunicipalOperationsService()
        self.fleet_mgr = FleetAreaManager()
        self.monitoring = LiveMonitoringService(
            data_provider=lambda: {
                "reports": [
                    {"report_id": 1, "area": "Bengeri", "priority": "High", "status": "Reported"},
                    {"report_id": 2, "area": "Bengeri", "priority": "High", "status": "Reported"},
                    {"report_id": 3, "area": "Bengeri", "priority": "High", "status": "Reported"},
                ],
                "drainage": [],
                "bins": [],
                "vehicles": [],
            }
        )
        self.monitoring.tick()
        alerts = self.monitoring.get_alerts(status_filter="Active")
        self.assertTrue(alerts, "Expected monitoring alert to be generated in test setup")
        self.sample_alert_id = alerts[0]["alert_id"]

        self.wa_repo = InMemoryWebAuthnRepository()
        self.wa_repo.add_user(
            UserAccount(
                user_id=1,
                username="admin",
                password_hash=generate_password_hash("Password@123"),
                full_name="HDMC Legacy Admin",
                role="admin",
                locality="Hubballi",
            )
        )
        self.wa_svc = WebAuthnService(
            repository=self.wa_repo,
            rp_id="localhost",
            rp_name="Hubballi Smart Waste AI",
            allowed_origins=["http://localhost:5000"],
        )

        flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = self.mops
        flask_module.app.config["FLEET_AREA_MANAGER"] = self.fleet_mgr
        flask_module.app.config["LIVE_MONITORING_SERVICE"] = self.monitoring
        flask_module.app.config["WEBAUTHN_SERVICE"] = self.wa_svc

        self.client = flask_module.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute
        flask_module.log_audit = self._orig_log_audit
        flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = self._orig_mops
        flask_module.app.config["FLEET_AREA_MANAGER"] = self._orig_fleet
        flask_module.app.config["LIVE_MONITORING_SERVICE"] = self._orig_mon
        flask_module.app.config["WEBAUTHN_SERVICE"] = self._orig_wa

    def _login_as(self, role: str, user_id: int = 10, expired: bool = False) -> None:
        now_ts = time.time() - 5000 if expired else time.time()
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user"] = {
                "user_id": user_id,
                "username": f"user_{role}_{user_id}",
                "full_name": f"Test {role}",
                "role": role,
                "locality": "Hubballi",
            }
            sess["auth_method"] = "password"
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
            sess["_csrf_token"] = "csrf_test_token_value_1234567890"

    def _logout_client(self) -> None:
        with self.client.session_transaction() as sess:
            sess.clear()

    # --------------------------------------------------------------------------
    # 1. Waste Management Routes & APIs (waste_admin & super_admin only)
    # --------------------------------------------------------------------------
    def test_01_waste_management_route_and_api_authorization(self) -> None:
        """Waste GET/POST routes require auth and permit waste_admin/super_admin while denying others."""
        # Unauthenticated: HTML -> 302 to /login; API -> 401
        for path in ("/rfid-verification", "/rfid/verification", "/waste-quantity"):
            r = self.client.get(path, follow_redirects=False)
            self.assertEqual(r.status_code, 302, msg=f"Expected 302 on {path}")
            self.assertIn("/login", r.headers.get("Location", ""))

        for api_get in ("/api/rfid/records", "/api/waste-quantity/summary"):
            r = self.client.get(api_get)
            self.assertEqual(r.status_code, 401, msg=f"Expected 401 on {api_get}")

        r_rfid_unauth = self.client.post("/api/rfid/scan", json={"action": "sweep"})
        self.assertEqual(r_rfid_unauth.status_code, 401)
        r_wq_unauth = self.client.post("/api/waste-quantity/record", json={})
        self.assertEqual(r_wq_unauth.status_code, 401)

        # Authorized roles: waste_admin and super_admin
        for role in (ROLE_WASTE_ADMIN, ROLE_SUPER_ADMIN):
            self._login_as(role, user_id=21)
            self.assertEqual(self.client.get("/rfid-verification").status_code, 200)
            self.assertEqual(self.client.get("/waste-quantity").status_code, 200)
            self.assertEqual(self.client.get("/api/rfid/records").status_code, 200)
            self.assertEqual(self.client.get("/api/waste-quantity/summary").status_code, 200)

            r_scan = self.client.post(
                "/api/rfid/scan",
                json={"tag_id": "RFID-HBL-OH-302", "status": "Collected"},
            )
            self.assertEqual(r_scan.status_code, 200)

            r_weight = self.client.post(
                "/api/waste-quantity/record",
                json={
                    "vehicle_number": "KA-25-G-4401",
                    "locality": "Vidya Nagar",
                    "waste_category": "Wet",
                    "net_weight_tons": 2.1,
                },
            )
            self.assertEqual(r_weight.status_code, 200)

        # Denied roles (cross-dept, legacy admin, staff, public roles)
        denied_roles = (
            ROLE_LEGACY_ADMIN,
            ROLE_FIELD_OPS_ADMIN,
            ROLE_FLEET_ADMIN,
            ROLE_COMPLAINT_ADMIN,
            ROLE_STAFF,
            ROLE_CITIZEN,
            ROLE_SHOPKEEPER,
            ROLE_RESIDENT,
        )
        for role in denied_roles:
            self._login_as(role, user_id=22)
            self.assertEqual(self.client.get("/rfid-verification", follow_redirects=False).status_code, 302)
            self.assertEqual(self.client.get("/waste-quantity", follow_redirects=False).status_code, 302)
            self.assertEqual(self.client.get("/api/rfid/records").status_code, 403)
            self.assertEqual(self.client.get("/api/waste-quantity/summary").status_code, 403)
            self.assertEqual(
                self.client.post("/api/rfid/scan", json={"action": "sweep"}).status_code,
                403,
            )
            self.assertEqual(
                self.client.post("/api/waste-quantity/record", json={}).status_code,
                403,
            )

    # --------------------------------------------------------------------------
    # 2. Field Operations, Staff Ownership & IDOR Protection
    # --------------------------------------------------------------------------
    def test_02_field_operations_and_staff_idor_protection(self) -> None:
        """Staff tasks, drainage status, alerts, and CCTV enforce Field Ops RBAC and task ownership."""
        # Unauthenticated checks
        self.assertEqual(self.client.get("/staff/tasks", follow_redirects=False).status_code, 302)
        self.assertEqual(
            self.client.post("/drainage/status/1", data={"status": "Resolved"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/api/monitoring/alerts/{self.sample_alert_id}/ack").status_code,
            401,
        )
        self.assertEqual(
            self.client.post(f"/api/monitoring/alerts/{self.sample_alert_id}/resolve").status_code,
            401,
        )
        self.assertEqual(self.client.get("/api/cctv/v1/status").status_code, 401)

        # Assigned staff (user_id=2): task 10 allowed, task 11 (user_id=3) -> 403 IDOR block
        self._login_as(ROLE_STAFF, user_id=2)
        r_tasks = self.client.get("/staff/tasks")
        self.assertEqual(r_tasks.status_code, 200)
        self.assertIn(b"#TASK-10", r_tasks.data)
        self.assertNotIn(b"#TASK-11", r_tasks.data)

        self.assertEqual(
            self.client.post("/staff/update/10", data={"status": "In Progress"}, follow_redirects=False).status_code,
            302,
        )
        self.assertEqual(
            self.client.post("/staff/update/11", data={"status": "In Progress"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/staff/complete/11", data={"notes": "hijack"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/api/monitoring/alerts/{self.sample_alert_id}/ack").status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/drainage/status/1", data={"status": "Inspection Scheduled"}, follow_redirects=False).status_code,
            302,
        )
        self.assertEqual(self.client.get("/api/cctv/v1/status").status_code, 200)

        # Field Ops Admin, Super Admin, Legacy Admin retain full Field Operations access
        for role in (ROLE_FIELD_OPS_ADMIN, ROLE_SUPER_ADMIN, ROLE_LEGACY_ADMIN):
            self._login_as(role, user_id=99)
            r_all = self.client.get("/staff/tasks")
            self.assertEqual(r_all.status_code, 200)
            self.assertIn(b"#TASK-10", r_all.data)
            self.assertIn(b"#TASK-11", r_all.data)
            self.assertEqual(
                self.client.post("/staff/update/11", data={"status": "In Progress"}, follow_redirects=False).status_code,
                302,
            )
            self.assertEqual(
                self.client.post(f"/api/monitoring/alerts/{self.sample_alert_id}/resolve").status_code,
                200,
            )
            self.assertEqual(self.client.get("/api/cctv/v1/events").status_code, 200)

        # Cross-department & public roles blocked from Field Operations
        for role in (ROLE_WASTE_ADMIN, ROLE_FLEET_ADMIN, ROLE_COMPLAINT_ADMIN, ROLE_CITIZEN):
            self._login_as(role, user_id=50)
            self.assertEqual(self.client.get("/staff/tasks", follow_redirects=False).status_code, 302)
            self.assertEqual(self.client.post("/staff/update/10", data={"status": "In Progress"}).status_code, 302)
            self.assertEqual(self.client.post("/drainage/status/1", data={"status": "Resolved"}).status_code, 403)
            self.assertEqual(
                self.client.post(f"/api/monitoring/alerts/{self.sample_alert_id}/ack").status_code,
                403,
            )
            self.assertEqual(
                self.client.post(f"/api/monitoring/alerts/{self.sample_alert_id}/resolve").status_code,
                403,
            )
            self.assertEqual(self.client.get("/api/cctv/v1/status").status_code, 403)

    # --------------------------------------------------------------------------
    # 3. Fleet Management Areas & Approval Protection
    # --------------------------------------------------------------------------
    def test_03_fleet_management_area_approval_and_api_authorization(self) -> None:
        """Fleet approvals and pending area views require fleet_admin/super_admin/legacy admin."""
        ok, _, rec = self.fleet_mgr.add_area(name="Gabbur Cross Sector", is_admin=False, submitted_by="citizen_1")
        self.assertTrue(ok)
        area_id = rec["area_id"]

        # Public approved list remains 200; pending/all require 401 unauthenticated
        self.assertEqual(self.client.get("/api/fleet/areas").status_code, 200)
        self.assertEqual(self.client.get("/api/fleet/areas?status=pending").status_code, 401)
        self.assertEqual(self.client.get("/api/fleet/areas?status=all").status_code, 401)
        self.assertEqual(
            self.client.post(f"/admin/fleet/areas/{area_id}/approve", follow_redirects=False).status_code,
            302,
        )

        # Unrelated dept admins cannot auto-approve or view pending/approve/reject
        for role in (ROLE_WASTE_ADMIN, ROLE_FIELD_OPS_ADMIN, ROLE_COMPLAINT_ADMIN, ROLE_STAFF, ROLE_CITIZEN):
            self._login_as(role, user_id=60)
            self.assertEqual(self.client.get("/api/fleet/areas?status=pending").status_code, 403)
            self.assertEqual(self.client.get("/api/fleet/areas?status=all").status_code, 403)
            self.assertEqual(
                self.client.post(f"/admin/fleet/areas/{area_id}/approve", follow_redirects=False).status_code,
                302,
            )
            self.assertEqual(
                self.client.post(f"/admin/fleet/areas/{area_id}/reject", follow_redirects=False).status_code,
                302,
            )
            # Adding area as non-fleet role stays Pending Approval, never Approved
            r_add = self.client.post(
                "/fleet/areas/add",
                data={"area_name": f"Citizen Extension {role}"},
                headers={"Accept": "application/json"},
            )
            self.assertEqual(r_add.status_code, 201)
            self.assertEqual(r_add.get_json()["area"]["status"], "Pending Approval")

        # Fleet Admin, Super Admin, and Legacy Admin can view pending/all and approve/reject
        for idx, role in enumerate((ROLE_FLEET_ADMIN, ROLE_SUPER_ADMIN, ROLE_LEGACY_ADMIN), start=1):
            ok2, _, r2 = self.fleet_mgr.add_area(name=f"Pending Fleet Zone {idx}", is_admin=False)
            self.assertTrue(ok2)
            self._login_as(role, user_id=70 + idx)
            self.assertEqual(self.client.get("/api/fleet/areas?status=pending").status_code, 200)
            self.assertEqual(self.client.get("/api/fleet/areas?status=all").status_code, 200)
            res_app = self.client.post(
                f"/admin/fleet/areas/{r2['area_id']}/approve",
                headers={"Accept": "application/json"},
            )
            self.assertEqual(res_app.status_code, 200)
            self.assertEqual(res_app.get_json()["area"]["status"], "Approved")

    # --------------------------------------------------------------------------
    # 4. Complaint Management Protection (verify, assign, export-csv)
    # --------------------------------------------------------------------------
    def test_04_complaint_management_routes_authorization(self) -> None:
        """Verify, assign, and export-csv allow complaint_admin/super_admin/legacy admin and deny others."""
        for role in (ROLE_COMPLAINT_ADMIN, ROLE_SUPER_ADMIN, ROLE_LEGACY_ADMIN):
            self._login_as(role, user_id=80)
            r_v = self.client.post("/admin/verify/101", follow_redirects=False)
            self.assertEqual(r_v.status_code, 302)
            self.assertIn("/admin/portal", r_v.headers.get("Location", ""))

            r_a = self.client.post("/admin/assign/101", data={"staff_id": "2"}, follow_redirects=False)
            self.assertEqual(r_a.status_code, 302)
            self.assertIn("/admin/portal", r_a.headers.get("Location", ""))

            r_csv = self.client.get("/admin/export-csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.content_type)
            self.assertIn("HBL-2026-AAA111", r_csv.get_data(as_text=True))

        self.db_writes.clear()
        for role in (ROLE_WASTE_ADMIN, ROLE_FIELD_OPS_ADMIN, ROLE_FLEET_ADMIN, ROLE_STAFF, ROLE_CITIZEN):
            self._login_as(role, user_id=81)
            r_v = self.client.post("/admin/verify/101", follow_redirects=False)
            self.assertEqual(r_v.status_code, 302)
            self.assertEqual(r_v.headers.get("Location"), "/")
            r_a = self.client.post("/admin/assign/101", data={"staff_id": "2"}, follow_redirects=False)
            self.assertEqual(r_a.status_code, 302)
            self.assertEqual(r_a.headers.get("Location"), "/")
            r_csv = self.client.get("/admin/export-csv", follow_redirects=False)
            self.assertEqual(r_csv.status_code, 302)
            self.assertEqual(r_csv.headers.get("Location"), "/")
        self.assertEqual(self.db_writes, [])

    # --------------------------------------------------------------------------
    # 5. Legacy Admin Compatibility & Non-Promotion + WebAuthn Admin Boundary
    # --------------------------------------------------------------------------
    def test_05_legacy_admin_compatibility_backup_portal_and_wildcard_removal(self) -> None:
        """Legacy admin preserves portal/backup/WebAuthn admin APIs without wildcard privilege promotion."""
        # Legacy admin accesses /admin/portal and /api/admin/webauthn/credentials
        self._login_as(ROLE_LEGACY_ADMIN, user_id=1)
        self.assertEqual(self.client.get("/admin/portal").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/webauthn/credentials").status_code, 200)
        with patch("app.backup_database", return_value="hubli_backup.sql"):
            r_bak = self.client.post("/admin/backup", follow_redirects=False)
            self.assertEqual(r_bak.status_code, 302)
            self.assertIn("/admin/portal", r_bak.headers.get("Location", ""))

        # Verify @role_required no longer grants wildcard bypass to legacy `admin`
        @flask_module.role_required(ROLE_SUPER_ADMIN)
        def _probe_super_only():
            return "SUPER_OK", 200

        with flask_module.app.test_request_context("/_test_super_admin_only_probe"):
            flask_module.session["user"] = {
                "user_id": 1,
                "username": "admin",
                "full_name": "Legacy Admin",
                "role": ROLE_LEGACY_ADMIN,
                "locality": "Hubballi",
            }
            denied_resp = _probe_super_only()
            self.assertEqual(denied_resp.status_code, 302)
            self.assertEqual(denied_resp.headers.get("Location"), "/")

        with flask_module.app.test_request_context("/_test_super_admin_only_probe"):
            flask_module.session["user"] = {
                "user_id": 2,
                "username": "super_admin_1",
                "full_name": "Super Admin",
                "role": ROLE_SUPER_ADMIN,
                "locality": "Hubballi",
            }
            self.assertEqual(_probe_super_only(), ("SUPER_OK", 200))

        # Super Admin preserves backup/portal cross-access while admin WebAuthn API stays legacy-only
        self._login_as(ROLE_SUPER_ADMIN, user_id=2)
        self.assertEqual(self.client.get("/admin/portal").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/webauthn/credentials").status_code, 403)

        # Department admins cannot access /admin/portal, /admin/backup, or admin WebAuthn APIs
        for dept_role in (ROLE_WASTE_ADMIN, ROLE_FIELD_OPS_ADMIN, ROLE_FLEET_ADMIN, ROLE_COMPLAINT_ADMIN):
            self._login_as(dept_role, user_id=30)
            self.assertEqual(self.client.get("/admin/portal", follow_redirects=False).status_code, 302)
            self.assertEqual(self.client.post("/admin/backup", follow_redirects=False).status_code, 302)
            self.assertEqual(self.client.get("/api/admin/webauthn/credentials").status_code, 403)

    # --------------------------------------------------------------------------
    # 6. Cross-Department Privacy & Intentional Public Endpoints Preserved
    # --------------------------------------------------------------------------
    def test_06_privacy_isolation_and_public_endpoints_preserved(self) -> None:
        """Public GET routes mask reporter/driver PII; unrelated dept admins also stay masked."""
        # Public /api/map-data and /vehicles remain accessible with masked PII
        r_veh = self.client.get("/vehicles")
        self.assertEqual(r_veh.status_code, 200)
        self.assertIn(b"98451*****", r_veh.data)
        self.assertNotIn(b"9845112233", r_veh.data)

        r_map = self.client.get("/api/map-data")
        self.assertEqual(r_map.status_code, 200)
        map_data = r_map.get_json()
        self.assertEqual(map_data["vehicles"][0]["driver_phone"], "98451*****")

        # waste_admin sees masked driver_phone on /api/map-data and /vehicles
        self._login_as(ROLE_WASTE_ADMIN, user_id=40)
        self.assertEqual(self.client.get("/api/map-data").get_json()["vehicles"][0]["driver_phone"], "98451*****")

        # fleet_admin sees unmasked driver_phone
        self._login_as(ROLE_FLEET_ADMIN, user_id=41)
        self.assertEqual(self.client.get("/api/map-data").get_json()["vehicles"][0]["driver_phone"], "9845112233")

        # Unauthenticated '/' shows public dashboard with guest login section; other public views stay HTTP 200
        self._logout_client()
        r_root = self.client.get("/", follow_redirects=False)
        self.assertEqual(r_root.status_code, 200)
        self.assertIn(b'id="dashboardLoginSection"', r_root.data)
        for pub_route in ("/smart-bins", "/monitoring", "/api/monitoring/alerts"):
            self.assertEqual(self.client.get(pub_route).status_code, 200)

        # Authenticated citizen opens dashboard '/' with HTTP 200
        self._login_as(ROLE_CITIZEN, user_id=42)
        self.assertEqual(self.client.get("/").status_code, 200)

    # --------------------------------------------------------------------------
    # 7. Session Validation & Public Citizen-Only Registration Preserved
    # --------------------------------------------------------------------------
    def test_07_expired_malformed_session_and_citizen_only_register(self) -> None:
        """Expired or malformed sessions are rejected; /register remains hardcoded to citizen."""
        # Expired session
        self._login_as(ROLE_WASTE_ADMIN, user_id=91, expired=True)
        self.assertEqual(self.client.get("/api/rfid/records").status_code, 401)

        # Malformed session missing integer user_id
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user"] = {"username": "forged", "role": ROLE_SUPER_ADMIN}
            sess["auth_issued_at"] = time.time()
            sess["last_activity_at"] = time.time()
        self.assertEqual(self.client.get("/api/waste-quantity/summary").status_code, 401)

        # Public registration attempts to escalate via forged role=super_admin -> forced to 'citizen'
        self._logout_client()
        self.db_writes.clear()
        r_reg = self.client.post(
            "/register",
            data={
                "full_name": "Escalation Tester",
                "username": "escalate_test",
                "email": "escalate@example.com",
                "phone": "9845000000",
                "locality": "Hubballi",
                "role": ROLE_SUPER_ADMIN,
                "password": "Password@123",
                "confirm_password": "Password@123",
            },
            follow_redirects=False,
        )
        self.assertEqual(r_reg.status_code, 302)
        user_inserts = [w for w in self.db_writes if "INSERT INTO users" in w[0]]
        self.assertEqual(len(user_inserts), 1)
        self.assertIn("'citizen'", user_inserts[0][0])


if __name__ == "__main__":
    unittest.main()
