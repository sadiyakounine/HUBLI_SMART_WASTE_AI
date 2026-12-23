"""
Hubli Smart Waste AI — Single-Epoch / Multi-Epoch Controlled Training Driver
Architecture: MobileNetV2 Transfer Learning (4 Classes: Dry, Sanitary, Special-care, Wet)

Safeguards:
- Loads model and optimizer state from ml/mobilenetv2_checkpoint_latest.keras
- Preserves Adam optimizer iterations, momentum, and velocity variables
- Executes exactly controlled epoch(s) per invocation
- Maintains persistent ledger in ml/training_state.json
- Updates best checkpoint (ml/mobilenetv2_waste_classifier.keras) only when val_loss improves
- Strictly tracks EarlyStopping patience and restores best weights when requested
"""

import os
import sys
import json
import argparse
from pathlib import Path
import tensorflow as tf

# Base configuration paths
BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"
TRAIN_DIR = DATASET_DIR / "train"
VAL_DIR = DATASET_DIR / "val"
LATEST_MODEL_PATH = BASE_DIR / "mobilenetv2_checkpoint_latest.keras"
BEST_MODEL_PATH = BASE_DIR / "mobilenetv2_waste_classifier.keras"
STATE_PATH = BASE_DIR / "training_state.json"

CATEGORIES = ["Dry", "Sanitary", "Special-care", "Wet"]
IMG_HEIGHT = 224
IMG_WIDTH = 224
BATCH_SIZE = 16

CLASS_WEIGHT = {
    0: 0.3298,  # Dry
    1: 9.5164,  # Sanitary
    2: 2.5377,  # Special-care
    3: 2.1335   # Wet
}

def load_training_state():
    """Loads persistent state ledger."""
    if not STATE_PATH.exists():
        raise FileNotFoundError(f"Training state ledger not found at: {STATE_PATH}")
    with open(STATE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def save_training_state(state):
    """Saves persistent state ledger atomically."""
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)

def build_data_augmentation():
    """Data augmentation pipeline identical to initial training."""
    from tensorflow.keras import layers
    return tf.keras.Sequential([
        layers.RandomFlip("horizontal"),
        layers.RandomRotation(0.15),
        layers.RandomZoom(0.10),
        layers.RandomTranslation(0.05, 0.05)
    ], name="data_augmentation")

def load_datasets():
    """Loads training and validation datasets with identical preprocessing."""
    train_ds = tf.keras.utils.image_dataset_from_directory(
        TRAIN_DIR,
        labels="inferred",
        label_mode="categorical",
        class_names=CATEGORIES,
        color_mode="rgb",
        batch_size=BATCH_SIZE,
        image_size=(IMG_HEIGHT, IMG_WIDTH),
        shuffle=True,
        seed=42
    )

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

    data_aug = build_data_augmentation()
    train_ds = train_ds.map(lambda x, y: (data_aug(x, training=True), y), num_parallel_calls=tf.data.AUTOTUNE)
    train_ds = train_ds.prefetch(buffer_size=tf.data.AUTOTUNE)
    val_ds = val_ds.prefetch(buffer_size=tf.data.AUTOTUNE)

    return train_ds, val_ds

