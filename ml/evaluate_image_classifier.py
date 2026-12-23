"""
Hubli Smart Waste AI — MobileNetV2 Deep Learning Evaluation Engine
Phase 4 Final Model Evaluation Script

Inference-only evaluation on all 1,444 validation samples:
1. Loads best model (ml/mobilenetv2_waste_classifier.keras) with compile=False
2. Evaluates without data augmentation (batch_size=16, shuffle=False)
3. Computes:
   - Overall Accuracy, Validation Loss, Correct & Incorrect Counts
   - Per-Class Precision, Recall, F1-Score, Support
   - Macro and Weighted F1-Scores
   - 4x4 Raw and Normalized Confusion Matrices
   - Misclassification analysis (list of misclassified files, true/pred labels, confidence)
   - Visual inspection artifacts: confusion matrix heatmap, training history curves, misclassified contact sheet
4. Updates ml/image_model_metadata.json with academic disclaimer
"""

import os
import sys
import json
import csv
from pathlib import Path
import numpy as np
import tensorflow as tf
from sklearn.metrics import (
    accuracy_score,
    precision_recall_fscore_support,
    classification_report,
    confusion_matrix,
    f1_score
)
import matplotlib
matplotlib.use("Agg")  # Non-interactive backend
import matplotlib.pyplot as plt

# Paths
BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"
VAL_DIR = DATASET_DIR / "val"
BEST_MODEL_PATH = BASE_DIR / "mobilenetv2_waste_classifier.keras"
STATE_PATH = BASE_DIR / "training_state.json"
METADATA_PATH = BASE_DIR / "image_model_metadata.json"
EVAL_DIR = BASE_DIR / "evaluation"
MISCLASSIFIED_DIR = EVAL_DIR / "misclassified_samples"
INSPECTION_DIR = DATASET_DIR / "inspection"

CATEGORIES = ["Dry", "Sanitary", "Special-care", "Wet"]
IMG_HEIGHT = 224
IMG_WIDTH = 224
BATCH_SIZE = 16

