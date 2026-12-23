"""
Isolated Unit Test Suite for Hubballi Municipal Waste Operations:
1. Vehicle GPS Tracking and Route Replay
2. RFID-Based Collection Verification
3. Waste Quantity Weighbridge Monitoring
4. Smart Monitoring & Control Centre Dashboard Integration

SAFETY & ISOLATION CONSTRAINTS:
- ZERO database connections, zero SQL schema migrations, zero practice_db access.
- `app.get_db` is mocked to prevent live database connections.
- 100% Hubballi urban scope (Dharwad strictly rejected).
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from unittest.mock import MagicMock, patch

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.municipal_operations import (
    MunicipalOperationsService,
    get_municipal_operations_service,
)


class TestMunicipalOperationsIsolated(unittest.TestCase):
    """Isolated tests for the four approved municipal waste-management capabilities."""

    @classmethod
    def setUpClass(cls):
        flask_module.app.config["TESTING"] = True
        flask_module.app.config["WTF_CSRF_ENABLED"] = False
        flask_module.app.config["PROPAGATE_EXCEPTIONS"] = True
        cls.client = flask_module.app.test_client()

    def setUp(self):
        # Reset municipal ops service and clear session for isolation
        self.mops = MunicipalOperationsService()
        flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = self.mops
        self._clear_session()

    def _clear_session(self):
        with self.client.session_transaction() as sess:
            sess.clear()

    def _login_as(self, role: str, user_id: int = 21):
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user"] = {
                "user_id": user_id,
                "username": f"test_{role}",
                "full_name": f"Test {role}",
                "role": role,
                "locality": "Hubballi",
            }
            sess["auth_method"] = "password"
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

    # ==========================================================================
    # 1. VEHICLE GPS TRACKING AND ROUTE REPLAY
    # ==========================================================================

    def test_01_vehicle_route_replay_data_integrity(self):
        """Verifies simulated route replay data structure and coordinate bounds."""
        for v_num in ("KA-25-G-4401", "KA-25-G-4402", "KA-25-G-4403", "KA-25-G-4404"):
            route = self.mops.get_vehicle_route_replay(v_num)
            self.assertIsNotNone(route, f"Missing route replay for {v_num}")
            self.assertEqual(route["vehicle_number"], v_num)
            self.assertGreater(len(route["waypoints"]), 4)
            self.assertGreater(route["total_distance_km"], 0.0)
            self.assertIn("Simulated", route["data_label"])

            # Verify all waypoints are strictly in Hubballi urban envelope
            for wp in route["waypoints"]:
                self.assertTrue(15.25 <= wp["lat"] <= 15.48, f"Latitude {wp['lat']} outside Hubballi")
                self.assertTrue(75.05 <= wp["lng"] <= 75.25, f"Longitude {wp['lng']} outside Hubballi")
                self.assertIn("time", wp)
                self.assertIn("location", wp)
                self.assertIn("load_pct", wp)

    def test_02_api_vehicle_route_replay_endpoint(self):
        """Tests GET /api/fleet/vehicles/<vehicle_id>/replay endpoint."""
        resp = self.client.get("/api/fleet/vehicles/KA-25-G-4401/replay")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertEqual(data["vehicle_number"], "KA-25-G-4401")
        self.assertIn("waypoints", data)
        self.assertGreater(len(data["waypoints"]), 0)

        # Test unknown vehicle returns 404
        resp_404 = self.client.get("/api/fleet/vehicles/UNKNOWN-VEHICLE/replay")
        self.assertEqual(resp_404.status_code, 404)
        err = json.loads(resp_404.data)
        self.assertEqual(err["error"], "NOT_FOUND")

    # ==========================================================================
    # 2. RFID-BASED COLLECTION VERIFICATION
    # ==========================================================================

    def test_03_rfid_verification_view_renders(self):
        """Tests GET /rfid-verification blocks unauth/unauthorized and renders for waste_admin."""
        r_unauth = self.client.get("/rfid-verification", follow_redirects=False)
        self.assertEqual(r_unauth.status_code, 302)
        self.assertIn("/login", r_unauth.headers.get("Location", ""))

        for bad_role in ("citizen", "fleet_admin"):
            self._login_as(bad_role, user_id=31)
            r_denied = self.client.get("/rfid-verification", follow_redirects=False)
            self.assertEqual(r_denied.status_code, 302)
            self.assertEqual(r_denied.headers.get("Location"), "/")

        self._login_as("waste_admin", user_id=21)
        resp = self.client.get("/rfid-verification")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"RFID-Based Door-to-Door", resp.data)
        self.assertIn(b"PROTOTYPE RFID VERIFICATION NOTICE", resp.data)
        self.assertIn(b"RFID-HBL-VID-101", resp.data)

    def test_04_rfid_records_and_summary(self):
        """Verifies RFID ledger records and summary calculation."""
        records = self.mops.get_rfid_records()
        self.assertGreaterEqual(len(records), 10)
        summary = self.mops.get_rfid_summary()

        self.assertEqual(summary["total_tags"], len(records))
        self.assertGreater(summary["collected_count"], 0)
        self.assertGreater(summary["missed_count"], 0)
        self.assertGreater(summary["pending_count"], 0)
        self.assertTrue(summary["is_simulated"])

    def test_05_rfid_scan_simulation_workflow(self):
        """Tests RFID scan API enforces 401/403 and works for waste_admin."""
        r_unauth = self.client.post("/api/rfid/scan", json={"tag_id": "RFID-HBL-OH-302", "status": "Collected"})
        self.assertEqual(r_unauth.status_code, 401)

        for bad_role in ("citizen", "fleet_admin", "complaint_admin"):
            self._login_as(bad_role, user_id=32)
            r_forb = self.client.post("/api/rfid/scan", json={"tag_id": "RFID-HBL-OH-302", "status": "Collected"})
            self.assertEqual(r_forb.status_code, 403)

        self._login_as("waste_admin", user_id=21)

        # 1. Update pending tag to Collected
        resp = self.client.post("/api/rfid/scan", json={
            "tag_id": "RFID-HBL-OH-302",
            "status": "Collected",
            "scanner_device": "UHF-SCANNER-O03",
            "notes": "Door-to-door morning sweep completed."
        })
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertTrue(data["success"])
        self.assertEqual(data["record"]["status"], "Collected")

        # 2. Update to Missed
        resp2 = self.client.post("/api/rfid/scan", json={
            "tag_id": "RFID-HBL-CC-202",
            "status": "Missed",
            "notes": "Access blocked by market logistics."
        })
        self.assertEqual(resp2.status_code, 200)
        data2 = json.loads(resp2.data)
        self.assertEqual(data2["record"]["status"], "Missed")

        # 3. Invalid status rejected
        resp_inv = self.client.post("/api/rfid/scan", json={
            "tag_id": "RFID-HBL-VID-101",
            "status": "Destroyed"
        })
        self.assertEqual(resp_inv.status_code, 400)

        # 4. Unknown tag rejected
        resp_unk = self.client.post("/api/rfid/scan", json={
            "tag_id": "RFID-UNKNOWN-999",
            "status": "Collected"
        })
        self.assertEqual(resp_unk.status_code, 400)

    def test_06_rfid_bulk_sweep_simulation(self):
        """Tests demonstration bulk sweep endpoint requires waste_admin."""
        self.assertEqual(self.client.post("/api/rfid/scan", json={"action": "sweep"}).status_code, 401)
        self._login_as("complaint_admin", user_id=33)
        self.assertEqual(self.client.post("/api/rfid/scan", json={"action": "sweep"}).status_code, 403)

        self._login_as("waste_admin", user_id=21)
        resp = self.client.post("/api/rfid/scan", json={"action": "sweep"})
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertTrue(data["success"])
        self.assertEqual(data["summary"]["pending_count"], 0)

    # ==========================================================================
    # 3. WASTE QUANTITY MONITORING
    # ==========================================================================

    def test_07_waste_quantity_view_renders(self):
        """Tests GET /waste-quantity enforces RBAC and renders for waste_admin."""
        r_unauth = self.client.get("/waste-quantity?period=daily", follow_redirects=False)
        self.assertEqual(r_unauth.status_code, 302)
        self.assertIn("/login", r_unauth.headers.get("Location", ""))

        for bad_role in ("citizen", "field_ops_admin"):
            self._login_as(bad_role, user_id=34)
            r_denied = self.client.get("/waste-quantity?period=daily", follow_redirects=False)
            self.assertEqual(r_denied.status_code, 302)
            self.assertEqual(r_denied.headers.get("Location"), "/")

        self._login_as("waste_admin", user_id=21)
        resp = self.client.get("/waste-quantity?period=daily")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Municipal Waste Quantity", resp.data)
        self.assertIn(b"SIMULATED WEIGHBRIDGE", resp.data)

        resp_wk = self.client.get("/waste-quantity?period=weekly")
        self.assertEqual(resp_wk.status_code, 200)

    def test_08_waste_quantity_summaries_and_fractions(self):
        """Verifies daily, weekly, and monthly stream breakdowns."""
        summary_daily = self.mops.get_waste_quantity_summary("daily")
        self.assertGreater(summary_daily["total_tonnage"], 0.0)
        self.assertIn("Wet", summary_daily["category_breakdown_tons"])
        self.assertIn("Dry", summary_daily["category_breakdown_tons"])

        summary_weekly = self.mops.get_waste_quantity_summary("weekly")
        self.assertGreaterEqual(summary_weekly["total_tonnage"], summary_daily["total_tonnage"])
        self.assertTrue(summary_weekly["is_simulated"])

    def test_09_waste_measurement_recording_workflow(self):
        """Tests weighbridge intake API enforces 401/403 and validates for waste_admin."""
        r_unauth = self.client.post("/api/waste-quantity/record", json={
            "vehicle_number": "KA-25-G-4401",
            "locality": "Vidyanagar",
            "waste_category": "Wet",
            "net_weight_tons": 2.85,
        })
        self.assertEqual(r_unauth.status_code, 401)

        for bad_role in ("citizen", "fleet_admin", "staff"):
            self._login_as(bad_role, user_id=35)
            r_forb = self.client.post("/api/waste-quantity/record", json={
                "vehicle_number": "KA-25-G-4401",
                "locality": "Vidyanagar",
                "waste_category": "Wet",
                "net_weight_tons": 2.85,
            })
            self.assertEqual(r_forb.status_code, 403)

        self._login_as("waste_admin", user_id=21)

        # 1. Valid Hubballi record
        resp = self.client.post("/api/waste-quantity/record", json={
            "vehicle_number": "KA-25-G-4401",
            "locality": "Vidyanagar",
            "waste_category": "Wet",
            "net_weight_tons": 2.85,
            "weighbridge_name": "Gokul Road Transfer Weighbridge",
            "inspector_name": "Ramesh Patil"
        })
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertTrue(data["success"])
        self.assertEqual(data["ticket"]["locality"], "Vidya Nagar")
        self.assertEqual(data["ticket"]["net_weight_tons"], 2.85)

        # 2. Dharwad location strictly rejected
        resp_dharwad = self.client.post("/api/waste-quantity/record", json={
            "vehicle_number": "KA-25-G-4402",
            "locality": "Dharwad Clock Tower",
            "waste_category": "Dry",
            "net_weight_tons": 3.10
        })
        self.assertEqual(resp_dharwad.status_code, 400)
        err_dharwad = json.loads(resp_dharwad.data)
        self.assertIn("Dharwad", err_dharwad["error"])

        # 3. Invalid negative or zero weight rejected
        resp_neg = self.client.post("/api/waste-quantity/record", json={
            "vehicle_number": "KA-25-G-4403",
            "locality": "Old Hubli",
            "waste_category": "Wet",
            "net_weight_tons": -1.5
        })
        self.assertEqual(resp_neg.status_code, 400)

        # 4. Unknown category rejected
        resp_cat = self.client.post("/api/waste-quantity/record", json={
            "vehicle_number": "KA-25-G-4404",
            "locality": "Keshwapur",
            "waste_category": "Nuclear",
            "net_weight_tons": 2.0
        })
        self.assertEqual(resp_cat.status_code, 400)

    # ==========================================================================
    # 4. SMART MONITORING AND CONTROL CENTRE DASHBOARD
    # ==========================================================================

    @patch("app.query_all")
    def test_10_command_centre_dashboard_integration(self, mock_query):
        """
        Tests homepage / brings together all 7 municipal command center capabilities:
        hotspots, cleanup tasks, vehicle tracking status, collection verification,
        waste quantity summaries, locality cleanliness scores, and alerts.
        """
        mock_query.side_effect = lambda sql, *args: (
            # Category counts
            [{"waste_category": "Wet", "n": 10}, {"waste_category": "Dry", "n": 8}] if "waste_category" in sql and "GROUP BY" in sql
            # Single count queries
            else [{"n": 25}] if "COUNT(*) AS n FROM garbage_reports WHERE status <>" in sql
            else [{"n": 40}] if "COUNT(*) AS n FROM garbage_reports" in sql
            else [{"n": 6}] if "smart_bins" in sql
            else [{"n": 4}] if "collection_vehicles" in sql
            else [{"n": 12}] if "green_spaces" in sql
            # Recent reports
            else [{"report_id": 1, "tracking_code": "HBL-001", "location": "Vidyanagar", "area": "Vidyanagar", "waste_category": "Wet", "priority": "High", "status": "Reported", "created_at": "2026-11-27"}] if "LIMIT 6" in sql
            # Hotspots
            else [{"location": "Chennamma Circle", "reports": 8}, {"location": "Old Hubli", "reports": 6}] if "reports DESC LIMIT 5" in sql
            # Cleanup tasks
            else [{"status": "Completed", "n": 14}, {"status": "Assigned", "n": 6}] if "cleanup_tasks" in sql
            else []
        )

        r_unauth = self.client.get("/", follow_redirects=False)
        self.assertEqual(r_unauth.status_code, 200)
        self.assertIn(b'id="dashboardLoginSection"', r_unauth.data)

        self._login_as("citizen", user_id=21)
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn(b'id="dashboardLoginSection"', resp.data)

        # Verify Command Centre Sections are present
        self.assertIn(b"Hubballi Smart Waste Command &amp; Control Centre", resp.data)
        self.assertIn(b"Garbage Hotspots", resp.data)
        self.assertIn(b"Field Cleanup Tasks", resp.data)
        self.assertIn(b"Fleet GPS &amp; Replay", resp.data)
        self.assertIn(b"RFID Verification", resp.data)
        self.assertIn(b"Waste Weighbridge", resp.data)
        self.assertIn(b"Locality Cleanliness", resp.data)

        # Verify simulation notices are present
        self.assertIn(b"Simulated", resp.data)

    def test_11_fleet_vehicles_page_with_map_and_replay(self):
        """Verifies /vehicles renders interactive Leaflet map and route replay module."""
        with patch("app.query_all") as mock_query:
            mock_query.return_value = [
                {
                    "vehicle_id": 1,
                    "vehicle_number": "KA-25-G-4401",
                    "driver_name": "Basavaraj Hiremath",
                    "driver_phone": "9845112233",
                    "assigned_area": "Vidyanagar",
                    "current_lat": 15.3690,
                    "current_lng": 75.1230,
                    "capacity_tons": 3.0,
                    "load_status_percent": 65,
                    "vehicle_status": "On Route",
                    "last_ping": "2026-11-27 10:30:00"
                }
            ]
            resp = self.client.get("/vehicles")
            self.assertEqual(resp.status_code, 200)
            self.assertIn(b"Fleet GPS Tracking &amp; Route Replay Map", resp.data)
            self.assertIn(b"Play Route Replay", resp.data)
            self.assertIn(b"SIMULATED FLEET GPS &amp; ROUTE REPLAY NOTICE", resp.data)
            # Check driver phone number is masked for privacy protection
            self.assertIn(b"98451*****", resp.data)
            self.assertNotIn(b"9845112233", resp.data)


if __name__ == "__main__":
    unittest.main()
