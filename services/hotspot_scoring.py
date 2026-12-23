"""
Hubballi Smart Waste AI — Unified MCDA Waste Hotspot Scoring & Integrity Engine.

Implements deterministic, Hubballi-only hotspot scoring shared across server
dashboards, map telemetry filtering, and 24/7 area live monitoring:
    S(L) = Sum [ Priority Weight * Status Weight * Time Decay ]
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from services.hubballi_localities import get_hubballi_locality, is_dharwad_locality

PRIORITY_WEIGHTS: Dict[str, float] = {
    "Urgent": 4.0,
    "High": 2.5,
    "Medium": 1.2,
    "Low": 0.8,
}

STATUS_WEIGHTS: Dict[str, float] = {
    "Reported": 1.5,
    "Under Review": 1.2,
    "Cleaning Assigned": 0.8,
    "In Progress": 0.8,
    "Resolved": 0.0,
}

ACTIVE_HOTSPOT_STATUSES = frozenset({
    "Reported",
    "Under Review",
    "Cleaning Assigned",
    "In Progress",
})

_PRIORITY_CANONICAL = {k.lower(): k for k in PRIORITY_WEIGHTS}
_STATUS_CANONICAL = {
    "reported": "Reported",
    "under review": "Under Review",
    "under_review": "Under Review",
    "cleaning assigned": "Cleaning Assigned",
    "cleaning_assigned": "Cleaning Assigned",
    "in progress": "In Progress",
    "in_progress": "In Progress",
    "resolved": "Resolved",
}

_DHARWAD_PIN_RE = re.compile(r"\b5800(?:0[1-9]|1[01])\b")

# Canonical Hubballi urban bounding box matching static/app.js isInsideHubballi()
HUBBALLI_LAT_MIN = 15.2500
HUBBALLI_LAT_MAX = 15.4500
HUBBALLI_LNG_MIN = 75.0500
HUBBALLI_LNG_MAX = 75.2200


def safe_bin_fill_percent(val: Any) -> Optional[float]:
    """Safely coerce smart-bin fill_level_percent to finite float, returning None when absent/invalid."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str) and not val.strip():
        return None
    try:
        parsed = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def normalize_priority(raw_priority: Any) -> str:
    """Normalize complaint priority case-insensitively; null/unknown falls back to Medium."""
    if not isinstance(raw_priority, str):
        return "Medium"
    cleaned = re.sub(r"\s+", " ", raw_priority.strip()).lower()
    return _PRIORITY_CANONICAL.get(cleaned, "Medium")


def normalize_complaint_status(raw_status: Any) -> str:
    """
    Normalize complaint status case-insensitively.
    Returns one of STATUS_WEIGHTS keys, or 'Unknown' when missing/null/unrecognized.
    """
    if not isinstance(raw_status, str):
        return "Unknown"
    cleaned = re.sub(r"\s+", " ", raw_status.strip()).lower()
    return _STATUS_CANONICAL.get(cleaned, "Unknown")


def is_resolved_status(raw_status: Any) -> bool:
    """Return True only when status represents Resolved (case-insensitive)."""
    return normalize_complaint_status(raw_status) == "Resolved"


def is_active_hotspot_status(raw_status: Any) -> bool:
    """Return True only for active unresolved workflow statuses."""
    return normalize_complaint_status(raw_status) in ACTIVE_HOTSPOT_STATUSES


def is_inside_hubballi_coords(lat: Any, lng: Any) -> bool:
    """Validate finite numeric coordinates fall strictly within Hubballi urban bounds."""
    if lat is None or lng is None or isinstance(lat, bool) or isinstance(lng, bool):
        return False
    try:
        f_lat = float(lat)
        f_lng = float(lng)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(f_lat) and math.isfinite(f_lng)):
        return False
    return (
        HUBBALLI_LAT_MIN <= f_lat <= HUBBALLI_LAT_MAX
        and HUBBALLI_LNG_MIN <= f_lng <= HUBBALLI_LNG_MAX
    )


def _contains_dharwad_text(value: Any) -> bool:
    if not value:
        return False
    text = str(value).strip()
    if not text:
        return False
    return bool(
        is_dharwad_locality(text)
        or "dharwad" in text.lower()
        or _DHARWAD_PIN_RE.search(text)
    )


def is_hubballi_complaint_eligible(record: Dict[str, Any]) -> bool:
    """
    Return False for any Dharwad record or record carrying explicit non-Hubballi coordinates.
    Unmapped non-Dharwad Hubballi records with missing coordinates remain eligible unless
    coordinate bounds are invalid/outside Hubballi.
    """
    if not isinstance(record, dict):
        return False
    for field in ("area", "location", "locality", "assigned_area"):
        if _contains_dharwad_text(record.get(field)):
            return False

    lat = record.get("latitude")
    lng = record.get("longitude")
    if lat is not None or lng is not None:
        # Reject partial, NaN, non-numeric, or out-of-Hubballi coordinates
        if not is_inside_hubballi_coords(lat, lng):
            return False
    return True


def resolve_canonical_hotspot_area(record: Dict[str, Any]) -> str:
    """
    Normalize locality naming via HUBBALLI_LOCALITIES / aliases so variants such as
    'Vidyanagar' and 'Vidya Nagar' aggregate consistently into one canonical locality.
    """
    raw_area = str(record.get("area") or "").strip() if record.get("area") is not None else ""
    raw_loc = str(record.get("location") or "").strip() if record.get("location") is not None else ""
    candidate = raw_area or raw_loc or "Hubballi Sector"

    meta = get_hubballi_locality(candidate)
    if meta:
        return meta["name"]
    if raw_area and raw_loc:
        loc_meta = get_hubballi_locality(raw_loc)
        if loc_meta:
            return loc_meta["name"]
    return re.sub(r"\s+", " ", candidate)


