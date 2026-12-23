# ==============================================================================
# Hubli Smart Waste AI — Phase 1 Advanced ML Automated Test Suite
# Tests:
#   1. Logistic Regression Category Classifier
#   2. Random Forest Priority Predictor
#   3. TF-IDF + Cosine Similarity Duplicate Detector
#   4. Haversine Distance Geometry
#   5. Flask & MySQL End-to-End Persistence
# ==============================================================================

import os
import sys
import unittest
import json

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app
from ml.predictor import predict_category, predict_priority, predict_waste
from ml.duplicate_detector import haversine_distance_km, detect_duplicate_complaint


class MockReportDB:
    """Isolated in-memory database mock for complaint persistence & duplicate tests."""

    def __init__(self):
        self.reports = []
        self._next_id = 1

    def execute(self, sql, params=()):
        sql_l = sql.lower()
        if "insert into garbage_reports" in sql_l:
            rec = {
                "report_id": self._next_id,
                "tracking_code": params[0],
                "reporter_name": params[1],
                "location": params[2],
                "area": params[3],
                "latitude": params[4],
                "longitude": params[5],
                "waste_category": params[6],
                "description": params[7],
                "image_path": params[8],
                "priority": params[9],
                "status": "Reported",
                "category_confidence": params[10],
                "priority_confidence": params[11],
                "duplicate_of_report_id": params[12],
                "duplicate_similarity_score": params[13],
            }
            self.reports.append(rec)
            assigned_id = self._next_id
            self._next_id += 1
            return assigned_id
        return 1

    def query_all(self, sql, params=()):
        sql_l = sql.lower()
        if "from garbage_reports" in sql_l:
            return [
                {
                    "report_id": r["report_id"],
                    "tracking_code": r["tracking_code"],
                    "latitude": r["latitude"],
                    "longitude": r["longitude"],
                    "description": r["description"],
                }
                for r in self.reports
                if r.get("status") != "Resolved"
            ]
        return []

    def query_one(self, sql, params=()):
        sql_l = sql.lower()
        if "from garbage_reports" in sql_l:
            if "where tracking_code = %s" in sql_l:
                return next((dict(r) for r in self.reports if r.get("tracking_code") == params[0]), None)
            if "where report_id = %s" in sql_l:
                return next((dict(r) for r in self.reports if r.get("report_id") == params[0]), None)
            if "order by report_id desc limit 1" in sql_l:
                return dict(self.reports[-1]) if self.reports else None
        return None


