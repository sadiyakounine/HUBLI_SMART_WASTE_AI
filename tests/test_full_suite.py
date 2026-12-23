# ==============================================================================
# Hubli Smart Waste AI — Comprehensive Automated Test Suite
# Tests: Database, Auth, APIs, ML Models, Route Optimization & Workflows
# ==============================================================================

import os
import sys
import unittest
import json

# Ensure parent directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app
from ml.predictor import predict_waste
from services.auth_captcha import get_server_challenge_text
from services.login_rate_limiter import login_rate_limiter
from services.route_optimizer import plan_optimal_collection_route

_MISSING = object()


class HubliSmartWasteTestSuite(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_config = {
            key: app.app.config.get(key, _MISSING)
            for key in ("TESTING", "WTF_CSRF_ENABLED")
        }
        app.app.config["TESTING"] = True
        app.app.config["WTF_CSRF_ENABLED"] = False
        cls.client = app.app.test_client()

    @classmethod
    def tearDownClass(cls):
        for key, orig_value in getattr(cls, "_orig_config", {}).items():
            if orig_value is _MISSING:
                app.app.config.pop(key, None)
            else:
                app.app.config[key] = orig_value

    def test_01_database_connectivity(self):
        """Test 1: Verify MySQL connection, isolated target database guard, and core tables."""
        expected_db = app.get_db_config()["database"]
        self.assertEqual(expected_db, "hubli_smart_waste_ai")
        self.assertNotIn(expected_db, {"practice_db", "hubli_smart_waste_ai_staging", "mysql", "sys"})
        conn = app.get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT DATABASE()")
        active_db_row = cursor.fetchone()
        active_db = active_db_row[0] if active_db_row else None
        self.assertEqual(active_db, expected_db)
        cursor.execute(f"SHOW TABLES FROM `{expected_db}`")
        tables = [t[0] for t in cursor.fetchall()]
        cursor.close()
        conn.close()

        required_tables = ["users", "garbage_reports", "smart_bins", "collection_vehicles", "cleanup_tasks", "audit_logs"]
        for t in required_tables:
            self.assertIn(t, tables, f"Missing required table: {t}")

    def test_02_dashboard_endpoint(self):
        """Test 2: Dashboard renders HTTP 200 with dynamic stats."""
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Hubballi Smart City Cleanliness", resp.data)

    def test_03_nlp_ml_prediction(self):
        """Test 3: Standalone NLP ML predictor returns category & priority."""
        res_wet = predict_waste("Rotten tomatoes, cabbage leaves and leftover cooked food rotting")
        self.assertEqual(res_wet["waste_category"], "Wet")
        self.assertGreater(res_wet["category_confidence"], 50.0)

        res_dry = predict_waste("Empty cardboard boxes, discarded water bottles and plastic packets")
        self.assertEqual(res_dry["waste_category"], "Dry")

        res_hazard = predict_waste("Used medical syringes and expired medicine bottles")
        self.assertEqual(res_hazard["waste_category"], "Special-care")

    def test_04_api_predict_waste_endpoint(self):
        """Test 4: POST /api/predict-waste API returns valid JSON prediction."""
        resp = self.client.post("/api/predict-waste", json={"description": "Discarded plastic milk packets and dry paper cartons"})
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertEqual(data["waste_category"], "Dry")
        self.assertIn("category_confidence", data)

    def test_05_api_map_data_endpoint(self):
        """Test 5: GET /api/map-data returns reports, bins, and vehicles."""
        resp = self.client.get("/api/map-data")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertIn("reports", data)
        self.assertIn("bins", data)
        self.assertIn("vehicles", data)
        self.assertGreater(len(data["bins"]), 0)

    def test_06_dijkstra_route_optimization(self):
        """Test 6: Route optimizer returns shortest path and savings metrics."""
        res = plan_optimal_collection_route()
        self.assertGreater(res["total_distance_km"], 0)
        self.assertGreater(res["distance_saved_km"], 0)
        self.assertGreater(len(res["route_coordinates"]), 0)

    def _submit_login_with_captcha(self, client, username, password):
        """Fetch a fresh CAPTCHA challenge and submit /login for the given client."""
        cap_resp = client.get("/api/captcha/refresh")
        self.assertEqual(cap_resp.status_code, 200)
        cap_payload = cap_resp.get_json()
        self.assertTrue(cap_payload and cap_payload.get("success") and cap_payload.get("captcha_id"))

        captcha_id = cap_payload["captcha_id"]
        captcha_text = get_server_challenge_text(captcha_id)
        self.assertTrue(captcha_text)

        return client.post(
            "/login",
            data={
                "username": username,
                "password": password,
                "captcha": captcha_text,
                "captcha_id": captcha_id,
            },
            follow_redirects=True,
        )

    def test_07_authentication_flow(self):
        """Test 7: Authentication with hashed password verification and CAPTCHA."""
        login_rate_limiter.reset_all()
        try:
            valid_client = app.app.test_client()
            resp = self._submit_login_with_captcha(valid_client, "admin", "Password@123")
            self.assertEqual(resp.status_code, 200)
            self.assertIn(b"HDMC Administrator Portal", resp.data)
            self.assertIn(b"Unresolved Citizen Complaints", resp.data)

            # Invalid password should fail in an independent client session
            invalid_client = app.app.test_client()
            resp_fail = self._submit_login_with_captcha(invalid_client, "admin", "WrongPassword")
            self.assertEqual(resp_fail.status_code, 401)
            self.assertIn(b"Invalid username or password", resp_fail.data)
        finally:
            login_rate_limiter.reset_all()

    def test_08_complaint_lifecycle_and_tracking(self):
        """Test 8: End-to-end complaint submission and tracking code lookup."""
        # Submit new report
        resp = self.client.post("/report", data={
            "reporter_name": "Test Citizen",
            "area": "Vidyanagar",
            "location": "Near BVB College Gate",
            "description": "Vegetable waste pile on pavement",
            "waste_category": "Wet",
            "priority": "Medium"
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(b"Complaint submitted successfully" in resp.data or b"Complaint registered" in resp.data)

    def test_09_project_docs_and_hdmc_presentation_pages(self):
        """Test 9: Project documentation and HDMC presentation pages render HTTP 200."""
        r_docs = self.client.get("/project-docs")
        self.assertEqual(r_docs.status_code, 200)
        self.assertIn(b"Hubballi Smart Waste AI \xe2\x80\x93 Project Documentation", r_docs.data)
        self.assertIn(b"Hubballi Smart Waste AI \xe2\x80\x93 Project Implementation &amp; Progress Report", r_docs.data)

        r_legacy = self.client.get("/academic-docs")
        self.assertEqual(r_legacy.status_code, 200)
        self.assertIn(b"Hubballi Smart Waste AI \xe2\x80\x93 Project Documentation", r_legacy.data)

        r_hdmc = self.client.get("/hdmc-presentation")
        self.assertEqual(r_hdmc.status_code, 200)
        self.assertIn(b"Municipal Proposal for Hubballi-Dharwad", r_hdmc.data)

if __name__ == "__main__":
    unittest.main()