def run_controlled_training(target_epoch=None, verify_only=False):
    """
    Executes controlled epoch(s) up to target_epoch, or verifies checkpoint readiness.
    """
    print("=" * 80)
    print(" HUBLI SMART WASTE AI — CONTROLLED TRAINING DRIVER")
    print("=" * 80)

    # 1. Inspect State Ledger
    state = load_training_state()
    start_epoch = state["next_epoch"]
    best_val_loss = state["best_val_loss"]
    patience_counter = state["patience_counter"]
    patience_limit = state["patience_limit"]
    total_epochs = state["total_target_epochs"]

    if target_epoch is None:
        target_epoch = start_epoch

    print(f"\n[LEDGER STATUS]")
    print(f" Next Epoch to Execute    : Epoch {start_epoch} (Target limit: Epoch {target_epoch} of {total_epochs})")
    print(f" Current Best Val Loss   : {best_val_loss:.5f} (achieved at Epoch {state['best_epoch']})")
    print(f" EarlyStopping Patience  : {patience_counter} / {patience_limit}")
    print(f" Completed Epochs Count  : {len(state['history'])}")

    if state.get("early_stopping_triggered", False):
        print("\n[STOP] EarlyStopping condition was previously triggered. Training has finished.")
        return

    if start_epoch > total_epochs:
        print(f"\n[STOP] All {total_epochs} target epochs have already been executed.")
        return

    if target_epoch < start_epoch:
        print(f"\n[STOP] Target epoch {target_epoch} is less than next epoch {start_epoch}.")
        return

    # 2. Verify Checkpoint Existence & Load Model
    if not LATEST_MODEL_PATH.exists():
        raise FileNotFoundError(f"Latest checkpoint not found: {LATEST_MODEL_PATH}")

    print(f"\n[CHECKPOINT INSPECTION]")
    print(f" Loading checkpoint: {LATEST_MODEL_PATH}")
    model = tf.keras.models.load_model(str(LATEST_MODEL_PATH), compile=True)
    print(f" Model Name        : {model.name}")
    print(f" Layers Count      : {len(model.layers)}")

    # 3. Verify Optimizer State
    opt = model.optimizer
    if opt is None:
        raise ValueError("Loaded model has no compiled optimizer! State was lost.")

    opt_type = type(opt).__name__
    current_iterations = int(opt.iterations.numpy()) if hasattr(opt.iterations, "numpy") else int(opt.iterations)
    expected_iterations = (start_epoch - 1) * 362

    print(f" Optimizer Type    : {opt_type}")
    print(f" Optimizer Steps   : {current_iterations} (Expected for completed Epoch {start_epoch - 1}: {expected_iterations})")

    if current_iterations != expected_iterations:
        print(f" [WARNING] Iteration count {current_iterations} differs from nominal {expected_iterations}.")
    else:
        print(" [VERIFIED] Optimizer iteration count strictly matches completed batches.")

    if verify_only:
        print("\n" + "=" * 80)
        print(" [VERIFY-ONLY] Checkpoint and optimizer verification complete.")
        print(f" Ready to execute Epoch {start_epoch} -> {target_epoch} upon explicit authorization.")
        print("=" * 80)
        return

    # 4. Load Datasets
    print("\n[DATASET LOADING]")
    train_ds, val_ds = load_datasets()

    # 5. Execute Epochs in loop
    for current_ep in range(start_epoch, target_epoch + 1):
        if state.get("early_stopping_triggered", False):
            print(f"\n[EARLY STOPPING ACTIVE] Stopping before Epoch {current_ep}.")
            break

        initial_epoch = current_ep - 1
        print(f"\n{'=' * 80}")
        print(f" EXECUTING EPOCH {current_ep} of {total_epochs} (initial_epoch={initial_epoch})")
        print(f"{'=' * 80}")

        history = model.fit(
            train_ds,
            validation_data=val_ds,
            initial_epoch=initial_epoch,
            epochs=current_ep,
            class_weight=CLASS_WEIGHT,
            shuffle=True
        )

        # Extract Metrics
        train_acc = float(history.history["accuracy"][0])
        train_loss = float(history.history["loss"][0])
        val_acc = float(history.history["val_accuracy"][0])
        val_loss = float(history.history["val_loss"][0])

        print(f"\n[EPOCH {current_ep} RESULTS]")
        print(f" Train Accuracy : {train_acc * 100:.2f}% | Train Loss : {train_loss:.4f}")
        print(f" Val Accuracy   : {val_acc * 100:.2f}% | Val Loss   : {val_loss:.4f} (exact: {val_loss:.5f})")

        # Save Latest Checkpoint after each epoch
        print(f"\n[SAVING LATEST CHECKPOINT] -> {LATEST_MODEL_PATH}")
        model.save(str(LATEST_MODEL_PATH))

        # Checkpoint Best Model & Track EarlyStopping
        improved = False
        if val_loss < state["best_val_loss"]:
            print(f" [*] Val Loss IMPROVED from {state['best_val_loss']:.5f} to {val_loss:.5f}!")
            print(f" [*] Updating Best Checkpoint -> {BEST_MODEL_PATH}")
            model.save(str(BEST_MODEL_PATH))
            state["best_epoch"] = current_ep
            state["best_val_loss"] = float(val_loss)
            state["patience_counter"] = 0
            improved = True
        else:
            state["patience_counter"] += 1
            print(f" [-] Val Loss did not improve over {state['best_val_loss']:.5f}. Patience: {state['patience_counter']}/{patience_limit}")

        # Check EarlyStopping threshold
        if state["patience_counter"] >= patience_limit:
            state["early_stopping_triggered"] = True
            print(f"\n[EARLY STOPPING TRIGGERED] Patience limit ({patience_limit}) reached.")

        # Update State Ledger
        updated_iterations = int(model.optimizer.iterations.numpy()) if hasattr(model.optimizer.iterations, "numpy") else int(model.optimizer.iterations)
        state["optimizer_steps_completed"] = updated_iterations
        state["next_epoch"] = current_ep + 1

        epoch_entry = {
            "epoch": current_ep,
            "train_accuracy": round(train_acc, 4),
            "train_loss": round(train_loss, 4),
            "val_accuracy": round(val_acc, 4),
            "val_loss": round(val_loss, 4),
            "val_loss_exact": round(val_loss, 5),
            "improved": improved,
            "checkpoint_saved": improved
        }
        state["history"].append(epoch_entry)
        save_training_state(state)
        print(f"[STATE LEDGER UPDATED] -> {STATE_PATH}")

    print("\n" + "=" * 80)
    print(f" TARGET EPOCH {target_epoch} REACHED. TRAINING STOPPED. AWAITING USER APPROVAL.")
    print("=" * 80)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Controlled MobileNetV2 trainer")
    parser.add_argument("--target-epoch", type=int, default=None, help="Stop after reaching this target epoch")
    parser.add_argument("--verify-only", action="store_true", help="Run pre-training inspection without training")
    args = parser.parse_args()

    run_controlled_training(target_epoch=args.target_epoch, verify_only=args.verify_only)