def parse_report_timestamp(raw_ts: Any) -> Optional[datetime]:
    """Parse datetime / ISO-8601 / SQL / RFC-2822 strings cleanly into UTC-aware datetime."""
    if raw_ts is None:
        return None
    if isinstance(raw_ts, datetime):
        return raw_ts.replace(tzinfo=timezone.utc) if raw_ts.tzinfo is None else raw_ts.astimezone(timezone.utc)
    if not isinstance(raw_ts, str):
        return None
    text = raw_ts.strip()
    if not text:
        return None

    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    for candidate in (iso_candidate, iso_candidate.replace(" ", "T")):
        try:
            dt = datetime.fromisoformat(candidate)
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        except ValueError:
            pass

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass

    try:
        dt = parsedate_to_datetime(text)
        if dt is not None:
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        pass
    return None


def compute_time_decay(created_at: Any, reference_dt: Optional[datetime] = None) -> float:
    """
    7-day half-life exponential time decay:
        D = 2^(-max(0, days_old) / 7.0)
    Returns 1.0 when created_at is absent or unparseable, and clamps future timestamps to 1.0.
    """
    parsed = parse_report_timestamp(created_at)
    if parsed is None:
        return 1.0
    ref = reference_dt or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    else:
        ref = ref.astimezone(timezone.utc)
    days_old = max(0.0, (ref - parsed).total_seconds() / 86400.0)
    return float(math.pow(2.0, -days_old / 7.0))


def serialize_timestamp_utc(raw_ts: Any) -> Optional[str]:
    """Serialize report timestamps consistently as ISO-8601 UTC strings for /api/map-data."""
    parsed = parse_report_timestamp(raw_ts)
    if parsed is None:
        return None
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def classify_hotspot_score(score: float) -> Tuple[str, str]:
    """Return (classification, badge_class) matching documented MCDA thresholds."""
    if score >= 15.0:
        return "Critical", "critical"
    if score >= 8.0:
        return "High", "high"
    if score >= 3.0:
        return "Moderate", "moderate"
    if score > 0.0:
        return "Low", "low"
    return "Zero (Inactive)", "resolved"


def compute_hotspot_scores(
    reports: Optional[Iterable[Dict[str, Any]]],
    *,
    reference_dt: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """
    Compute deterministic Hubballi-only MCDA hotspot scores from complaint rows.
    Excludes Dharwad records, resolved/unknown/zero-score records, and sorts
    deterministically by (-score, -active_count, locality_name.lower()).
    """
    if not reports:
        return []

    ref = reference_dt or datetime.now(timezone.utc)
    locality_map: Dict[str, Dict[str, Any]] = {}

    for raw in reports:
        if not isinstance(raw, dict):
            continue
        if not is_hubballi_complaint_eligible(raw):
            continue

        loc_name = resolve_canonical_hotspot_area(raw)
        entry = locality_map.get(loc_name)
        if entry is None:
            meta = get_hubballi_locality(loc_name)
            entry = {
                "name": loc_name,
                "location": loc_name,
                "active_count": 0,
                "resolved_count": 0,
                "unknown_count": 0,
                "evaluated_count": 0,
                "reports": 0,
                "score": 0.0,
                "lat": float(meta["lat"]) if meta else 0.0,
                "lng": float(meta["lng"]) if meta else 0.0,
                "categories": {},
            }
            locality_map[loc_name] = entry

        status = normalize_complaint_status(raw.get("status"))
        entry["evaluated_count"] += 1

        if is_inside_hubballi_coords(raw.get("latitude"), raw.get("longitude")) and (not entry["lat"] or not entry["lng"]):
            entry["lat"] = float(raw["latitude"])
            entry["lng"] = float(raw["longitude"])

        if status == "Resolved":
            entry["resolved_count"] += 1
            continue
        if status == "Unknown":
            entry["unknown_count"] += 1
            continue

        # Active complaint contributes P * S * D
        entry["active_count"] += 1
        entry["reports"] += 1

        cat = str(raw.get("waste_category") or "Unclassified").strip() or "Unclassified"
        entry["categories"][cat] = entry["categories"].get(cat, 0) + 1

        pri = normalize_priority(raw.get("priority"))
        pri_weight = PRIORITY_WEIGHTS[pri]
        status_weight = STATUS_WEIGHTS[status]
        decay = compute_time_decay(raw.get("created_at"), reference_dt=ref)
        entry["score"] += pri_weight * status_weight * decay

    results: List[Dict[str, Any]] = []
    for entry in locality_map.values():
        rounded = round(entry["score"], 2)
        if rounded <= 0.0 or entry["active_count"] <= 0:
            continue

        classification, badge_class = classify_hotspot_score(rounded)
        top_cat = "Unclassified"
        if entry["categories"]:
            top_cat = sorted(
                entry["categories"].items(),
                key=lambda kv: (-kv[1], kv[0].lower()),
            )[0][0]

        entry["score"] = rounded
        entry["classification"] = classification
        entry["badge_class"] = badge_class
        entry["dominant_category"] = top_cat
        results.append(entry)

    results.sort(key=lambda h: (-h["score"], -h["active_count"], h["name"].lower()))
    return results
