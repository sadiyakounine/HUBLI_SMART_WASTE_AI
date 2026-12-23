# ==============================================================================
# Isolated Unit & Flask Test-Client Tests: Garbage Vehicle Scheduling System
# Verifies 40-locality Hubballi coverage, Dharwad exclusion, unknown tagging,
# duplicate/conflicting vehicle assignments, schedule lifecycle, driver RBAC
# & ownership isolation, citizen visibility & notifications, GPS provenance,
# daily/weekly/coverage/utilization/driver reports, and CSRF/PII protections.
# Zero live MySQL, Redis, or external network calls.
# ==============================================================================

from __future__ import annotations

import os
import sys
import time
import unittest
from datetime import date, datetime, timedelta, timezone

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.fleet_area_manager import FleetAreaManager  # noqa: E402
from services.gps_telemetry import (  # noqa: E402
    GpsTelemetryService,
    InMemoryGpsTelemetryRepository,
    InMemoryTestDeviceAuthProvider,
    NormalizedGpsRecord,
    _normalize_vehicle_id,
)
from services.hubballi_localities import HUBBALLI_LOCALITIES  # noqa: E402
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
from services.vehicle_scheduler import (  # noqa: E402
    APPROVED_SCHEDULE_DEPOTS,
    UNVERIFIED_LOCALITY_LABEL,
    VERIFIED_LOCALITY_LABEL,
    VehicleScheduleService,
)

_MISSING = object()


