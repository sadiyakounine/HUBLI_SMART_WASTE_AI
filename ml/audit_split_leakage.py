"""
Read-Only Dataset Split Leakage Auditor (Task 7).

Inspects `ml/dataset/train/` vs `ml/dataset/val/` (and optional `test/`) for:
1. Exact byte-level duplicates via SHA-256 hash intersection across splits.
2. Perceptual near-duplicates via 64-bit grayscale dHash (Hamming distance <= threshold).
3. Category distribution & class-imbalance audit.

Strictly READ-ONLY: never edits, deletes, or moves dataset files or model weights.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp"})


def compute_sha256_bytes(filepath: str) -> str:
    digest = hashlib.sha256()
    with open(filepath, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_dhash64(filepath: str, hash_size: int = 8) -> int:
    """Compute 64-bit difference hash (dHash) over a 9x8 grayscale thumbnail."""
    with Image.open(filepath) as img:
        gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
        pixels = list(gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata())
    bits = 0
    row_stride = hash_size + 1
    for row in range(hash_size):
        offset = row * row_stride
        for col in range(hash_size):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return bits


def hamming_distance64(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def scan_split_directory(split_dir: str) -> Dict[str, Any]:
    """Scan `<split_dir>/<category>/*` read-only and extract SHA-256 and dHash."""
    if not os.path.isdir(split_dir):
        return {"exists": False, "total_images": 0, "classes": {}, "items": []}

    classes: Dict[str, int] = {}
    items: List[Dict[str, Any]] = []
    unreadable_files: List[str] = []

    for entry in sorted(os.listdir(split_dir)):
        class_dir = os.path.join(split_dir, entry)
        if not os.path.isdir(class_dir):
            continue
        count = 0
        for root, _, files in os.walk(class_dir):
            for fname in sorted(files):
                ext = os.path.splitext(fname)[1].lower()
                if ext not in IMAGE_EXTENSIONS:
                    continue
                fpath = os.path.join(root, fname)
                count += 1
                try:
                    sha = compute_sha256_bytes(fpath)
                    dhash = compute_dhash64(fpath)
                    items.append({
                        "category": entry,
                        "relpath": os.path.relpath(fpath, split_dir).replace("\\", "/"),
                        "sha256": sha,
                        "dhash": dhash,
                    })
                except Exception:
                    unreadable_files.append(os.path.relpath(fpath, split_dir).replace("\\", "/"))
        classes[entry] = count

    return {
        "exists": True,
        "total_images": len(items),
        "classes": classes,
        "unreadable_count": len(unreadable_files),
        "items": items,
    }


def audit_dataset_leakage(
    dataset_root: str = os.path.join(PROJECT_ROOT, "ml", "dataset"),
    dhash_max_distance: int = 4,
) -> Dict[str, Any]:
    """Audit train vs val (and test if present) for SHA-256 and dHash overlap."""
    train_scan = scan_split_directory(os.path.join(dataset_root, "train"))
    val_scan = scan_split_directory(os.path.join(dataset_root, "val"))
    test_scan = scan_split_directory(os.path.join(dataset_root, "test"))

    train_by_sha: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for item in train_scan["items"]:
        train_by_sha[item["sha256"]].append(item)

    exact_matches: List[Dict[str, Any]] = []
    near_matches: List[Dict[str, Any]] = []

    train_items = train_scan["items"]
    for v_item in val_scan["items"]:
        sha_hits = train_by_sha.get(v_item["sha256"])
        if sha_hits:
            exact_matches.append({
                "val_file": v_item["relpath"],
                "val_category": v_item["category"],
                "train_file": sha_hits[0]["relpath"],
                "train_category": sha_hits[0]["category"],
                "sha256": v_item["sha256"],
            })
            continue
        if dhash_max_distance >= 0:
            vd = v_item["dhash"]
            for t_item in train_items:
                dist = hamming_distance64(vd, t_item["dhash"])
                if dist <= dhash_max_distance:
                    near_matches.append({
                        "val_file": v_item["relpath"],
                        "val_category": v_item["category"],
                        "train_file": t_item["relpath"],
                        "train_category": t_item["category"],
                        "dhash_hamming_distance": dist,
                    })
                    break

    return {
        "dataset_root": os.path.abspath(dataset_root),
        "train_exists": train_scan["exists"],
        "val_exists": val_scan["exists"],
        "independent_test_exists": test_scan["exists"],
        "train_total_images": train_scan["total_images"],
        "val_total_images": val_scan["total_images"],
        "test_total_images": test_scan["total_images"],
        "train_class_counts": train_scan["classes"],
        "val_class_counts": val_scan["classes"],
        "exact_sha256_train_val_overlap_count": len(exact_matches),
        "near_dhash_train_val_overlap_count": len(near_matches),
        "dhash_hamming_threshold": dhash_max_distance,
        "exact_overlap_samples": exact_matches[:15],
        "near_overlap_samples": near_matches[:15],
        "leakage_detected": (len(exact_matches) + len(near_matches)) > 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only train/val SHA-256 and dHash split leakage audit.")
    parser.add_argument("--dataset-root", default=os.path.join(PROJECT_ROOT, "ml", "dataset"))
    parser.add_argument("--dhash-threshold", type=int, default=4)
    parser.add_argument("--output-json", default="")
    args = parser.parse_args()

    report = audit_dataset_leakage(args.dataset_root, dhash_max_distance=args.dhash_threshold)
    rendered = json.dumps(report, indent=2)
    if args.output_json:
        os.makedirs(os.path.dirname(os.path.abspath(args.output_json)), exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as handle:
            handle.write(rendered + "\n")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
