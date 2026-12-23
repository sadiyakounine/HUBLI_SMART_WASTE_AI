# ==============================================================================
# Isolated Unit Tests for P2-04 Task 7: ML Split Leakage & Test Rigor
# Scope: Verifies SHA-256 exact leakage detection, 64-bit dHash perceptual
# near-duplicate detection, fail-closed behavior when ml/dataset/test/ is absent,
# and synthetic independent test precision/recall/F1/confusion computation.
# Zero modifications to ml/dataset/ or ml/mobilenetv2_waste_classifier.keras.
# ==============================================================================

import io
import os
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from ml.audit_split_leakage import audit_dataset_leakage
from ml.evaluate_independent_test import evaluate_independent_test_set


def _write_pattern_image(path: str, mode: str = "A") -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGB", (64, 64), color=(240, 240, 240))
    draw = ImageDraw.Draw(img)
    if mode == "A":
        draw.rectangle([4, 4, 30, 60], fill=(20, 40, 200))
    elif mode == "A_slightly_edited":
        draw.rectangle([4, 4, 30, 60], fill=(20, 40, 200))
        img.putpixel((63, 63), (255, 0, 0))
    else:
        draw.ellipse([10, 10, 56, 56], fill=(10, 180, 50))
    img.save(path, format="PNG")


class IsolatedMlValidationTests(unittest.TestCase):
    def setUp(self):
        self._orig_get_db = flask_module.get_db
        flask_module.get_db = lambda: (_ for _ in ()).throw(
            AssertionError("Real get_db() MUST NOT be called in isolated ML validation tests.")
        )

    def tearDown(self):
        flask_module.get_db = self._orig_get_db

    def test_01_sha256_and_dhash_split_leakage_detection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            _write_pattern_image(os.path.join(tmpdir, "train", "Dry", "t1.png"), "A")
            _write_pattern_image(os.path.join(tmpdir, "train", "Wet", "t2.png"), "B")

            # Exact SHA-256 copy + near-duplicate dHash across train & val
            _write_pattern_image(os.path.join(tmpdir, "val", "Dry", "v_exact.png"), "A")
            _write_pattern_image(os.path.join(tmpdir, "val", "Dry", "v_near.png"), "A_slightly_edited")
            _write_pattern_image(os.path.join(tmpdir, "val", "Wet", "v_clean.png"), "B")

            # Use one distinct mode for Wet train vs val clean check:
            # Make v_clean genuinely distinct first
            img_distinct = Image.new("RGB", (64, 64), color=(15, 15, 15))
            d = ImageDraw.Draw(img_distinct)
            d.polygon([(5, 55), (32, 5), (58, 55)], fill=(250, 200, 10))
            img_distinct.save(os.path.join(tmpdir, "val", "Wet", "v_clean.png"), format="PNG")

            report = audit_dataset_leakage(tmpdir, dhash_max_distance=4)
            self.assertTrue(report["leakage_detected"])
            self.assertEqual(report["exact_sha256_train_val_overlap_count"], 1)
            self.assertEqual(report["near_dhash_train_val_overlap_count"], 1)

    def test_02_independent_test_evaluator_fails_closed_when_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = evaluate_independent_test_set(os.path.join(tmpdir, "does_not_exist"))
            self.assertEqual(missing["status"], "BLOCKED_NO_INDEPENDENT_TEST_SET")
            self.assertNotIn("accuracy", missing)

    def test_03_independent_test_evaluator_computes_metrics_on_disjoint_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            _write_pattern_image(os.path.join(tmpdir, "Dry", "d1.png"), "A")
            _write_pattern_image(os.path.join(tmpdir, "Wet", "w1.png"), "B")

            def _stub_predict(path: str):
                cat = os.path.basename(os.path.dirname(path))
                return cat, 95.0

            res = evaluate_independent_test_set(tmpdir, predict_fn=_stub_predict)
            self.assertEqual(res["status"], "EVALUATED_INDEPENDENT_TEST_SET")
            self.assertEqual(res["total_samples"], 2)
            self.assertEqual(res["accuracy"], 1.0)
            self.assertIn("per_class_metrics", res)


if __name__ == "__main__":
    unittest.main()