def run_evaluation():
    print("=" * 80)
    print(" HUBLI SMART WASTE AI — MOBILENETV2 FINAL MODEL EVALUATION")
    print("=" * 80)

    # 1. Setup Directories
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    MISCLASSIFIED_DIR.mkdir(parents=True, exist_ok=True)
    INSPECTION_DIR.mkdir(parents=True, exist_ok=True)

    # 2. Verify Checkpoint
    if not BEST_MODEL_PATH.exists():
        raise FileNotFoundError(f"Best checkpoint not found: {BEST_MODEL_PATH}")

    print(f"\n[STEP 1] Loading Best Checkpoint in Inference Mode (compile=False)...")
    print(f" Source: {BEST_MODEL_PATH}")
    model = tf.keras.models.load_model(str(BEST_MODEL_PATH), compile=False)
    print(f" Model Name        : {model.name}")
    print(f" Input Tensor      : {model.input_shape}")
    print(f" Output Tensor     : {model.output_shape}")
    print(f" Number of Layers  : {len(model.layers)}")

    # 3. Load Validation Dataset (Batch processing, shuffle=False)
    print(f"\n[STEP 2] Loading 1,444 Validation Images (shuffle=False, batch_size={BATCH_SIZE})...")
    val_ds = tf.keras.utils.image_dataset_from_directory(
        VAL_DIR,
        labels="inferred",
        label_mode="categorical",
        class_names=CATEGORIES,
        color_mode="rgb",
        batch_size=BATCH_SIZE,
        image_size=(IMG_HEIGHT, IMG_WIDTH),
        shuffle=False
    )

    file_paths = val_ds.file_paths
    total_samples = len(file_paths)
    print(f" Total validation samples found: {total_samples}")
    if total_samples != 1444:
        print(f" [WARNING] Expected 1,444 samples, found {total_samples}!")

    # Extract ground truth label vectors
    val_labels = []
    for _, lbls in val_ds:
        val_labels.append(lbls.numpy())
    val_labels = np.concatenate(val_labels, axis=0)
    y_true = np.argmax(val_labels, axis=1)

    # 4. Perform Inference
    print(f"\n[STEP 3] Running Batch Prediction over Validation Dataset...")
    preds_prob = model.predict(val_ds, verbose=1)
    y_pred = np.argmax(preds_prob, axis=1)
    confidences = np.max(preds_prob, axis=1)

    # Categorical crossentropy loss
    cce = tf.keras.losses.CategoricalCrossentropy()
    val_loss = float(cce(val_labels, preds_prob).numpy())

    # 5. Compute Quantitative Metrics
    acc = float(accuracy_score(y_true, y_pred))
    correct_count = int(np.sum(y_true == y_pred))
    incorrect_count = int(np.sum(y_true != y_pred))

    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=[0, 1, 2, 3], zero_division=0
    )
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))

    # Confusion matrix
    cm_raw = confusion_matrix(y_true, y_pred, labels=[0, 1, 2, 3])
    cm_norm = cm_raw.astype(float) / cm_raw.sum(axis=1, keepdims=True)

    print("\n" + "=" * 80)
    print(" EVALUATION RESULTS SUMMARY")
    print("=" * 80)
    print(f" Overall Accuracy      : {acc * 100:.2f}% ({correct_count} / {total_samples})")
    print(f" Validation Loss (CCE) : {val_loss:.5f}")
    print(f" Correct Predictions   : {correct_count}")
    print(f" Incorrect Predictions : {incorrect_count}")
    print(f" Macro F1-Score        : {macro_f1 * 100:.2f}%")
    print(f" Weighted F1-Score     : {weighted_f1 * 100:.2f}%")

    print("\nPer-Class Classification Report:")
    report_str = classification_report(y_true, y_pred, target_names=CATEGORIES, digits=4, zero_division=0)
    print(report_str)

    print("Raw Confusion Matrix:")
    print(cm_raw)

    print("\nNormalized Confusion Matrix (%):")
    print(np.round(cm_norm * 100, 2))

    # 6. Misclassification Analysis
    misclassified_indices = np.where(y_true != y_pred)[0]
    misclassified_records = []
    for idx in misclassified_indices:
        record = {
            "index": int(idx),
            "file_path": str(file_paths[idx]),
            "file_name": Path(file_paths[idx]).name,
            "true_class_idx": int(y_true[idx]),
            "true_class": CATEGORIES[y_true[idx]],
            "predicted_class_idx": int(y_pred[idx]),
            "predicted_class": CATEGORIES[y_pred[idx]],
            "confidence": round(float(confidences[idx]), 4),
            "probabilities": {CATEGORIES[i]: round(float(preds_prob[idx][i]), 4) for i in range(4)}
        }
        misclassified_records.append(record)

    print(f"\nMisclassified Samples: {len(misclassified_records)} found.")

    # Save misclassified records (JSON + CSV)
    misc_json_path = MISCLASSIFIED_DIR / "misclassified_report.json"
    with open(misc_json_path, "w", encoding="utf-8") as f:
        json.dump(misclassified_records, f, indent=2)

    misc_csv_path = MISCLASSIFIED_DIR / "misclassified_report.csv"
    with open(misc_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Index", "Filename", "True Class", "Predicted Class", "Confidence", "Path"])
        for r in misclassified_records:
            writer.writerow([r["index"], r["file_name"], r["true_class"], r["predicted_class"], r["confidence"], r["file_path"]])

    # Generate Misclassified Contact Sheet
    if len(misclassified_records) > 0:
        num_misc = min(len(misclassified_records), 16)
        cols = 4
        rows = (num_misc + cols - 1) // cols
        fig, axes = plt.subplots(rows, cols, figsize=(16, 4 * rows))
        axes = np.array(axes).reshape(-1)

        for i in range(len(axes)):
            if i < num_misc:
                rec = misclassified_records[i]
                img = tf.keras.utils.load_img(rec["file_path"], target_size=(224, 224))
                axes[i].imshow(img)
                axes[i].set_title(
                    f"True: {rec['true_class']}\nPred: {rec['predicted_class']} ({rec['confidence']*100:.1f}%)",
                    fontsize=10,
                    color="red"
                )
            axes[i].axis("off")
        plt.suptitle(f"Sample Misclassifications (Showing {num_misc} of {len(misclassified_records)})", fontsize=14, fontweight="bold")
        plt.tight_layout()
        contact_sheet_path = MISCLASSIFIED_DIR / "misclassified_contact_sheet.png"
        plt.savefig(contact_sheet_path, dpi=150)
        plt.close()
        print(f" Misclassified contact sheet saved: {contact_sheet_path}")

    # 7. Generate Visualizations
    # (a) Confusion Matrix Heatmap
    fig, ax = plt.subplots(figsize=(8, 7))
    im = ax.imshow(cm_norm, interpolation='nearest', cmap=plt.cm.Blues)
    ax.figure.colorbar(im, ax=ax)
    ax.set(
        xticks=np.arange(4),
        yticks=np.arange(4),
        xticklabels=CATEGORIES,
        yticklabels=CATEGORIES,
        title="Normalized Confusion Matrix — MobileNetV2 Waste Classifier",
        ylabel="True Category",
        xlabel="Predicted Category"
    )
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right", rotation_mode="anchor")

    thresh = cm_norm.max() / 2.0
    for i in range(4):
        for j in range(4):
            text_str = f"{cm_raw[i, j]}\n({cm_norm[i, j]*100:.1f}%)"
            ax.text(j, i, text_str, ha="center", va="center",
                    color="white" if cm_norm[i, j] > thresh else "black",
                    fontsize=10, fontweight="bold" if i == j else "normal")
    plt.tight_layout()
    cm_path = EVAL_DIR / "confusion_matrix.png"
    plt.savefig(cm_path, dpi=200)
    plt.close()
    print(f" Confusion matrix heatmap saved: {cm_path}")

    # (b) Training History Curves (Accuracy & Loss)
    if STATE_PATH.exists():
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            state_data = json.load(f)
        history_list = state_data.get("history", [])
        if len(history_list) > 0:
            epochs_x = [h["epoch"] for h in history_list]
            train_accs = [h["train_accuracy"] * 100 for h in history_list]
            val_accs = [h["val_accuracy"] * 100 for h in history_list]
            train_losses = [h["train_loss"] for h in history_list]
            val_losses = [h["val_loss"] for h in history_list]

            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))

            # Accuracy Plot
            ax1.plot(epochs_x, train_accs, 'o-', color='#1f77b4', label='Training Accuracy (Augmented)')
            ax1.plot(epochs_x, val_accs, 's-', color='#2ca02c', label='Validation Accuracy (Deterministic)')
            ax1.axvline(x=15, color='gray', linestyle='--', alpha=0.6, label='Best Model Checkpoint (Epoch 15)')
            ax1.set_title("Training vs Validation Accuracy Across 15 Epochs", fontsize=12, fontweight="bold")
            ax1.set_xlabel("Epoch", fontsize=10)
            ax1.set_ylabel("Accuracy (%)", fontsize=10)
            ax1.set_xticks(epochs_x)
            ax1.grid(True, linestyle=":", alpha=0.6)
            ax1.legend(loc='lower right')

            # Loss Plot
            ax2.plot(epochs_x, train_losses, 'o-', color='#d62728', label='Training Loss')
            ax2.plot(epochs_x, val_losses, 's-', color='#ff7f0e', label='Validation Loss')
            ax2.axvline(x=15, color='gray', linestyle='--', alpha=0.6, label='Best Model Checkpoint (Epoch 15)')
            ax2.set_title("Training vs Validation Loss Across 15 Epochs", fontsize=12, fontweight="bold")
            ax2.set_xlabel("Epoch", fontsize=10)
            ax2.set_ylabel("Categorical Cross-Entropy Loss", fontsize=10)
            ax2.set_xticks(epochs_x)
            ax2.grid(True, linestyle=":", alpha=0.6)
            ax2.legend(loc='upper right')

            plt.tight_layout()
            history_path = EVAL_DIR / "training_history.png"
            inspection_history_path = INSPECTION_DIR / "training_curves.png"
            plt.savefig(history_path, dpi=200)
            plt.savefig(inspection_history_path, dpi=200)
            plt.close()
            print(f" Training curves saved: {history_path}")

    # 8. Save Classification Report Text & Metrics JSON
    report_txt_path = EVAL_DIR / "classification_report.txt"
    with open(report_txt_path, "w", encoding="utf-8") as f:
        f.write("=" * 80 + "\n")
        f.write(" HUBLI SMART WASTE MANAGEMENT AI — MOBILENETV2 EVALUATION REPORT\n")
        f.write("=" * 80 + "\n\n")
        f.write(f"Evaluated Model Checkpoint: {BEST_MODEL_PATH.name}\n")
        f.write(f"Inference Mode: compile=False (Read-only)\n")
        f.write(f"Total Validation Samples: {total_samples}\n")
        f.write(f"Overall Accuracy: {acc * 100:.2f}%\n")
        f.write(f"Validation Loss: {val_loss:.5f}\n")
        f.write(f"Macro F1-Score: {macro_f1 * 100:.2f}%\n")
        f.write(f"Weighted F1-Score: {weighted_f1 * 100:.2f}%\n")
        f.write(f"Correct Predictions: {correct_count}\n")
        f.write(f"Incorrect Predictions: {incorrect_count}\n\n")
        f.write("-" * 80 + "\n")
        f.write("Per-Class Classification Metrics:\n")
        f.write("-" * 80 + "\n")
        f.write(report_str + "\n\n")
        f.write("-" * 80 + "\n")
        f.write("Confusion Matrix (Raw):\n")
        f.write("-" * 80 + "\n")
        f.write(np.array2string(cm_raw, separator=', ') + "\n\n")
        f.write("-" * 80 + "\n")
        f.write("Confusion Matrix (Normalized %):\n")
        f.write("-" * 80 + "\n")
        f.write(np.array2string(np.round(cm_norm * 100, 2), separator=', ') + "\n\n")
        f.write("=" * 80 + "\n")
        f.write("ACADEMIC NOTICE & DISCLOSURE:\n")
        f.write("Trained and evaluated on genuine external benchmark datasets (TrashNet, RealWaste,\n")
        f.write("Sanitary Waste, Special-care Waste). Total 7,230 images (5,786 train, 1,444 val).\n")
        f.write("This benchmark confirms image classification capability under controlled academic\n")
        f.write("conditions, but does not claim or establish real-world Hubballi municipal telemetry.\n")
        f.write("=" * 80 + "\n")

    eval_json_path = EVAL_DIR / "evaluation_metrics.json"
    eval_metrics = {
        "model_file": str(BEST_MODEL_PATH.name),
        "total_validation_samples": total_samples,
        "overall_accuracy": round(acc, 4),
        "overall_accuracy_percent": round(acc * 100, 2),
        "validation_loss": round(val_loss, 5),
        "correct_predictions": correct_count,
        "incorrect_predictions": incorrect_count,
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "per_class": {
            CATEGORIES[i]: {
                "precision": round(float(precision[i]), 4),
                "recall": round(float(recall[i]), 4),
                "f1_score": round(float(f1[i]), 4),
                "support": int(support[i])
            }
            for i in range(4)
        },
        "confusion_matrix_raw": cm_raw.tolist(),
        "confusion_matrix_normalized": np.round(cm_norm, 4).tolist(),
        "categories": CATEGORIES
    }
    with open(eval_json_path, "w", encoding="utf-8") as f:
        json.dump(eval_metrics, f, indent=2)

    # 9. Update Model Metadata JSON
    metadata = {
        "model_architecture": "MobileNetV2 (Transfer Learning)",
        "pretrained_weights": "ImageNet",
        "input_shape": [IMG_HEIGHT, IMG_WIDTH, 3],
        "num_classes": 4,
        "categories": CATEGORIES,
        "class_indices": {cat: i for i, cat in enumerate(CATEGORIES)},
        "status": "Trained and Evaluated",
        "best_epoch": 15,
        "total_epochs_trained": 15,
        "total_optimizer_steps": 5430,
        "evaluation": {
            "validation_accuracy_percent": round(acc * 100, 2),
            "validation_loss": round(val_loss, 5),
            "macro_f1_percent": round(macro_f1 * 100, 2),
            "weighted_f1_percent": round(weighted_f1 * 100, 2),
            "correct_predictions": correct_count,
            "incorrect_predictions": incorrect_count,
            "total_val_samples": total_samples,
            "per_class": eval_metrics["per_class"]
        },
        "dataset_provenance": {
            "total_images": 7230,
            "train_images": 5786,
            "val_images": 1444,
            "sources": [
                {"name": "TrashNet", "target_class": "Dry", "license": "MIT"},
                {"name": "UCI RealWaste", "target_class": "Wet, Dry", "license": "CC BY 4.0 / Open Access"},
                {"name": "Kirouane Sanitary Pad Waste", "target_class": "Sanitary", "license": "Open Access"},
                {"name": "Harsh Garg Biomedical Waste", "target_class": "Special-care", "license": "Open Access"}
            ]
        },
        "academic_disclosure": "Trained and evaluated on genuine external benchmark datasets (TrashNet, RealWaste, Sanitary Waste, Biomedical Waste). This benchmark evaluation confirms computer vision waste classification capability under academic conditions, but does not claim or establish real-world Hubballi municipal telemetry."
    }
    with open(METADATA_PATH, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)
    print(f" Model metadata updated: {METADATA_PATH}")

    print("\n" + "=" * 80)
    print(" EVALUATION ENGINE EXECUTION COMPLETED")
    print("=" * 80)

if __name__ == "__main__":
    run_evaluation()
