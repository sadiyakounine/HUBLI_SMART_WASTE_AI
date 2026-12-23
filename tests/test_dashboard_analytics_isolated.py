"""
Isolated Unit & Flask Integration Tests for Module 5 — Dashboard & Analytics
Covers:
1. NULL / non-numeric `load_status_percent` in fleet dashboard Chart.js JS (`admin_fleet.html`) & `/vehicles`
2. NULL / malformed `fill_level_percent` in `/smart-bins` and `/admin/waste` (empty vs DB failure vs string)
3. Empty datasets (`[]` / `{}`) showing valid neutral empty states vs DB failure showing "Data unavailable"
4. Strict reporting period validation (`daily`, `weekly`, `monthly`) rejecting invalid periods with HTTP 400
5. Hubballi-only filtering across `/api/map-data` (all 4 layers incl. vehicles) and dashboards (Dharwad excluded)
6. Server-computed KPI accuracy on `/`, no fabricated monitoring defaults, and Chart.js / `static/app.js` checks

Zero live MySQL/Redis connections; `flask_module.get_db` raises AssertionError.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.fleet_area_manager import FleetAreaManager  # noqa: E402
from services.live_monitoring import LiveMonitoringService  # noqa: E402
from services.municipal_operations import MunicipalOperationsService  # noqa: E402
from services.rbac_permissions import ROLE_CITIZEN, ROLE_FLEET_ADMIN, ROLE_SUPER_ADMIN, ROLE_WASTE_ADMIN  # noqa: E402

_MISSING = object()


class TestModule5DashboardAnalyticsIsolated(unittest.TestCase):
    """Focused isolated verification of Module 5 dashboard & analytics remediations."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._orig_config = {
            k: flask_module.app.config.get(k, _MISSING)
            for k in ("TESTING", "WTF_CSRF_ENABLED", "PROPAGATE_EXCEPTIONS")
        }
        flask_module.app.config["TESTING"] = True
        flask_module.app.config["WTF_CSRF_ENABLED"] = False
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
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_mops = flask_module.app.config.get("MUNICIPAL_OPERATIONS_SERVICE", _MISSING)
        self._orig_mon = flask_module.app.config.get("LIVE_MONITORING_SERVICE", _MISSING)
        self._orig_fleet = flask_module.app.config.get("FLEET_AREA_MANAGER", _MISSING)

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated Module 5 tests.")

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = lambda sql, params=(): None
        flask_module.query_all = lambda sql, params=(): []

        self.mops = MunicipalOperationsService()
        self.mon = LiveMonitoringService(
            data_provider=lambda: {"reports": [], "drainage": [], "bins": [], "vehicles": []}
        )
        self.mon.tick()
        flask_module.app.config["MUNICIPAL_OPERATIONS_SERVICE"] = self.mops
        flask_module.app.config["LIVE_MONITORING_SERVICE"] = self.mon
        flask_module.app.config["FLEET_AREA_MANAGER"] = FleetAreaManager()
        self.client = flask_module.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        for k, v in (
            ("MUNICIPAL_OPERATIONS_SERVICE", self._orig_mops),
            ("LIVE_MONITORING_SERVICE", self._orig_mon),
            ("FLEET_AREA_MANAGER", self._orig_fleet),
        ):
            if v is _MISSING:
                flask_module.app.config.pop(k, None)
            else:
                flask_module.app.config[k] = v

    def _login_as(self, role: str, user_id: int = 10) -> None:
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess.clear()
            sess["user"] = {
                "user_id": user_id,
                "username": f"mod5_{role}",
                "full_name": f"Mod5 {role}",
                "role": role,
                "locality": "Vidya Nagar",
            }
            sess["auth_method"] = "password"
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
            sess["_csrf_token"] = "csrf_mod5_test_token_123456"

    # --------------------------------------------------------------------------
    # 1. NULL / non-numeric vehicle load handling in fleet Chart.js & table
    # --------------------------------------------------------------------------
    def test_01_fleet_dashboard_null_load_status_never_emits_python_none_in_js(self) -> None:
        flask_module.query_all = lambda sql, p=(): (
            [
                {
                    "vehicle_id": 1,
                    "vehicle_number": "KA-25-G-4401",
                    "driver_name": "Basavaraj Hiremath",
                    "driver_phone": "9845112233",
                    "assigned_area": "Vidya Nagar",
                    "current_lat": 15.3687,
                    "current_lng": 75.1226,
                    "capacity_tons": 3.0,
                    "load_status_percent": None,
                    "vehicle_status": "On Route",
                    "data_label": "Simulated Fleet Telemetry",
                },
                {
                    "vehicle_id": 2,
                    "vehicle_number": "KA-25-G-4402",
                    "driver_name": "Somanna Lamani",
                    "driver_phone": "9845998877",
                    "assigned_area": "Keshwapur",
                    "current_lat": 15.3621,
                    "current_lng": 75.1482,
                    "capacity_tons": 4.5,
                    "load_status_percent": "bad-val",
                    "vehicle_status": "Idle",
                    "data_label": "Simulated Fleet Telemetry",
                },
            ]
            if "collection_vehicles" in sql
            else []
        )

        self._login_as(ROLE_FLEET_ADMIN)
        resp = self.client.get("/admin/fleet")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertNotIn("data: [None", html)
        self.assertIn("data: [0, 0]", html)
        self.assertIn("<td><b>N/A</b></td>", html)
        self.assertNotIn("None%", html)

        # Public /vehicles also renders N/A safely without None%
        veh_resp = self.client.get("/vehicles")
        self.assertEqual(veh_resp.status_code, 200)
        veh_html = veh_resp.get_data(as_text=True)
        self.assertNotIn("None%", veh_html)
        self.assertIn("<b>N/A</b>", veh_html)

    # --------------------------------------------------------------------------
    # 2. Smart-bin NULL, malformed string, empty & DB-outage handling
    # --------------------------------------------------------------------------
    def test_02_smart_bins_null_malformed_empty_and_db_outage_states(self) -> None:
        flask_module.query_all = lambda sql, p=(): (
            [
                {
                    "bin_code": "BIN-NULL",
                    "location_name": "Court Circle",
                    "area": "Court Circle",
                    "capacity_liters": 240,
                    "fill_level_percent": None,
                    "status": "Active",
                    "waste_type": "Mixed",
                },
                {
                    "bin_code": "BIN-BADSTR",
                    "location_name": "Gokul Road",
                    "area": "Gokul Road",
                    "capacity_liters": 240,
                    "fill_level_percent": "INVALID_STR",
                    "status": "Normal",
                    "waste_type": "Dry",
                },
                {
                    "bin_code": "BIN-OVER",
                    "location_name": "Vidya Nagar",
                    "area": "Vidya Nagar",
                    "capacity_liters": 240,
                    "fill_level_percent": 91.5,
                    "status": "Overflowing",
                    "waste_type": "Wet",
                },
            ]
            if "smart_bins" in sql
            else []
        )
        res = self.client.get("/smart-bins")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn("BIN-NULL", html)
        self.assertIn("BIN-BADSTR", html)
        self.assertIn("BIN-OVER", html)
        self.assertIn("91.5%", html)
        self.assertIn("N/A", html)

        # Valid empty table -> neutral empty-state card
        flask_module.query_all = lambda sql, p=(): []
        empty_res = self.client.get("/smart-bins")
        self.assertEqual(empty_res.status_code, 200)
        empty_html = empty_res.get_data(as_text=True)
        self.assertIn("No smart bin telemetry records found.", empty_html)
        self.assertNotIn("Data unavailable", empty_html)

        # Simulated DB failure -> Data unavailable (no stack trace or error secret leaked)
        def _fail_db(sql, p=()):
            raise RuntimeError("SECRET_MYSQL_OUTAGE_STRING")

        flask_module.query_all = _fail_db
        down_res = self.client.get("/smart-bins")
        self.assertEqual(down_res.status_code, 200)
        down_html = down_res.get_data(as_text=True)
        self.assertIn("Data unavailable", down_html)
        self.assertNotIn("SECRET_MYSQL_OUTAGE_STRING", down_html)

    # --------------------------------------------------------------------------
    # 3. Empty datasets vs DB outage across all 5 department dashboards
    # --------------------------------------------------------------------------
    def test_03_department_dashboards_empty_state_vs_db_unavailable(self) -> None:
        flask_module.query_all = lambda sql, p=(): []
        self._login_as(ROLE_SUPER_ADMIN, user_id=1)

        expected_empty_markers = {
            "/admin/super": ("No user account records yet.", "No complaint records logged yet."),
            "/admin/waste": ("No garbage report categories recorded yet.", "No smart bin records found."),
            "/admin/field": ("No cleanup tasks recorded yet.", "No drainage reports found."),
            "/admin/fleet": ("No fleet vehicles recorded yet.", "No fleet vehicles recorded."),
            "/admin/complaints": ("No complaint status records yet.", "No complaint priority records yet."),
        }
        for path, markers in expected_empty_markers.items():
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            body = resp.get_data(as_text=True)
            self.assertNotIn("Data unavailable", body, f"Empty table on {path} wrongly displayed 'Data unavailable'")
            for marker in markers:
                self.assertIn(marker, body, f"Expected empty state marker {marker!r} missing on {path}")

        # Verify DB outage still displays 'Data unavailable'
        flask_module.query_all = lambda sql, p=(): (_ for _ in ()).throw(RuntimeError("DB down"))
        for path in expected_empty_markers:
            down_resp = self.client.get(path)
            self.assertEqual(down_resp.status_code, 200)
            self.assertIn("Data unavailable", down_resp.get_data(as_text=True))

    # --------------------------------------------------------------------------
    # 4. Reporting periods reject invalid inputs instead of silent daily fallback
    # --------------------------------------------------------------------------
    def test_04_invalid_reporting_periods_rejected_without_silent_daily_fallback(self) -> None:
        for bad_period in ("yearly", "quarterly", "bogus", "", "   ", 123, None):
            with self.assertRaises(ValueError):
                self.mops.get_waste_quantity_summary(period=bad_period)
            with self.assertRaises(ValueError):
                self.mon.get_time_series_reports(period=bad_period)

        # Valid periods still work cleanly
        for good_period in ("daily", "weekly", "MONTHLY"):
            wq = self.mops.get_waste_quantity_summary(period=good_period)
            self.assertEqual(wq["period"], good_period.lower())
            mr = self.mon.get_time_series_reports(period=good_period)
            self.assertEqual(mr["period"], good_period.lower())

        # API endpoints return HTTP 400 INVALID_PERIOD on invalid periods
        self._login_as(ROLE_WASTE_ADMIN, user_id=21)
        for bad_q in ("yearly", "bogus", ""):
            api_wq = self.client.get(f"/api/waste-quantity/summary?period={bad_q}")
            self.assertEqual(api_wq.status_code, 400)
            self.assertEqual(api_wq.get_json()["error"], "INVALID_PERIOD")

            html_wq = self.client.get(f"/waste-quantity?period={bad_q}")
            self.assertEqual(html_wq.status_code, 400)
            self.assertIn(b"INVALID REPORTING PERIOD", html_wq.data)

            api_mon = self.client.get(f"/api/monitoring/reports?period={bad_q}")
            self.assertEqual(api_mon.status_code, 400)
            self.assertEqual(api_mon.get_json()["error"], "INVALID_PERIOD")

    # --------------------------------------------------------------------------
    # 5. Hubballi-only filtering across /api/map-data and dashboard analytics
    # --------------------------------------------------------------------------
    def test_05_dharwad_excluded_from_map_vehicles_bins_reports_and_dashboards(self) -> None:
        def _mock_mixed_city_data(sql, p=()):
            if "SELECT waste_category, COUNT(*)" in sql:
                return [{"waste_category": None, "count": 2, "n": 2}, {"waste_category": "Wet", "count": 3, "n": 3}]
            if "SELECT status, COUNT(*) AS count FROM garbage_reports" in sql:
                return [{"status": None, "count": 1}, {"status": "Reported", "count": 2}]
            if "SELECT priority, COUNT(*) AS count FROM garbage_reports" in sql:
                return [{"priority": None, "count": 1}, {"priority": "Urgent", "count": 2}]
            if "SELECT COUNT(*) AS n FROM garbage_reports WHERE status" in sql:
                return [{"n": 2}]
            if "SELECT COUNT(*) AS n FROM" in sql:
                return [{"n": 1}]
            if "FROM collection_vehicles" in sql:
                return [
                    {
                        "vehicle_id": 1,
                        "vehicle_number": "KA-25-HBL-1",
                        "driver_name": "Hubballi Driver",
                        "driver_phone": "9845112233",
                        "assigned_area": "Vidya Nagar",
                        "current_lat": 15.3687,
                        "current_lng": 75.1226,
                        "capacity_tons": 3.5,
                        "load_status_percent": 40,
                        "vehicle_status": "On Route",
                        "data_label": "Simulated",
                    },
                    {
                        "vehicle_id": 2,
                        "vehicle_number": "KA-25-DW-9",
                        "driver_name": "Dharwad Driver",
                        "driver_phone": "9845000000",
                        "assigned_area": "Malmaddi",
                        "current_lat": 15.4589,
                        "current_lng": 75.0078,
                        "capacity_tons": 5.0,
                        "load_status_percent": 80,
                        "vehicle_status": "On Route",
                        "data_label": "Simulated",
                    },
                ]
            if "FROM smart_bins" in sql:
                return [
                    {
                        "bin_code": "BIN-HBL",
                        "location_name": "Unkal Cross",
                        "area": "Unkal",
                        "latitude": 15.3790,
                        "longitude": 75.1150,
                        "capacity_liters": 240,
                        "fill_level_percent": 50,
                        "status": "Active",
                        "waste_type": "Wet",
                    },
                    {
                        "bin_code": "BIN-DW",
                        "location_name": "Saptapur Main",
                        "area": "Saptapur",
                        "latitude": 15.4589,
                        "longitude": 75.0078,
                        "capacity_liters": 240,
                        "fill_level_percent": 95,
                        "status": "Overflowing",
                        "waste_type": "Dry",
                    },
                ]
            if "FROM garbage_reports" in sql:
                return [
                    {
                        "report_id": 1,
                        "tracking_code": "HBL-2026-V001",
                        "reporter_name": "Secret Citizen",
                        "location": "Vidya Nagar",
                        "area": "Vidya Nagar",
                        "latitude": 15.3687,
                        "longitude": 75.1226,
                        "waste_category": "Wet",
                        "priority": "Urgent",
                        "status": "Reported",
                        "created_at": "2026-12-10 10:00:00",
                    },
                    {
                        "report_id": 2,
                        "tracking_code": "DW-2026-BAD",
                        "reporter_name": "Dharwad Reporter",
                        "location": "Jubilee Circle",
                        "area": "Jubilee Circle",
                        "latitude": 15.4589,
                        "longitude": 75.0078,
                        "waste_category": "Dry",
                        "priority": "High",
                        "status": "Reported",
                        "created_at": "2026-12-10 10:00:00",
                    },
                ]
            if "FROM green_spaces" in sql:
                return [
                    {"site_name": "Tolankere Park", "area": "Vidya Nagar", "activity": "Planting", "trees_planned": 50, "trees_planted": 40, "maintenance_status": "Active"},
                    {"site_name": "Kelgeri Lake Park", "area": "Kelgeri", "activity": "Planting", "trees_planned": 50, "trees_planted": 40, "maintenance_status": "Active"},
                ]
            if "FROM drainage_reports" in sql:
                return [
                    {"drainage_id": 1, "location": "CBT Underpass", "area": "CBT Area", "severity": "High", "status": "Reported", "data_label": "Field", "created_at": "2026-12-10"},
                    {"drainage_id": 2, "location": "Sattur Nala", "area": "Sattur", "severity": "Critical", "status": "Reported", "data_label": "Field", "created_at": "2026-12-10"},
                ]
            return []

        flask_module.query_all = _mock_mixed_city_data

        # /api/map-data excludes Dharwad across vehicles, bins, reports, drainage, and localities
        map_data = self.client.get("/api/map-data").get_json()
        self.assertEqual([v["vehicle_number"] for v in map_data["vehicles"]], ["KA-25-HBL-1"])
        self.assertEqual([b["bin_code"] for b in map_data["bins"]], ["BIN-HBL"])
        self.assertEqual([r["tracking_code"] for r in map_data["reports"]], ["HBL-2026-V001"])
        self.assertEqual([d["drainage_id"] for d in map_data["drainage"]], [1])

        # /smart-bins excludes BIN-DW
        bins_html = self.client.get("/smart-bins").get_data(as_text=True)
        self.assertIn("BIN-HBL", bins_html)
        self.assertNotIn("BIN-DW", bins_html)

        # Citizen / dashboard computes Urgent & High server-side (=1 Hubballi Urgent) & excludes Dharwad recent reports
        self._login_as(ROLE_CITIZEN, user_id=22)
        dash_html = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="urgentHighComplaintsCount">1<', dash_html)
        self.assertIn("HBL-2026-V001", dash_html)
        self.assertNotIn("DW-2026-BAD", dash_html)

        # Department dashboards exclude Dharwad rows and normalize NULL category/status keys cleanly
        self._login_as(ROLE_SUPER_ADMIN, user_id=1)
        waste_html = self.client.get("/admin/waste").get_data(as_text=True)
        self.assertIn("BIN-HBL", waste_html)
        self.assertNotIn("BIN-DW", waste_html)
        self.assertIn("Tolankere Park", waste_html)
        self.assertNotIn("Kelgeri Lake Park", waste_html)
        self.assertIn("Unclassified", waste_html)

        field_html = self.client.get("/admin/field").get_data(as_text=True)
        self.assertIn("#DRN-1", field_html)
        self.assertNotIn("#DRN-2", field_html)

        fleet_html = self.client.get("/admin/fleet").get_data(as_text=True)
        self.assertIn("KA-25-HBL-1", fleet_html)
        self.assertNotIn("KA-25-DW-9", fleet_html)

        cmp_html = self.client.get("/admin/complaints").get_data(as_text=True)
        self.assertIn("HBL-2026-V001", cmp_html)
        self.assertNotIn("DW-2026-BAD", cmp_html)

    # --------------------------------------------------------------------------
    # 6. Command centre never fabricates monitoring scores when unavailable
    # --------------------------------------------------------------------------
    def test_06_command_centre_and_app_js_consistency(self) -> None:
        cc = self.mops.get_command_centre_summary(
            db_stats={"reports": 2, "open": 5},  # malformed/skewed open > reports must clamp resolved >= 0
            monitoring_summary=None,
        )
        self.assertEqual(cc["complaints"]["resolved"], 0)
        self.assertIsNone(cc["locality_health"]["cleanliness_index"])
        self.assertIsNone(cc["locality_health"]["clean_areas"])
        self.assertIsNone(cc["locality_health"]["critical_areas"])

        with open(os.path.join(PROJECT_ROOT, "static", "app.js"), "r", encoding="utf-8") as f:
            js_src = f.read()
        self.assertIn("Payload N/A", js_src)
        self.assertIn("updateDashboardCharts(cachedMapData.reports)", js_src)


if __name__ == "__main__":
    unittest.main()