class Phase1MLTestSuite(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.app.config["TESTING"] = True
        app.app.config["WTF_CSRF_ENABLED"] = False
        cls.client = app.app.test_client()

    def setUp(self):
        self.mock_db = MockReportDB()
        self._orig_query_all = app.query_all
        self._orig_query_one = app.query_one
        self._orig_execute = app.execute
        self._orig_get_db = app.get_db

        def _forbid_get_db():
            raise AssertionError("Real get_db() forbidden in isolated test.")

        app.query_all = self.mock_db.query_all
        app.query_one = self.mock_db.query_one
        app.execute = self.mock_db.execute
        app.get_db = _forbid_get_db

    def tearDown(self):
        app.query_all = self._orig_query_all
        app.query_one = self._orig_query_one
        app.execute = self._orig_execute
        app.get_db = self._orig_get_db

    def test_01_logistic_regression_category(self):
        """Test Component 1: Logistic Regression text classification."""
        # Wet waste test
        res_wet = predict_category("Rotten vegetables, spoiled tomatoes and food leftovers smelling")
        self.assertEqual(res_wet["waste_category"], "Wet")
        self.assertGreater(res_wet["category_confidence"], 50.0)
        self.assertIn("Logistic Regression", res_wet["algorithm"])

        # Dry waste test
        res_dry = predict_category("Empty cardboard boxes, discarded polythene bags and plastic soda bottles")
        self.assertEqual(res_dry["waste_category"], "Dry")
        self.assertGreater(res_dry["category_confidence"], 50.0)

        # Sanitary waste test
        res_san = predict_category("Used baby diapers and soiled sanitary napkins in open bin")
        self.assertEqual(res_san["waste_category"], "Sanitary")

        # Special-care test
        res_haz = predict_category("Used medical injection syringes, broken glass vials and needle caps")
        self.assertEqual(res_haz["waste_category"], "Special-care")

        # Empty & whitespace safety
        res_empty = predict_category("")
        self.assertEqual(res_empty["waste_category"], "Unclassified")
        self.assertEqual(res_empty["category_confidence"], 0.0)

        res_spaces = predict_category("    \n\t  ")
        self.assertEqual(res_spaces["waste_category"], "Unclassified")

    def test_02_random_forest_priority(self):
        """Test Component 2: Random Forest cleanup priority prediction."""
        res = predict_priority("Severe rotting food waste overflowing in drain causing foul smell and health hazard")
        self.assertIn(res["priority"], ["Low", "Medium", "High", "Urgent"])
        self.assertGreater(res["priority_confidence"], 0.0)
        self.assertIn("Random Forest", res["algorithm"])

        # Empty & whitespace safety
        res_empty = predict_priority("")
        self.assertEqual(res_empty["priority"], "Medium")
        self.assertEqual(res_empty["priority_confidence"], 0.0)

    def test_03_haversine_distance_calculation(self):
        """Test Haversine distance formula accuracy."""
        # Chennamma Circle (15.3533, 75.1384) to Court Circle (15.3510, 75.1340) ~ 0.53 km
        dist = haversine_distance_km(15.3533, 75.1384, 15.3510, 75.1340)
        self.assertGreater(dist, 0.4)
        self.assertLess(dist, 0.7)

        # Same point distance should be 0.0
        dist_zero = haversine_distance_km(15.3533, 75.1384, 15.3533, 75.1384)
        self.assertEqual(dist_zero, 0.0)

    def test_04_duplicate_complaint_detection(self):
        """Test Component 4: TF-IDF + Cosine Similarity duplicate detector."""
        mock_active_reports = [
            {
                "report_id": 101,
                "tracking_code": "HBL-2026-TEST01",
                "latitude": 15.3533,
                "longitude": 75.1384,
                "description": "Large pile of rotting vegetables and garbage overflowing near Chennamma circle"
            },
            {
                "report_id": 102,
                "tracking_code": "HBL-2026-TEST02",
                "latitude": 15.3687,
                "longitude": 75.1226,
                "description": "Discarded cardboard packaging cartons outside KLE Tech main gate"
            }
        ]

        # Case A: Near location (< 50m) and very similar text -> SHOULD BE FLAGGED
        res_dup = detect_duplicate_complaint(
            "Rotting vegetable waste and garbage pile overflowing near Chennamma circle bus stop",
            15.3534, 75.1385, mock_active_reports, text_similarity_threshold=0.35, distance_threshold_km=0.35
        )
        self.assertTrue(res_dup["is_duplicate"])
        self.assertEqual(res_dup["original_report_id"], 101)
        self.assertGreater(res_dup["similarity_score"], 30.0)
        self.assertLess(res_dup["distance_km"], 0.1)

        # Case B: Far location (> 2km) with similar text -> SHOULD NOT BE FLAGGED
        res_far = detect_duplicate_complaint(
            "Rotting vegetable waste and garbage pile overflowing near vegetable market",
            15.3855, 75.1165, mock_active_reports  # Unkal lake coordinates
        )
        self.assertFalse(res_far["is_duplicate"])

        # Case C: Same location, completely distinct text -> SHOULD NOT BE FLAGGED
        res_diff = detect_duplicate_complaint(
            "Broken electronic circuit boards and dead batteries thrown on road",
            15.3533, 75.1384, mock_active_reports, text_similarity_threshold=0.50
        )
        self.assertFalse(res_diff["is_duplicate"])

    def test_05_flask_api_predict_waste(self):
        """Test REST API /api/predict-waste returns both model predictions."""
        resp = self.client.post("/api/predict-waste", json={"description": "Discarded plastic packaging and water bottles"})
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data)
        self.assertEqual(data["waste_category"], "Dry")
        self.assertIn("category_confidence", data)
        self.assertIn("priority", data)
        self.assertIn("priority_confidence", data)

    def test_06_database_persistence_with_phase1_fields(self):
        """Test full submission workflow stores confidence & duplicate fields in MySQL."""
        import time
        run_tag = f"RUN_{int(time.time()*1000)}"
        desc_orig = f"Unique {run_tag}: Massive heap of rotting vegetables and kitchen garbage leaking liquid"
        desc_dup = f"Unique {run_tag}: Massive heap of rotting vegetables and kitchen garbage leaking liquid on road"

        # 1. First submission (Original report)
        resp1 = self.client.post("/report", data={
            "reporter_name": "Dr. Sneha Joshi",
            "area": "Chennamma Circle",
            "location": "Opposite HDMC Garden Gate",
            "description": desc_orig,
            "waste_category": "Wet",
            "priority": "High"
        }, follow_redirects=True)
        self.assertEqual(resp1.status_code, 200)

        # Query latest report from DB
        orig_row = app.query_one("SELECT * FROM garbage_reports ORDER BY report_id DESC LIMIT 1")
        self.assertIsNotNone(orig_row)
        self.assertIsNotNone(orig_row["category_confidence"])
        self.assertIsNotNone(orig_row["priority_confidence"])

        # 2. Second submission in the same area with near-identical text -> MUST FLAG AS DUPLICATE
        resp2 = self.client.post("/report", data={
            "reporter_name": "Concerned Citizen",
            "area": "Chennamma Circle",
            "location": "Near HDMC Garden Entrance",
            "description": desc_dup,
            "waste_category": "Wet",
            "priority": "High"
        }, follow_redirects=True)
        self.assertEqual(resp2.status_code, 200)
        self.assertIn(b"Flagged as potential duplicate", resp2.data)

        # Verify duplicate flag persisted in database
        dup_row = app.query_one("SELECT * FROM garbage_reports ORDER BY report_id DESC LIMIT 1")
        self.assertIsNotNone(dup_row["duplicate_of_report_id"])
        self.assertEqual(dup_row["duplicate_of_report_id"], orig_row["report_id"])
        self.assertGreater(dup_row["duplicate_similarity_score"], 50.0)

    def test_07_public_track_bare_endpoint_displays_search_form(self):
        """Test GET /track without query parameter loads search form without error."""
        resp = self.client.get("/track")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Lookup Complaint Status", resp.data)
        self.assertIn(b"Enter Tracking Code", resp.data)
        self.assertIn(b"Public Complaint Tracking System", resp.data)
        # Ensure no UnboundLocalError or template crash occurred
        self.assertNotIn(b"Internal Server Error", resp.data)

    def test_08_public_track_with_code_and_duplicate_handling(self):
        """Test GET /track with valid tracking code and duplicate linkage display."""
        # 1. Submit original report
        resp1 = self.client.post("/report", data={
            "reporter_name": "Smt. Roopa Bellad",
            "area": "Vidyanagar",
            "location": "Near BVB College Gate",
            "description": "Overflowing waste bin near campus footpath spilling on street",
            "waste_category": "Dry",
            "priority": "Medium"
        }, follow_redirects=True)
        self.assertEqual(resp1.status_code, 200)

        orig_row = app.query_one("SELECT * FROM garbage_reports ORDER BY report_id DESC LIMIT 1")
        self.assertIsNotNone(orig_row)
        orig_code = orig_row["tracking_code"]

        # 2. Track original complaint (public/submitter view masks full reporter name)
        resp_orig_track = self.client.get(f"/track?code={orig_code}")
        self.assertEqual(resp_orig_track.status_code, 200)
        self.assertIn(orig_code.encode(), resp_orig_track.data)
        self.assertIn(b"S*** R**** B*****", resp_orig_track.data)
        self.assertNotIn(b"Smt. Roopa Bellad", resp_orig_track.data)
        self.assertNotIn(b"Roopa", resp_orig_track.data)
        self.assertNotIn(b"Bellad", resp_orig_track.data)
        self.assertIn(b"Near BVB College Gate", resp_orig_track.data)
        self.assertNotIn(b"MUNICIPAL REVIEW NOTICE", resp_orig_track.data)

        # 3. Submit duplicate complaint in same locality
        resp2 = self.client.post("/report", data={
            "reporter_name": "Student Volunteer",
            "area": "Vidyanagar",
            "location": "BVB College Main Gate Footpath",
            "description": "Overflowing waste bin near campus footpath spilling onto street path",
            "waste_category": "Dry",
            "priority": "Medium"
        }, follow_redirects=True)
        self.assertEqual(resp2.status_code, 200)

        dup_row = app.query_one("SELECT * FROM garbage_reports ORDER BY report_id DESC LIMIT 1")
        self.assertIsNotNone(dup_row)
        dup_code = dup_row["tracking_code"]
        self.assertEqual(dup_row["duplicate_of_report_id"], orig_row["report_id"])

        # 4. Track duplicate complaint -> must display duplicate linkage notice
        resp_dup_track = self.client.get(f"/track?code={dup_code}")
        self.assertEqual(resp_dup_track.status_code, 200)
        self.assertIn(dup_code.encode(), resp_dup_track.data)
        self.assertIn(b"MUNICIPAL REVIEW NOTICE", resp_dup_track.data)
        self.assertIn(orig_code.encode(), resp_dup_track.data)
        self.assertIn(b"close geographic proximity", resp_dup_track.data)

if __name__ == "__main__":
    unittest.main()
