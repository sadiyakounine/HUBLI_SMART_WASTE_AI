"""
Isolated Unit Tests for Driver Phone Number Privacy and Role-Based Access Control.
Verifies:
1. Public visitors and unauthenticated clients receive masked driver phone numbers.
2. GET /api/map-data masks driver contact numbers for non-privileged callers.
3. GET /api/monitoring/vehicles masks driver phone numbers for non-privileged callers.
4. GET /vehicles renders masked driver contact numbers for public visitors.
5. Authenticated staff/admin sessions can access unmasked contact info where authorized.
6. Missing, empty, or malformed phone numbers are handled gracefully.
7. No alternate unmasked contact fields are leaked in serialized vehicle objects.

STRICT RESTRICTIONS:
- Zero real database connections (get_db / query_all mocked).
- Zero schema modifications.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from unittest.mock import patch

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.live_monitoring import (
    LiveMonitoringService,
    VehicleLiveState,
    mask_driver_phone,
)


class TestDriverPrivacyIsolated(unittest.TestCase):
    """Isolated tests for driver phone number privacy protection."""

    @classmethod
    def setUpClass(cls):
        flask_module.app.config["TESTING"] = True
        flask_module.app.config["WTF_CSRF_ENABLED"] = False
        flask_module.app.config["PROPAGATE_EXCEPTIONS"] = True
        cls.client = flask_module.app.test_client()

    def setUp(self):
        # Create an isolated LiveMonitoringService instance
        self.mock_service = LiveMonitoringService()
        flask_module.app.config["LIVE_MONITORING_SERVICE"] = self.mock_service
        # Clear session to ensure tests start in an isolated, unauthenticated state
        with self.client.session_transaction() as sess:
            sess.clear()

    # ==========================================================================
    # 1. UNIT TESTS: mask_driver_phone Helper
    # ==========================================================================

    def test_01_mask_driver_phone_variations(self):
        """Verifies mask_driver_phone logic against standard and edge cases."""
        # Standard 10-digit Indian numbers
        self.assertEqual(mask_driver_phone("9845112233"), "98451*****")
        self.assertEqual(mask_driver_phone("9845012345"), "98450*****")
        self.assertEqual(mask_driver_phone("+91 98451 12233"), "98451*****")
        self.assertEqual(mask_driver_phone("0836-2213800"), "08362*****")

        # Shorter numbers
        self.assertEqual(mask_driver_phone("123456"), "123*****")
        self.assertEqual(mask_driver_phone("1234"), "*****")

        # None and empty
        self.assertEqual(mask_driver_phone(None), "")
        self.assertEqual(mask_driver_phone(""), "")
        self.assertEqual(mask_driver_phone("   "), "")

        # Already masked
        self.assertEqual(mask_driver_phone("98451*****"), "98451*****")

        # Non-numeric string
        self.assertEqual(mask_driver_phone("N/A"), "")
        self.assertEqual(mask_driver_phone("Unknown"), "")

    # ==========================================================================
    # 2. ENDPOINT: GET /api/map-data
    # ==========================================================================

    @patch("app.query_all")
    def test_02_api_map_data_public_visitor_is_masked(self, mock_query):
        """Public visitor calling GET /api/map-data must receive masked phone numbers."""
        mock_query.side_effect = lambda sql, *args: (
            [
                {
                    "vehicle_id": 1,
                    "vehicle_number": "KA-25-G-4401",
                    "driver_name": "Basavaraj Hiremath",
                    "driver_phone": "9845112233",
                    "assigned_area": "Vidyanagar",
                    "current_lat": 15.3690,
                    "current_lng": 75.1230,
                    "load_status_percent": 65,
                    "vehicle_status": "On Route",
                    "data_label": "Simulated Fleet GPS",
                }
            ] if "collection_vehicles" in sql else []
        )

        resp = self.client.get("/api/map-data")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)

        self.assertIn("vehicles", data)
        self.assertEqual(len(data["vehicles"]), 1)
        vehicle = data["vehicles"][0]

        # Verify phone is masked
        self.assertEqual(vehicle["driver_phone"], "98451*****")
        # Ensure full raw phone number is NOT present anywhere in JSON response
        self.assertNotIn(b"9845112233", resp.data)

        # Verify no alternate fields leak raw contact info
        for key in vehicle.keys():
            self.assertNotIn("raw", key.lower())
            self.assertNotIn("contact", key.lower())

    @patch("app.query_all")
    def test_03_api_map_data_citizen_session_is_masked(self, mock_query):
        """Logged-in citizen calling GET /api/map-data must still receive masked phone."""
        mock_query.side_effect = lambda sql, *args: (
            [
                {
                    "vehicle_id": 1,
                    "vehicle_number": "KA-25-G-4401",
                    "driver_name": "Basavaraj Hiremath",
                    "driver_phone": "9845112233",
                    "assigned_area": "Vidyanagar",
                    "current_lat": 15.3690,
                    "current_lng": 75.1230,
                    "load_status_percent": 65,
                    "vehicle_status": "On Route",
                    "data_label": "Simulated Fleet GPS",
                }
            ] if "collection_vehicles" in sql else []
        )

        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 10,
                "username": "citizen_sneha",
                "role": "citizen",
                "full_name": "Dr. Sneha Joshi",
                "locality": "Vidyanagar",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

        resp = self.client.get("/api/map-data")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertEqual(data["vehicles"][0]["driver_phone"], "98451*****")
        self.assertNotIn(b"9845112233", resp.data)

    @patch("app.query_all")
    def test_04_api_map_data_staff_admin_gets_unmasked(self, mock_query):
        """Authorized staff or admin calling GET /api/map-data receives full contact details."""
        mock_query.side_effect = lambda sql, *args: (
            [
                {
                    "vehicle_id": 1,
                    "vehicle_number": "KA-25-G-4401",
                    "driver_name": "Basavaraj Hiremath",
                    "driver_phone": "9845112233",
                    "assigned_area": "Vidyanagar",
                    "current_lat": 15.3690,
                    "current_lng": 75.1230,
                    "load_status_percent": 65,
                    "vehicle_status": "On Route",
                    "data_label": "Simulated Fleet GPS",
                }
            ] if "collection_vehicles" in sql else []
        )

        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 2,
                "username": "staff_ramesh",
                "role": "staff",
                "full_name": "Ramesh Patil",
                "locality": "Vidyanagar",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

        resp = self.client.get("/api/map-data")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertEqual(data["vehicles"][0]["driver_phone"], "9845112233")
        self.assertIn(b"9845112233", resp.data)

    # ==========================================================================
    # 3. ENDPOINT: GET /api/monitoring/vehicles
    # ==========================================================================

    def test_05_api_monitoring_vehicles_public_is_masked(self):
        """Public visitor calling GET /api/monitoring/vehicles gets masked numbers."""
        # Ingest a vehicle with raw phone into LiveMonitoringService
        veh = VehicleLiveState(
            vehicle_id="1",
            vehicle_number="KA-25-G-4401",
            driver_name="Basavaraj Hiremath",
            driver_phone="9845112233",
            assigned_area="Vidyanagar",
            lat=15.3647,
            lng=75.1240,
            speed_kmh=12.0,
            battery_percent=95,
            load_status_percent=40,
            source_type="phone_gps",
            connectivity_status="Online",
            last_heartbeat="2026-11-27T10:00:00Z",
            last_known_lat=15.3647,
            last_known_lng=75.1240,
            last_known_time="2026-11-27T10:00:00Z",
            stops_completed=2,
            total_stops=10,
            data_label="Verified Telemetry",
        )
        self.mock_service._vehicles["1"] = veh

        # Unauthenticated request
        resp = self.client.get("/api/monitoring/vehicles")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertIn("vehicles", data)
        self.assertEqual(data["vehicles"][0]["driver_phone"], "98451*****")
        self.assertNotIn(b"9845112233", resp.data)

    def test_06_api_monitoring_vehicles_staff_admin_gets_unmasked(self):
        """Authenticated staff/admin calling GET /api/monitoring/vehicles gets full number."""
        veh = VehicleLiveState(
            vehicle_id="1",
            vehicle_number="KA-25-G-4401",
            driver_name="Basavaraj Hiremath",
            driver_phone="9845112233",
            assigned_area="Vidyanagar",
            lat=15.3647,
            lng=75.1240,
            speed_kmh=12.0,
            battery_percent=95,
            load_status_percent=40,
            source_type="phone_gps",
            connectivity_status="Online",
            last_heartbeat="2026-11-27T10:00:00Z",
            last_known_lat=15.3647,
            last_known_lng=75.1240,
            last_known_time="2026-11-27T10:00:00Z",
            stops_completed=2,
            total_stops=10,
            data_label="Verified Telemetry",
        )
        self.mock_service._vehicles["1"] = veh

        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 1,
                "username": "admin",
                "role": "admin",
                "full_name": "HDMC Chief Administrator",
                "locality": "HDMC Central Office",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

        resp = self.client.get("/api/monitoring/vehicles")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertEqual(data["vehicles"][0]["driver_phone"], "9845112233")
        self.assertIn(b"9845112233", resp.data)

    # ==========================================================================
    # 4. VIEW: GET /vehicles (Fleet Page)
    # ==========================================================================

    @patch("app.query_all")
    def test_07_fleet_page_public_visitor_is_masked(self, mock_query):
        """Public visitor visiting /vehicles must not see any raw phone numbers."""
        mock_query.side_effect = lambda sql, *args: (
            [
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
                    "last_ping": "2026-11-27 10:30:00",
                }
            ] if "collection_vehicles" in sql else []
        )

        resp = self.client.get("/vehicles")
        self.assertEqual(resp.status_code, 200)

        # Masked representation should be present
        self.assertIn(b"98451*****", resp.data)
        self.assertIn(b"Protected", resp.data)

        # Raw phone number must NEVER be present anywhere in HTML or embedded JS
        self.assertNotIn(b"9845112233", resp.data)

    @patch("app.query_all")
    def test_08_fleet_page_staff_admin_sees_contact(self, mock_query):
        """Authenticated staff/admin visiting /vehicles can view driver contact info."""
        mock_query.side_effect = lambda sql, *args: (
            [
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
                    "last_ping": "2026-11-27 10:30:00",
                }
            ] if "collection_vehicles" in sql else []
        )

        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 2,
                "username": "staff_ramesh",
                "role": "staff",
                "full_name": "Ramesh Patil",
                "locality": "Vidyanagar",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

        resp = self.client.get("/vehicles")
        self.assertEqual(resp.status_code, 200)

        # Unmasked phone is present for staff view
        self.assertIn(b"9845112233", resp.data)
        self.assertIn(b"Staff View", resp.data)

    # ==========================================================================
    # 5. EDGE CASES: Missing, Empty, and None Phone Numbers
    # ==========================================================================

    @patch("app.query_all")
    def test_09_missing_and_none_phone_numbers_handled_safely(self, mock_query):
        """Verifies that None, empty, and malformed phone numbers do not cause crashes."""
        mock_query.side_effect = lambda sql, *args: (
            [
                {
                    "vehicle_id": 1,
                    "vehicle_number": "KA-25-G-4401",
                    "driver_name": "Driver None",
                    "driver_phone": None,
                    "assigned_area": "Vidyanagar",
                    "current_lat": 15.3690,
                    "current_lng": 75.1230,
                    "load_status_percent": 50,
                    "vehicle_status": "On Route",
                    "data_label": "Simulated",
                },
                {
                    "vehicle_id": 2,
                    "vehicle_number": "KA-25-G-4402",
                    "driver_name": "Driver Empty",
                    "driver_phone": "",
                    "assigned_area": "Chennamma Circle",
                    "current_lat": 15.3540,
                    "current_lng": 75.1390,
                    "load_status_percent": 30,
                    "vehicle_status": "Idle",
                    "data_label": "Simulated",
                },
                {
                    "vehicle_id": 3,
                    "vehicle_number": "KA-25-G-4403",
                    "driver_name": "Driver Malformed",
                    "driver_phone": "INVALID-CONTACT",
                    "assigned_area": "Old Hubli",
                    "current_lat": 15.3430,
                    "current_lng": 75.1440,
                    "load_status_percent": 10,
                    "vehicle_status": "Idle",
                    "data_label": "Simulated",
                },
            ] if "collection_vehicles" in sql else []
        )

        # 1. Map API returns safely
        resp_map = self.client.get("/api/map-data")
        self.assertEqual(resp_map.status_code, 200)
        data_map = json.loads(resp_map.data)
        self.assertEqual(len(data_map["vehicles"]), 3)
        self.assertEqual(data_map["vehicles"][0]["driver_phone"], "")
        self.assertEqual(data_map["vehicles"][1]["driver_phone"], "")
        self.assertEqual(data_map["vehicles"][2]["driver_phone"], "")

        # 2. Fleet HTML view renders safely without error
        resp_fleet = self.client.get("/vehicles")
        self.assertEqual(resp_fleet.status_code, 200)
        self.assertIn(b"Not on record", resp_fleet.data)


if __name__ == "__main__":
    unittest.main()
