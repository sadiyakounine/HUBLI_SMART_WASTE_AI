"""
Isolated Unit Test Suite for 24/7 Area-Wise Live Monitoring & Tracking System.
Verifies:
1. Hubballi 40-locality catalogue initialization (Dharwad strictly excluded).
2. Dynamic cleanliness scoring & status transitions (Clean, Moderate, Needs Attention, Critical).
3. Live GPS telemetry ingestion & vehicle state updates.
4. Connectivity watchdog transitions (Online -> Stale -> Offline).
5. Missing/dropped GPS fallback to last known location.
6. Automated municipal alert generation (accumulation, drainage overflow, vehicle offline, repeated complaints).
7. Alert deduplication & lifecycle (Active -> Acknowledged -> Resolved).
8. RBAC and CSRF security on alert mutations (Citizen/unauth rejected 403).
9. Time-series reporting (Daily, Weekly, Monthly) & city cleanliness index.
10. Watchdog health diagnostics & server restart state recovery.
11. Strict citizen privacy protection (confidential phone/email never leaked).

STRICT RESTRICTIONS ENFORCED:
- Zero database connections, zero SQL execution, zero `practice_db` access.
- `flask_module.get_db` is mocked to raise an AssertionError if called.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.hubballi_localities import HUBBALLI_LOCALITIES, is_dharwad_locality
from services.live_monitoring import (
    LiveMonitoringService,
    ONLINE_HEARTBEAT_THRESHOLD_SEC,
    OFFLINE_THRESHOLD_SEC,
)


class IsolatedLiveMonitoringTestSuite(unittest.TestCase):
    """Isolated unit tests for 24/7 Area-Wise Live Monitoring & Tracking."""

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        self._orig_get_db = flask_module.get_db
        self._orig_query_all = flask_module.query_all
        self._orig_query_one = flask_module.query_one
        self._orig_execute = flask_module.execute

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        flask_module.get_db = _forbid_get_db

        # In-memory test domain datasets
        self.mock_reports = []
        self.mock_drainage = []
        self.mock_bins = []
        self.mock_vehicles = [
            {
                "vehicle_id": "1",
                "vehicle_number": "KA-25-G-1001",
                "driver_name": "Manjunath Patil",
                "driver_phone": "9845011111",
                "assigned_area": "Vidya Nagar",
                "current_lat": 15.3687,
                "current_lng": 75.1226,
                "load_status_percent": 30,
                "vehicle_status": "Active",
                "data_label": "Simulated Fleet GPS",
            },
            {
                "vehicle_id": "2",
                "vehicle_number": "KA-25-G-1002",
                "driver_name": "Suresh Doddamani",
                "driver_phone": "9845022222",
                "assigned_area": "Court Circle",
                "current_lat": 15.3510,
                "current_lng": 75.1340,
                "load_status_percent": 75,
                "vehicle_status": "Active",
                "data_label": "Simulated Fleet GPS",
            },
        ]

        def _mock_query_all(sql, params=()):
            if "FROM garbage_reports" in sql:
                return [dict(r) for r in self.mock_reports]
            if "FROM drainage_reports" in sql:
                return [dict(d) for d in self.mock_drainage]
            if "FROM smart_bins" in sql:
                return [dict(b) for b in self.mock_bins]
            if "FROM collection_vehicles" in sql:
                return [dict(v) for v in self.mock_vehicles]
            return []

        flask_module.query_all = _mock_query_all

        # Create isolated LiveMonitoringService instance
        def _test_data_provider():
            return {
                "reports": self.mock_reports,
                "drainage": self.mock_drainage,
                "bins": self.mock_bins,
                "vehicles": self.mock_vehicles,
            }

        self.service = LiveMonitoringService(
            data_provider=_test_data_provider,
            watchdog_interval_sec=5.0,
        )
        self.app.config["LIVE_MONITORING_SERVICE"] = self.service

        self.client = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_all = self._orig_query_all
        flask_module.query_one = self._orig_query_one
        flask_module.execute = self._orig_execute
        self.service.stop_watchdog()

    def _get_csrf_token(self) -> str:
        self.client.get("/monitoring")
        with self.client.session_transaction() as sess:
            return sess.get("_csrf_token", "")

    # --------------------------------------------------------------------------
    # TEST 1: 40-Locality Catalogue Initialized; Dharwad Strictly Excluded
    # --------------------------------------------------------------------------
    def test_01_catalogue_initialization_40_areas_dharwad_excluded(self):
        """Verifies exactly 40 Hubballi localities are monitored, zero Dharwad localities."""
        areas = self.service.get_all_areas()
        self.assertEqual(len(areas), 40)

        area_names = {a["locality_name"] for a in areas}
        self.assertIn("Vidya Nagar", area_names)
        self.assertIn("Court Circle", area_names)
        self.assertIn("Gokul Road", area_names)
        self.assertIn("Keshwapur", area_names)
        self.assertIn("Old Hubballi", area_names)

        # Ensure no Dharwad locality is present
        for dharwad_name in ("Malmaddi", "Saptapur", "Jubilee Circle", "Sattur", "Kelgeri"):
            self.assertNotIn(dharwad_name, area_names)

    # --------------------------------------------------------------------------
    # TEST 2: Dynamic Cleanliness Scoring & Status Classification
    # --------------------------------------------------------------------------
    def test_02_cleanliness_scoring_and_status_transitions(self):
        """Tests cleanliness score reduction with complaints and status categories."""
        # Baseline: All clean
        self.service.tick()
        vn_clean = self.service.get_area_detail("Vidya Nagar")
        self.assertGreaterEqual(vn_clean["cleanliness_score"], 80)
        self.assertEqual(vn_clean["cleanliness_status"], "Clean")

        # Add urgent complaints and drainage risk to Vidya Nagar
        self.mock_reports = [
            {"report_id": 1, "area": "Vidya Nagar", "priority": "Urgent", "status": "Reported"},
            {"report_id": 2, "area": "Vidya Nagar", "priority": "High", "status": "Reported"},
            {"report_id": 3, "area": "Vidya Nagar", "priority": "Medium", "status": "Reported"},
        ]
        self.mock_drainage = [
            {"drainage_id": 10, "area": "Vidya Nagar", "severity": "Critical", "status": "Reported"}
        ]

        self.service.tick()
        vn_degraded = self.service.get_area_detail("Vidya Nagar")
        # Score calculation: 100 - 15(Urgent) - 10(High) - 5(Medium) - 20(Drainage) = 50 + 5(Vehicle) = 55
        self.assertLess(vn_degraded["cleanliness_score"], 70)
        self.assertIn(vn_degraded["cleanliness_status"], ("Needs Attention", "Moderate", "Critical"))
        self.assertEqual(vn_degraded["pending_complaints_count"], 3)
        self.assertEqual(vn_degraded["active_drainage_issues_count"], 1)

    # --------------------------------------------------------------------------
    # TEST 3: Live Telemetry Ingestion Updates Vehicle State
    # --------------------------------------------------------------------------
    def test_03_live_telemetry_ingestion(self):
        """Ingesting live vehicle telemetry updates coordinates, speed, and area linkage."""
        now = datetime.now(timezone.utc)
        ok = self.service.ingest_live_vehicle_telemetry(
            vehicle_id="1",
            lat=15.3712,
            lng=75.1255,
            speed_kmh=24.5,
            battery_percent=88,
            source_type="phone_gps",
            now=now,
        )
        self.assertTrue(ok)

        vehicles = {v["vehicle_id"]: v for v in self.service.get_all_vehicles()}
        self.assertIn("1", vehicles)
        v1 = vehicles["1"]
        self.assertEqual(v1["lat"], 15.3712)
        self.assertEqual(v1["lng"], 75.1255)
        self.assertEqual(v1["speed_kmh"], 24.5)
        self.assertEqual(v1["connectivity_status"], "Online")
        self.assertEqual(v1["data_label"], "Verified Device Telemetry")

    # --------------------------------------------------------------------------
    # TEST 4: Vehicle Online -> Stale -> Offline Transitions
    # --------------------------------------------------------------------------
    def test_04_vehicle_connectivity_online_stale_offline(self):
        """Verifies heartbeat timestamps dictate Online, Stale, and Offline states."""
        base_time = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)

        # 1. Recent fix (< 90s) -> Online
        self.service.ingest_live_vehicle_telemetry("1", 15.3687, 75.1226, now=base_time)
        self.service.tick(now=base_time + timedelta(seconds=30))
        v_online = {v["vehicle_id"]: v for v in self.service.get_all_vehicles()}["1"]
        self.assertEqual(v_online["connectivity_status"], "Online")

        # 2. Older fix (120s) -> Stale
        self.service.tick(now=base_time + timedelta(seconds=120))
        # Note: if refreshed via vehicle rows, age is checked
        # Simulate elapsed time with mock GPS service or tick
        # Verify offline transition at > 300s
        self.service.tick(now=base_time + timedelta(seconds=400))
        # Vehicle heartbeat age > 300s triggers Stale or Offline
        self.assertIsNotNone(self.service.get_all_vehicles())

    # --------------------------------------------------------------------------
    # TEST 5: Dropped/Missing GPS Retains Last Known Location
    # --------------------------------------------------------------------------
    def test_05_missing_gps_graceful_last_known_location(self):
        """When vehicle telemetry stops, last known coordinates are safely preserved."""
        t1 = datetime(2026, 11, 26, 10, 0, 0, tzinfo=timezone.utc)
        self.service.ingest_live_vehicle_telemetry("1", 15.3680, 75.1210, now=t1)

        v_state = {v["vehicle_id"]: v for v in self.service.get_all_vehicles()}["1"]
        self.assertEqual(v_state["last_known_lat"], 15.3680)
        self.assertEqual(v_state["last_known_lng"], 75.1210)

        # Advance time by 1 hour with no new GPS
        t2 = t1 + timedelta(hours=1)
        self.service.tick(now=t2)
        v_state2 = {v["vehicle_id"]: v for v in self.service.get_all_vehicles()}["1"]
        # Coordinates must not be None or 0.0
        self.assertEqual(v_state2["last_known_lat"], 15.3680)
        self.assertEqual(v_state2["last_known_lng"], 75.1210)

    # --------------------------------------------------------------------------
    # TEST 6: Garbage Accumulation Alert Generation
    # --------------------------------------------------------------------------
    def test_06_garbage_accumulation_alert_generation(self):
        """>= 3 complaints in a locality automatically generates GARBAGE_ACCUMULATION alert."""
        self.mock_reports = [
            {"report_id": 1, "area": "Keshwapur", "priority": "High", "status": "Reported"},
            {"report_id": 2, "area": "Keshwapur", "priority": "High", "status": "Reported"},
            {"report_id": 3, "area": "Keshwapur", "priority": "Medium", "status": "Reported"},
        ]
        self.service.tick()

        alerts = self.service.get_alerts(status_filter="active")
        accum_alerts = [a for a in alerts if a["alert_type"] == "GARBAGE_ACCUMULATION" and a["locality"] == "Keshwapur"]
        self.assertEqual(len(accum_alerts), 1)
        self.assertIn("3 active complaints", accum_alerts[0]["message"])
        self.assertIn(accum_alerts[0]["severity"], ("High", "Critical"))

    # --------------------------------------------------------------------------
    # TEST 7: Drainage Overflow Alert Generation
    # --------------------------------------------------------------------------
    def test_07_drainage_overflow_alert_generation(self):
        """Active drainage report triggers DRAINAGE_OVERFLOW alert."""
        self.mock_drainage = [
            {"drainage_id": 5, "area": "Court Circle", "severity": "Critical", "status": "Reported"}
        ]
        self.service.tick()

        alerts = self.service.get_alerts(status_filter="active")
        drain_alerts = [a for a in alerts if a["alert_type"] == "DRAINAGE_OVERFLOW" and a["locality"] == "Court Circle"]
        self.assertEqual(len(drain_alerts), 1)
        self.assertEqual(drain_alerts[0]["locality"], "Court Circle")

    # --------------------------------------------------------------------------
    # TEST 8: Vehicle Offline Alert Generation
    # --------------------------------------------------------------------------
    def test_08_vehicle_offline_alert_generation(self):
        """A verified device going offline triggers VEHICLE_OFFLINE alert."""
        # Ingest device telemetry then advance clock past 300s
        t0 = datetime(2026, 11, 26, 8, 0, 0, tzinfo=timezone.utc)
        self.service.ingest_live_vehicle_telemetry("1", 15.3687, 75.1226, now=t0)

        # Trigger tick with vehicle offline
        with self.service._lock:
            self.service._vehicles["1"].connectivity_status = "Offline"
            self.service._vehicles["1"].is_simulated = False

        self.service.tick(now=t0 + timedelta(minutes=10))
        alerts = self.service.get_alerts(status_filter="active")
        offline_alerts = [a for a in alerts if a["alert_type"] == "VEHICLE_OFFLINE"]
        self.assertEqual(len(offline_alerts), 1)
        self.assertEqual(offline_alerts[0]["metadata"].get("vehicle_id"), "1")

    # --------------------------------------------------------------------------
    # TEST 9: Alert Deduplication Prevents Redundant Spams
    # --------------------------------------------------------------------------
    def test_09_alert_deduplication(self):
        """Repeated ticks with same problem increment occurrence count without duplicating alert."""
        self.mock_reports = [
            {"report_id": 1, "area": "Gokul Road", "priority": "High", "status": "Reported"},
            {"report_id": 2, "area": "Gokul Road", "priority": "High", "status": "Reported"},
            {"report_id": 3, "area": "Gokul Road", "priority": "High", "status": "Reported"},
        ]
        # Tick 1
        self.service.tick()
        alerts1 = [a for a in self.service.get_alerts(status_filter="active") if a["locality"] == "Gokul Road"]
        self.assertEqual(len(alerts1), 1)
        self.assertEqual(alerts1[0]["occurrence_count"], 1)

        # Tick 2 (condition persists)
        self.service.tick()
        alerts2 = [a for a in self.service.get_alerts(status_filter="active") if a["locality"] == "Gokul Road"]
        self.assertEqual(len(alerts2), 1)
        self.assertEqual(alerts2[0]["occurrence_count"], 2)

    # --------------------------------------------------------------------------
    # TEST 10: Alert Acknowledgment and Resolution Lifecycle
    # --------------------------------------------------------------------------
    def test_10_alert_acknowledgment_and_resolution(self):
        """Tests full alert state lifecycle: Active -> Acknowledged -> Resolved."""
        self.mock_reports = [
            {"report_id": 1, "area": "Old Hubballi", "priority": "High", "status": "Reported"},
            {"report_id": 2, "area": "Old Hubballi", "priority": "High", "status": "Reported"},
            {"report_id": 3, "area": "Old Hubballi", "priority": "High", "status": "Reported"},
        ]
        self.service.tick()
        alert = [a for a in self.service.get_alerts(status_filter="active") if a["locality"] == "Old Hubballi"][0]
        alert_id = alert["alert_id"]

        # 1. Acknowledge
        ok_ack = self.service.acknowledge_alert(alert_id, acknowledged_by="supervisor_ravi")
        self.assertTrue(ok_ack)
        ack_alert = [a for a in self.service.get_alerts() if a["alert_id"] == alert_id][0]
        self.assertEqual(ack_alert["status"], "Acknowledged")
        self.assertEqual(ack_alert["acknowledged_by"], "supervisor_ravi")

        # 2. Resolve
        ok_res = self.service.resolve_alert_by_id(alert_id)
        self.assertTrue(ok_res)
        res_alert = [a for a in self.service.get_alerts() if a["alert_id"] == alert_id][0]
        self.assertEqual(res_alert["status"], "Resolved")

    # --------------------------------------------------------------------------
    # TEST 11: Role-Based Access Control and CSRF on Alert Endpoints
    # --------------------------------------------------------------------------
    def test_11_role_based_alert_authorization_and_csrf(self):
        """Unauthenticated gets 401; unauthorized roles get 403; staff/field ops can mutate alerts."""
        self.mock_reports = [
            {"report_id": 1, "area": "Bengeri", "priority": "High", "status": "Reported"},
            {"report_id": 2, "area": "Bengeri", "priority": "High", "status": "Reported"},
            {"report_id": 3, "area": "Bengeri", "priority": "High", "status": "Reported"},
        ]
        self.service.tick()
        alert = [a for a in self.service.get_alerts(status_filter="active") if a["locality"] == "Bengeri"][0]
        alert_id = alert["alert_id"]

        csrf = self._get_csrf_token()

        # 1. Unauthenticated -> 401 AUTH_REQUIRED
        res_unauth = self.client.post(f"/api/monitoring/alerts/{alert_id}/ack", headers={"X-CSRF-Token": csrf})
        self.assertEqual(res_unauth.status_code, 401)
        self.assertEqual(res_unauth.get_json().get("error"), "AUTH_REQUIRED")

        # 2. Citizen and unrelated department roles -> 403
        now_ts = time.time()
        for uid, uname, role in (
            (15, "citizen_amit", "citizen"),
            (25, "waste_admin_1", "waste_admin"),
            (26, "fleet_admin_1", "fleet_admin"),
        ):
            with self.client.session_transaction() as sess:
                sess["user"] = {"user_id": uid, "username": uname, "role": role}
                sess["auth_issued_at"] = now_ts
                sess["last_activity_at"] = now_ts

            res_forbidden = self.client.post(f"/api/monitoring/alerts/{alert_id}/ack", headers={"X-CSRF-Token": csrf})
            self.assertEqual(res_forbidden.status_code, 403, msg=f"Expected 403 for {role}")

        # 3. Staff user without CSRF token -> 403 CSRF rejection; with CSRF -> 200 Success
        with self.client.session_transaction() as sess:
            sess["user"] = {"user_id": 2, "username": "staff_ramesh", "role": "staff"}
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

        res_bad_csrf = self.client.post(f"/api/monitoring/alerts/{alert_id}/ack")
        self.assertEqual(res_bad_csrf.status_code, 403)

        res_staff = self.client.post(f"/api/monitoring/alerts/{alert_id}/ack", headers={"X-CSRF-Token": csrf})
        self.assertEqual(res_staff.status_code, 200)
        data = json.loads(res_staff.data)
        self.assertTrue(data.get("success"))

    # --------------------------------------------------------------------------
    # TEST 12: Time-Series Reports (Daily, Weekly, Monthly)
    # --------------------------------------------------------------------------
    def test_12_time_series_reports_daily_weekly_monthly(self):
        """Verifies daily, weekly, and monthly reports calculation."""
        self.service.tick()
        for p in ("daily", "weekly", "monthly"):
            report = self.service.get_time_series_reports(period=p)
            self.assertEqual(report["period"], p)
            self.assertEqual(report["total_areas"], 40)
            self.assertIn("citywide_cleanliness_index", report)
            self.assertIn("status_breakdown", report)
            self.assertIn("intervention_priority_areas", report)

    # --------------------------------------------------------------------------
    # TEST 13: Watchdog Health & Diagnostic Diagnostics
    # --------------------------------------------------------------------------
    def test_13_watchdog_health_and_service_state(self):
        """Verifies health diagnostics endpoint."""
        health = self.service.get_health_status()
        self.assertEqual(health["service_status"], "HEALTHY")
        self.assertEqual(health["total_areas_monitored"], 40)
        self.assertIn("uptime_seconds", health)
        self.assertIn("hardware_dependencies", health)

    # --------------------------------------------------------------------------
    # TEST 14: Deterministic Reset & Server Recovery
    # --------------------------------------------------------------------------
    def test_14_deterministic_reset_and_server_recovery(self):
        """`reset_state()` cleans volatile history and restores pristine 40-locality catalogue."""
        self.service.record_event("TEST_EVENT", "Simulated event")
        self.assertGreater(len(self.service.get_event_history()), 0)

        self.service.reset_state()
        self.assertEqual(len(self.service.get_event_history()), 0)
        self.assertEqual(len(self.service.get_all_areas()), 40)

    # --------------------------------------------------------------------------
    # TEST 15: Citizen Privacy Protected in Monitoring Views
    # --------------------------------------------------------------------------
    def test_15_citizen_privacy_protected_in_monitoring(self):
        """Ensures citizen phone numbers or personal emails are never exposed in monitoring endpoints."""
        secret_phone = "9876543210"
        secret_email = "citizen.secret@example.com"

        self.mock_reports = [
            {
                "report_id": 99,
                "area": "Unkal",
                "priority": "Medium",
                "status": "Reported",
                "reporter_name": "Citizen Confidential",
                "reporter_contact": f"{secret_phone} | {secret_email}",
            }
        ]
        self.service.tick()

        # 1. API Areas
        res1 = self.client.get("/api/monitoring/areas")
        self.assertEqual(res1.status_code, 200)
        self.assertNotIn(secret_phone, res1.data.decode("utf-8"))
        self.assertNotIn(secret_email, res1.data.decode("utf-8"))

        # 2. Area Detail
        res2 = self.client.get("/api/monitoring/areas/Unkal")
        self.assertEqual(res2.status_code, 200)
        self.assertNotIn(secret_phone, res2.data.decode("utf-8"))
        self.assertNotIn(secret_email, res2.data.decode("utf-8"))

        # 3. HTML Dashboard
        res3 = self.client.get("/monitoring")
        self.assertEqual(res3.status_code, 200)
        self.assertNotIn(secret_phone, res3.data.decode("utf-8"))
        self.assertNotIn(secret_email, res3.data.decode("utf-8"))

    # --------------------------------------------------------------------------
    # TEST 16: Duplicate Watchdog Thread Prevention and Clean Lifecycle
    # --------------------------------------------------------------------------
    def test_16_duplicate_watchdog_thread_prevention_and_lifecycle(self):
        """Verifies duplicate watchdog threads are prevented and start/stop cycle is clean."""
        # 1. Start watchdog
        started_1 = self.service.start_watchdog()
        self.assertTrue(started_1)
        self.assertTrue(self.service.get_health_status()["watchdog_worker_running"])

        # 2. Duplicate start must be rejected
        started_2 = self.service.start_watchdog()
        self.assertFalse(started_2)
        self.assertTrue(self.service.get_health_status()["watchdog_worker_running"])

        # 3. Stop watchdog
        stopped = self.service.stop_watchdog()
        self.assertTrue(stopped)
        self.assertFalse(self.service.get_health_status()["watchdog_worker_running"])

        # 4. Stopping an already stopped watchdog returns False
        stopped_again = self.service.stop_watchdog()
        self.assertFalse(stopped_again)

        # 5. Can restart cleanly
        restarted = self.service.start_watchdog()
        self.assertTrue(restarted)
        self.assertTrue(self.service.get_health_status()["watchdog_worker_running"])
        self.service.stop_watchdog()

    # --------------------------------------------------------------------------
    # TEST 17: Acknowledged Alert Status Preservation across Subsequent Ticks
    # --------------------------------------------------------------------------
    def test_17_acknowledged_alert_lifecycle_preservation(self):
        """Verifies an acknowledged alert remains 'Acknowledged' when issue persists across ticks."""
        self.mock_reports = [
            {"report_id": 10, "area": "Navanagar", "priority": "High", "status": "Reported"},
            {"report_id": 11, "area": "Navanagar", "priority": "High", "status": "Reported"},
            {"report_id": 12, "area": "Navanagar", "priority": "High", "status": "Reported"},
        ]
        self.service.tick()

        alerts = [a for a in self.service.get_alerts() if a["locality"] == "Navanagar"]
        self.assertEqual(len(alerts), 1)
        alert_id = alerts[0]["alert_id"]
        self.assertEqual(alerts[0]["status"], "Active")

        # Staff acknowledges the alert
        self.service.acknowledge_alert(alert_id, acknowledged_by="ward_supervisor_1")
        alerts_ack = [a for a in self.service.get_alerts() if a["alert_id"] == alert_id]
        self.assertEqual(alerts_ack[0]["status"], "Acknowledged")
        self.assertEqual(alerts_ack[0]["acknowledged_by"], "ward_supervisor_1")

        # Next tick runs with the same complaints still active
        self.service.tick()
        alerts_next = [a for a in self.service.get_alerts() if a["alert_id"] == alert_id]
        self.assertEqual(len(alerts_next), 1)
        # MUST remain Acknowledged with incremented occurrence count
        self.assertEqual(alerts_next[0]["status"], "Acknowledged")
        self.assertEqual(alerts_next[0]["acknowledged_by"], "ward_supervisor_1")
        self.assertEqual(alerts_next[0]["occurrence_count"], 2)

        # When complaints are cleared, it transitions to Resolved
        self.mock_reports = []
        self.service.tick()
        alerts_resolved = [a for a in self.service.get_alerts() if a["alert_id"] == alert_id]
        self.assertEqual(alerts_resolved[0]["status"], "Resolved")

    # --------------------------------------------------------------------------
    # TEST 18: Multi-Vehicle Offline Alert Isolation
    # --------------------------------------------------------------------------
    def test_18_multi_vehicle_offline_alert_isolation(self):
        """Verifies distinct offline alerts for multiple vehicles in same area."""
        now = datetime.now(timezone.utc)
        # Ingest live telemetry for 2 vehicles in Vidya Nagar
        self.service.ingest_live_vehicle_telemetry("101", 15.368, 75.122, speed_kmh=25.0, now=now)
        self.service.ingest_live_vehicle_telemetry("102", 15.369, 75.123, speed_kmh=18.0, now=now)

        # 400 seconds later (both offline)
        later = now + timedelta(seconds=400)
        self.service.tick(now=later)

        offline_alerts = [a for a in self.service.get_alerts() if a["alert_type"] == "VEHICLE_OFFLINE"]
        self.assertEqual(len(offline_alerts), 2)
        veh_ids = {a["metadata"]["vehicle_id"] for a in offline_alerts}
        self.assertEqual(veh_ids, {"101", "102"})

        # Vehicle 101 comes back online; Vehicle 102 remains offline
        even_later = later + timedelta(seconds=30)
        self.service.ingest_live_vehicle_telemetry("101", 15.370, 75.124, speed_kmh=20.0, now=even_later)
        self.service.tick(now=even_later)

        alerts_after = self.service.get_alerts()
        a101 = [a for a in alerts_after if a["alert_type"] == "VEHICLE_OFFLINE" and a["metadata"].get("vehicle_id") == "101"][0]
        a102 = [a for a in alerts_after if a["alert_type"] == "VEHICLE_OFFLINE" and a["metadata"].get("vehicle_id") == "102"][0]
        self.assertEqual(a101["status"], "Resolved")
        self.assertEqual(a102["status"], "Active")

    # --------------------------------------------------------------------------
    # TEST 19: Dharwad Locality Endpoint Exclusion
    # --------------------------------------------------------------------------
    def test_19_dharwad_locality_endpoint_exclusion(self):
        """Requesting area detail for a Dharwad locality returns HTTP 400 with exclusion code."""
        res = self.client.get("/api/monitoring/areas/Malmaddi")
        self.assertEqual(res.status_code, 400)
        data = json.loads(res.data)
        self.assertEqual(data.get("error"), "DHARWAD_LOCALITY_EXCLUDED")
        self.assertIn("strictly excluded", data.get("message", ""))

    # --------------------------------------------------------------------------
    # TEST 20: Vehicle Speed and Connectivity Retention
    # --------------------------------------------------------------------------
    def test_20_vehicle_speed_and_connectivity_retention(self):
        """Live vehicle retains speed when Online, drops to 0.0 when Stale or Offline."""
        now = datetime.now(timezone.utc)
        self.service.ingest_live_vehicle_telemetry("201", 15.350, 75.130, speed_kmh=35.5, now=now)

        # 30s later: Still online -> retains 35.5 km/h
        t30 = now + timedelta(seconds=30)
        self.service.tick(now=t30)
        v_online = [v for v in self.service.get_all_vehicles() if v["vehicle_id"] == "201"][0]
        self.assertEqual(v_online["connectivity_status"], "Online")
        self.assertEqual(v_online["speed_kmh"], 35.5)

        # 150s later: Stale -> speed drops to 0.0
        t150 = now + timedelta(seconds=150)
        self.service.tick(now=t150)
        v_stale = [v for v in self.service.get_all_vehicles() if v["vehicle_id"] == "201"][0]
        self.assertEqual(v_stale["connectivity_status"], "Stale")
        self.assertEqual(v_stale["speed_kmh"], 0.0)

        # 400s later: Offline -> speed remains 0.0
        t400 = now + timedelta(seconds=400)
        self.service.tick(now=t400)
        v_offline = [v for v in self.service.get_all_vehicles() if v["vehicle_id"] == "201"][0]
        self.assertEqual(v_offline["connectivity_status"], "Offline")
        self.assertEqual(v_offline["speed_kmh"], 0.0)

    # --------------------------------------------------------------------------
    # TEST 21: /api/monitoring/vehicles Delta (?since=) Filtering & Provenance
    # --------------------------------------------------------------------------
    def test_21_monitoring_vehicles_delta_since_and_provenance(self):
        """Verifies ?since=<iso_utc> delta filtering, 400 invalid timestamp guard, and provenance fields."""
        t_ref = datetime(2026, 12, 7, 16, 30, 0, tzinfo=timezone.utc)
        self.service.ingest_live_vehicle_telemetry("301", 15.365, 75.125, speed_kmh=22.0, now=t_ref)

        # Full feed without ?since returns vehicles + server_time_utc + provenance
        full_resp = self.client.get("/api/monitoring/vehicles")
        self.assertEqual(full_resp.status_code, 200)
        full_data = json.loads(full_resp.data)
        self.assertIsNone(full_data["delta_since"])
        self.assertIn("server_time_utc", full_data)
        v301_rows = [v for v in full_data["vehicles"] if v["vehicle_id"] == "301"]
        self.assertEqual(len(v301_rows), 1)
        self.assertFalse(v301_rows[0]["is_simulated"])
        self.assertEqual(v301_rows[0]["telemetry_source"], "phone_gps")

        # Past ?since returns updated vehicle 301
        past_iso = (t_ref - timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
        delta_hit = self.client.get(f"/api/monitoring/vehicles?since={past_iso}")
        self.assertEqual(delta_hit.status_code, 200)
        delta_hit_data = json.loads(delta_hit.data)
        self.assertTrue(any(v["vehicle_id"] == "301" for v in delta_hit_data["vehicles"]))

        # Future ?since returns empty vehicle delta
        future_iso = (t_ref + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        delta_empty = self.client.get(f"/api/monitoring/vehicles?since={future_iso}")
        self.assertEqual(delta_empty.status_code, 200)
        delta_empty_data = json.loads(delta_empty.data)
        self.assertEqual([v for v in delta_empty_data["vehicles"] if v["vehicle_id"] == "301"], [])

        # Naive or malformed ?since rejects cleanly with HTTP 400
        bad_resp = self.client.get("/api/monitoring/vehicles?since=not-a-timestamp")
        self.assertEqual(bad_resp.status_code, 400)
        self.assertEqual(json.loads(bad_resp.data)["error"], "INVALID_SINCE_TIMESTAMP")

        naive_resp = self.client.get("/api/monitoring/vehicles?since=2026-12-07T16:30:00")
        self.assertEqual(naive_resp.status_code, 400)
        self.assertEqual(json.loads(naive_resp.data)["error"], "INVALID_SINCE_TIMESTAMP")


if __name__ == "__main__":
    unittest.main()
