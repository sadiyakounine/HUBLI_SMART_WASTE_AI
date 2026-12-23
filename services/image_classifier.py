# ==============================================================================
# Hubli Smart Waste AI — MobileNetV2 Image Classification Service (Phase 5)
# Real-Time Deep Learning Computer Vision Service for Municipal Waste Segregation
# ==============================================================================

import os
import io
import logging
import threading
from pathlib import Path
from typing import Union, Dict, Any, Tuple
import numpy as np
from PIL import Image

logger = logging.getLogger("HubliSmartWaste.ImageClassifier")

# Base directory for resolving relative paths
BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = BASE_DIR / "ml" / "mobilenetv2_waste_classifier.keras"

# Canonical Class Order (Alphabetical, matches Training and Evaluation)
CATEGORIES = ["Dry", "Sanitary", "Special-care", "Wet"]
CLASS_INDICES = {cat: idx for idx, cat in enumerate(CATEGORIES)}
INPUT_SHAPE = (224, 224)

# Thread-safe Singleton Model Holder
_MODEL_LOCK = threading.Lock()
_CACHED_MODEL = None


def get_model_path() -> Path:
    """Returns the verified absolute path to the MobileNetV2 model file."""
    return MODEL_PATH


def load_image_model(force_reload: bool = False):
    """
    Safely loads the trained MobileNetV2 waste classifier in inference-only mode.
    Uses compile=False to avoid loading training/optimizer state and maximize inference speed.
    Thread-safe lazy-singleton pattern.
    """
    global _CACHED_MODEL
    with _MODEL_LOCK:
        if _CACHED_MODEL is None or force_reload:
            target_path = get_model_path()
            if not target_path.exists():
                error_msg = f"Model checkpoint not found at: {target_path}"
                logger.error(error_msg)
                raise FileNotFoundError(error_msg)

            logger.info(f"Loading MobileNetV2 waste classifier from: {target_path}")
            # Defer TensorFlow import until model inference is actually requested
            os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
            import tensorflow as tf

            # Load in pure inference mode (compile=False)
            model = tf.keras.models.load_model(str(target_path), compile=False)
            _CACHED_MODEL = model
            logger.info("MobileNetV2 waste classifier loaded successfully.")
        return _CACHED_MODEL


def preprocess_image(
    image_input: Union[str, Path, bytes, io.BytesIO, Image.Image]
) -> Tuple[np.ndarray, Tuple[int, int]]:
    """
    Validates and preprocesses an input image for MobileNetV2:
    1. Opens image from file path, bytes, BytesIO, or PIL Image.
    2. Converts color space strictly to RGB (3 channels).
    3. Resizes to (224, 224) using high-quality bilinear interpolation.
    4. Converts to float32 NumPy array with values in [0.0, 255.0] and batch dimension (1, 224, 224, 3).
    
    IMPORTANT: The MobileNetV2 Keras model graph already incorporates internal
    'true_divide' (/ 127.5) and 'subtract' (- 1.0) layers. Therefore, input values
    MUST remain in the raw [0.0, 255.0] range to prevent double-preprocessing.
    """
    img = None
    original_size = (0, 0)

    if isinstance(image_input, Image.Image):
        img = image_input
        original_size = img.size
    elif isinstance(image_input, (str, Path)):
        file_path = Path(image_input)
        if not file_path.exists() or not file_path.is_file():
            raise FileNotFoundError(f"Image file does not exist: {file_path}")
        if file_path.stat().st_size == 0:
            raise ValueError(f"Image file is empty (0 bytes): {file_path}")
        img = Image.open(file_path)
        original_size = img.size
    elif isinstance(image_input, bytes):
        if len(image_input) == 0:
            raise ValueError("Image byte stream is empty (0 bytes).")
        img = Image.open(io.BytesIO(image_input))
        original_size = img.size
    elif hasattr(image_input, "read"):
        # File-like object (e.g., Flask request.files or io.BytesIO)
        raw_bytes = image_input.read()
        if len(raw_bytes) == 0:
            raise ValueError("Uploaded file stream is empty (0 bytes).")
        img = Image.open(io.BytesIO(raw_bytes))
        original_size = img.size
        # Reset pointer if seekable
        if hasattr(image_input, "seek"):
            try:
                image_input.seek(0)
            except Exception:
                pass
    else:
        raise TypeError(f"Unsupported image input type: {type(image_input)}")

    # Ensure 3-channel RGB (handles RGBA, grayscale, CMYK, etc.)
    if img.mode != "RGB":
        img = img.convert("RGB")

    # Resize to model input shape (224, 224)
    img_resized = img.resize(INPUT_SHAPE, Image.Resampling.BILINEAR)

    # Convert to float32 array in [0.0, 255.0]
    img_array = np.array(img_resized, dtype=np.float32)

    # Add batch dimension -> (1, 224, 224, 3)
    img_tensor = np.expand_dims(img_array, axis=0)

    return img_tensor, original_size


def classify_waste_image(
    image_input: Union[str, Path, bytes, io.BytesIO, Image.Image]
) -> Dict[str, Any]:
    """
    Main entry point for single-image waste category classification.
    
    Returns structured dictionary:
    {
        "success": bool,
        "predicted_category": str,
        "category_index": int,
        "confidence": float (0.0 to 100.0),
        "probabilities": dict {class_name: float},
        "original_dimensions": tuple (width, height),
        "model_architecture": str,
        "status": str ("success" or "error"),
        "error": str (only if success is False),
        "academic_disclosure": str
    }
    """
    try:
        # Preprocess input image
        img_tensor, original_size = preprocess_image(image_input)

        # Load or retrieve cached model
        model = load_image_model()

        # Run model inference in eval mode (training=False)
        # Calling model directly avoids Keras predict overhead for single samples
        predictions = model(img_tensor, training=False).numpy()[0]

        # Extract predictions
        pred_idx = int(np.argmax(predictions))
        predicted_class = CATEGORIES[pred_idx]
        confidence_percent = round(float(predictions[pred_idx] * 100.0), 2)

        # Build class probabilities dictionary
        probabilities = {
            CATEGORIES[i]: round(float(predictions[i] * 100.0), 2)
            for i in range(len(CATEGORIES))
        }

        return {
            "success": True,
            "predicted_category": predicted_class,
            "category_index": pred_idx,
            "confidence": confidence_percent,
            "probabilities": probabilities,
            "original_dimensions": list(original_size),
            "model_architecture": "MobileNetV2 (Transfer Learning, 224x224 RGB)",
            "status": "success",
            "academic_disclosure": (
                "Trained and evaluated on genuine external benchmark datasets "
                "(TrashNet, RealWaste, Sanitary Waste, Biomedical Waste). "
                "Confirms computer vision capability under academic conditions, "
                "without claiming real-world Hubballi municipal telemetry."
            )
        }

    except Exception as e:
        logger.warning(f"Image classification failed: {e}")
        return {
            "success": False,
            "error": str(e),
            "predicted_category": "Unclassified",
            "category_index": -1,
            "confidence": 0.0,
            "probabilities": {cat: 0.0 for cat in CATEGORIES},
            "status": "error",
            "model_architecture": "MobileNetV2 (Transfer Learning)",
            "academic_disclosure": (
                "Trained and evaluated on genuine external benchmark datasets. "
                "Academic demonstration prototype."
            )
        }
