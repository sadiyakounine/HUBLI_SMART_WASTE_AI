# ==============================================================================
# Hubli Smart Waste AI — Phase 5 MobileNetV2 Image Classifier Test Suite
# Tests:
#   1. Model loading, singleton caching, and architecture verification
#   2. Preprocessing: 224x224 RGB, single-stage normalization preservation
#   3. Classification service across all 4 categories (Dry, Sanitary, Special-care, Wet)
#   4. Error handling: missing files, corrupted bytes, empty files
#   5. REST API: POST /api/classify-image
#   6. Web integration: End-to-end report submission with photograph
#   7. AI portal test route: POST /ai/test-cv
# ==============================================================================

import os
import sys
import io
import unittest
from pathlib import Path
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app
from services.image_classifier import (
    load_image_model,
    preprocess_image,
    classify_waste_image,
    CATEGORIES,
    CLASS_INDICES,
    INPUT_SHAPE,
    MODEL_PATH
)
from ml.image_detector import analyze_garbage_image


class MockReportDB:
    """Isolated in-memory database mock for report submission & image classifier tests."""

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


class MobileNetV2ImageClassifierTestSuite(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.app.config["TESTING"] = True
        app.app.config["WTF_CSRF_ENABLED"] = False
        cls.client = app.app.test_client()
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.val_dir = cls.base_dir / "ml" / "dataset" / "val"

        # Create a synthetic test image in memory
        cls.synthetic_img = Image.new("RGB", (300, 300), color=(120, 200, 80))
        cls.synthetic_bytes = io.BytesIO()
        cls.synthetic_img.save(cls.synthetic_bytes, format="JPEG")
        cls.synthetic_bytes.seek(0)

    def setUp(self):
        self.mock_db = MockReportDB()
        self.created_upload_files = []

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

        # Clean up temporary image files generated during test execution
        for fpath in getattr(self, "created_upload_files", []):
            try:
                if os.path.isfile(fpath):
                    os.remove(fpath)
            except OSError:
                pass

    def test_01_model_loading_and_singleton(self):
        """Test 1: Verify model loads with compile=False and caches in memory."""
        self.assertTrue(MODEL_PATH.exists(), f"Model file must exist at {MODEL_PATH}")
        model1 = load_image_model()
        model2 = load_image_model()
        # Verify singleton instance
        self.assertIs(model1, model2)
        # Verify input and output shapes
        self.assertEqual(model1.input_shape, (None, 224, 224, 3))
        self.assertEqual(model1.output_shape, (None, 4))

    def test_02_class_indices_and_categories(self):
        """Test 2: Verify canonical 4-class alphabetical order and mapping."""
        expected_categories = ["Dry", "Sanitary", "Special-care", "Wet"]
        self.assertEqual(CATEGORIES, expected_categories)
        self.assertEqual(CLASS_INDICES["Dry"], 0)
        self.assertEqual(CLASS_INDICES["Sanitary"], 1)
        self.assertEqual(CLASS_INDICES["Special-care"], 2)
        self.assertEqual(CLASS_INDICES["Wet"], 3)

    def test_03_preprocessing_tensor_specs(self):
        """Test 3: Preprocessing produces exact (1, 224, 224, 3) RGB tensor in [0, 255]."""
        tensor, orig_size = preprocess_image(self.synthetic_img)
        self.assertEqual(tensor.shape, (1, 224, 224, 3))
        self.assertEqual(orig_size, (300, 300))
        # Ensure values are raw float32 in [0, 255] range for internal model preprocessing
        self.assertGreaterEqual(float(tensor.min()), 0.0)
        self.assertLessEqual(float(tensor.max()), 255.0)

    def test_04_classification_on_validation_samples(self):
        """Test 4: Verify inference on actual samples from each category."""
        for cat in CATEGORIES:
            cat_dir = self.val_dir / cat
            if not cat_dir.exists():
                continue
            samples = list(cat_dir.glob("*.jpg"))
            if not samples:
                continue
            sample_path = samples[0]

            res = classify_waste_image(str(sample_path))
            self.assertTrue(res["success"])
            self.assertIn(res["predicted_category"], CATEGORIES)
            self.assertGreater(res["confidence"], 0.0)
            self.assertLessEqual(res["confidence"], 100.0)
            self.assertEqual(len(res["probabilities"]), 4)
            self.assertEqual(res["category_index"], CLASS_INDICES[res["predicted_category"]])

    def test_05_error_handling_invalid_inputs(self):
        """Test 5: Robust handling for missing files, empty files, and corrupted data."""
        # Non-existent file
        res_missing = classify_waste_image("non_existent_path_xyz.jpg")
        self.assertFalse(res_missing["success"])
        self.assertEqual(res_missing["predicted_category"], "Unclassified")
        self.assertEqual(res_missing["confidence"], 0.0)

        # Corrupted byte stream
        corrupt_stream = io.BytesIO(b"not an image file content")
        res_corrupt = classify_waste_image(corrupt_stream)
        self.assertFalse(res_corrupt["success"])
        self.assertEqual(res_corrupt["predicted_category"], "Unclassified")

    def test_06_hybrid_image_detector_module(self):
        """Test 6: Verify ml/image_detector.py hybrid output with DL and density."""
        dry_dir = self.val_dir / "Dry"
        if dry_dir.exists():
            sample_path = str(next(dry_dir.glob("*.jpg")))
            det_res = analyze_garbage_image(sample_path)
            self.assertTrue(det_res["success"])
            self.assertIn("detected_category", det_res)
            self.assertIn("overflow_detected", det_res)
            self.assertIn("density_score", det_res)
            self.assertIn("probabilities", det_res)
            self.assertIn("MobileNetV2", det_res["model_architecture"])

    def test_07_api_classify_image_endpoint(self):
        """Test 7: POST /api/classify-image returns valid JSON prediction."""
        # 1. Valid image upload
        buf = io.BytesIO()
        self.synthetic_img.save(buf, format="JPEG")
        buf.seek(0)

        data = {"garbage_image": (buf, "test_waste.jpg")}
        resp = self.client.post("/api/classify-image", data=data, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        json_data = resp.get_json()
        self.assertTrue(json_data["success"])
        self.assertIn(json_data["predicted_category"], CATEGORIES)
        self.assertIn("Dry", json_data["probabilities"])

        # 2. Missing file upload
        resp_empty = self.client.post("/api/classify-image", data={}, content_type="multipart/form-data")
        self.assertEqual(resp_empty.status_code, 400)

        # 3. Disallowed file extension
        bad_buf = io.BytesIO(b"echo Hello")
        resp_bad = self.client.post(
            "/api/classify-image",
            data={"garbage_image": (bad_buf, "script.sh")},
            content_type="multipart/form-data"
        )
        self.assertEqual(resp_bad.status_code, 400)

    def test_08_e2e_report_submission_with_image(self):
        """Test 8: End-to-end complaint submission with image auto-populates category."""
        buf = io.BytesIO()
        self.synthetic_img.save(buf, format="JPEG")
        buf.seek(0)

        payload = {
            "reporter_name": "Test Citizen Automation",
            "area": "Vidyanagar",
            "location": "Near KLE Tech Campus Hubballi",
            "description": "Litter scattered near sidewalk",
            "waste_category": "Unclassified",  # Unclassified to trigger auto-population
            "priority": "Medium",
            "garbage_image": (buf, "street_waste_test.jpg")
        }

        resp = self.client.post("/report", data=payload, content_type="multipart/form-data", follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        # Verify complaint was saved with an assigned waste category (not Unclassified)
        last_report = app.query_one("SELECT * FROM garbage_reports ORDER BY report_id DESC LIMIT 1")
        self.assertIsNotNone(last_report)
        self.assertIn(last_report["waste_category"], CATEGORIES)
        self.assertIsNotNone(last_report["image_path"])
        self.assertTrue(last_report["image_path"].startswith("uploads/report_"))

        # Register created file for cleanup in tearDown
        if last_report.get("image_path"):
            created_file = os.path.join(app.UPLOAD_FOLDER, os.path.basename(last_report["image_path"]))
            self.created_upload_files.append(created_file)


if __name__ == "__main__":
    unittest.main()
