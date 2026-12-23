# ==============================================================================
# Isolated Unit Tests for P2-04 Tasks 5 & 6: Ward Verification & Road Integrity
# Scope: Verifies /api/map-data provisional ward metadata exposure, offline HDMC
# GeoJSON ward importer (PENDING_EXTERNAL_GIS_DATA vs valid GeoJSON match),
# and validate_road_network_integrity() across 40 Hubballi localities & 11 Dharwad exclusions.
# Zero database connections.
# ==============================================================================

import json
import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from scripts.verify_hdmc_wards import verify_wards_against_geojson
from services.hubballi_localities import get_locality_verification_register
from services.route_optimizer import validate_road_network_integrity


class IsolatedWardAndRouteAuditTests(unittest.TestCase):
    def setUp(self):
        self._orig_get_db = flask_module.get_db
        self._orig_query_all = flask_module.query_all
        flask_module.get_db = lambda: (_ for _ in ()).throw(
            AssertionError("Real get_db() MUST NOT be called in isolated ward/route tests.")
        )
        flask_module.query_all = lambda sql, params=(): []

    def tearDown(self):
        flask_module.get_db = self._orig_get_db
        flask_module.query_all = self._orig_query_all

    def test_01_map_data_exposes_provisional_ward_metadata(self):
        flask_module.app.config["TESTING"] = True
        client = flask_module.app.test_client()
        resp = client.get("/api/map-data")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("localities", data)
        self.assertEqual(len(data["localities"]), 40)
        for loc in data["localities"]:
            self.assertIn("ward_status", loc)
            self.assertEqual(loc["ward_status"], "Unverified / Provisional")
            self.assertIn("boundary_verification", loc)

        register = get_locality_verification_register()
        self.assertEqual(len(register), 51)
        hubballi_entries = [r for r in register if r.get("ward_status") == "Unverified / Provisional"]
        excluded_entries = [r for r in register if r.get("ward_status") == "Excluded"]
        self.assertEqual(len(hubballi_entries), 40)
        self.assertEqual(len(excluded_entries), 11)

    def test_02_hdmc_ward_importer_handles_missing_and_valid_geojson(self):
        missing = verify_wards_against_geojson(None)
        self.assertEqual(missing["status"], "PENDING_EXTERNAL_GIS_DATA")
        self.assertEqual(missing["verified_count"], 0)
        self.assertEqual(missing["provisional_count"], 40)
        self.assertEqual(missing["verified_depot_count"], 0)
        self.assertEqual(missing["provisional_depot_count"], 4)
        self.assertGreaterEqual(missing["boundary_warning_count"], 2)

        # Synthetic polygon bounding Vidyanagar (15.3679, 75.1225) to test polygon match logic
        geojson = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"ward_no": 41},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[
                            [75.115, 15.360],
                            [75.130, 15.360],
                            [75.130, 15.375],
                            [75.115, 15.375],
                            [75.115, 15.360],
                        ]],
                    },
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            gj_path = os.path.join(tmpdir, "hdmc_sample.geojson")
            with open(gj_path, "w", encoding="utf-8") as handle:
                json.dump(geojson, handle)
            result = verify_wards_against_geojson(gj_path)
            self.assertEqual(result["status"], "VERIFIED_AGAINST_EXTERNAL_GEOJSON")
            self.assertGreaterEqual(result["verified_count"], 1)

    def test_03_road_network_integrity_validator_passes_all_invariants(self):
        report = validate_road_network_integrity()
        self.assertTrue(report["passed"], msg=str(report))
        self.assertEqual(report["canonical_locality_count"], 40)
        self.assertEqual(report["depot_count"], 4)
        self.assertEqual(report["graph_node_count"], 48)
        self.assertEqual(report["directed_edge_count"], 186)
        self.assertEqual(report["edge_detail_count"], 139)
        self.assertEqual(report["dharwad_exclusion_count"], 11)
        self.assertTrue(report["zero_chennamma_fallback_verified"])
        self.assertEqual(report["documented_osm_anomalies"], 7)

    def test_04_geojson_hole_and_multipolygon_containment(self):
        from scripts.verify_hdmc_wards import point_in_geojson_geometry

        poly_with_hole = {
            "type": "Polygon",
            "coordinates": [
                [[75.10, 15.34], [75.15, 15.34], [75.15, 15.38], [75.10, 15.38], [75.10, 15.34]],
                [[75.12, 15.35], [75.13, 15.35], [75.13, 15.36], [75.12, 15.36], [75.12, 15.35]],
            ],
        }
        self.assertTrue(point_in_geojson_geometry(75.11, 15.37, poly_with_hole))
        self.assertFalse(point_in_geojson_geometry(75.125, 15.355, poly_with_hole))

        multi_poly = {
            "type": "MultiPolygon",
            "coordinates": [
                [[[75.08, 15.33], [75.09, 15.33], [75.09, 15.34], [75.08, 15.34], [75.08, 15.33]]],
                [[[75.13, 15.34], [75.14, 15.34], [75.14, 15.35], [75.13, 15.35], [75.13, 15.34]]],
            ],
        }
        self.assertTrue(point_in_geojson_geometry(75.085, 15.335, multi_poly))
        self.assertFalse(point_in_geojson_geometry(75.11, 15.35, multi_poly))


if __name__ == "__main__":
    unittest.main()
