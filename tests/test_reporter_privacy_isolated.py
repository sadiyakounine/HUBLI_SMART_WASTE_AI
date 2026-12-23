"""
Isolated Phase 1 Security & Privacy Tests — Issue 4:
Reporter-Name Privacy Protection (Public Masking vs Verified Staff/Admin Access).

STRICT RESTRICTIONS ENFORCED:
- Zero real database connections, zero SQL execution, zero practice_db access, zero Redis calls.
- `flask_module.get_db` is patched to raise AssertionError if called.
"""

from __future__ import annotations

import os
import re
import sys
import time
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402


class IsolatedReporterPrivacyTests(unittest.TestCase):
    """Isolated verification suite for Issue 4: Reporter-Name Privacy Protection."""

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        self._orig_get_webauthn = flask_module._get_webauthn_service

        self._next_report_id = 100
        self._next_drainage_id = 200

        self.garbage_reports = [
            {
                "report_id": 1,
                "tracking_code": "HBL-2026-AA11BB",
                "reporter_name": "Raghavendra Kulkarni",
                "reporter_contact": "9845099111",
                "location": "Vidyanagar Bus Stop",
                "area": "Vidya Nagar",
                "latitude": 15.3647,
                "longitude": 75.1240,
                "description": "Overflowing waste near bus shelter.",
                "waste_category": "Mixed",
                "priority": "High",
                "status": "Reported",
                "assigned_staff_id": None,
                "duplicate_of_report_id": None,
                "created_at": "2026-12-05 10:00:00",
            }
        ]
        self.drainage_reports = [
            {
                "drainage_id": 1,
                "data_label": "DRN-2026-CC22DD",
                "reporter_name": "Kavita Patil",
                "reporter_contact": "9900112233",
                "location": "Gokul Road Cross",
                "area": "Gokul Road",
                "pin_code": "580030",
                "latitude": 15.3510,
                "longitude": 75.1090,
                "issue_type": "Drainage blockage",
                "severity": "High",
                "description": "Stormwater drain silted near Gokul Road cross.",
                "status": "Pending",
                "created_at": "2026-12-05 10:15:00",
            }
        ]
        self.vehicles = [
            {
                "vehicle_id": 1,
                "vehicle_number": "KA-25-G-1001",
                "driver_name": "Basavaraj Driver",
                "driver_phone": "9880011223",
                "assigned_area": "Vidya Nagar",
                "current_lat": 15.3647,
                "current_lng": 75.1240,
                "load_status_percent": 40,
                "vehicle_status": "Active",
                "data_label": "LIVE_SIM",
            }
        ]

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        def _mock_query_all(sql, params=()):
            sql_l = sql.lower()
            if "count(*) as n" in sql_l and "group by" not in sql_l:
                if "from garbage_reports" in sql_l:
                    return [{"n": len(self.garbage_reports)}]
                if "from collection_vehicles" in sql_l:
                    return [{"n": len(self.vehicles)}]
                return [{"n": 0}]
            if "from garbage_reports" in sql_l:
                if "group by waste_category" in sql_l:
                    return [{"waste_category": "Mixed", "n": len(self.garbage_reports)}]
                if "group by" in sql_l:
                    return []
                return [dict(r) for r in reversed(self.garbage_reports)]
            if "from drainage_reports" in sql_l:
                return [dict(r) for r in reversed(self.drainage_reports)]
            if "from collection_vehicles" in sql_l:
                return [dict(v) for v in self.vehicles]
            if "from smart_bins" in sql_l:
                return []
            if "from users" in sql_l:
                return [{"user_id": 10, "full_name": "Staff Supervisor", "locality": "Vidya Nagar"}]
            if "from audit_logs" in sql_l:
                return []
            return []

        def _mock_query_one(sql, params=()):
            sql_l = sql.lower()
            if "from garbage_reports" in sql_l:
                if "count(*)" in sql_l:
                    return {"c": len(self.garbage_reports)}
                if "where tracking_code = %s" in sql_l:
                    code = str(params[0]).upper()
                    for r in self.garbage_reports:
                        if (r.get("tracking_code") or "").upper() == code:
                            return dict(r)
                if "where report_id = %s" in sql_l:
                    rid = int(params[0])
                    for r in self.garbage_reports:
                        if r["report_id"] == rid:
                            return dict(r)
            if "from smart_bins" in sql_l and "count(*)" in sql_l:
                return {"c": 0}
            if "from collection_vehicles" in sql_l and "count(*)" in sql_l:
                return {"c": len(self.vehicles)}
            if "from users" in sql_l and params:
                return {"full_name": "Staff Supervisor"}
            return None

        def _mock_execute(sql, params=()):
            sql_l = sql.lower()
            if "insert into garbage_reports" in sql_l:
                self._next_report_id += 1
                self.garbage_reports.append({
                    "report_id": self._next_report_id,
                    "tracking_code": params[0],
                    "reporter_name": params[1],
                    "location": params[2],
                    "area": params[3],
                    "latitude": params[4],
                    "longitude": params[5],
                    "description": params[6],
                    "waste_category": params[7],
                    "priority": params[8],
                    "duplicate_of_report_id": params[11],
                    "status": "Reported",
                    "reporter_contact": "9000012345",
                    "created_at": "2026-12-05 11:00:00",
                })
                return self._next_report_id
            if "insert into drainage_reports" in sql_l:
                self._next_drainage_id += 1
                self.drainage_reports.append({
                    "drainage_id": self._next_drainage_id,
                    "reporter_name": params[0],
                    "reporter_contact": "9000054321",
                    "location": params[1],
                    "area": params[2],
                    "latitude": params[3],
                    "longitude": params[4],
                    "severity": params[5],
                    "description": params[6],
                    "image_path": params[7],
                    "status": "Reported",
                    "data_label": params[8],
                    "created_at": "2026-12-05 11:05:00",
                })
                return self._next_drainage_id
            return 1

        class _DummyWebAuthnService:
            rp_id = "localhost"

            def list_user_credentials(self, uid):
                return []

            def list_all_credentials_for_admin(self, role):
                return []

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute
        flask_module._get_webauthn_service = lambda: _DummyWebAuthnService()

        self.client_public = self.app.test_client()
        self.client_citizen = self.app.test_client()
        self.client_staff = self.app.test_client()
        self.client_admin = self.app.test_client()
        self.client_expired = self.app.test_client()
        self.client_malformed = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute
        flask_module._get_webauthn_service = self._orig_get_webauthn

    def _set_session_user(self, client, role: str, user_id: int = 50, age_seconds: float = 0.0) -> None:
        now_ts = time.time() - age_seconds
        with client.session_transaction() as sess:
            sess["user"] = {
                "user_id": user_id,
                "username": f"{role}_{user_id}",
                "full_name": f"Session {role.title()}",
                "role": role,
                "locality": "Hubballi",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

    def _get_csrf(self, client, path: str = "/report") -> str:
        res = client.get(path)
        self.assertEqual(res.status_code, 200)
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', res.data.decode("utf-8"))
        self.assertIsNotNone(m, f"CSRF token missing on {path}")
        return m.group(1)

    # --------------------------------------------------------------------------
    # 1. Helper Masking & Public Garbage-Report Masking
    # --------------------------------------------------------------------------
    def test_01_mask_reporter_name_helper_and_public_dashboard_sanitization(self) -> None:
        """mask_reporter_name handles multi-part names, single letters, blanks, and is idempotent."""
        self.assertEqual(flask_module.mask_reporter_name(None), "Anonymous Citizen")
        self.assertEqual(flask_module.mask_reporter_name("   "), "Anonymous Citizen")
        self.assertEqual(flask_module.mask_reporter_name("Raghavendra Kulkarni"), "R********** K*******")
        self.assertEqual(flask_module.mask_reporter_name("Kavita Patil"), "K***** P****")
        self.assertEqual(flask_module.mask_reporter_name("Savita H"), "S***** *")
        self.assertEqual(flask_module.mask_reporter_name("Smt. Roopa Bellad"), "S*** R**** B*****")
        # Idempotency
        once = flask_module.mask_reporter_name("Anand Angadi")
        self.assertEqual(once, "A**** A*****")
        self.assertEqual(flask_module.mask_reporter_name(once), once)

        # Unauthenticated '/' renders 200 with guest login section and reveals zero reporter PII;
        # authenticated citizen dashboard '/' renders 200 without login section or reporter PII
        res_unauth = self.client_public.get("/", follow_redirects=False)
        self.assertEqual(res_unauth.status_code, 200)
        unauth_html = res_unauth.data.decode("utf-8")
        self.assertIn('id="dashboardLoginSection"', unauth_html)
        self.assertNotIn("Raghavendra", unauth_html)
        self.assertNotIn("Kulkarni", unauth_html)
        self.assertNotIn("9845099111", unauth_html)

        self._set_session_user(self.client_citizen, role="citizen", user_id=201)
        res_dash = self.client_citizen.get("/")
        self.assertEqual(res_dash.status_code, 200)
        html_dash = res_dash.data.decode("utf-8")
        self.assertNotIn("Raghavendra", html_dash)
        self.assertNotIn("Kulkarni", html_dash)
        self.assertNotIn("9845099111", html_dash)

        # Defensive row sanitizer masks absent or present reporter_name for public callers
        sanitized_pub = flask_module._sanitize_public_report_row(self.garbage_reports[0], is_staff_or_admin=False)
        self.assertEqual(sanitized_pub["reporter_name"], "R********** K*******")
        self.assertNotIn("reporter_contact", sanitized_pub)

        sanitized_staff = flask_module._sanitize_public_report_row(self.garbage_reports[0], is_staff_or_admin=True)
        self.assertEqual(sanitized_staff["reporter_name"], "Raghavendra Kulkarni")
        self.assertNotIn("reporter_contact", sanitized_staff)

    # --------------------------------------------------------------------------
    # 2. Public Drainage-Report Masking
    # --------------------------------------------------------------------------
    def test_02_public_and_citizen_drainage_list_mask_reporter_name(self) -> None:
        """GET /drainage masks citizen reporter names for unauthenticated visitors and citizen sessions."""
        self._set_session_user(self.client_citizen, role="citizen", user_id=201)

        for label, client in [("public", self.client_public), ("citizen", self.client_citizen)]:
            res = client.get("/drainage")
            self.assertEqual(res.status_code, 200, msg=f"Failed for {label}")
            html = res.data.decode("utf-8")
            self.assertIn("K***** P****", html, msg=f"Masked name missing for {label}")
            self.assertNotIn("Kavita Patil", html)
            self.assertNotIn("Kavita", html)
            self.assertNotIn("Patil", html)
            self.assertNotIn("9900112233", html)

    # --------------------------------------------------------------------------
    # 3. Public Tracking-Page Privacy (HBL & DRN)
    # --------------------------------------------------------------------------
    def test_03_submitter_tracking_page_masks_reporter_name_on_hbl_and_drn(self) -> None:
        """
        Even the submitting citizen session receives masked reporter_name on /track
        and /drainage?track=..., while tracking status and locality work normally.
        """
        csrf_g = self._get_csrf(self.client_public, "/report")
        res_g = self.client_public.post(
            "/report",
            data={
                "csrf_token": csrf_g,
                "reporter_name": "Meenakshi Deshpande",
                "area": "Keshwapur",
                "location": "Keshwapur Circle",
                "description": "Private citizen garbage complaint near circle.",
                "waste_category": "Wet",
                "priority": "High",
            },
            follow_redirects=False,
        )
        self.assertEqual(res_g.status_code, 302)
        hbl_code = re.search(r"code=(HBL-2026-[A-F0-9]{6})", res_g.headers["Location"]).group(1)

        track_g = self.client_public.get(f"/track?code={hbl_code}")
        self.assertEqual(track_g.status_code, 200)
        html_g = track_g.data.decode("utf-8")
        self.assertIn(hbl_code, html_g)
        self.assertIn("Keshwapur Circle", html_g)
        self.assertIn("M******** D********", html_g)
        self.assertNotIn("Meenakshi", html_g)
        self.assertNotIn("Deshpande", html_g)
        self.assertNotIn("9000012345", html_g)

        csrf_d = self._get_csrf(self.client_public, "/drainage")
        res_d = self.client_public.post(
            "/drainage",
            data={
                "csrf_token": csrf_d,
                "form_action": "submit_complaint",
                "reporter_name": "Prakash Hosamani",
                "area": "Shirur Park",
                "location": "Shirur Park Stage 2",
                "pin_code": "580021",
                "issue_type": "Choked gutter",
                "severity": "High",
                "description": "Storm gutter blocked near park gate.",
            },
            follow_redirects=False,
        )
        self.assertEqual(res_d.status_code, 302)
        drn_code = re.search(r"track=(DRN-2026-[A-F0-9]{6})", res_d.headers["Location"]).group(1)

        track_d = self.client_public.get(f"/drainage?track={drn_code}")
        self.assertEqual(track_d.status_code, 200)
        html_d = track_d.data.decode("utf-8")
        self.assertIn(drn_code, html_d)
        self.assertIn("Shirur Park Stage 2", html_d)
        self.assertIn("P****** H*******", html_d)
        self.assertNotIn("Prakash", html_d)
        self.assertNotIn("Hosamani", html_d)
        self.assertNotIn("9000054321", html_d)

    # --------------------------------------------------------------------------
    # 4. Public API / JSON Privacy (/api/map-data)
    # --------------------------------------------------------------------------
    def test_04_public_and_citizen_api_map_data_never_leak_raw_reporter_names(self) -> None:
        """GET /api/map-data masks reporter_name (even on SELECT * style rows) for public/citizen callers."""
        self._set_session_user(self.client_citizen, role="citizen", user_id=202)

        for label, client in [("public", self.client_public), ("citizen", self.client_citizen)]:
            res = client.get("/api/map-data")
            self.assertEqual(res.status_code, 200, msg=f"Failed for {label}")
            payload = res.get_json()
            raw_json = res.get_data(as_text=True)

            self.assertNotIn("Raghavendra Kulkarni", raw_json)
            self.assertNotIn("Kavita Patil", raw_json)
            self.assertNotIn("9845099111", raw_json)
            self.assertNotIn("9900112233", raw_json)

            self.assertGreaterEqual(len(payload["reports"]), 1)
            self.assertEqual(payload["reports"][0]["reporter_name"], "R********** K*******")
            self.assertNotIn("reporter_contact", payload["reports"][0])

            self.assertGreaterEqual(len(payload["drainage"]), 1)
            self.assertEqual(payload["drainage"][0]["reporter_name"], "K***** P****")
            self.assertNotIn("reporter_contact", payload["drainage"][0])

    # --------------------------------------------------------------------------
    # 5. Authorized Staff & Admin Access
    # --------------------------------------------------------------------------
    def test_05_verified_staff_and_admin_preserve_full_reporter_names(self) -> None:
        """Verified staff and admin sessions retain operational visibility of full reporter names."""
        self._set_session_user(self.client_staff, role="staff", user_id=301)
        self._set_session_user(self.client_admin, role="admin", user_id=1)

        # Staff views /track, /drainage, and /api/map-data with full reporter names
        res_track_staff = self.client_staff.get("/track?code=HBL-2026-AA11BB")
        self.assertEqual(res_track_staff.status_code, 200)
        self.assertIn("Raghavendra Kulkarni", res_track_staff.data.decode("utf-8"))

        res_drain_staff = self.client_staff.get("/drainage?track=DRN-2026-CC22DD")
        self.assertEqual(res_drain_staff.status_code, 200)
        self.assertIn("Kavita Patil", res_drain_staff.data.decode("utf-8"))

        res_map_staff = self.client_staff.get("/api/map-data")
        self.assertEqual(res_map_staff.status_code, 200)
        staff_json = res_map_staff.get_json()
        self.assertEqual(staff_json["reports"][0]["reporter_name"], "Raghavendra Kulkarni")
        self.assertEqual(staff_json["drainage"][0]["reporter_name"], "Kavita Patil")

        # Admin views /admin/portal, /track, and /drainage with full reporter names
        res_portal = self.client_admin.get("/admin/portal")
        self.assertEqual(res_portal.status_code, 200)
        self.assertIn("HBL-2026-AA11BB", res_portal.data.decode("utf-8"))

        res_track_admin = self.client_admin.get("/track?code=HBL-2026-AA11BB")
        self.assertEqual(res_track_admin.status_code, 200)
        self.assertIn("Raghavendra Kulkarni", res_track_admin.data.decode("utf-8"))

        res_drain_admin = self.client_admin.get("/drainage")
        self.assertEqual(res_drain_admin.status_code, 200)
        self.assertIn("Kavita Patil", res_drain_admin.data.decode("utf-8"))

    # --------------------------------------------------------------------------
    # 6. Unauthorized, Malformed & Expired Sessions Cannot Leak Names
    # --------------------------------------------------------------------------
    def test_06_expired_malformed_and_unauthorized_sessions_cannot_obtain_full_names(self) -> None:
        """Expired or malformed staff/admin sessions are invalidated and receive masked names only."""
        # Expired admin session (idle beyond 1800s timeout)
        self._set_session_user(self.client_expired, role="admin", user_id=99, age_seconds=4000)

        res_portal_exp = self.client_expired.get("/admin/portal", follow_redirects=False)
        self.assertEqual(res_portal_exp.status_code, 302)

        res_drain_exp = self.client_expired.get("/drainage")
        self.assertEqual(res_drain_exp.status_code, 200)
        html_drain_exp = res_drain_exp.data.decode("utf-8")
        self.assertIn("K***** P****", html_drain_exp)
        self.assertNotIn("Kavita Patil", html_drain_exp)

        res_map_exp = self.client_expired.get("/api/map-data")
        self.assertEqual(res_map_exp.status_code, 200)
        self.assertNotIn("Raghavendra Kulkarni", res_map_exp.get_data(as_text=True))
        self.assertNotIn("Kavita Patil", res_map_exp.get_data(as_text=True))

        # Malformed session missing integer user_id
        with self.client_malformed.session_transaction() as sess:
            sess["user"] = {"username": "forged", "role": "staff"}
            sess["auth_issued_at"] = time.time()
            sess["last_activity_at"] = time.time()

        res_drain_mal = self.client_malformed.get("/drainage", follow_redirects=False)
        self.assertEqual(res_drain_mal.status_code, 302)
        res_drain_mal_cleared = self.client_malformed.get("/drainage")
        self.assertEqual(res_drain_mal_cleared.status_code, 200)
        self.assertNotIn("Kavita Patil", res_drain_mal_cleared.data.decode("utf-8"))
        self.assertIn("K***** P****", res_drain_mal_cleared.data.decode("utf-8"))

        # Citizen blocked from /admin/portal and gets masked name even on tracked HBL if owned
        self._set_session_user(self.client_citizen, role="citizen", user_id=203)
        self.assertEqual(self.client_citizen.get("/admin/portal", follow_redirects=False).status_code, 302)
        with self.client_citizen.session_transaction() as sess:
            sess["owned_tracking_codes"] = ["HBL-2026-AA11BB"]
        res_cit_track = self.client_citizen.get("/track?code=HBL-2026-AA11BB")
        self.assertEqual(res_cit_track.status_code, 200)
        html_cit_track = res_cit_track.data.decode("utf-8")
        self.assertIn("R********** K*******", html_cit_track)
        self.assertNotIn("Raghavendra Kulkarni", html_cit_track)

    # --------------------------------------------------------------------------
    # 7. Zero Hidden HTML / Attribute / Script Template Leaks
    # --------------------------------------------------------------------------
    def test_07_no_hidden_html_attributes_or_script_leaks(self) -> None:
        """
        Raw HTML returned on /, /track, and /drainage to unauthenticated or citizen
        callers contains zero raw fragments of personal reporter names in hidden fields,
        data-* attributes, or inline JavaScript.
        """
        with self.client_public.session_transaction() as sess:
            sess["owned_tracking_codes"] = ["HBL-2026-AA11BB", "DRN-2026-CC22DD"]

        res_unauth_root = self.client_public.get("/", follow_redirects=False)
        self.assertEqual(res_unauth_root.status_code, 200)
        unauth_root_body = res_unauth_root.data.decode("utf-8")
        self.assertIn('id="dashboardLoginSection"', unauth_root_body)
        for forbidden in ("Raghavendra", "Kulkarni", "Kavita", "Patil", "9845099111", "9900112233"):
            self.assertNotIn(forbidden, unauth_root_body, msg=f"PII fragment '{forbidden}' leaked on public /")

        self._set_session_user(self.client_citizen, role="citizen", user_id=201)
        res_cit_root = self.client_citizen.get("/")
        self.assertEqual(res_cit_root.status_code, 200)
        cit_body = res_cit_root.data.decode("utf-8")
        for forbidden in ("Raghavendra", "Kulkarni", "Kavita", "Patil", "9845099111", "9900112233"):
            self.assertNotIn(forbidden, cit_body, msg=f"PII fragment '{forbidden}' leaked on authenticated /")

        for route in ("/track?code=HBL-2026-AA11BB", "/drainage", "/drainage?track=DRN-2026-CC22DD"):
            res = self.client_public.get(route)
            self.assertEqual(res.status_code, 200, msg=f"Unexpected status on {route}")
            body = res.data.decode("utf-8")
            for forbidden in ("Raghavendra", "Kulkarni", "Kavita", "Patil", "9845099111", "9900112233"):
                self.assertNotIn(forbidden, body, msg=f"PII fragment '{forbidden}' leaked on {route}")

    # --------------------------------------------------------------------------
    # 8. Regression Preservation: Dharwad Exclusion & Tracking Enumeration Block
    # --------------------------------------------------------------------------
    def test_08_dharwad_exclusion_and_other_citizen_tracking_block_remain_intact(self) -> None:
        """Preserves Hubballi-only PIN/locality enforcement and Issue 3 anti-enumeration guards."""
        csrf_d = self._get_csrf(self.client_public, "/drainage")
        res_dharwad = self.client_public.post(
            "/drainage",
            data={
                "csrf_token": csrf_d,
                "form_action": "submit_complaint",
                "reporter_name": "Dharwad Tester",
                "area": "Vidya Nagar",
                "location": "Main Road",
                "pin_code": "580001",
                "issue_type": "Drainage blockage",
                "severity": "High",
                "description": "Blocked drain test.",
            },
        )
        self.assertEqual(res_dharwad.status_code, 400)
        self.assertIn("This service accepts complaints only from Hubballi.", res_dharwad.data.decode("utf-8"))

        # Public caller without ownership cannot view another citizen's report via /track
        res_unauth_track = self.client_public.get("/track?code=HBL-2026-AA11BB")
        self.assertEqual(res_unauth_track.status_code, 404)
        html_unauth = res_unauth_track.data.decode("utf-8")
        self.assertNotIn("Raghavendra", html_unauth)
        self.assertNotIn("R********** K*******", html_unauth)
        self.assertIn("No accessible complaint found matching this tracking reference.", html_unauth)


if __name__ == "__main__":
    unittest.main()
