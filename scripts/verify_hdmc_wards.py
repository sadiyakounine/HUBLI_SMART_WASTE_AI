"""
Offline HDMC Official Ward Boundary Verification Importer (Task 5).

Reads an optional external HDMC GeoJSON polygon dataset (`Polygon` / `MultiPolygon`)
and verifies canonical Hubballi locality coordinates against official ward polygons
via pure-Python ray casting without inventing ward numbers or mutating code files.

When no external GeoJSON file is provided or found, fails cleanly with status
`PENDING_EXTERNAL_GIS_DATA`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from services.hubballi_localities import HUBBALLI_DEPOTS, HUBBALLI_LOCALITIES


def _point_in_ring(lng: float, lat: float, ring: Sequence[Sequence[float]]) -> bool:
    if len(ring) < 3:
        return False
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        intersects = ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / ((yj - yi) if (yj - yi) != 0 else 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def point_in_geojson_geometry(lng: float, lat: float, geometry: Dict[str, Any]) -> bool:
    """Evaluate GeoJSON Polygon or MultiPolygon containment with optional hole rings."""
    geom_type = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if geom_type == "Polygon":
        if not coords:
            return False
        if not _point_in_ring(lng, lat, coords[0]):
            return False
        return not any(_point_in_ring(lng, lat, hole) for hole in coords[1:])
    if geom_type == "MultiPolygon":
        for poly in coords:
            if not poly:
                continue
            if _point_in_ring(lng, lat, poly[0]) and not any(_point_in_ring(lng, lat, hole) for hole in poly[1:]):
                return True
        return False
    return False


def verify_wards_against_geojson(geojson_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Compare all 40 canonical Hubballi localities and 4 depots against an official HDMC GeoJSON file.
    Returns `PENDING_EXTERNAL_GIS_DATA` if the external file is absent.
    """
    boundary_warning_count = sum(1 for loc in HUBBALLI_LOCALITIES if loc.get("boundary_warning"))
    if not geojson_path or not os.path.isfile(geojson_path):
        return {
            "status": "PENDING_EXTERNAL_GIS_DATA",
            "verified_count": 0,
            "provisional_count": len(HUBBALLI_LOCALITIES),
            "verified_depot_count": 0,
            "provisional_depot_count": len(HUBBALLI_DEPOTS),
            "boundary_warning_count": boundary_warning_count,
            "mismatches": [],
            "depot_mismatches": [],
            "message": "Official HDMC GIS GeoJSON shapefile/dataset not yet supplied; all 40 localities and 4 depots remain Unverified / Provisional.",
        }

    with open(geojson_path, "r", encoding="utf-8") as handle:
        fc = json.load(handle)

    features = fc.get("features") if isinstance(fc, dict) else None
    if not isinstance(features, list):
        raise ValueError("Invalid GeoJSON FeatureCollection: missing 'features' list.")

    verified_count = 0
    mismatches: List[Dict[str, Any]] = []
    unmatched: List[str] = []

    for loc in HUBBALLI_LOCALITIES:
        lng = float(loc["lng"])
        lat = float(loc["lat"])
        matched_ward: Optional[Any] = None
        for feat in features:
            geom = feat.get("geometry") or {}
            if point_in_geojson_geometry(lng, lat, geom):
                props = feat.get("properties") or {}
                matched_ward = props.get("ward_no", props.get("WARD_NO", props.get("ward")))
                break

        if matched_ward is None:
            unmatched.append(loc["name"])
            continue

        verified_count += 1
        recorded_ward = loc.get("ward_no")
        if recorded_ward is None or str(recorded_ward) != str(matched_ward):
            mismatches.append({
                "locality": loc["name"],
                "recorded_ward_no": recorded_ward,
                "geojson_ward_no": matched_ward,
            })

    verified_depot_count = 0
    depot_mismatches: List[Dict[str, Any]] = []
    unmatched_depots: List[str] = []
    for depot in HUBBALLI_DEPOTS:
        lng = float(depot["lng"])
        lat = float(depot["lat"])
        matched_ward = None
        for feat in features:
            geom = feat.get("geometry") or {}
            if point_in_geojson_geometry(lng, lat, geom):
                props = feat.get("properties") or {}
                matched_ward = props.get("ward_no", props.get("WARD_NO", props.get("ward")))
                break
        if matched_ward is None:
            unmatched_depots.append(depot["name"])
            continue
        verified_depot_count += 1
        rec_ward = depot.get("provisional_ward_no", depot.get("ward_no"))
        if rec_ward is None or str(rec_ward) != str(matched_ward):
            depot_mismatches.append({
                "depot": depot["name"],
                "recorded_provisional_ward_no": rec_ward,
                "geojson_ward_no": matched_ward,
            })

    return {
        "status": "VERIFIED_AGAINST_EXTERNAL_GEOJSON",
        "geojson_path": os.path.abspath(geojson_path),
        "total_localities": len(HUBBALLI_LOCALITIES),
        "verified_count": verified_count,
        "unmatched_localities": unmatched,
        "mismatches": mismatches,
        "total_depots": len(HUBBALLI_DEPOTS),
        "verified_depot_count": verified_depot_count,
        "unmatched_depots": unmatched_depots,
        "depot_mismatches": depot_mismatches,
        "boundary_warning_count": boundary_warning_count,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Hubballi ward numbers against official HDMC GeoJSON.")
    parser.add_argument("--geojson", default="", help="Path to official HDMC ward polygons GeoJSON file.")
    args = parser.parse_args()
    report = verify_wards_against_geojson(args.geojson or None)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
