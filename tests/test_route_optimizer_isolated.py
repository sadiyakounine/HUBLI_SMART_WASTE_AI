# ==============================================================================
# Hubli Smart Waste AI — Isolated In-Memory Test Suite for Route Optimization
# 100% In-Memory, Zero Database Connection Required, Strictly Hubballi City
# Tests Road-Network Routing, Snapping, One-Way Constraints & Strict VRP Capacity
# ==============================================================================

import os
import sys
import unittest
import math
from unittest.mock import patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from services.hubballi_localities import (
    HUBBALLI_LOCALITIES,
    EXCLUDED_DHARWAD_LOCALITIES,
    HUBBALLI_DEPOTS,
    search_hubballi_localities,
    get_hubballi_locality,
    is_dharwad_locality,
    get_locality_verification_register
)
from services.route_optimizer import (
    plan_optimal_collection_route,
    solve_capacitated_vrp,
    two_opt_tsp,
    priority_weighted_nearest_neighbour,
    haversine_distance,
    dijkstra_shortest_path,
    snap_to_road_network,
    is_node_in_road_graph,
    resolve_coordinates,
    get_node_distance,
    get_node_distance_with_provenance,
    get_road_network_metadata,
    HUBBALLI_NODES,
    ROAD_GRAPH,
    HUBBALLI_CIRCUITY_FACTOR,
    UNRESOLVABLE_LOCALITY_STATUS,
)

