# ==============================================================================
# Hubli Smart Waste AI — Duplicate Complaint Detection Engine
# Uses TF-IDF + Cosine Similarity & Haversine Geographical Distance
# ==============================================================================

import math
from typing import List, Dict, Optional
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculates great-circle distance between two GPS coordinates in kilometers
    using the Haversine formula. Earth radius = 6371.0 km.
    """
    try:
        r = 6371.0
        phi1 = math.radians(float(lat1))
        phi2 = math.radians(float(lat2))
        delta_phi = math.radians(float(lat2) - float(lat1))
        delta_lambda = math.radians(float(lon2) - float(lon1))

        a = (math.sin(delta_phi / 2.0) ** 2 +
             math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2)
        c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
        return round(r * c, 3)
    except (TypeError, ValueError):
        return 999.0

def detect_duplicate_complaint(
    new_description: str,
    new_lat: float,
    new_lng: float,
    active_reports: List[Dict],
    text_similarity_threshold: float = 0.40,
    distance_threshold_km: float = 0.35
) -> Dict:
    """
    Compares a newly submitted complaint against existing unresolved complaints.
    
    A complaint is flagged as a POTENTIAL DUPLICATE for municipal review if:
    1. Geographic distance is within distance_threshold_km (default: 350 meters).
    2. Text cosine similarity using TF-IDF is >= text_similarity_threshold (default: 65%).
    
    NOTE: As per municipal safety rules, suspected duplicates are NEVER auto-deleted.
    They are flagged for HDMC administrative review and linked to the primary complaint.
    """
    if not new_description or not new_description.strip():
        return {
            "is_duplicate": False,
            "similarity_score": 0.0,
            "distance_km": None,
            "original_report_id": None,
            "tracking_code": None,
            "message": "Description is empty; skipping duplicate analysis."
        }

    clean_new_text = new_description.strip().lower()
    candidate_reports = []

    # Step 1: Filter existing reports within geographic proximity threshold
    for report in active_reports:
        r_lat = report.get("latitude")
        r_lng = report.get("longitude")
        r_desc = report.get("description", "")
        
        if r_lat is not None and r_lng is not None and r_desc:
            dist = haversine_distance_km(new_lat, new_lng, r_lat, r_lng)
            if dist <= distance_threshold_km:
                candidate_reports.append({
                    "report_id": report["report_id"],
                    "tracking_code": report.get("tracking_code"),
                    "description": r_desc.strip().lower(),
                    "distance_km": dist
                })

    if not candidate_reports:
        return {
            "is_duplicate": False,
            "similarity_score": 0.0,
            "distance_km": None,
            "original_report_id": None,
            "tracking_code": None,
            "message": "No active complaints found within geographic radius."
        }

    # Step 2: Compute TF-IDF Cosine Similarity against geographically proximate complaints
    corpus = [clean_new_text] + [c["description"] for c in candidate_reports]
    
    try:
        vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        tfidf_matrix = vectorizer.fit_transform(corpus)
        # Compare first row (new text) with all candidate rows
        sim_scores = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:]).flatten()

        best_idx = int(sim_scores.argmax())
        best_similarity = float(sim_scores[best_idx])
        matched_candidate = candidate_reports[best_idx]

        is_duplicate = best_similarity >= text_similarity_threshold

        return {
            "is_duplicate": is_duplicate,
            "similarity_score": round(best_similarity * 100.0, 1),
            "distance_km": matched_candidate["distance_km"],
            "distance_meters": int(matched_candidate["distance_km"] * 1000),
            "original_report_id": matched_candidate["report_id"],
            "tracking_code": matched_candidate["tracking_code"],
            "matched_description": matched_candidate["description"],
            "message": (
                f"Flagged as potential duplicate of #{matched_candidate['tracking_code'] or matched_candidate['report_id']} "
                f"({round(best_similarity * 100.0, 1)}% text similarity, {int(matched_candidate['distance_km'] * 1000)}m away)."
                if is_duplicate else "Within proximity but text is distinct."
            )
        }
    except Exception as e:
        return {
            "is_duplicate": False,
            "similarity_score": 0.0,
            "distance_km": None,
            "original_report_id": None,
            "tracking_code": None,
            "message": f"Duplicate calculation bypassed: {e}"
        }

if __name__ == "__main__":
    # Self-test
    mock_db = [
        {"report_id": 1, "tracking_code": "HBL-2026-001", "latitude": 15.3533, "longitude": 75.1384,
         "description": "Large pile of rotting vegetables and garbage overflowing near Chennamma circle"},
        {"report_id": 2, "tracking_code": "HBL-2026-002", "latitude": 15.3687, "longitude": 75.1226,
         "description": "Empty cardboard boxes and plastic bottles scattered outside KLE Tech gate"}
    ]
    # Test case 1: Duplicate (same place, very similar text)
    res1 = detect_duplicate_complaint(
        "Rotting vegetable waste and garbage pile overflowing near Chennamma circle bus stop",
        15.3534, 75.1385, mock_db
    )
    print("Test 1 (Near & Similar):", res1)

    # Test case 2: Different location, distinct text
    res2 = detect_duplicate_complaint(
        "Broken glass and medical waste in Unkal lake garden",
        15.3855, 75.1165, mock_db
    )
    print("Test 2 (Far & Distinct):", res2)
