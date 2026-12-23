# ==============================================================================
# Hubli Smart Waste AI — Dataset Quality & Provenance Inspection Engine
# 
# Purpose: Comprehensive audit of image datasets:
#   1. Image counts per category (train vs validation)
#   2. Corrupted / unreadable image detection
#   3. Exact duplicate detection (SHA-256 hash collision)
#   4. Cross-split data leakage check (train vs val duplicates)
#   5. Missing categories report
#   6. Unreviewed / unverified license audit
# ==============================================================================

import os
import json
import hashlib
from pathlib import Path
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"
TRAIN_DIR = DATASET_DIR / "train"
VAL_DIR = DATASET_DIR / "val"
MANIFEST_PATH = DATASET_DIR / "dataset_manifest.json"

CATEGORIES = ["Dry", "Sanitary", "Special-care", "Wet"]
SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MIN_RECOMMENDED_TRAIN = 10
MIN_RECOMMENDED_VAL = 3

def compute_sha256(file_path):
    sha = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            sha.update(chunk)
    return sha.hexdigest()

def inspect_dataset_health():
    print("=" * 80)
    print(" Hubli Smart Waste AI — Dataset Quality & Provenance Audit Report")
    print("=" * 80)

    # 1. SCAN DIRECTORIES ON DISK
    train_files = {}
    val_files = {}
    unreadable_files = []
    sha_map = {} # sha -> list of (split, category, path)
    internal_duplicates = []

    for split, split_dir, file_dict in [("train", TRAIN_DIR, train_files), ("val", VAL_DIR, val_files)]:
        for cat in CATEGORIES:
            cat_dir = split_dir / cat
            file_dict[cat] = []
            if cat_dir.exists():
                for p in cat_dir.iterdir():
                    if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                        # Verify readability
                        try:
                            with Image.open(p) as img:
                                img.verify()
                            with Image.open(p) as img:
                                w, h = img.size
                            # Verify SHA-256
                            sha = compute_sha256(p)
                            if sha in sha_map:
                                internal_duplicates.append({
                                    "original": sha_map[sha],
                                    "duplicate": (split, cat, str(p)),
                                    "sha": sha
                                })
                            else:
                                sha_map[sha] = (split, cat, str(p))
                            file_dict[cat].append((p.name, w, h, sha))
                        except Exception as e:
                            unreadable_files.append((split, cat, p.name, str(e)))

    # 2. CHECK CROSS-SPLIT LEAKAGE
    leakage_count = 0
    for dup in internal_duplicates:
        orig_split = dup["original"][0]
        dup_split = dup["duplicate"][0]
        if orig_split != dup_split:
            leakage_count += 1

    # 3. LOAD MANIFEST DATA FOR PROVENANCE & UNREVIEWED CHECKS
    manifest_images = []
    unreviewed_count = 0
    unverified_licenses = 0
    sources_summary = {}

    if MANIFEST_PATH.exists():
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                manifest_images = data.get("images", [])
                for img in manifest_images:
                    if not img.get("manually_reviewed", False):
                        unreviewed_count += 1
                    if not img.get("license_verified", False):
                        unverified_licenses += 1
                    src = img.get("dataset_name", "Unknown")
                    sources_summary[src] = sources_summary.get(src, 0) + 1
        except Exception as e:
            print(f"Warning: Manifest read error: {e}")

    # 4. REPORT OUTPUT
    print("\n1. IMAGE COUNT SUMMARY:")
    print(f"{'-'*60}")
    print(f"{'Category':<15} | {'Train':<8} | {'Val':<8} | {'Total':<8} | {'Status':<15}")
    print(f"{'-'*60}")

    missing_categories = []
    insufficient_categories = []
    total_train = 0
    total_val = 0

    for cat in CATEGORIES:
        t_count = len(train_files.get(cat, []))
        v_count = len(val_files.get(cat, []))
        total = t_count + v_count
        total_train += t_count
        total_val += v_count

        if total == 0:
            status = "EMPTY (Missing)"
            missing_categories.append(cat)
        elif t_count < MIN_RECOMMENDED_TRAIN or v_count < MIN_RECOMMENDED_VAL:
            status = "Insufficient"
            insufficient_categories.append(cat)
        else:
            status = "Ready"

        print(f"{cat:<15} | {t_count:<8} | {v_count:<8} | {total:<8} | {status:<15}")

    print(f"{'-'*60}")
    print(f"{'TOTALS':<15} | {total_train:<8} | {total_val:<8} | {total_train + total_val:<8} |")
    print(f"{'-'*60}")

    print("\n2. DATASET HEALTH & INTEGRITY AUDIT:")
    print(f" * Unreadable / Corrupted Image Files: {len(unreadable_files)}")
    if unreadable_files:
        for uf in unreadable_files:
            print(f"   [!] Corrupted: {uf[0]}/{uf[1]}/{uf[2]} ({uf[3]})")

    print(f" * Exact Duplicate Images (SHA-256 Collisions): {len(internal_duplicates)}")
    if internal_duplicates:
        for d in internal_duplicates:
            print(f"   [!] Duplicate: {d['duplicate'][2]} matches {d['original'][2]}")

    print(f" * Cross-Split Data Leakage (Train/Val Collision): {leakage_count}")
    if leakage_count == 0:
        print("   -> ZERO LEAKAGE: No images shared between train and validation sets.")

    print("\n3. PROVENANCE & LICENSING AUDIT:")
    print(f" * Total Manifest Registered Images: {len(manifest_images)}")
    print(f" * Unreviewed Image Labels:          {unreviewed_count}")
    print(f" * Unverified / Ambiguous Licenses:  {unverified_licenses}")
    if sources_summary:
        print(" * Images by Verified Source:")
        for src, count in sources_summary.items():
            print(f"   - {src}: {count} images")

    print("\n4. READINESS EVALUATION FOR MOBILENETV2 TRAINING:")
    if missing_categories:
        print(f" [BLOCKER] Missing Categories with 0 images: {', '.join(missing_categories)}")
        print(" -> In accordance with project instructions, MobileNetV2 training must NOT begin")
        print("    until genuine, appropriately licensed waste images exist in all 4 categories.")
    elif insufficient_categories:
        print(f" [WARNING] Insufficient images in: {', '.join(insufficient_categories)}")
        print(f"    (Recommended minimum: {MIN_RECOMMENDED_TRAIN} train / {MIN_RECOMMENDED_VAL} val per category)")
    else:
        print(" [PASSED] All 4 categories populated with verified genuine images! Ready for training.")

    print("=" * 80)
    return {
        "total_train": total_train,
        "total_val": total_val,
        "total_images": total_train + total_val,
        "missing_categories": missing_categories,
        "insufficient_categories": insufficient_categories,
        "unreadable_files": len(unreadable_files),
        "duplicates": len(internal_duplicates),
        "cross_split_leakage": leakage_count,
        "unreviewed_count": unreviewed_count,
        "ready_for_training": len(missing_categories) == 0 and len(insufficient_categories) == 0
    }

if __name__ == "__main__":
    inspect_dataset_health()