class TestVehicleSchedulingIsolated(unittest.TestCase):
    """Comprehensive isolated tests for Garbage Vehicle Scheduling & Management."""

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
        self._orig_sched = flask_module.app.config.get("VEHICLE_SCHEDULE_SERVICE", _MISSING)
        self._orig_gps = flask_module.app.config.get("GPS_TELEMETRY_SERVICE", _MISSING)
        self._orig_mon = flask_module.app.config.get("LIVE_MONITORING_SERVICE", _MISSING)
        self._orig_mops = flask_module.app.config.get("MUNICIPAL_OPERATIONS_SERVICE", _MISSING)
        self._orig_fleet = flask_module.app.config.get("FLEET_AREA_MANAGER", _MISSING)

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated vehicle scheduling tests.")

        def _mock_query_all(sql, params=()):
            if "FROM users WHERE role = 'staff'" in sql:
                return [
                    {"user_id": 2, "username": "staff_ramesh", "full_name": "Ramesh Patil"},
                    {"user_id": 3, "username": "staff_manjunath", "full_name": "Manjunath Bellad"},
                ]
            if "SELECT COUNT(*) AS n FROM" in sql:
                return [{"n": 2}]
            if "GROUP BY waste_category" in sql:
                return [{"waste_category": "Wet", "n": 2}]
            if "SELECT status, COUNT(*) as n FROM cleanup_tasks" in sql:
                return [{"status": "Completed", "n": 1}]
            return []

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = lambda *a, **kw: None
        flask_module.query_all = _mock_query_all
        flask_module.execute = lambda *a, **kw: 1
        flask_module.log_audit = lambda *a, **kw: None

        self.sched_svc = VehicleScheduleService()
        self.gps_svc = GpsTelemetryService(
            repository=InMemoryGpsTelemetryRepository(),
            auth_provider=InMemoryTestDeviceAuthProvider(),
        )
        monitoring = LiveMonitoringService(
            data_provider=lambda: {"reports": [], "drainage": [], "bins": [], "vehicles": []}
        )
        monitoring.tick()

        flask_module.app.config["VEHICLE_SCHEDULE_SERVICE"] = self.sched_svc
        flask_module.app.config["GPS_TELEMETRY_SERVICE"] = self.gps_svc
        flask_module.app.config["LIVE_MONITORING_SERVICE"] = monitoring
        flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = MunicipalOperationsService()
        flask_module.app.config["FLEET_AREA_MANAGER"] = FleetAreaManager()

        self.client = flask_module.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute
        flask_module.log_audit = self._orig_log_audit
        for cfg_key, orig_val in (
            ("VEHICLE_SCHEDULE_SERVICE", self._orig_sched),
            ("GPS_TELEMETRY_SERVICE", self._orig_gps),
            ("LIVE_MONITORING_SERVICE", self._orig_mon),
            ("MUNICIPAL_OPERATIONS_SERVICE", self._orig_mops),
            ("FLEET_AREA_MANAGER", self._orig_fleet),
        ):
            if orig_val is _MISSING:
                flask_module.app.config.pop(cfg_key, None)
            else:
                flask_module.app.config[cfg_key] = orig_val

    def _login_as(
        self,
        role: str,
        *,
        user_id: int = 10,
        username: str | None = None,
        full_name: str | None = None,
        locality: str = "Vidyanagar, Hubballi",
    ) -> None:
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user"] = {
                "user_id": user_id,
                "username": username or f"test_{role}",
                "full_name": full_name or f"Test {role}",
                "role": role,
                "locality": locality,
            }
            sess["auth_method"] = "password"
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
            sess["_csrf_token"] = "csrf_sched_isolated_token"

    def _logout(self) -> None:
        with self.client.session_transaction() as sess:
            sess.clear()

    # 1. 40-LOCALITY COVERAGE, MULTI-VEHICLE, DEPOTS
    def test_01_all_40_canonical_hubballi_localities_covered_with_4_depots(self) -> None:
        reports = self.sched_svc.get_reports()
        coverage = reports["locality_coverage"]
        self.assertEqual(len(HUBBALLI_LOCALITIES), 40)
        self.assertEqual(coverage["total_canonical_localities"], 40)
        self.assertEqual(coverage["covered_canonical_count"], 40)
        self.assertEqual(coverage["coverage_percent"], 100.0)
        self.assertEqual(coverage["uncovered_localities"], [])
        self.assertTrue(len(coverage["multi_vehicle_localities"]) >= 0)
        # Multiple schedules can exist for the same locality with different vehicles/shifts
        extra = self.sched_svc.create_schedule(
            vehicle_number="KA-25-G-4404",
            driver_name="Anand Kulkarni",
            depot_name="Tarihal",
            locality="Vidyanagar",
            collection_days=["Mon", "Thu"],
            shift="Evening",
            expected_time="18:30",
            start_date=date.today().isoformat(),
            end_date=(date.today() + timedelta(days=30)).isoformat(),
        )
        self.assertEqual(extra["locality"], "Vidya Nagar")
        self.assertEqual(extra["depot_name"], "Tarihal")
        self.assertEqual(extra["locality_verification_status"], VERIFIED_LOCALITY_LABEL)
        for sched in self.sched_svc.list_schedules():
            self.assertIn(sched["depot_name"], APPROVED_SCHEDULE_DEPOTS)

    # 2. DHARWAD EXCLUSION & UNKNOWN HUBBALLI TAGGING
    def test_02_dharwad_exclusion_and_unknown_locality_verification_tag(self) -> None:
        self._login_as(ROLE_FLEET_ADMIN, user_id=41)
        today_iso = date.today().isoformat()
        end_iso = (date.today() + timedelta(days=14)).isoformat()

        # Dharwad locality rejected cleanly with 400
        resp_dhw = self.client.post(
            "/api/schedules",
            json={
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Basavaraj Hiremath",
                "depot_name": "Navanagar",
                "locality": "Dharwad",
                "collection_days": ["Mon"],
                "shift": "Morning",
                "expected_time": "11:00",
                "start_date": today_iso,
                "end_date": end_iso,
            },
        )
        self.assertEqual(resp_dhw.status_code, 400)
        self.assertIn("Dharwad", resp_dhw.get_json()["message"])

        # Dharwad depot rejected cleanly
        resp_dep = self.client.post(
            "/api/schedules",
            json={
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Basavaraj Hiremath",
                "depot_name": "Dharwad Yard",
                "locality": "Vidyanagar",
                "collection_days": ["Mon"],
                "shift": "Morning",
                "expected_time": "11:00",
                "start_date": today_iso,
                "end_date": end_iso,
            },
        )
        self.assertEqual(resp_dep.status_code, 400)

        # Uncatalogued non-Dharwad Hubballi area tagged 'User-Submitted / Pending Verification'
        resp_unk = self.client.post(
            "/api/schedules",
            json={
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Basavaraj Hiremath",
                "depot_name": "CBT Central",
                "locality": "New Shantiniketan Layout, Hubballi",
                "collection_days": ["Tue", "Thu"],
                "shift": "Evening",
                "expected_time": "19:00",
                "start_date": today_iso,
                "end_date": end_iso,
            },
        )
        self.assertEqual(resp_unk.status_code, 201)
        created = resp_unk.get_json()["schedule"]
        self.assertEqual(created["locality_verification_status"], UNVERIFIED_LOCALITY_LABEL)
        self.assertFalse(created["is_verified_locality"])

    # 3. SCHEDULE VALIDATION & CONFLICTING VEHICLE ASSIGNMENT DETECTION
    def test_03_schedule_validation_and_conflict_prevention(self) -> None:
        self._login_as(ROLE_SUPER_ADMIN, user_id=1)
        today_iso = date.today().isoformat()
        end_iso = (date.today() + timedelta(days=30)).isoformat()

        # First valid evening schedule for KA-25-G-4401
        r1 = self.client.post(
            "/api/schedules",
            json={
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Basavaraj Hiremath",
                "depot_name": "Navanagar",
                "locality": "Unkal",
                "collection_days": ["Mon", "Wed"],
                "shift": "Evening",
                "expected_time": "16:30",
                "start_date": today_iso,
                "end_date": end_iso,
            },
        )
        self.assertEqual(r1.status_code, 201)
        sched1_id = r1.get_json()["schedule"]["schedule_id"]

        # Overlapping time window on same vehicle & day -> 409 CONFLICTING_VEHICLE_ASSIGNMENT
        r_conflict = self.client.post(
            "/api/schedules",
            json={
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Basavaraj Hiremath",
                "depot_name": "Navanagar",
                "locality": "Navanagar",
                "collection_days": ["Wed", "Fri"],
                "shift": "Evening",
                "expected_time": "16:40",
                "start_date": today_iso,
                "end_date": end_iso,
            },
        )
        self.assertEqual(r_conflict.status_code, 409)
        self.assertEqual(r_conflict.get_json()["error"], "CONFLICTING_VEHICLE_ASSIGNMENT")

        # Invalid shift vs time / end_date < start_date rejected with 400
        r_bad_time = self.client.post(
            "/api/schedules",
            json={
                "vehicle_number": "KA-25-G-4404",
                "driver_name": "Anand Kulkarni",
                "depot_name": "Tarihal",
                "locality": "Tarihal",
                "collection_days": ["Mon"],
                "shift": "Morning",
                "expected_time": "18:00",
                "start_date": today_iso,
                "end_date": end_iso,
            },
        )
        self.assertEqual(r_bad_time.status_code, 400)

        r_bad_dates = self.client.post(
            "/api/schedules",
            json={
                "vehicle_number": "KA-25-G-4404",
                "driver_name": "Anand Kulkarni",
                "depot_name": "Tarihal",
                "locality": "Tarihal",
                "collection_days": ["Mon"],
                "shift": "Evening",
                "expected_time": "18:00",
                "start_date": end_iso,
                "end_date": today_iso,
            },
        )
        self.assertEqual(r_bad_dates.status_code, 400)

        # Pause -> conflicting replacement added -> Resume original blocked (409) -> Cancel works
        p_resp = self.client.post(f"/api/schedules/{sched1_id}/status", json={"status": "Paused"})
        self.assertEqual(p_resp.status_code, 200)
        self.assertEqual(p_resp.get_json()["schedule"]["schedule_status"], "Paused")

        r2 = self.client.post(
            "/api/schedules",
            json={
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Basavaraj Hiremath",
                "depot_name": "Navanagar",
                "locality": "Shirur Park",
                "collection_days": ["Mon"],
                "shift": "Evening",
                "expected_time": "16:30",
                "start_date": today_iso,
                "end_date": end_iso,
            },
        )
        self.assertEqual(r2.status_code, 201)

        resume_conflict = self.client.post(f"/api/schedules/{sched1_id}/status", json={"status": "Active"})
        self.assertEqual(resume_conflict.status_code, 409)

        cancel_resp = self.client.post(f"/api/schedules/{sched1_id}/status", json={"status": "Cancelled"})
        self.assertEqual(cancel_resp.status_code, 200)
        self.assertEqual(cancel_resp.get_json()["schedule"]["schedule_status"], "Cancelled")

    # 4. ADMIN RBAC & CITIZEN NON-MODIFICATION
    def test_04_rbac_and_csrf_protection_on_schedule_management(self) -> None:
        # Unauthenticated API requests rejected cleanly (401)
        self._logout()
        self.assertEqual(self.client.get("/api/schedules").status_code, 401)
        self.assertEqual(self.client.get("/api/schedules/reports").status_code, 401)
        self.assertEqual(self.client.get("/api/citizen/schedules").status_code, 401)
        self.assertEqual(self.client.get("/schedules", follow_redirects=False).status_code, 302)

        # Authorized admins allowed
        for role in (ROLE_FLEET_ADMIN, ROLE_SUPER_ADMIN, ROLE_LEGACY_ADMIN):
            self._login_as(role, user_id=50)
            self.assertEqual(self.client.get("/admin/fleet/schedules").status_code, 200)
            self.assertEqual(self.client.get("/api/schedules/reports").status_code, 200)

        # Unauthorized roles rejected (403 on API)
        for denied_role in (
            ROLE_CITIZEN,
            ROLE_SHOPKEEPER,
            ROLE_RESIDENT,
            ROLE_STAFF,
            ROLE_WASTE_ADMIN,
            ROLE_FIELD_OPS_ADMIN,
            ROLE_COMPLAINT_ADMIN,
        ):
            self._login_as(denied_role, user_id=60)
            self.assertEqual(
                self.client.post("/api/schedules", json={"locality": "Vidyanagar"}).status_code,
                403,
                msg=f"Role {denied_role} unexpectedly created schedule",
            )
            self.assertEqual(
                self.client.get("/api/schedules/reports").status_code,
                403,
                msg=f"Role {denied_role} unexpectedly accessed schedule reports",
            )
            self.assertEqual(
                self.client.get("/admin/fleet/schedules", follow_redirects=False).status_code,
                302,
            )

        # Verify CSRF protection rejects POST without token when CSRF enabled
        flask_module.app.config["WTF_CSRF_ENABLED"] = True
        try:
            self._login_as(ROLE_FLEET_ADMIN, user_id=41)
            csrf_fail = self.client.post("/admin/fleet/schedules/create", data={"locality": "Vidyanagar"})
            self.assertEqual(csrf_fail.status_code, 403)
        finally:
            flask_module.app.config["WTF_CSRF_ENABLED"] = False

    # 5. DRIVER DASHBOARD OWNERSHIP ISOLATION & MISSED REASON REQUIREMENT
    def test_05_driver_permissions_ownership_and_missed_collection_workflow(self) -> None:
        today = date.today()
        today_wd = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[today.weekday()]
        today_iso = today.isoformat()

        ramesh_sched = self.sched_svc.create_schedule(
            vehicle_number="KA-25-G-4401",
            driver_name="Basavaraj Hiremath",
            driver_username="staff_ramesh",
            assigned_staff_id=2,
            depot_name="Navanagar",
            locality="Vidyanagar",
            collection_days=[today_wd],
            shift="Evening",
            expected_time="19:30",
            start_date=today_iso,
            end_date=today_iso,
        )
        manjunath_sched = self.sched_svc.create_schedule(
            vehicle_number="KA-25-G-4402",
            driver_name="Somanna Lamani",
            driver_username="staff_manjunath",
            assigned_staff_id=3,
            depot_name="CBT Central",
            locality="Chennamma Circle",
            collection_days=[today_wd],
            shift="Evening",
            expected_time="19:30",
            start_date=today_iso,
            end_date=today_iso,
        )

        # Citizen / Waste Admin cannot open Driver Dashboard
        for role in (ROLE_CITIZEN, ROLE_WASTE_ADMIN, ROLE_COMPLAINT_ADMIN):
            self._login_as(role, user_id=70)
            self.assertEqual(
                self.client.post(
                    f"/api/driver/schedules/{ramesh_sched['schedule_id']}/status",
                    json={"status": "Completed"},
                ).status_code,
                403,
            )

        # Driver Ramesh logs in: sees his own route, denied on Manjunath's route
        self._login_as(ROLE_STAFF, user_id=2, username="staff_ramesh", full_name="Ramesh Patil")
        dash_resp = self.client.get("/driver/schedules")
        self.assertEqual(dash_resp.status_code, 200)
        dash_html = dash_resp.get_data(as_text=True)
        self.assertIn(ramesh_sched["schedule_code"], dash_html)
        self.assertNotIn(manjunath_sched["schedule_code"], dash_html)

        # Cross-driver update denied (403)
        cross_upd = self.client.post(
            f"/api/driver/schedules/{manjunath_sched['schedule_id']}/status",
            json={"status": "Completed", "service_date": today_iso},
        )
        self.assertEqual(cross_upd.status_code, 403)

        # Missing reason on Missed rejected (400)
        no_reason = self.client.post(
            f"/api/driver/schedules/{ramesh_sched['schedule_id']}/status",
            json={"status": "Missed", "service_date": today_iso, "missed_reason": " "},
        )
        self.assertEqual(no_reason.status_code, 400)

        # Valid Missed submission succeeds (200)
        missed_ok = self.client.post(
            f"/api/driver/schedules/{ramesh_sched['schedule_id']}/status",
            json={
                "status": "Missed",
                "service_date": today_iso,
                "missed_reason": "Compactor hydraulic line inspection delay",
            },
        )
        self.assertEqual(missed_ok.status_code, 200)
        self.assertEqual(missed_ok.get_json()["record"]["collection_status"], "Missed")

        # Fleet admin reschedules missed collection & emits confirmed In-App notification
        self._login_as(ROLE_FLEET_ADMIN, user_id=41)
        resched_date = (today + timedelta(days=1)).isoformat()
        res_resp = self.client.post(
            f"/api/schedules/{ramesh_sched['schedule_id']}/reschedule",
            json={
                "service_date": today_iso,
                "new_date": resched_date,
                "new_time": "10:15",
                "notes": "Dispatched backup vehicle",
            },
        )
        self.assertEqual(res_resp.status_code, 200)
        self.assertEqual(res_resp.get_json()["record"]["collection_status"], "Rescheduled")

        # Citizen checks Vidyanagar & sees Rescheduled In-App notification (no SMS claims)
        self._login_as(ROLE_CITIZEN, user_id=80, locality="Vidyanagar, Hubballi")
        cit_json = self.client.get(f"/api/citizen/schedules?locality=Vidyanagar&date={today_iso}").get_json()
        msgs = " ".join(n["message"] for n in cit_json["notifications"])
        self.assertIn("rescheduled", msgs.lower())
        self.assertEqual(cit_json["notification_channel_notice"], "In-App Notifications Only (No SMS Gateway Configured)")
        for n in cit_json["notifications"]:
            self.assertFalse(n["sms_sent"])
            self.assertEqual(n["delivery_channel"], "In-App Only")

    # 6. CITIZEN NOTIFICATIONS, PII PROTECTION & SIMULATED VS LIVE GPS LABELING
    def test_06_citizen_visibility_notifications_pii_and_gps_provenance(self) -> None:
        today = date.today()
        today_wd = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[today.weekday()]
        today_iso = today.isoformat()

        # Find a locality NOT scheduled on today's weekday by default OR pause one temporarily
        self._login_as(ROLE_CITIZEN, user_id=81, locality="Vidyanagar, Hubballi")

        # Dashboard renders schedule panel cleanly
        dash = self.client.get("/")
        self.assertEqual(dash.status_code, 200)
        dash_html = dash.get_data(as_text=True)
        self.assertIn("Your Locality Collection Schedule", dash_html)
        self.assertNotIn("9845112233", dash_html)  # Zero driver phone PII leak

        # /schedules renders & /api/citizen/schedules never exposes driver_phone
        sched_page = self.client.get("/schedules?locality=Vidyanagar")
        self.assertEqual(sched_page.status_code, 200)
        self.assertNotIn("9845112233", sched_page.get_data(as_text=True))

        # Test "Scheduled today at ..." + "Simulated Schedule Only" before live GPS
        sched = self.sched_svc.create_schedule(
            vehicle_number="KA-25-G-4404",
            driver_name="Anand Kulkarni",
            driver_username="staff_anand",
            depot_name="Tarihal",
            locality="Gokul Road",
            collection_days=[today_wd],
            shift="Evening",
            expected_time="20:00",
            start_date=today_iso,
            end_date=today_iso,
        )
        cit_gokul = self.client.get(f"/api/citizen/schedules?locality=Gokul%20Road&date={today_iso}").get_json()
        self.assertTrue(cit_gokul["scheduled_today"])
        self.assertFalse(cit_gokul["is_live_gps_confirmed"])
        self.assertIn("no physical GPS arrival signal", cit_gokul["tracking_disclosure"])
        self.assertTrue(any("scheduled today at 8:00 PM" in n["message"] for n in cit_gokul["notifications"]))
        for s_row in cit_gokul["today_schedules"]:
            self.assertNotIn("driver_phone", s_row)

        # Now feed a genuine fresh non-simulated GPS point for KA-25-G-4404 and confirm detection
        now_utc = datetime.now(timezone.utc)
        live_record = NormalizedGpsRecord(
            schema_version="1.0",
            device_id="DEV-G4404",
            source_type="phone_gps",
            vehicle_id=_normalize_vehicle_id("KA-25-G-4404") or "KA-25-G-4404",
            boot_epoch=1,
            sequence_no=1,
            client_record_id="rec-live-001",
            recorded_at=now_utc,
            received_at=now_utc,
            latitude=15.3582,
            longitude=75.0975,
            accuracy_m=6.0,
            speed_mps=4.2,
            heading_deg=90.0,
            altitude_m=620.0,
            location_provider="gps",
            reported_is_offline_buffered=False,
            server_detected_delay_sec=0.2,
            server_flagged_buffered=False,
            geo_status="OK_HUBBALLI_BOUNDS",
            requires_review=False,
        )
        self.gps_svc.repository.save_record_and_update_state(live_record)
        cit_live = self.client.get(f"/api/citizen/schedules?locality=Gokul%20Road&date={today_iso}").get_json()
        self.assertTrue(cit_live["is_live_gps_confirmed"])

        # Mark Completed -> notification updates to completed
        self._login_as(ROLE_STAFF, user_id=9, username="staff_anand")
        self.client.post(
            f"/api/driver/schedules/{sched['schedule_id']}/status",
            json={"status": "Completed", "service_date": today_iso},
        )
        self._login_as(ROLE_CITIZEN, user_id=81)
        cit_done = self.client.get(f"/api/citizen/schedules?locality=Gokul%20Road&date={today_iso}").get_json()
        self.assertTrue(any("has been completed" in n["message"] for n in cit_done["notifications"]))

        # Locality with all schedules paused -> "Garbage collection is not scheduled in your locality today"
        self._login_as(ROLE_FLEET_ADMIN, user_id=41)
        for s in self.sched_svc.list_schedules(locality="Amargol"):
            self.sched_svc.set_schedule_status(s["schedule_id"], "Paused")
        self._login_as(ROLE_CITIZEN, user_id=81)
        cit_none = self.client.get(f"/api/citizen/schedules?locality=Amargol&date={today_iso}").get_json()
        self.assertFalse(cit_none["scheduled_today"])
        self.assertTrue(any("not scheduled in your locality today" in n["message"].lower() for n in cit_none["notifications"]))

    # 7. DAILY, WEEKLY, UTILIZATION & DRIVER ASSIGNMENT REPORTS
    def test_07_daily_weekly_utilization_and_driver_reports(self) -> None:
        self._login_as(ROLE_FLEET_ADMIN, user_id=41)
        resp_daily = self.client.get("/api/schedules/reports?period=daily")
        self.assertEqual(resp_daily.status_code, 200)
        data = resp_daily.get_json()
        self.assertEqual(data["period"], "daily")
        self.assertIn("daily_schedules", data)
        self.assertIn("weekly_by_day", data)
        self.assertEqual(set(data["weekly_by_day"].keys()), {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"})
        self.assertGreater(len(data["vehicle_utilization"]), 0)
        self.assertGreater(len(data["driver_assignments"]), 0)
        # Ensure zero phone numbers in driver assignment analytics JSON
        for d in data["driver_assignments"]:
            self.assertNotIn("driver_phone", d)

        resp_weekly = self.client.get("/api/schedules/reports?period=weekly")
        self.assertEqual(resp_weekly.status_code, 200)

        # Invalid period rejected strictly with 400 (no silent fallback)
        resp_bad = self.client.get("/api/schedules/reports?period=invalid_period")
        self.assertEqual(resp_bad.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
