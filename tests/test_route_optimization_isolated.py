"""
Isolated Unit & Flask Integration Tests for Module 6 — GPS Route Optimization
Remediations:
- Reject zero, negative, non-numeric, boolean, NaN/Inf vehicle capacities safely
- Validate malformed JSON and malformed route-stop / priority payloads (400 JSON, never 500)
- Reject unknown or Dharwad depots instead of silently falling back to CBT
- Validate road-network & Hubballi bounding coordinates (reject NaN/Inf/out-of-bounds/Dharwad)
- Normalize locality names and aliases before duplicate detection
- Display actual rated & available vehicle capacity instead of hardcoded values
- Verify Dharwad exclusion, 4 approved depots preservation, CSRF, and fleet/route RBAC

Zero live MySQL/Redis connections; `flask_module.get_db` raises AssertionError.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.hubballi_localities import (  # noqa: E402
    EXCLUDED_DHARWAD_LOCALITIES,
    HUBBALLI_DEPOTS,
    get_hubballi_locality,
)
from services.municipal_operations import MunicipalOperationsService  # noqa: E402
from services.route_optimizer import (  # noqa: E402
    HUBBALLI_NODES,
    haversine_distance,
    is_valid_hubballi_coordinate,
    normalize_stop_name,
    plan_optimal_collection_route,
    resolve_approved_depot,
    resolve_coordinates,
    snap_to_road_network,
    solve_capacitated_vrp,
    validate_road_network_integrity,
)

_MISSING = object()


class TestModule6RouteOptimizationIsolated(unittest.TestCase):
    """Focused isolated tests covering every Module 6 remediation."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._orig_config = {
            k: flask_module.app.config.get(k, _MISSING)
            for k in ("TESTING", "WTF_CSRF_ENABLED", "PROPAGATE_EXCEPTIONS")
        }
        flask_module.app.config["TESTING"] = True
        flask_module.app.config["PROPAGATE_EXCEPTIONS"] = False

    @classmethod
    def tearDownClass(cls) -> None:
        for k, v in cls._orig_config.items():
            if v is _MISSING:
                flask_module.app.config.pop(k, None)
            else:
                flask_module.app.config[k] = v

    def setUp(self) -> None:
        self._orig_get_db = flask_module.get_db
        self._orig_query_all = flask_module.query_all
        self._orig_mops = flask_module.app.config.get("MUNICIPAL_OPERATIONS_SERVICE", _MISSING)

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated Module 6 tests.")

        flask_module.get_db = _forbid_get_db
        flask_module.query_all = lambda sql, params=(): []
        flask_module.app.config["WTF_CSRF_ENABLED"] = False
        flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = MunicipalOperationsService()
        self.client = flask_module.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_all = self._orig_query_all
        if self._orig_mops is _MISSING:
            flask_module.app.config.pop("MUNICIPAL_OPERATIONS_SERVICE", None)
        else:
            flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = self._orig_mops

    def _login_as(self, role: str, user_id: int = 51) -> None:
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user"] = {
                "user_id": user_id,
                "username": f"mod6_{role}",
                "full_name": f"Module6 {role}",
                "role": role,
                "locality": "Vidya Nagar",
            }
            sess["auth_method"] = "password"
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
            sess["_csrf_token"] = "csrf_module6_test_token_123456"

    # --------------------------------------------------------------------------
    # 1. Zero, negative, NaN/Inf, bool, and non-numeric capacity rejection
    # --------------------------------------------------------------------------
    def test_01_zero_and_negative_capacities_rejected_safely(self) -> None:
        for bad_cap in (0, 0.0, -500, -0.01, float("nan"), float("inf"), True, False, "invalid"):
            with self.assertRaises(ValueError):
                plan_optimal_collection_route(["Vidya Nagar"], start_depot="CBT Area", vehicle_capacity_kg=bad_cap)
            if isinstance(bad_cap, (int, float, bool)):
                with self.assertRaises(ValueError):
                    solve_capacitated_vrp("CBT Area", ["Vidya Nagar"], num_vehicles=2, vehicle_capacity_kg=bad_cap)

        for api_cap in (0, 0.0, -500, -1, None, True, "abc", "NaN", "inf"):
            resp = self.client.post(
                "/api/optimize-route",
                json={"stops": ["Vidya Nagar"], "start_depot": "CBT Area", "vehicle_capacity": api_cap},
            )
            self.assertEqual(resp.status_code, 400, f"Expected 400 for api_cap={api_cap!r}")
            body = resp.get_json()
            self.assertFalse(body["success"])
            self.assertIn("capacity", body["message"].lower())

        for form_cap in ("0", "-250", "abc", "nan"):
            html_resp = self.client.post(
                "/routes",
                data={
                    "stops": ["Vidya Nagar"],
                    "start_depot": "CBT Area",
                    "num_vehicles": "1",
                    "vehicle_capacity": form_cap,
                    "algorithm": "2opt_tsp",
                },
            )
            self.assertEqual(html_resp.status_code, 400)
            self.assertIn(b"ROUTE PARAMETER VALIDATION ERROR", html_resp.data)

    # --------------------------------------------------------------------------
    # 2. Malformed JSON and route-stop payload validation
    # --------------------------------------------------------------------------
    def test_02_malformed_json_and_stop_payloads_return_400_json(self) -> None:
        bad_requests = [
            {"data": "{not valid json", "content_type": "application/json"},
            {"json": ["Vidya Nagar"]},
            {"json": "Vidya Nagar"},
            {"json": {"stops": "Vidya Nagar"}},
            {"json": {"stops": 123}},
            {"json": {"stops": [123, "Vidya Nagar"]}},
            {"json": {"stops": [None, "Vidya Nagar"]}},
            {"json": {"stops": [""]}},
            {"json": {"stops": ["Vidya Nagar"], "num_vehicles": 0}},
            {"json": {"stops": ["Vidya Nagar"], "num_vehicles": -2}},
            {"json": {"stops": ["Vidya Nagar"], "num_vehicles": True}},
            {"json": {"stops": ["Vidya Nagar"], "num_vehicles": "abc"}},
            {"json": {"stops": ["Vidya Nagar"], "algorithm": "magic_ai"}},
            {"json": {"stops": ["Vidya Nagar"], "priorities": ["High"]}},
            {"json": {"stops": ["Vidya Nagar"], "priorities": {"Vidya Nagar": "Extreme"}}},
        ]
        for kwargs in bad_requests:
            resp = self.client.post("/api/optimize-route", **kwargs)
            self.assertEqual(resp.status_code, 400, f"Expected 400 for {kwargs!r}, got {resp.status_code}")
            payload = resp.get_json()
            self.assertIsInstance(payload, dict)
            self.assertFalse(payload["success"])
            self.assertIn("error", payload)

    # --------------------------------------------------------------------------
    # 3. Unknown or Dharwad depots rejected (no silent CBT fallback)
    # --------------------------------------------------------------------------
    def test_03_unknown_and_dharwad_depots_rejected_and_four_depots_preserved(self) -> None:
        self.assertEqual(len(HUBBALLI_DEPOTS), 4)
        self.assertEqual(
            [d["name"] for d in HUBBALLI_DEPOTS],
            ["CBT Area", "Navanagar", "Gabbur", "Tarihal"],
        )

        # All 4 approved depots + CBT Central / CBT / City Bus Terminal aliases work cleanly
        for valid_depot in ("CBT Central", "CBT Area", "CBT / City Bus Terminal", "Navanagar", "Gabbur", "Tarihal"):
            plan = plan_optimal_collection_route(
                stops_list=["Vidya Nagar", "Keshwapur"],
                start_depot=valid_depot,
            )
            self.assertTrue(plan["is_simulated_route"])
            self.assertGreater(plan["total_distance_km"], 0.0)
            self.assertEqual(plan["waypoint_sequence"][0], plan["start_point"])
            self.assertEqual(plan["waypoint_sequence"][-1], plan["start_point"])

        # Unknown and Dharwad depots MUST be rejected rather than falling back to CBT
        invalid_depots = ["Malmaddi", "Sattur", "Dharwad", "Unknown Depot X", "Vidya Nagar", "", "   ", 123]
        for bad_depot in invalid_depots:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for depot {bad_depot!r}"):
                resolve_approved_depot(bad_depot)
            if isinstance(bad_depot, str):
                with self.assertRaises(ValueError):
                    plan_optimal_collection_route(stops_list=["Vidya Nagar"], start_depot=bad_depot)
            api_resp = self.client.post(
                "/api/optimize-route",
                json={"stops": ["Vidya Nagar"], "start_depot": bad_depot},
            )
            self.assertEqual(api_resp.status_code, 400)
            self.assertIn(api_resp.get_json()["error"], ("DHARWAD_EXCLUDED", "INVALID_DEPOT"))

        html_bad_depot = self.client.post(
            "/routes",
            data={"stops": ["Vidya Nagar"], "start_depot": "Sattur", "num_vehicles": "1", "vehicle_capacity": "3500"},
        )
        self.assertEqual(html_bad_depot.status_code, 400)
        self.assertIn(b"Sattur", html_bad_depot.data)

    # --------------------------------------------------------------------------
    # 4. Road-network & coordinate validation (reject NaN/Inf/out-of-bounds/Dharwad)
    # --------------------------------------------------------------------------
    def test_04_coordinate_validation_rejects_nan_dharwad_and_out_of_bounds(self) -> None:
        self.assertTrue(is_valid_hubballi_coordinate(15.3533, 75.1384))
        for bad_lat, bad_lng in (
            (float("nan"), 75.13),
            (15.35, float("inf")),
            (True, 75.13),
            (15.4589, 75.0078),  # Dharwad core
            (95.0, 200.0),
            (12.9716, 77.5946),  # Bengaluru
        ):
            self.assertFalse(is_valid_hubballi_coordinate(bad_lat, bad_lng))

        with patch.dict(
            HUBBALLI_NODES,
            {
                "Corrupt NaN Node": (float("nan"), 75.13),
                "OutOfBounds Node": (19.0760, 72.8777),
                "Dharwad Sector Node": (15.4600, 75.0100),
            },
        ):
            for bad_node in ("Corrupt NaN Node", "OutOfBounds Node", "Dharwad Sector Node"):
                self.assertIsNone(resolve_coordinates(bad_node))
                snap = snap_to_road_network(bad_node)
                self.assertIsNone(snap["latitude"])
                self.assertIsNone(snap["longitude"])

        with self.assertRaises(ValueError):
            haversine_distance(float("nan"), 75.13, 15.35, 75.13)
        with self.assertRaises(ValueError):
            haversine_distance(95.0, 75.13, 15.35, 75.13)

        integrity = validate_road_network_integrity()
        self.assertTrue(integrity["passed"], msg=str(integrity))
        self.assertEqual(integrity["invalid_graph_nodes"], [])

    # --------------------------------------------------------------------------
    # 5. Alias normalization before duplicate detection
    # --------------------------------------------------------------------------
    def test_05_locality_aliases_normalized_before_deduplication(self) -> None:
        self.assertEqual(normalize_stop_name("Vidyanagar KLE Cross"), "Vidya Nagar")
        self.assertEqual(normalize_stop_name("  vidyanagar  "), "Vidya Nagar")
        self.assertEqual(normalize_stop_name("Old Hubli (Durgad Bail)"), "Old Hubballi")
        self.assertEqual(normalize_stop_name("CBT Central"), "CBT Area")

        plan = plan_optimal_collection_route(
            stops_list=[
                "Vidya Nagar",
                "Vidyanagar KLE Cross",
                "  vidyanagar ",
                "Old Hubballi",
                "Old Hubli (Durgad Bail)",
                "Malmaddi",
                "Unknown Colony",
                "  unknown  colony ",
            ],
            start_depot="CBT Central",
        )
        self.assertEqual(plan["stops"], ["Vidya Nagar", "Old Hubballi"])
        self.assertEqual(plan["unresolvable_localities"], ["Unknown Colony"])
        # Confirm payload equals single count of Vidya Nagar + Old Hubballi (never double-counted)
        expected_kg = round(
            get_hubballi_locality("Vidya Nagar")["waste_volume_est_kg"]
            + get_hubballi_locality("Old Hubballi")["waste_volume_est_kg"],
            1,
        )
        self.assertEqual(plan["total_payload_kg"], expected_kg)

    # --------------------------------------------------------------------------
    # 6. Dynamic actual vehicle capacity display (no hardcoded 13.5 Tons)
    # --------------------------------------------------------------------------
    def test_06_actual_available_vehicle_capacity_displayed_not_hardcoded(self) -> None:
        # Mock DB returning vehicles totaling 9.0 Tons (50% loaded -> 4.5 Tons available)
        def _mock_two_vehicles(sql, params=()):
            if "collection_vehicles" in sql:
                return [
                    {
                        "vehicle_id": 1,
                        "vehicle_number": "KA-25-G-4401",
                        "driver_name": "Basavaraj Hiremath",
                        "driver_phone": "9845112233",
                        "assigned_area": "Vidya Nagar",
                        "current_lat": 15.3687,
                        "current_lng": 75.1226,
                        "capacity_tons": 5.0,
                        "load_status_percent": 60,
                        "vehicle_status": "On Route",
                        "last_ping": "2026-11-27 10:00:00",
                    },
                    {
                        "vehicle_id": 2,
                        "vehicle_number": "KA-25-G-4402",
                        "driver_name": "Somanna Lamani",
                        "driver_phone": "9845998877",
                        "assigned_area": "Keshwapur",
                        "current_lat": 15.3621,
                        "current_lng": 75.1482,
                        "capacity_tons": 4.0,
                        "load_status_percent": 25,
                        "vehicle_status": "On Route",
                        "last_ping": "2026-11-27 10:05:00",
                    },
                ]
            return []

        flask_module.query_all = _mock_two_vehicles
        resp = self.client.get("/vehicles")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertNotIn("13.5 Tons", html)
        self.assertIn("9.0 Tons", html)
        # 5.0 * 0.4 + 4.0 * 0.75 = 2.0 + 3.0 = 5.0 Tons available
        self.assertIn("Available now: <b>5.0 Tons</b>", html)

        # Empty fleet -> 0.0 Tons (not hardcoded 13.5 Tons)
        flask_module.query_all = lambda sql, params=(): []
        resp_empty = self.client.get("/vehicles")
        self.assertEqual(resp_empty.status_code, 200)
        html_empty = resp_empty.get_data(as_text=True)
        self.assertNotIn("13.5 Tons", html_empty)
        self.assertIn("0.0 Tons", html_empty)

        # Missing capacity_tons column -> Data unavailable (never fabricated)
        flask_module.query_all = lambda sql, params=(): (
            [{
                "vehicle_id": 1,
                "vehicle_number": "KA-25-G-4401",
                "driver_name": "Driver A",
                "driver_phone": "9845112233",
                "assigned_area": "Vidya Nagar",
                "current_lat": 15.3687,
                "current_lng": 75.1226,
                "load_status_percent": 50,
                "vehicle_status": "On Route",
            }] if "collection_vehicles" in sql else []
        )
        resp_missing = self.client.get("/vehicles")
        self.assertEqual(resp_missing.status_code, 200)
        html_missing = resp_missing.get_data(as_text=True)
        self.assertNotIn("13.5 Tons", html_missing)
        self.assertIn("Data unavailable", html_missing)

    # --------------------------------------------------------------------------
    # 7. Hubballi localities & Dharwad exclusion + route/fleet RBAC & CSRF review
    # --------------------------------------------------------------------------
    def test_07_localities_dharwad_exclusion_csrf_and_fleet_rbac(self) -> None:
        # /api/hubballi-localities returns all 40 Hubballi localities and rejects Dharwad queries cleanly
        all_locs = self.client.get("/api/hubballi-localities").get_json()
        self.assertEqual(all_locs["city"], "Hubballi")
        self.assertEqual(all_locs["total_count"], 40)
        self.assertTrue(all_locs["dharwad_excluded"])

        for bad_q in ("Malmaddi", "Saptapur", "Dharwad"):
            res_dw = self.client.get(f"/api/hubballi-localities?q={bad_q}").get_json()
            self.assertEqual(res_dw["total_count"], 0)
            self.assertEqual(res_dw["localities"], [])
            self.assertTrue(res_dw["dharwad_excluded"])

        # CSRF enforced on /api/optimize-route and /routes POST when WTF_CSRF_ENABLED=True
        flask_module.app.config["WTF_CSRF_ENABLED"] = True
        r_csrf_api = self.client.post("/api/optimize-route", json={"stops": ["Vidya Nagar"]})
        self.assertEqual(r_csrf_api.status_code, 403)
        r_csrf_form = self.client.post("/routes", data={"stops": ["Vidya Nagar"]})
        self.assertEqual(r_csrf_form.status_code, 403)
        flask_module.app.config["WTF_CSRF_ENABLED"] = False

        # Fleet admin endpoints remain RBAC protected while public demo routes expose zero PII
        self.assertEqual(self.client.get("/admin/fleet", follow_redirects=False).status_code, 302)
        self.assertEqual(self.client.get("/api/fleet/areas?status=pending").status_code, 401)
        self._login_as("waste_admin")
        self.assertEqual(self.client.get("/admin/fleet", follow_redirects=False).status_code, 302)
        self.assertEqual(self.client.get("/api/fleet/areas?status=pending").status_code, 403)
        self._login_as("fleet_admin")
        self.assertEqual(self.client.get("/admin/fleet").status_code, 200)
        self.assertEqual(self.client.get("/api/fleet/areas?status=pending").status_code, 200)


if __name__ == "__main__":
    unittest.main()
