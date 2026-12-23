"""
Isolated Phase 1 Security & Integrity Tests — Issue 3:
Tracking-ID Enumeration Protection (HBL & DRN Prefixes, Format Validation, Ownership & Anti-Oracle Responses).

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


class IsolatedTrackingEnumerationProtectionTests(unittest.TestCase):
    """Isolated tests for Phase 1 Issue 3 tracking-ID validation and anti-enumeration controls."""

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute

        self.garbage_reports = []
        self.drainage_reports = []
        self.query_one_calls = []
        self.raise_on_garbage_lookup = False
        self._next_report_id = 1
        self._next_drainage_id = 1

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        def _mock_query_all(sql, params=()):
            sql_l = sql.lower()
            if "from garbage_reports" in sql_l:
                return [
                    {
                        "report_id": r["report_id"],
                        "tracking_code": r["tracking_code"],
                        "latitude": r["latitude"],
                        "longitude": r["longitude"],
                        "description": r["description"],
                    }
                    for r in self.garbage_reports
                    if r.get("status") != "Resolved"
                ]
            if "from drainage_reports" in sql_l:
                return [dict(r) for r in reversed(self.drainage_reports)]
            return []

        def _mock_query_one(sql, params=()):
            self.query_one_calls.append((sql, params))
            sql_l = sql.lower()
            if "from garbage_reports" in sql_l:
                if self.raise_on_garbage_lookup:
                    raise RuntimeError("Simulated internal MySQL detail: errno 1146 secret_table")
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
            return None

        def _mock_execute(sql, params=()):
            sql_l = sql.lower()
            if "insert into garbage_reports" in sql_l:
                rid = self._next_report_id
                self._next_report_id += 1
                self.garbage_reports.append({
                    "report_id": rid,
                    "tracking_code": params[0],
                    "reporter_name": params[1],
                    "location": params[2],
                    "area": params[3],
                    "latitude": params[4],
                    "longitude": params[5],
                    "waste_category": params[6],
                    "description": params[7],
                    "image_path": params[8],
                    "priority": params[9],
                    "status": "Reported",
                    "verified_by": None,
                    "assigned_staff_id": None,
                    "duplicate_of_report_id": params[12],
                    "duplicate_similarity_score": params[13],
                    "created_at": "2026-12-05 21:55:00",
                })
                return rid
            if "insert into drainage_reports" in sql_l:
                did = self._next_drainage_id
                self._next_drainage_id += 1
                self.drainage_reports.append({
                    "drainage_id": did,
                    "reporter_name": params[0],
                    "location": params[1],
                    "area": params[2],
                    "latitude": params[3],
                    "longitude": params[4],
                    "severity": params[5],
                    "description": params[6],
                    "image_path": params[7],
                    "status": "Reported",
                    "data_label": params[8],
                    "created_at": "2026-12-05 21:55:00",
                })
                return did
            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute

        self.client_a = self.app.test_client()
        self.client_b = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute

    def _get_csrf(self, client, path: str = "/drainage") -> str:
        client.get(path)
        with client.session_transaction() as sess:
            return sess.get("_csrf_token", "")

    def _set_user_session(self, client, role: str = "staff", expired: bool = False) -> None:
        now_ts = time.time() - (7200 if expired else 0)
        with client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 99,
                "username": f"test_{role}",
                "full_name": f"Test {role.title()}",
                "role": role,
                "locality": "Hubballi",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

    def _submit_garbage_report(self, client, reporter: str = "Submitter A", location: str = "KLE Gate Vidyanagar") -> str:
        csrf = self._get_csrf(client, "/report")
        res = client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "reporter_name": reporter,
                "area": "Vidya Nagar",
                "location": location,
                "description": "Private waste accumulation report details.",
                "waste_category": "Wet",
                "priority": "High",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        loc = res.headers.get("Location", "")
        m = re.search(r"code=(HBL-2026-[A-F0-9]{6})", loc)
        self.assertIsNotNone(m, f"Expected HBL tracking code in redirect '{loc}'")
        return m.group(1)

    def _submit_drainage_report(self, client, reporter: str = "Drainage A", location: str = "Shirur Park Nala") -> str:
        csrf = self._get_csrf(client, "/drainage")
        res = client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": reporter,
                "area": "Shirur Park",
                "location": location,
                "pin_code": "580021",
                "issue_type": "Drainage blockage",
                "severity": "High",
                "description": "Blocked culvert details private to submitter.",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        loc = res.headers.get("Location", "")
        m = re.search(r"track=(DRN-2026-[A-F0-9]{6})", loc)
        self.assertIsNotNone(m, f"Expected DRN tracking code in redirect '{loc}'")
        return m.group(1)

    # --------------------------------------------------------------------------
    # 1. Valid HBL Tracking IDs
    # --------------------------------------------------------------------------
    def test_01_valid_hbl_tracking_id_submitter_and_verified_staff(self) -> None:
        """Valid HBL-YYYY-XXXXXX IDs work for the submitting session and verified staff/admin."""
        hbl_code = self._submit_garbage_report(self.client_a, reporter="Anand Citizen", location="Shirur Park Circle")

        # Submitter session tracks own HBL complaint (reporter name masked for non-staff)
        res_owner = self.client_a.get(f"/track?code={hbl_code}")
        self.assertEqual(res_owner.status_code, 200)
        html_owner = res_owner.data.decode("utf-8")
        self.assertIn(hbl_code, html_owner)
        self.assertIn("Shirur Park Circle", html_owner)
        self.assertIn("A**** C******", html_owner)
        self.assertNotIn("Anand Citizen", html_owner)

        # Case-insensitive lowercase query normalizes cleanly
        res_lower = self.client_a.get(f"/track?code={hbl_code.lower()}")
        self.assertEqual(res_lower.status_code, 200)
        self.assertIn(hbl_code, res_lower.data.decode("utf-8"))

        # Verified staff user on separate client can look up valid HBL complaint
        self._set_user_session(self.client_b, role="staff")
        res_staff = self.client_b.get(f"/track?code={hbl_code}")
        self.assertEqual(res_staff.status_code, 200)
        self.assertIn(hbl_code, res_staff.data.decode("utf-8"))

    # --------------------------------------------------------------------------
    # 2. Valid DRN Tracking IDs
    # --------------------------------------------------------------------------
    def test_02_valid_drn_tracking_id_redirects_and_tracks(self) -> None:
        """Valid DRN-YYYY-XXXXXX IDs route via /track & /drainage/track and display progress for owner/staff."""
        drn_code = self._submit_drainage_report(self.client_a, reporter="Savita D", location="Unkal Cross Drain")

        r_pub = self.client_a.get(f"/track?code={drn_code}", follow_redirects=False)
        self.assertEqual(r_pub.status_code, 302)
        self.assertIn(f"/drainage?track={drn_code}", r_pub.headers.get("Location", ""))

        r_drn = self.client_a.get(f"/drainage/track?code={drn_code}", follow_redirects=False)
        self.assertEqual(r_drn.status_code, 302)
        self.assertIn(f"/drainage?track={drn_code}", r_drn.headers.get("Location", ""))

        r_view = self.client_a.get(f"/drainage?track={drn_code}")
        self.assertEqual(r_view.status_code, 200)
        html = r_view.data.decode("utf-8")
        self.assertIn('id="trackedResultSection"', html)
        self.assertIn(drn_code, html)
        self.assertIn("Unkal Cross Drain", html)

        # Verified admin can inspect any valid DRN reference
        self._set_user_session(self.client_b, role="admin")
        r_admin = self.client_b.get(f"/drainage?track={drn_code}")
        self.assertEqual(r_admin.status_code, 200)
        self.assertIn('id="trackedResultSection"', r_admin.data.decode("utf-8"))

    # --------------------------------------------------------------------------
    # 3. Numeric-Only Tracking IDs Rejected Before DB Lookup
    # --------------------------------------------------------------------------
    def test_03_numeric_only_tracking_ids_rejected_without_db_lookup(self) -> None:
        """Numeric complaint/drainage IDs are rejected with HTTP 400 and never trigger DB lookup."""
        self._submit_garbage_report(self.client_a, reporter="Secret Citizen", location="Secret Garbage Spot")
        self._submit_drainage_report(self.client_a, reporter="Secret Drainage", location="Secret Drain Spot")

        self.query_one_calls.clear()
        for numeric_id in ("1", "2", "101", "2026"):
            res_track = self.client_b.get(f"/track?code={numeric_id}")
            self.assertEqual(res_track.status_code, 400)
            html_t = res_track.data.decode("utf-8")
            self.assertIn("Numeric complaint IDs are not permitted", html_t)
            self.assertNotIn("Secret Citizen", html_t)
            self.assertNotIn("Secret Garbage Spot", html_t)

            res_drn = self.client_b.get(f"/drainage?track={numeric_id}")
            self.assertEqual(res_drn.status_code, 400)
            html_d = res_drn.data.decode("utf-8")
            self.assertNotIn('id="trackedResultSection"', html_d)
            self.assertIn("Numeric complaint IDs are not permitted", html_d)

            res_drn_trk = self.client_b.get(f"/drainage/track?code={numeric_id}", follow_redirects=False)
            self.assertEqual(res_drn_trk.status_code, 400)

        self.assertEqual(self.query_one_calls, [], "Numeric tracking IDs must be rejected before any query_one() DB lookup.")

    # --------------------------------------------------------------------------
    # 4. Malformed & Unsupported Prefixes Rejected Before DB Lookup
    # --------------------------------------------------------------------------
    def test_04_malformed_and_unsupported_prefixes_rejected(self) -> None:
        """Malformed strings, short IDs, SQLi payloads, and unsupported prefixes fail validation with 400."""
        bad_inputs = (
            "HBL-1",
            "HBL-2026",
            "HBL-2026-A",
            "HBL-2026-A1!",
            "DRN-1",
            "DRN-2026-XY",
            "RPT-2026-ABCDEF",
            "ADM-2026-123456",
            "1 OR 1=1",
            "../etc/passwd",
        )
        self.query_one_calls.clear()
        for bad in bad_inputs:
            r1 = self.client_b.get("/track", query_string={"code": bad})
            self.assertEqual(r1.status_code, 400, f"Expected 400 on /track for {bad!r}")
            self.assertIn("Invalid tracking ID format", r1.data.decode("utf-8"))

            r2 = self.client_b.get("/drainage/track", query_string={"code": bad}, follow_redirects=False)
            self.assertEqual(r2.status_code, 400, f"Expected 400 on /drainage/track for {bad!r}")

        # Wrong prefix submitted directly to /drainage?track=HBL-... must also reject cleanly with 400
        r_wrong_prefix = self.client_b.get("/drainage?track=HBL-2026-AAAAAA")
        self.assertEqual(r_wrong_prefix.status_code, 400)
        self.assertIn("Invalid tracking ID prefix", r_wrong_prefix.data.decode("utf-8"))

        self.assertEqual(self.query_one_calls, [])

    # --------------------------------------------------------------------------
    # 5. Attempts to Access Another Report Using Guessed Valid-Format ID
    # --------------------------------------------------------------------------
    def test_05_guessed_other_user_tracking_id_blocked_with_anti_oracle_response(self) -> None:
        """Another citizen or anonymous session guessing a valid HBL/DRN ID cannot discover or view the report."""
        victim_hbl = self._submit_garbage_report(
            self.client_a,
            reporter="Private Citizen Vikram",
            location="Confidential Alley 7",
        )
        victim_drn = self._submit_drainage_report(
            self.client_a,
            reporter="Private Citizen Meera",
            location="Confidential Culvert 8",
        )

        # Client B is a separate citizen session (does NOT own victim_hbl / victim_drn)
        self._set_user_session(self.client_b, role="citizen")
        self.query_one_calls.clear()

        # Guess existing HBL code vs non-existent HBL code -> identical 404 anti-oracle behavior
        res_guess_existing = self.client_b.get(f"/track?code={victim_hbl}")
        res_guess_nonexistent = self.client_b.get("/track?code=HBL-2026-FFFFFF")

        self.assertEqual(res_guess_existing.status_code, 404)
        self.assertEqual(res_guess_nonexistent.status_code, 404)
        self.assertEqual(self.query_one_calls, [], "Unauthorized HBL guess must not query garbage_reports.")

        body_existing = res_guess_existing.data.decode("utf-8")
        body_nonexistent = res_guess_nonexistent.data.decode("utf-8")
        self.assertIn("No accessible complaint found matching this tracking reference.", body_existing)
        self.assertIn("No accessible complaint found matching this tracking reference.", body_nonexistent)
        self.assertNotIn("Private Citizen Vikram", body_existing)
        self.assertNotIn("Confidential Alley 7", body_existing)

        # Guess existing DRN code vs non-existent DRN code on /drainage?track=
        drn_existing = self.client_b.get(f"/drainage?track={victim_drn}")
        drn_nonexistent = self.client_b.get("/drainage?track=DRN-2026-FFFFFF")
        self.assertEqual(drn_existing.status_code, 404)
        self.assertEqual(drn_nonexistent.status_code, 404)
        self.assertNotIn('id="trackedResultSection"', drn_existing.data.decode("utf-8"))
        self.assertNotIn('id="trackedResultSection"', drn_nonexistent.data.decode("utf-8"))
        self.assertIn("No accessible complaint found matching this tracking reference.", drn_existing.data.decode("utf-8"))

        # Expired staff session is cleared by session timeout security check (302 to login) and exposes nothing
        self._set_user_session(self.client_b, role="staff", expired=True)
        res_expired_staff = self.client_b.get(f"/track?code={victim_hbl}", follow_redirects=False)
        self.assertEqual(res_expired_staff.status_code, 302)
        self.assertIn("/login", res_expired_staff.headers.get("Location", ""))
        self.assertNotIn("Private Citizen Vikram", res_expired_staff.data.decode("utf-8"))

        # Subsequent request in cleared session behaves identically to unauthenticated 404 anti-oracle response
        res_after_clear = self.client_b.get(f"/track?code={victim_hbl}", follow_redirects=False)
        self.assertEqual(res_after_clear.status_code, 404)
        self.assertNotIn("Private Citizen Vikram", res_after_clear.data.decode("utf-8"))

    # --------------------------------------------------------------------------
    # 6. Safe Handling of Internal Database Errors (No Leakage) & Feedback Redirect
    # --------------------------------------------------------------------------
    def test_06_db_failure_does_not_leak_internal_details_and_feedback_avoids_numeric_redirect(self) -> None:
        """Database exceptions during authorized lookup return generic 503 without internal error strings."""
        hbl_code = self._submit_garbage_report(self.client_a)
        self.raise_on_garbage_lookup = True
        res = self.client_a.get(f"/track?code={hbl_code}")
        self.assertEqual(res.status_code, 503)
        html = res.data.decode("utf-8")
        self.assertIn("Complaint tracking service is temporarily unavailable.", html)
        self.assertNotIn("secret_table", html)
        self.assertNotIn("MySQL", html)
        self.assertNotIn("1146", html)

        # Feedback redirect resolves tracking_code safely instead of numeric ?code=<report_id>
        self.raise_on_garbage_lookup = False
        self.garbage_reports[0]["status"] = "Resolved"
        csrf = self._get_csrf(self.client_a, "/track")
        fb_res = self.client_a.post(
            "/feedback/1",
            data={"csrf_token": csrf, "rating": "5", "comments": "Prompt clearance"},
            follow_redirects=False,
        )
        self.assertEqual(fb_res.status_code, 302)
        self.assertIn(f"code={hbl_code}", fb_res.headers.get("Location", ""))
        self.assertNotIn("code=1", fb_res.headers.get("Location", ""))


if __name__ == "__main__":
    unittest.main()