class IsolatedRouteOptimizerTestSuite(unittest.TestCase):
    """
    Unit test suite covering the 15 required route optimization, snapping,
    one-way traffic constraint, and strict capacity enforcement specifications.
    Zero external database calls, 100% in-memory verification.
    """

    def test_01_all_catalogue_entries_classified(self):
        """Test 1: Verify all 40 catalogue entries are classified (37 provisional, 3 boundary uncertain, 0 officially verified)."""
        self.assertEqual(len(HUBBALLI_LOCALITIES), 40)
        register = get_locality_verification_register()
        self.assertEqual(len(register), 51)  # 40 Hubballi + 11 Excluded Dharwad

        provisional_count = sum(1 for loc in HUBBALLI_LOCALITIES if loc.get("boundary_verification") == "Provisionally identified as Hubballi")
        uncertain_count = sum(1 for loc in HUBBALLI_LOCALITIES if loc.get("boundary_verification") == "Boundary uncertain")
        verified_count = sum(1 for loc in HUBBALLI_LOCALITIES if loc.get("boundary_verification") == "Officially verified")

        self.assertEqual(provisional_count, 37)
        self.assertEqual(uncertain_count, 3)
        self.assertEqual(verified_count, 0)

        # Boundary warnings on the 3 peripheral/corridor localities
        self.assertTrue(get_hubballi_locality("Rayapur")["boundary_warning"])
        self.assertTrue(get_hubballi_locality("Kusugal Road")["boundary_warning"])
        self.assertTrue(get_hubballi_locality("Gopankoppa")["boundary_warning"])

    def test_02_dharwad_localities_excluded(self):
        """Test 2: Verify all 11 Dharwad localities are identified and excluded from routing."""
        self.assertGreaterEqual(len(EXCLUDED_DHARWAD_LOCALITIES), 11)
        for item in EXCLUDED_DHARWAD_LOCALITIES:
            self.assertTrue(is_dharwad_locality(item["name"]))

        test_stops = ["Vidya Nagar", "Malmaddi", "Unkal", "Saptapur", "Jubilee Circle"]
        plan = plan_optimal_collection_route(stops_list=test_stops)
        for prohibited in ["Malmaddi", "Saptapur", "Jubilee Circle"]:
            self.assertNotIn(prohibited, plan["stops"])
            self.assertNotIn(prohibited, plan["waypoint_sequence"])

    def test_03_no_unsupported_ward_numbers_assigned(self):
        """Test 3: Verify all 40 entries retain 'Unverified / Provisional' status without unsupported delimitation claims."""
        for loc in HUBBALLI_LOCALITIES:
            self.assertIn("Unverified", loc["ward_status"])
            self.assertIn("ward_evidence", loc)
            self.assertIn("Gazette", loc["ward_evidence"])

    def test_04_coordinates_validated_within_hubballi_bounds(self):
        """Test 4: Verify coordinates of all 40 entries fall strictly within Hubballi urban bounds."""
        for loc in HUBBALLI_LOCALITIES:
            self.assertTrue(15.25 <= loc["lat"] <= 15.45, f"Latitude out of Hubballi bounds: {loc['name']}")
            self.assertTrue(75.05 <= loc["lng"] <= 75.22, f"Longitude out of Hubballi bounds: {loc['name']}")

    def test_05_localities_snap_to_suitable_road_network_nodes(self):
        """Test 5: Verify all 40 catalogue localities snap to suitable road-network nodes with distance <= 50m."""
        for loc in HUBBALLI_LOCALITIES:
            snap = snap_to_road_network(loc["name"])
            self.assertIsNotNone(snap["snapped_node"])
            self.assertLessEqual(snap["snapping_distance_m"], 50.0)
            self.assertIn("Snapped", snap["status"])

    def test_06_oneway_road_restrictions_respected(self):
        """Test 6: Verify one-way road restrictions are physically respected (Broadway -> Durgad Bail)."""
        # Forward direct connection is allowed
        d_fwd, p_fwd, m_fwd = dijkstra_shortest_path(ROAD_GRAPH, "Broadway", "Durgad Bail")
        self.assertEqual(d_fwd, 0.5)
        self.assertEqual(p_fwd, ["Broadway", "Durgad Bail"])
        self.assertEqual(m_fwd, "road_network")

        # Reverse direct connection is prohibited: must detour around
        d_rev, p_rev, m_rev = dijkstra_shortest_path(ROAD_GRAPH, "Durgad Bail", "Broadway")
        self.assertGreater(d_rev, 0.5)
        self.assertIn("CBT Area", p_rev)
        self.assertEqual(m_rev, "road_network")

    def test_07_unreachable_nodes_reported(self):
        """Test 7: Off-graph Hubballi nodes report simulated fallback while unknown unresolvable nodes return None coords safely."""
        # A. Legitimate off-graph Hubballi node with real coordinates uses explicit simulated circuity
        off_graph_name = "Hubballi OffGraph Sector 9"
        with patch.dict(HUBBALLI_NODES, {off_graph_name: (15.3715, 75.1195)}):
            plan_off = plan_optimal_collection_route(
                stops_list=["Vidya Nagar", off_graph_name],
                start_depot="CBT Area",
            )
            self.assertIn(off_graph_name, plan_off["missing_road_graph_nodes"])
            self.assertGreater(plan_off["simulated_legs_count"], 0)
            provenances = [leg["provenance"] for leg in plan_off["leg_provenance_details"]]
            self.assertIn("simulated_circuity_1.32x", provenances)

        # B. Truly unknown locality must NEVER receive Chennamma Circle fallback coordinates
        plan_unknown = plan_optimal_collection_route(
            stops_list=["Vidya Nagar", "Nonexistent Isolated Site"],
            start_depot="CBT Area",
        )
        self.assertIn("Nonexistent Isolated Site", plan_unknown["missing_road_graph_nodes"])
        self.assertIn("Nonexistent Isolated Site", plan_unknown["unresolvable_localities"])
        self.assertNotIn("Nonexistent Isolated Site", plan_unknown["stops"])
        self.assertEqual(plan_unknown["simulated_legs_count"], 0)

    def test_08_road_distances_differ_from_straight_line(self):
        """Test 8: Verify road distances differ from geometric straight-line distances where appropriate."""
        c1 = resolve_coordinates("Vidya Nagar")
        c2 = resolve_coordinates("Keshwapur")
        straight_km = haversine_distance(c1[0], c1[1], c2[0], c2[1], circuity=1.0)
        road_km, _, _ = dijkstra_shortest_path(ROAD_GRAPH, "Vidya Nagar", "Keshwapur")
        self.assertNotEqual(road_km, straight_km)
        self.assertGreater(road_km, straight_km)

    def test_09_depot_return_is_included(self):
        """Test 9: Verify depot return is strictly included in both single-vehicle and multi-vehicle routes."""
        stops = ["Vidya Nagar", "Keshwapur", "Unkal"]
        # Single vehicle
        p1 = plan_optimal_collection_route(stops_list=stops, start_depot="CBT Area", num_vehicles=1)
        self.assertEqual(p1["waypoint_sequence"][0], "CBT Area")
        self.assertEqual(p1["waypoint_sequence"][-1], "CBT Area")

        # Multi-vehicle VRP
        p2 = plan_optimal_collection_route(stops_list=stops, start_depot="Navanagar", num_vehicles=2)
        for vr in p2["vehicle_routes"]:
            self.assertEqual(vr["tour"][0], "Navanagar")
            self.assertEqual(vr["tour"][-1], "Navanagar")

    def test_10_vehicle_capacity_is_never_exceeded(self):
        """Test 10: Verify vehicle capacity is never exceeded on any route."""
        stops = ["Vidya Nagar", "Unkal", "Keshwapur", "Old Hubballi", "Anand Nagar", "Deshpande Nagar"]
        plan = plan_optimal_collection_route(
            stops_list=stops,
            start_depot="CBT Area",
            num_vehicles=2,
            vehicle_capacity_kg=1200.0
        )
        for vr in plan["vehicle_routes"]:
            self.assertLessEqual(vr["payload_kg"], 1200.0)

    def test_11_oversized_stops_are_reported(self):
        """Test 11: Verify oversized individual stops exceeding vehicle capacity are detected and reported."""
        # Durgad Bail has 1100 kg. Set vehicle capacity to 700 kg
        plan = plan_optimal_collection_route(
            stops_list=["Durgad Bail", "Vidya Nagar"],
            start_depot="CBT Area",
            num_vehicles=2,
            vehicle_capacity_kg=700.0
        )
        self.assertFalse(plan["is_capacity_feasible"])
        infeasible_names = [i["name"] for i in plan["infeasible_stops"]]
        self.assertIn("Durgad Bail", infeasible_names)
        for vr in plan["vehicle_routes"]:
            self.assertNotIn("Durgad Bail", vr["stops"])

    def test_12_unassigned_stops_are_reported(self):
        """Test 12: Verify unassigned stops are reported when fleet capacity is exhausted."""
        stops = ["Vidya Nagar", "Unkal", "Keshwapur", "Old Hubballi", "Anand Nagar"]
        plan = plan_optimal_collection_route(
            stops_list=stops,
            start_depot="CBT Area",
            num_vehicles=2,
            vehicle_capacity_kg=800.0
        )
        self.assertFalse(plan["is_capacity_feasible"])
        self.assertGreater(len(plan["unassigned_stops"]), 0)

    def test_13_no_route_silently_uses_simulated_fallback(self):
        """Test 13: Verify all legs have explicit provenance (no silent fallback)."""
        plan = plan_optimal_collection_route(stops_list=["Vidya Nagar", "Keshwapur", "Unkal"])
        self.assertIn("leg_provenance_details", plan)
        for leg in plan["leg_provenance_details"]:
            self.assertIn("provenance", leg)
            self.assertIn(leg["provenance"], ("road_network", "simulated_circuity_1.32x"))
            self.assertIn("provenance_label", leg)

    def test_14_route_provenance_is_correctly_displayed(self):
        """Test 14: Verify route provenance breakdown and leg metrics are correctly reported."""
        plan = plan_optimal_collection_route(stops_list=["Vidya Nagar", "Unkal", "Keshwapur"])
        self.assertEqual(plan["road_network_coverage_pct"], 100.0)
        self.assertEqual(plan["simulated_legs_count"], 0)
        self.assertGreater(plan["road_network_legs_count"], 0)
        self.assertIn("leg_provenance_details", plan)
        self.assertGreater(len(plan["leg_provenance_details"]), 0)

    def test_15_empty_and_invalid_route_requests_handled_safely(self):
        """Test 15: Verify empty lists, duplicate stops, and invalid depots are handled safely without exceptions."""
        # Empty stops list
        p_empty = plan_optimal_collection_route(stops_list=[], start_depot="CBT Area")
        self.assertEqual(p_empty["total_distance_km"], 0.0)
        self.assertEqual(len(p_empty["stops"]), 0)

        # Duplicate stops deduplicated
        p_dups = plan_optimal_collection_route(stops_list=["Vidya Nagar", "Vidya Nagar", "Unkal", "Unkal"])
        self.assertEqual(len(p_dups["stops"]), 2)

        # Invalid Dharwad depot must be rejected cleanly (no silent CBT fallback)
        with self.assertRaises(ValueError):
            plan_optimal_collection_route(stops_list=["Vidya Nagar"], start_depot="Malmaddi")

    # --------------------------------------------------------------------------
    # Phase 1 Issue 2 Tests: Coordinate Resolution & Fallback Removal
    # --------------------------------------------------------------------------
    def test_16_valid_hubballi_locality_coordinate_resolution(self):
        """Test 16: All 40 approved Hubballi localities, aliases, and depots resolve to valid coordinates."""
        for loc in HUBBALLI_LOCALITIES:
            coords = resolve_coordinates(loc["name"])
            self.assertIsNotNone(coords, f"Expected coordinates for canonical locality '{loc['name']}'")
            self.assertAlmostEqual(coords[0], loc["lat"], places=4)
            self.assertAlmostEqual(coords[1], loc["lng"], places=4)

        # Verify legitimate Chennamma Circle & CBT Area coordinates remain intact
        self.assertEqual(resolve_coordinates("CBT Area"), (15.3490, 75.1320))
        self.assertEqual(resolve_coordinates("CBT / City Bus Terminal"), (15.3490, 75.1320))
        self.assertEqual(resolve_coordinates("Chennamma Circle"), (15.3533, 75.1384))
        self.assertEqual(resolve_coordinates("Vidyanagar KLE Cross"), (15.3687, 75.1226))

    def test_17_unknown_locality_returns_none_and_no_chennamma_fallback(self):
        """Test 17: Blank and unknown localities return None and NEVER fall back to Chennamma Circle (15.3490, 75.1320)."""
        unknown_inputs = [
            None,
            "",
            "   ",
            "Unknown Phantom Colony",
            "Imaginary Hubballi Layout 99",
            "Byahatti",
            "Anchatageri",
        ]
        for item in unknown_inputs:
            coords = resolve_coordinates(item)
            self.assertIsNone(coords, f"Expected None for unknown input {item!r}, got {coords!r}")
            self.assertNotEqual(coords, (15.3490, 75.1320))
            self.assertNotEqual(coords, (15.3533, 75.1384))

        snap = snap_to_road_network("Unknown Phantom Colony")
        self.assertIsNone(snap["latitude"])
        self.assertIsNone(snap["longitude"])
        self.assertIsNone(snap["snapped_node"])
        self.assertEqual(snap["status"], UNRESOLVABLE_LOCALITY_STATUS)
        self.assertEqual(snap["status"], "Unresolvable Locality (Not Found in Hubballi Catalogue)")

    def test_18_dharwad_localities_return_none_and_stay_excluded(self):
        """Test 18: All 11 excluded Dharwad localities and arbitrary Dharwad strings return None and are excluded from routing."""
        for d in EXCLUDED_DHARWAD_LOCALITIES:
            self.assertIsNone(resolve_coordinates(d["name"]))
            snap = snap_to_road_network(d["name"])
            self.assertIsNone(snap["latitude"])
            self.assertIsNone(snap["longitude"])
            self.assertEqual(snap["status"], UNRESOLVABLE_LOCALITY_STATUS)

        self.assertIsNone(resolve_coordinates("Dharwad New Extension"))

        # Dharwad start_depot must raise ValueError instead of falling back to CBT
        with self.assertRaises(ValueError):
            plan_optimal_collection_route(
                stops_list=["Saptapur", "Malmaddi", "Vidya Nagar"],
                start_depot="Sattur",
            )

        plan = plan_optimal_collection_route(
            stops_list=["Saptapur", "Malmaddi", "Vidya Nagar"],
            start_depot="CBT Area",
        )
        self.assertEqual(plan["stops"], ["Vidya Nagar"])
        self.assertEqual(plan["start_point"], "CBT Area")
        for forbidden in ("Saptapur", "Malmaddi", "Sattur"):
            self.assertNotIn(forbidden, plan["waypoint_sequence"])

    def test_19_route_handling_when_coordinates_are_unavailable(self):
        """Test 19: Distance helpers, VRP, TSP, Dijkstra, and all-unknown route plans safely handle missing coordinates."""
        unknown = "Nonexistent Hubballi Sector 404"

        # Direct distance helpers return None / unresolvable provenance without raising TypeError
        dist, prov = get_node_distance_with_provenance("Vidya Nagar", unknown)
        self.assertIsNone(dist)
        self.assertEqual(prov, "unresolvable_coordinates")
        self.assertIsNone(get_node_distance(unknown, "Keshwapur"))

        d_dist, d_path, d_method = dijkstra_shortest_path(ROAD_GRAPH, "Vidya Nagar", unknown)
        self.assertIsNone(d_dist)
        self.assertEqual(d_path, ["Vidya Nagar", unknown])
        self.assertEqual(d_method, "unresolvable_coordinates")

        # Tour builders skip unresolvable candidates safely
        nn_tour = priority_weighted_nearest_neighbour("CBT Area", ["Vidya Nagar", unknown])
        self.assertEqual(nn_tour, ["CBT Area", "Vidya Nagar", "CBT Area"])
        self.assertEqual(two_opt_tsp(["CBT Area", unknown, "CBT Area"]), ["CBT Area", unknown, "CBT Area"])

        # Multi-vehicle VRP excludes unresolvable stops and never assigns (15.3490, 75.1320)
        vrp = solve_capacitated_vrp("CBT Area", ["Vidya Nagar", "Keshwapur", unknown], num_vehicles=2)
        self.assertEqual([u["name"] for u in vrp["unresolvable_stops"]], [unknown])
        self.assertEqual(vrp["unresolvable_stops"][0]["status"], UNRESOLVABLE_LOCALITY_STATUS)
        for route in vrp["vehicle_routes"]:
            self.assertNotIn(unknown, route["stops"])

        # Plan with mixed known + unknown stops across algorithms
        for algo in ("2opt_tsp", "nearest_neighbour", "dijkstra"):
            plan = plan_optimal_collection_route(
                stops_list=["Vidya Nagar", unknown, "Keshwapur"],
                start_depot="CBT Area",
                algorithm=algo,
            )
            self.assertEqual(set(plan["stops"]), {"Vidya Nagar", "Keshwapur"})
            self.assertEqual(plan["unresolvable_localities"], [unknown])
            self.assertTrue(plan["has_unresolvable_stops"])
            self.assertIsNone(plan["unresolvable_stops"][0]["latitude"])
            self.assertIsNone(plan["unresolvable_stops"][0]["longitude"])
            self.assertEqual(plan["unresolvable_stops"][0]["status"], UNRESOLVABLE_LOCALITY_STATUS)
            coord_names = [c["name"] for c in plan["route_coordinates"]]
            self.assertNotIn(unknown, coord_names)

        # Unknown start_depot must be rejected safely instead of silent CBT fallback
        with self.assertRaises(ValueError):
            plan_optimal_collection_route(
                stops_list=[unknown, "Another Unknown Place"],
                start_depot="Unknown Depot X",
            )

        # Plan with all-unknown stops and valid depot returns 0.0 km safely without fallback coordinates
        plan_all_unknown = plan_optimal_collection_route(
            stops_list=[unknown, "Another Unknown Place"],
            start_depot="CBT Area",
        )
        self.assertEqual(plan_all_unknown["stops"], [])
        self.assertEqual(len(plan_all_unknown["unresolvable_stops"]), 2)
        self.assertEqual(plan_all_unknown["total_distance_km"], 0.0)
        self.assertEqual(plan_all_unknown["unoptimized_distance_km"], 0.0)
        self.assertEqual(plan_all_unknown["start_point"], "CBT Area")

    def test_20_existing_valid_route_optimization_regression(self):
        """Test 20: Default and multi-vehicle valid Hubballi route plans continue to produce full road-network output."""
        default_plan = plan_optimal_collection_route()
        self.assertFalse(default_plan["has_unresolvable_stops"])
        self.assertEqual(default_plan["unresolvable_stops"], [])
        self.assertEqual(len(default_plan["stops"]), 4)
        self.assertGreater(default_plan["total_distance_km"], 0.0)
        self.assertGreater(default_plan["distance_saved_km"], 0.0)
        self.assertEqual(default_plan["waypoint_sequence"][0], default_plan["start_point"])
        self.assertEqual(default_plan["waypoint_sequence"][-1], default_plan["start_point"])

        multi_plan = plan_optimal_collection_route(
            stops_list=["Vidya Nagar", "Unkal", "Keshwapur", "Old Hubballi"],
            start_depot="CBT Area",
            num_vehicles=2,
            vehicle_capacity_kg=3500.0,
        )
        self.assertFalse(multi_plan["has_unresolvable_stops"])
        self.assertGreaterEqual(len(multi_plan["vehicle_routes"]), 1)
        self.assertGreater(multi_plan["total_distance_km"], 0.0)

if __name__ == "__main__":
    unittest.main()
