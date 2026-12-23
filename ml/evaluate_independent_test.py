"""
Fail-Closed Independent Held-Out Test Set Evaluator (Task 7).

Safety & Scientific Rigor Rules:
1. Evaluates ONLY an independent `test/` directory (never substitutes `val/`).
2. Fails closed cleanly with `status = "BLOCKED_NO_INDEPENDENT_TEST_SET"` when
   `ml/dataset/test/` is absent or contains zero images — zero fabricated scores.
3. Never retrains or overwrites `ml/mobilenetv2_waste_classifier.keras` or `val` metrics.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from services.image_classifier import CATEGORIES

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp"})


def collect_labeled_images(test_dir: str) -> List[Tuple[str, str]]:
    """Return sorted list of `(filepath, expected_category)` under `test_dir/<category>/`."""
    if not os.path.isdir(test_dir):
        return []
    samples: List[Tuple[str, str]] = []
    for category in sorted(os.listdir(test_dir)):
        if category not in CATEGORIES:
            continue
        cat_dir = os.path.join(test_dir, category)
        if not os.path.isdir(cat_dir):
            continue
        for root, _, files in os.walk(cat_dir):
            for fname in sorted(files):
                if os.path.splitext(fname)[1].lower() in IMAGE_EXTENSIONS:
                    samples.append((os.path.join(root, fname), category))
    return samples


def compute_classification_summary(
    y_true: List[str],
    y_pred: List[str],
    labels: Tuple[str, ...] = tuple(CATEGORIES),
) -> Dict[str, Any]:
    total = len(y_true)
    if total == 0:
        raise ValueError("Cannot compute classification metrics on 0 samples.")

    label_to_idx = {label: idx for idx, label in enumerate(labels)}
    k = len(labels)
    matrix = [[0 for _ in range(k)] for _ in range(k)]
    correct = 0
    for truth, pred in zip(y_true, y_pred):
        if truth == pred:
            correct += 1
        if truth in label_to_idx and pred in label_to_idx:
            matrix[label_to_idx[truth]][label_to_idx[pred]] += 1

    per_class: Dict[str, Dict[str, Any]] = {}
    f1_scores: List[float] = []
    weighted_f1_sum = 0.0
    for idx, label in enumerate(labels):
        tp = matrix[idx][idx]
        fp = sum(matrix[r][idx] for r in range(k) if r != idx)
        fn = sum(matrix[idx][c] for c in range(k) if c != idx)
        support = tp + fn
        precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
        recall = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        per_class[label] = {
            "precision": round(precision, 6),
            "recall": round(recall, 6),
            "f1": round(f1, 6),
            "support": support,
        }
        f1_scores.append(f1)
        weighted_f1_sum += f1 * support

    return {
        "total_samples": total,
        "correct_predictions": correct,
        "accuracy": round(correct / total, 6),
        "macro_f1": round(sum(f1_scores) / len(f1_scores), 6),
        "weighted_f1": round(weighted_f1_sum / total, 6),
        "labels": list(labels),
        "confusion_matrix": matrix,
        "per_class_metrics": per_class,
    }


def evaluate_independent_test_set(
    test_dir: str = os.path.join(PROJECT_ROOT, "ml", "dataset", "test"),
    predict_fn: Optional[Callable[[str], Tuple[str, float]]] = None,
) -> Dict[str, Any]:
    """
    Evaluate classifier on an independent held-out `test_dir`.
    Fails closed when `test_dir` is missing or empty — zero metric fabrication.
    """
    if not os.path.isdir(test_dir):
        return {
            "status": "BLOCKED_NO_INDEPENDENT_TEST_SET",
            "test_dir": os.path.abspath(test_dir),
            "message": "Independent held-out test set directory (ml/dataset/test/) does not exist. Metrics cannot be computed or fabricated from validation data.",
        }

    samples = collect_labeled_images(test_dir)
    if not samples:
        return {
            "status": "BLOCKED_NO_INDEPENDENT_TEST_SET",
            "test_dir": os.path.abspath(test_dir),
            "message": "No labeled waste images found under independent test directory.",
        }

    if predict_fn is None:
        from services.image_classifier import classify_waste_image

        def _default_predict(path: str) -> Tuple[str, float]:
            with open(path, "rb") as handle:
                return classify_waste_image(handle)

        predict_fn = _default_predict

    y_true: List[str] = []
    y_pred: List[str] = []
    for filepath, expected_cat in samples:
        pred_cat, _ = predict_fn(filepath)
        y_true.append(expected_cat)
        y_pred.append(pred_cat)

    metrics = compute_classification_summary(y_true, y_pred)
    metrics["status"] = "EVALUATED_INDEPENDENT_TEST_SET"
    metrics["test_dir"] = os.path.abspath(test_dir)
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Fail-closed independent held-out ML test set evaluation.")
    parser.add_argument("--test-dir", default=os.path.join(PROJECT_ROOT, "ml", "dataset", "test"))
    parser.add_argument("--output-json", default="")
    args = parser.parse_args()

    result = evaluate_independent_test_set(args.test_dir)
    rendered = json.dumps(result, indent=2)
    if args.output_json:
        os.makedirs(os.path.dirname(os.path.abspath(args.output_json)), exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as handle:
            handle.write(rendered + "\n")
    print(rendered)
    return 0 if result.get("status") == "EVALUATED_INDEPENDENT_TEST_SET" else 2


if __name__ == "__main__":
    raise SystemExit(main())
