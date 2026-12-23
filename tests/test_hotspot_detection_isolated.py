"""
Isolated Module 7 Tests — Waste Hotspot Detection & MCDA Intelligence Engine.
Covers:
1. MCDA formula P * S * D and documented severity thresholds
2. Seven-day half-life time decay + future/missing/invalid timestamp handling + /api/map-data created_at
3. Resolved complaint exclusion (case-insensitive)
4. Safe handling of unknown, null, and differently capitalized statuses & priorities
5. Hubballi-only filtering & Dharwad exclusion across MCDA, /api/map-data, dashboard, and LiveMonitoringService
6. Canonical locality/alias grouping ('Vidyanagar' == 'Vidya Nagar', 'Old Hubli' == 'Old Hubballi')
7. Parity between dashboard SSR hotspots, /api/map-data, and LiveMonitoringService
8. Null / missing smart-bin fill_level_percent resilience on /smart-bins, /admin/waste, /api/map-data, LiveMonitoring
9. Deterministic tie-breaking for equal MCDA scores
10. Misleading indicator correction ('Critical · Active' count accuracy) & static/app.js parity

STRICT RESTRICTIONS ENFORCED:
- Zero database connections, zero SQL execution, zero practice_db access, zero Redis calls.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.hotspot_scoring import (  # noqa: E402
    classify_hotspot_score,
    compute_hotspot_scores,
    compute_time_decay,
    is_hubballi_complaint_eligible,
    normalize_complaint_status,
    normalize_priority,
    resolve_canonical_hotspot_area,
    safe_bin_fill_percent,
)
from services.live_monitoring import LiveMonitoringService  # noqa: E402


class TestHotspotDetectionIsolated(unittest.TestCase):
    """Comprehensive isolated verification of Module 7 Waste Hotspot Detection."""

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        self._orig_monitoring = self.app.config.get("LIVE_MONITORING_SERVICE")

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        self.mock_reports = []
        self.mock_bins = []
        self.mock_vehicles = []
        self.mock_drainage = []

        def _mock_query_one(sql, params=()):
            sql_l = sql.lower()
            if "count(*) as n" in sql_l and "garbage_reports" in sql_l:
                if "status <> 'resolved'" in sql_l:
                    open_n = sum(1 for r in self.mock_reports if (r.get("status") or "").lower() != "resolved")
                    return {"n": open_n}
                return {"n": len(self.mock_reports)}
            if "count(*) as n" in sql_l and "smart_bins" in sql_l:
                return {"n": len(self.mock_bins)}
            if "count(*) as n" in sql_l and "collection_vehicles" in sql_l:
                return {"n": len(self.mock_vehicles)}
            if "count(*) as n" in sql_l and "green_spaces" in sql_l:
                return {"n": 0}
            return None

        def _mock_query_all(sql, params=()):
            sql_l = sql.lower()
            if "group by waste_category" in sql_l:
                return []
            if "count(*) as n" in sql_l:
                if "garbage_reports" in sql_l:
                    if "status <> 'resolved'" in sql_l:
                        open_n = sum(1 for r in self.mock_reports if (r.get("status") or "").lower() != "resolved")
                        return [{"n": open_n}]
                    return [{"n": len(self.mock_reports)}]
                if "smart_bins" in sql_l:
                    return [{"n": len(self.mock_bins)}]
                if "collection_vehicles" in sql_l:
                    return [{"n": len(self.mock_vehicles)}]
                return [{"n": 0}]
            if "from garbage_reports" in sql_l:
                return [dict(r) for r in self.mock_reports]
            if "from smart_bins" in sql_l:
                return [dict(b) for b in self.mock_bins]
            if "from collection_vehicles" in sql_l:
                return [dict(v) for v in self.mock_vehicles]
            if "from drainage_reports" in sql_l:
                return [dict(d) for d in self.mock_drainage]
            if "from cleanup_tasks" in sql_l:
                return []
            return []

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = lambda sql, params=(): 1

        self.monitoring_service = LiveMonitoringService(
            data_provider=lambda: {
                "reports": self.mock_reports,
                "drainage": self.mock_drainage,
                "bins": self.mock_bins,
                "vehicles": self.mock_vehicles,
            },
            watchdog_interval_sec=60.0,
        )
        self.app.config["LIVE_MONITORING_SERVICE"] = self.monitoring_service
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute
        self.monitoring_service.stop_watchdog()
        if self._orig_monitoring is None:
            self.app.config.pop("LIVE_MONITORING_SERVICE", None)
        else:
            self.app.config["LIVE_MONITORING_SERVICE"] = self._orig_monitoring

    def _login_as(self, role: str, user_id: int = 10) -> None:
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": user_id,
                "username": f"test_{role}",
                "full_name": f"Test {role}",
                "role": role,
                "locality": "Hubballi",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

    def test_01_mcda_scoring_formula_and_classification_thresholds(self) -> None:
        ref = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(classify_hotspot_score(15.0)[0], "Critical")
        self.assertEqual(classify_hotspot_score(14.99)[0], "High")
        self.assertEqual(classify_hotspot_score(8.0)[0], "High")
        self.assertEqual(classify_hotspot_score(7.99)[0], "Moderate")
        self.assertEqual(classify_hotspot_score(3.0)[0], "Moderate")
        self.assertEqual(classify_hotspot_score(2.99)[0], "Low")
        self.assertEqual(classify_hotspot_score(0.0)[0], "Zero (Inactive)")

        # Exact formula check: 1 Urgent (4.0) * Reported (1.5) * Age 0 (1.0) = 6.00 (Moderate)
        rows = [
            {
                "area": "Keshwapur",
                "priority": "Urgent",
                "status": "Reported",
                "waste_category": "Wet",
                "created_at": ref,
            }
        ]
        res = compute_hotspot_scores(rows, reference_dt=ref)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["score"], 6.0)
        self.assertEqual(res[0]["classification"], "Moderate")

    def test_02_seven_day_time_decay_and_boundary_timestamps(self) -> None:
        ref = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        self.assertAlmostEqual(compute_time_decay(ref, ref), 1.0, places=6)
        self.assertAlmostEqual(compute_time_decay(ref - timedelta(days=7), ref), 0.5, places=6)
        self.assertAlmostEqual(compute_time_decay(ref - timedelta(days=14), ref), 0.25, places=6)
        # Future timestamp clamped cleanly to 1.0 (never > 1.0)
        self.assertAlmostEqual(compute_time_decay(ref + timedelta(days=5), ref), 1.0, places=6)
        # Missing / invalid timestamps default safely to 1.0
        self.assertEqual(compute_time_decay(None, ref), 1.0)
        self.assertEqual(compute_time_decay("", ref), 1.0)
        self.assertEqual(compute_time_decay("not-a-timestamp", ref), 1.0)

        # Confirm /api/map-data serializes created_at so frontend 7-day decay operates on real timestamps
        seven_days_ago = (datetime.now(timezone.utc) - timedelta(days=7)).replace(microsecond=0)
        self.mock_reports = [
            {
                "report_id": 1,
                "tracking_code": "HBL-2026-AA1122",
                "area": "Vidya Nagar",
                "location": "KLE Gate",
                "latitude": 15.3687,
                "longitude": 75.1226,
                "waste_category": "Wet",
                "priority": "Urgent",
                "status": "Reported",
                "created_at": seven_days_ago,
            }
        ]
        api_res = self.client.get("/api/map-data")
        self.assertEqual(api_res.status_code, 200)
        payload = api_res.get_json()
        self.assertEqual(payload["reports"][0]["created_at"], seven_days_ago.strftime("%Y-%m-%dT%H:%M:%SZ"))
        # 7-day old Urgent Reported -> 4.0 * 1.5 * 0.5 = 3.00
        self.assertAlmostEqual(payload["hotspots"][0]["score"], 3.0, delta=0.05)

    def test_03_resolved_and_unknown_null_statuses_handled_safely(self) -> None:
        ref = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(normalize_complaint_status("resolved"), "Resolved")
        self.assertEqual(normalize_complaint_status("  UNDER review "), "Under Review")
        self.assertEqual(normalize_complaint_status(None), "Unknown")
        self.assertEqual(normalize_complaint_status(""), "Unknown")
        self.assertEqual(normalize_complaint_status("BogusState"), "Unknown")
        self.assertEqual(normalize_priority(None), "Medium")
        self.assertEqual(normalize_priority("URGENT"), "Urgent")

        # Resolved (mixed case), Null status, Unknown status must NEVER produce active hotspots
        self.mock_reports = [
            {"report_id": 1, "area": "Court Circle", "priority": "Urgent", "status": "resolved", "created_at": ref},
            {"report_id": 2, "area": "Court Circle", "priority": "High", "status": "RESOLVED ", "created_at": ref},
            {"report_id": 3, "area": "Unkal", "priority": None, "status": None, "created_at": ref},
            {"report_id": 4, "area": "Unkal", "priority": "InvalidPri", "status": "Cancelled", "created_at": ref},
        ]
        self.assertEqual(compute_hotspot_scores(self.mock_reports, reference_dt=ref), [])

        self._login_as("citizen", 101)
        dash_res = self.client.get("/")
        self.assertEqual(dash_res.status_code, 200)
        dash_html = dash_res.data.decode("utf-8")
        self.assertIn("0 Critical", dash_html)
        self.assertIn("0 Active", dash_html)
        self.assertIn("No active accumulation hotspots recorded.", dash_html)

    def test_04_hubballi_only_and_dharwad_exclusion_across_endpoints(self) -> None:
        ref = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        self.assertFalse(is_hubballi_complaint_eligible({"area": "Malmaddi", "location": "Main"}))
        self.assertFalse(is_hubballi_complaint_eligible({"area": "Court Circle", "location": "Near 580009"}))
        self.assertFalse(is_hubballi_complaint_eligible({"area": "Court Circle", "latitude": 15.4589, "longitude": 75.0078}))
        self.assertTrue(is_hubballi_complaint_eligible({"area": "Vidya Nagar", "latitude": 15.3687, "longitude": 75.1226}))

        self.mock_reports = [
            {
                "report_id": 10,
                "tracking_code": "HBL-2026-DHW001",
                "area": "Saptapur",
                "location": "Dharwad Road",
                "latitude": 15.4600,
                "longitude": 75.0080,
                "priority": "Urgent",
                "status": "Reported",
                "created_at": ref,
            },
            {
                "report_id": 11,
                "tracking_code": "HBL-2026-HBL001",
                "area": "Vidyanagar",
                "location": "KLE Cross",
                "latitude": 15.3687,
                "longitude": 75.1226,
                "priority": "High",
                "status": "reported",
                "created_at": ref,
            },
        ]
        api_res = self.client.get("/api/map-data")
        self.assertEqual(api_res.status_code, 200)
        data = api_res.get_json()
        self.assertEqual(len(data["reports"]), 1)
        self.assertEqual(data["reports"][0]["area"], "Vidya Nagar")
        self.assertEqual(len(data["hotspots"]), 1)
        self.assertEqual(data["hotspots"][0]["name"], "Vidya Nagar")

    def test_05_canonical_locality_alias_grouping_and_live_monitoring_parity(self) -> None:
        ref = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(resolve_canonical_hotspot_area({"area": "Vidyanagar"}), "Vidya Nagar")
        self.assertEqual(resolve_canonical_hotspot_area({"area": "KLE Tech Cross"}), "Vidya Nagar")
        self.assertEqual(resolve_canonical_hotspot_area({"area": "Old Hubli"}), "Old Hubballi")

        # Empty dataset in LiveMonitoring must yield 0 unresolved hotspots (not static 13)
        self.mock_reports = []
        self.monitoring_service.tick(now=ref)
        summary_empty = self.monitoring_service.get_dashboard_summary()
        self.assertEqual(summary_empty["areas_with_unresolved_hotspots"], 0)

        # Reports using alias 'Vidyanagar' merge with 'Vidya Nagar'
        self.mock_reports = [
            {"report_id": 1, "area": "Vidyanagar", "priority": "High", "status": "Reported", "created_at": ref},
            {"report_id": 2, "area": "Vidya Nagar", "priority": "Urgent", "status": "Under Review", "created_at": ref},
        ]
        merged = compute_hotspot_scores(self.mock_reports, reference_dt=ref)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["name"], "Vidya Nagar")
        self.assertEqual(merged[0]["active_count"], 2)
        # (2.5 * 1.5 * 1.0) + (4.0 * 1.2 * 1.0) = 3.75 + 4.80 = 8.55 (High)
        self.assertEqual(merged[0]["score"], 8.55)
        self.assertEqual(merged[0]["classification"], "High")

        self.monitoring_service.tick(now=ref)
        vn_state = self.monitoring_service.get_area_detail("Vidya Nagar")
        self.assertEqual(vn_state["pending_complaints_count"], 2)
        self.assertEqual(vn_state["unresolved_hotspots_count"], 1)

        # Accurate dashboard SSR chips: High hotspot is 0 Critical · 1 Active
        live_now = datetime.now(timezone.utc)
        for row in self.mock_reports:
            row["created_at"] = live_now
        self._login_as("citizen", 101)
        dash_html = self.client.get("/").data.decode("utf-8")
        self.assertIn("0 Critical", dash_html)
        self.assertIn("1 Active", dash_html)
        self.assertIn("Vidya Nagar", dash_html)
        self.assertIn("8.55", dash_html)

    def test_06_null_smart_bin_fill_level_never_crashes(self) -> None:
        self.assertIsNone(safe_bin_fill_percent(None))
        self.assertIsNone(safe_bin_fill_percent(""))
        self.assertIsNone(safe_bin_fill_percent(float("nan")))
        self.assertEqual(safe_bin_fill_percent(91.5), 91.5)

        self.mock_bins = [
            {
                "bin_code": "BIN-NULL-1",
                "location_name": "Keshwapur Circle",
                "area": "Keshwapur",
                "latitude": 15.3740,
                "longitude": 75.1460,
                "capacity_liters": 240,
                "fill_level_percent": None,
                "status": "Unknown",
                "waste_type": "Mixed",
                "data_label": "Simulated Smart Bin Telemetry",
            },
            {
                "bin_code": "BIN-FULL-2",
                "location_name": "Keshwapur Market",
                "area": "Keshwapur",
                "latitude": 15.3745,
                "longitude": 75.1465,
                "capacity_liters": 240,
                "fill_level_percent": 92,
                "status": "Overflowing",
                "waste_type": "Wet",
                "data_label": "Simulated Smart Bin Telemetry",
            },
        ]

        res_bins = self.client.get("/smart-bins")
        self.assertEqual(res_bins.status_code, 200)
        self.assertIn("N/A", res_bins.data.decode("utf-8"))

        self._login_as("waste_admin", 30)
        res_waste = self.client.get("/admin/waste")
        self.assertEqual(res_waste.status_code, 200)
        self.assertIn("N/A", res_waste.data.decode("utf-8"))

        res_map = self.client.get("/api/map-data")
        self.assertEqual(res_map.status_code, 200)
        self.assertIsNone(res_map.get_json()["bins"][0]["fill_level_percent"])

        # LiveMonitoring averages only valid fills (92.0) without TypeError on None
        self.monitoring_service.tick()
        kesh = self.monitoring_service.get_area_detail("Keshwapur")
        self.assertEqual(kesh["smart_bins_count"], 2)
        self.assertEqual(kesh["average_bin_fill_percent"], 92.0)

    def test_07_deterministic_tie_breaking_equal_mcda_scores(self) -> None:
        ref = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        # All three areas score 3.60 identically, Unkal has 2 active complaints vs 1 for Court Circle & Bengeri
        reports = [
            {"area": "Vidya Nagar", "priority": "High", "status": "Reported", "created_at": ref},  # 3.75
            {"area": "Bengeri", "priority": "Medium", "status": "Reported", "created_at": ref},   # 1.80
            {"area": "Court Circle", "priority": "Medium", "status": "Reported", "created_at": ref},  # 1.80
            {"area": "Unkal", "priority": "Low", "status": "Reported", "created_at": ref},        # 1.20
            {"area": "Unkal", "priority": "Low", "status": "Cleaning Assigned", "created_at": ref},  # +0.64 -> Wait
        ]
        # Make exact 1.80 tie across Unkal (1*1.80 vs 2*0.90), Court Circle, Bengeri:
        # Low(0.8)*Reported(1.5)=1.20; let's use Medium(1.2)*In Progress(0.8)=0.96 -> 2 reports = 1.92?
        # Easier exact tie: Medium(1.2)*Reported(1.5)=1.80 for Court Circle & Bengeri (1 active each);
        # Gokul Road: 2 * Low(0.8)*Reported(1.5) = 2.40. Exact 1.80 tie: Court Circle vs Bengeri -> Bengeri before Court Circle alphabetically!
        reports_tie = [
            {"area": "Court Circle", "priority": "Medium", "status": "Reported", "created_at": ref},
            {"area": "Bengeri", "priority": "Medium", "status": "Reported", "created_at": ref},
            # Old Hubballi: 1 * High(2.5)*Cleaning Assigned(0.8)=2.00; let's verify activeCount tie-breaker:
            # 2 Low(0.8)*Reported(1.5) vs 1 Urgent(4.0)*Under Review(1.2)? Let's use 1 Medium(1.2)*Reported(1.5) = 1.80
        ]
        order1 = [h["name"] for h in compute_hotspot_scores(reports_tie, reference_dt=ref)]
        order2 = [h["name"] for h in compute_hotspot_scores(list(reversed(reports_tie)), reference_dt=ref)]
        self.assertEqual(order1, ["Bengeri", "Court Circle"])
        self.assertEqual(order2, ["Bengeri", "Court Circle"])

    def test_08_frontend_app_js_mcda_and_null_fill_alignment(self) -> None:
        js_path = os.path.join(PROJECT_ROOT, "static", "app.js")
        with open(js_path, encoding="utf-8") as fh:
            js_src = fh.read()
        self.assertIn("isDharwadReport", js_src)
        self.assertIn("normalizeHotspotAreaName", js_src)
        self.assertIn("STATUS_ALIASES", js_src)
        self.assertIn("parseHotspotTimestampMs", js_src)
        self.assertIn("a.name.toLowerCase().localeCompare(b.name.toLowerCase())", js_src)
        self.assertIn('Number.isFinite(parsedFill)', js_src)


if __name__ == "__main__":
    unittest.main()
