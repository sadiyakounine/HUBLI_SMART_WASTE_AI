# ==============================================================================
# Hubli Smart Waste AI — Machine Learning Inference Module (Phase 1)
# 
# Separate Models:
#   1. Logistic Regression: Waste Category Classification (Wet, Dry, Sanitary, Special-care)
#   2. Random Forest: Cleanup Priority / Urgency Prediction (Low, Medium, High, Urgent)
# ==============================================================================

import os
import joblib

_CATEGORY_MODEL = None
_PRIORITY_MODEL = None

def get_model_paths():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    return {
        "category": os.path.join(base_dir, "category_model.pkl"),
        "priority": os.path.join(base_dir, "priority_model.pkl"),
        "legacy": os.path.join(base_dir, "waste_classifier_model.pkl")
    }

def load_models():
    """Loads the separate Category (Logistic Regression) and Priority (Random Forest) models."""
    global _CATEGORY_MODEL, _PRIORITY_MODEL
    paths = get_model_paths()

    if _CATEGORY_MODEL is None or _PRIORITY_MODEL is None:
        if not os.path.exists(paths["category"]) or not os.path.exists(paths["priority"]):
            from .train_classifier import train_and_evaluate_models
            train_and_evaluate_models()

        if os.path.exists(paths["category"]):
            _CATEGORY_MODEL = joblib.load(paths["category"])
        if os.path.exists(paths["priority"]):
            _PRIORITY_MODEL = joblib.load(paths["priority"])

        # Fallback to legacy bundle if separate files missing
        if _CATEGORY_MODEL is None or _PRIORITY_MODEL is None:
            if os.path.exists(paths["legacy"]):
                bundle = joblib.load(paths["legacy"])
                _CATEGORY_MODEL = bundle.get("category_model")
                _PRIORITY_MODEL = bundle.get("priority_model")

    return _CATEGORY_MODEL, _PRIORITY_MODEL

def predict_category(description: str) -> dict:
    """
    Component 1: Logistic Regression Waste Category Classifier
    Takes complaint text and predicts: 'Wet', 'Dry', 'Sanitary', or 'Special-care'
    with exact class posterior probability (confidence score).
    """
    if not description or not str(description).strip():
        return {
            "waste_category": "Unclassified",
            "category_confidence": 0.0,
            "algorithm": "Logistic Regression (TF-IDF)",
            "status": "empty_input"
        }

    clean_text = str(description).strip()
    cat_model, _ = load_models()
    if cat_model is None:
        return {"waste_category": "Unclassified", "category_confidence": 0.0, "status": "model_error"}

    category = cat_model.predict([clean_text])[0]
    cat_probs = cat_model.predict_proba([clean_text])[0]
    cat_conf = float(max(cat_probs) * 100.0)

    return {
        "waste_category": category,
        "category_confidence": round(cat_conf, 1),
        "algorithm": "Logistic Regression (TF-IDF N-Gram)",
        "status": "success"
    }

def predict_priority(description: str, category: str = None) -> dict:
    """
    Component 2: Random Forest Cleanup Priority Predictor
    Takes complaint text and optional category context to predict urgency:
    'Low', 'Medium', 'High', or 'Urgent' with confidence score.
    """
    if not description or not str(description).strip():
        return {
            "priority": "Medium",
            "priority_confidence": 0.0,
            "algorithm": "Random Forest Classifier (Enriched Features + 150 Trees)",
            "status": "empty_input"
        }

    clean_text = str(description).strip()
    _, pri_model = load_models()
    if pri_model is None:
        return {"priority": "Medium", "priority_confidence": 0.0, "status": "model_error"}

    # Infer or normalize category context
    if not category or not str(category).strip():
        inferred = predict_category(clean_text)
        cat_context = inferred.get("waste_category", "General")
        if cat_context == "Unclassified":
            cat_context = "General"
    else:
        cat_context = str(category).strip()

    combined_input = f"Category: {cat_context} | Description: {clean_text}"

    priority = pri_model.predict([combined_input])[0]
    pri_probs = pri_model.predict_proba([combined_input])[0]
    pri_conf = float(max(pri_probs) * 100.0)

    return {
        "priority": priority,
        "priority_confidence": round(pri_conf, 1),
        "algorithm": "Random Forest Classifier (Enriched Features + 150 Trees)",
        "status": "success"
    }

def predict_waste(description: str) -> dict:
    """
    Unified Inference Interface: Combines Logistic Regression (Category)
    and Random Forest (Priority) for real-time frontend and REST API responses.
    """
    cat_res = predict_category(description)
    pri_res = predict_priority(description, category=cat_res.get("waste_category"))

    return {
        "description": str(description).strip() if description else "",
        "waste_category": cat_res["waste_category"],
        "category_confidence": cat_res["category_confidence"],
        "category_algorithm": cat_res["algorithm"],
        "priority": pri_res["priority"],
        "priority_confidence": pri_res["priority_confidence"],
        "priority_algorithm": pri_res["algorithm"],
        "notice": "Demonstration prediction evaluated on synthetic training data. Academic prototype only.",
        "is_demonstration": True
    }

if __name__ == "__main__":
    test_cases = [
        "Rotten tomatoes, cabbage leaves and leftover sambar dumped in open drain",
        "Clean flattened cardboard boxes and paper cartons tied and stacked neatly",
        "Used medical injection syringes, blood vials and discarded blister packs",
        "Used baby diapers and soiled sanitary pads littering sidewalk",
        "",  # Empty test
        "    "  # Whitespace test
    ]
    print("Testing Separate ML Predictors (Logistic Regression + Random Forest):")
    for text in test_cases:
        res = predict_waste(text)
        print(f"\nInput: \"{text}\"")
        print(f" -> Category: {res['waste_category']} ({res['category_confidence']}%) [{res['category_algorithm']}]")
        print(f" -> Priority: {res['priority']} ({res['priority_confidence']}%) [{res['priority_algorithm']}]")
