"""
Isolated Module 2 Security & Validation Tests — Complaint Feedback (/feedback/<id>):
Covers all six feedback defects:
1. Non-numeric ratings rejected safely (HTTP 400, never 500)
2. Empty / missing / whitespace ratings rejected safely (HTTP 400, never 500)
3. Out-of-range ratings (0, -1, 6, 99) rejected (HTTP 400)
4. Nonexistent report IDs rejected (HTTP 404)
5. Ownership & unauthorized access checks (HTTP 403 for non-owners/unauth/staff/admin)
6. Unresolved report status checks (HTTP 400 for Reported/Under Review/Cleaning Assigned)
plus CSRF enforcement, UI form visibility gating, DB outage resilience, and zero-DB isolation.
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


class TestFeedbackValidationAndAuthIsolated(unittest.TestCase):
    """Focused isolated tests for Module 2 feedback validation and authorization."""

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
        self.feedback_rows = []
        self.audit_logs = []
        self.raise_on_lookup = False
        self.raise_on_insert = False
        self._next_report_id = 1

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
            return []

        def _mock_query_one(sql, params=()):
            sql_l = sql.lower()
            if "from garbage_reports" in sql_l:
                if self.raise_on_lookup:
                    raise RuntimeError("Simulated MySQL outage secret-host-10.0.0.5")
                if "where tracking_code = %s" in sql_l and params:
                    code = str(params[0]).upper()
                    for r in self.garbage_reports:
                        if (r.get("tracking_code") or "").upper() == code:
                            return dict(r)
                if "where report_id = %s" in sql_l and params:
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
                    "created_at": "2026-12-13 20:00:00",
                })
                return rid
            if "insert into complaint_feedback" in sql_l:
                if self.raise_on_insert:
                    raise RuntimeError("Simulated MySQL insert failure")
                fid = len(self.feedback_rows) + 1
                self.feedback_rows.append({
                    "feedback_id": fid,
                    "report_id": params[0],
                    "citizen_name": params[1],
                    "rating": params[2],
                    "comments": params[3],
                })
                return fid
            if "insert into audit_logs" in sql_l:
                self.audit_logs.append(params)
                return len(self.audit_logs)
            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute

        self.client_owner = self.app.test_client()
        self.client_other = self.app.test_client()
        self.client_staff = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute

    def _get_csrf(self, client, path: str = "/track") -> str:
        res = client.get(path)
        self.assertEqual(res.status_code, 200)
        html = res.data.decode("utf-8")
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html) or re.search(
            r'name="csrf-token"\s+content="([^"]+)"', html
        )
        self.assertIsNotNone(m, f"Missing CSRF token on {path}")
        return m.group(1)

    def _set_user_session(self, client, role: str, user_id: int, full_name: str) -> None:
        now_ts = time.time()
        with client.session_transaction() as sess:
            sess["user"] = {
                "user_id": user_id,
                "username": f"{role}_{user_id}",
                "full_name": full_name,
                "role": role,
                "locality": "Vidyanagar",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

    def _submit_garbage_report(self, client, status: str = "Reported") -> tuple[int, str]:
        csrf = self._get_csrf(client, "/report")
        res = client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "reporter_name": "Meera Kulkarni",
                "area": "Vidya Nagar",
                "location": "Vidyanagar Bus Stand",
                "description": "Overflowing community waste container near bus stand.",
                "waste_category": "Wet",
                "priority": "High",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        m = re.search(r"code=(HBL-2026-[A-F0-9]{6})", res.headers["Location"])
        self.assertIsNotNone(m)
        code = m.group(1)
        report = self.garbage_reports[-1]
        report["status"] = status
        return report["report_id"], code

    def test_01_valid_ratings_1_through_5_accepted_for_owned_resolved_report(self) -> None:
        self._set_user_session(self.client_owner, "citizen", 101, "Meera Kulkarni")
        report_id, code = self._submit_garbage_report(self.client_owner, status="Resolved")

        for rating_val in ("1", "2", "3", "4", " 5 "):
            with self.subTest(rating=rating_val):
                csrf = self._get_csrf(self.client_owner, "/track")
                res = self.client_owner.post(
                    f"/feedback/{report_id}",
                    data={
                        "csrf_token": csrf,
                        "rating": rating_val,
                        "comments": f"Checked score {rating_val.strip()}",
                    },
                    follow_redirects=False,
                )
                self.assertEqual(res.status_code, 302)
                self.assertIn(f"code={code}", res.headers.get("Location", ""))

        self.assertEqual(len(self.feedback_rows), 5)
        self.assertEqual([row["rating"] for row in self.feedback_rows], [1, 2, 3, 4, 5])

    def test_02_non_numeric_and_empty_ratings_return_400_never_500(self) -> None:
        self._set_user_session(self.client_owner, "citizen", 101, "Meera Kulkarni")
        report_id, _ = self._submit_garbage_report(self.client_owner, status="Resolved")

        for bad_payload_name, bad_rating in (
            ("non_numeric_alpha", "abc"),
            ("non_numeric_word", "five"),
            ("decimal_float", "4.5"),
            ("empty_string", ""),
            ("whitespace_only", "   "),
            ("missing_key", None),
        ):
            with self.subTest(case=bad_payload_name):
                csrf = self._get_csrf(self.client_owner, "/track")
                data = {"csrf_token": csrf, "comments": "Test input"}
                if bad_rating is not None:
                    data["rating"] = bad_rating
                res = self.client_owner.post(
                    f"/feedback/{report_id}",
                    data=data,
                    follow_redirects=False,
                )
                self.assertEqual(res.status_code, 400)
                self.assertEqual(len(self.feedback_rows), 0)

    def test_03_out_of_range_ratings_rejected_with_400(self) -> None:
        self._set_user_session(self.client_owner, "citizen", 101, "Meera Kulkarni")
        report_id, _ = self._submit_garbage_report(self.client_owner, status="Resolved")

        for bad_rating in ("0", "-1", "-99", "6", "99", "1000"):
            with self.subTest(rating=bad_rating):
                csrf = self._get_csrf(self.client_owner, "/track")
                res = self.client_owner.post(
                    f"/feedback/{report_id}",
                    data={"csrf_token": csrf, "rating": bad_rating, "comments": "Out of range"},
                    follow_redirects=False,
                )
                self.assertEqual(res.status_code, 400)
                self.assertEqual(len(self.feedback_rows), 0)

    def test_04_nonexistent_and_zero_report_ids_rejected_with_404(self) -> None:
        self._set_user_session(self.client_owner, "citizen", 101, "Meera Kulkarni")
        self._submit_garbage_report(self.client_owner, status="Resolved")

        for target_id in (99999, 0):
            with self.subTest(report_id=target_id):
                csrf = self._get_csrf(self.client_owner, "/track")
                res = self.client_owner.post(
                    f"/feedback/{target_id}",
                    data={"csrf_token": csrf, "rating": "5", "comments": "Missing report"},
                    follow_redirects=False,
                )
                self.assertEqual(res.status_code, 404)
                self.assertEqual(len(self.feedback_rows), 0)

    def test_05_ownership_enforced_against_unauth_other_citizens_and_staff(self) -> None:
        self._set_user_session(self.client_owner, "citizen", 101, "Meera Kulkarni")
        report_id, code = self._submit_garbage_report(self.client_owner, status="Resolved")

        # Other citizen cannot submit feedback on report they do not own
        self._set_user_session(self.client_other, "citizen", 102, "Other Citizen")
        csrf_other = self._get_csrf(self.client_other, "/track")
        res_other = self.client_other.post(
            f"/feedback/{report_id}",
            data={"csrf_token": csrf_other, "rating": "1", "comments": "Cross-user abuse"},
            follow_redirects=False,
        )
        self.assertEqual(res_other.status_code, 403)
        self.assertEqual(len(self.feedback_rows), 0)

        # Unauthenticated stranger cannot submit feedback without ownership
        client_anon = self.app.test_client()
        csrf_anon = self._get_csrf(client_anon, "/track")
        res_anon = client_anon.post(
            f"/feedback/{report_id}",
            data={"csrf_token": csrf_anon, "rating": "2", "comments": "Anon abuse"},
            follow_redirects=False,
        )
        self.assertEqual(res_anon.status_code, 403)
        self.assertEqual(len(self.feedback_rows), 0)

        # Staff can view tracking details operationally but cannot forge citizen feedback or see form
        self._set_user_session(self.client_staff, "staff", 201, "Staff Ramesh")
        track_staff = self.client_staff.get(f"/track?code={code}")
        self.assertEqual(track_staff.status_code, 200)
        self.assertNotIn(f'action="/feedback/{report_id}"', track_staff.data.decode("utf-8"))

        csrf_staff = self._get_csrf(self.client_staff, "/track")
        res_staff = self.client_staff.post(
            f"/feedback/{report_id}",
            data={"csrf_token": csrf_staff, "rating": "5", "comments": "Staff self-rating"},
            follow_redirects=False,
        )
        self.assertEqual(res_staff.status_code, 403)
        self.assertEqual(len(self.feedback_rows), 0)

        # Owner DOES see the feedback form on resolved tracking view
        track_owner = self.client_owner.get(f"/track?code={code}")
        self.assertEqual(track_owner.status_code, 200)
        self.assertIn(f'action="/feedback/{report_id}"', track_owner.data.decode("utf-8"))

    def test_06_unresolved_reports_cannot_receive_feedback(self) -> None:
        self._set_user_session(self.client_owner, "citizen", 101, "Meera Kulkarni")
        for unresolved_status in ("Reported", "Under Review", "Cleaning Assigned"):
            with self.subTest(status=unresolved_status):
                report_id, _ = self._submit_garbage_report(self.client_owner, status=unresolved_status)
                csrf = self._get_csrf(self.client_owner, "/track")
                res = self.client_owner.post(
                    f"/feedback/{report_id}",
                    data={"csrf_token": csrf, "rating": "4", "comments": "Too early"},
                    follow_redirects=False,
                )
                self.assertEqual(res.status_code, 400)
                self.assertEqual(len(self.feedback_rows), 0)

    def test_07_csrf_and_database_outage_resilience(self) -> None:
        self._set_user_session(self.client_owner, "citizen", 101, "Meera Kulkarni")
        report_id, _ = self._submit_garbage_report(self.client_owner, status="Resolved")

        # Missing CSRF token rejected
        res_no_csrf = self.client_owner.post(
            f"/feedback/{report_id}",
            data={"rating": "5", "comments": "No CSRF"},
            follow_redirects=False,
        )
        self.assertEqual(res_no_csrf.status_code, 403)
        self.assertEqual(len(self.feedback_rows), 0)

        # Lookup DB outage returns sanitized 503 without internal host leak
        csrf = self._get_csrf(self.client_owner, "/track")
        self.raise_on_lookup = True
        res_err = self.client_owner.post(
            f"/feedback/{report_id}",
            data={"csrf_token": csrf, "rating": "5", "comments": "DB down"},
            follow_redirects=False,
        )
        self.assertEqual(res_err.status_code, 503)
        self.assertNotIn("secret-host-10.0.0.5", res_err.data.decode("utf-8"))

        # Insert DB outage returns sanitized 503
        self.raise_on_lookup = False
        self.raise_on_insert = True
        csrf2 = self._get_csrf(self.client_owner, "/track")
        res_ins_err = self.client_owner.post(
            f"/feedback/{report_id}",
            data={"csrf_token": csrf2, "rating": "5", "comments": "Insert fail"},
            follow_redirects=False,
        )
        self.assertEqual(res_ins_err.status_code, 503)
        self.assertEqual(len(self.feedback_rows), 0)


if __name__ == "__main__":
    unittest.main()
