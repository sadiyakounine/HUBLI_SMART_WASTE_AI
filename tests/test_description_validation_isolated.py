"""
Isolated Phase 1 Input Validation Tests — Issue 5:
Description Input Validation (Garbage & Drainage Complaint Submissions + Frontend Consistency).

STRICT RESTRICTIONS ENFORCED:
- Zero real database connections, zero SQL execution, zero practice_db access, zero Redis calls.
- `flask_module.get_db` is patched to raise AssertionError if called.
"""

from __future__ import annotations

import os
import re
import sys
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402


class IsolatedDescriptionValidationTests(unittest.TestCase):
    """Isolated verification suite for Issue 5: Description Input Validation."""

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute

        self._next_report_id = 1
        self._next_drainage_id = 1
        self.garbage_reports = []
        self.drainage_reports = []
        self.execute_calls = []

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
            sql_l = sql.lower()
            if "from garbage_reports" in sql_l and "where tracking_code = %s" in sql_l:
                code = str(params[0]).upper()
                for r in self.garbage_reports:
                    if (r.get("tracking_code") or "").upper() == code:
                        return dict(r)
            return None

        def _mock_execute(sql, params=()):
            self.execute_calls.append((sql, params))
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
                    "duplicate_of_report_id": params[12],
                    "created_at": "2026-12-05 22:15:00",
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
                    "created_at": "2026-12-05 22:15:00",
                })
                return did
            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute

        self.client = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute

    def _get_csrf(self, path: str) -> str:
        res = self.client.get(path)
        self.assertEqual(res.status_code, 200)
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', res.data.decode("utf-8"))
        self.assertIsNotNone(m, f"CSRF token missing on {path}")
        return m.group(1)

    def _post_garbage(self, description_val: str | None, path: str = "/report"):
        csrf = self._get_csrf(path)
        payload = {
            "csrf_token": csrf,
            "reporter_name": "Hubballi Resident",
            "area": "Vidya Nagar",
            "location": "Near KLE Gate",
            "waste_category": "Wet",
            "priority": "High",
        }
        if description_val is not None:
            payload["description"] = description_val
        return self.client.post(path, data=payload, follow_redirects=False)

    def _post_drainage(self, description_val: str | None):
        csrf = self._get_csrf("/drainage")
        payload = {
            "csrf_token": csrf,
            "form_action": "submit_complaint",
            "reporter_name": "Hubballi Resident",
            "area": "Court Circle",
            "location": "Court Circle Underpass",
            "pin_code": "580020",
            "issue_type": "Drainage blockage",
            "severity": "High",
        }
        if description_val is not None:
            payload["description"] = description_val
        return self.client.post("/drainage", data=payload, follow_redirects=False)

    # --------------------------------------------------------------------------
    # 1. Valid Descriptions (5+ Meaningful Characters Preserved)
    # --------------------------------------------------------------------------
    def test_01_valid_descriptions_of_5_or_more_chars_accepted_and_preserved(self) -> None:
        """Descriptions with >= 5 meaningful characters succeed and preserve legitimate internal formatting."""
        valid_cases = [
            ("Waste", "Waste"),
            ("  Trash  ", "Trash"),
            ("\tDrain\t", "Drain"),
            ("Rotting vegetables & plastic\n   outside Ward 12 bin", "Rotting vegetables & plastic\n   outside Ward 12 bin"),
        ]
        for raw, expected_stored in valid_cases:
            ok, err, cleaned = flask_module.validate_complaint_description(raw)
            self.assertTrue(ok, msg=f"Expected valid for {raw!r}, got err={err}")
            self.assertIsNone(err)
            self.assertEqual(cleaned, expected_stored)

    # --------------------------------------------------------------------------
    # 2. Short Descriptions (< 5 Characters) Rejected
    # --------------------------------------------------------------------------
    def test_02_short_descriptions_under_5_chars_rejected_on_garbage_and_drainage(self) -> None:
        """Descriptions shorter than 5 meaningful characters return HTTP 400 and never insert."""
        for short_text in ("a", "ab", "abc", "abcd", "1234", "  bin "):
            res_g = self._post_garbage(short_text, "/report")
            self.assertEqual(res_g.status_code, 400, msg=f"/report did not return 400 for {short_text!r}")
            self.assertIn("at least 5 meaningful characters", res_g.data.decode("utf-8"))

            res_d = self._post_drainage(short_text)
            self.assertEqual(res_d.status_code, 400, msg=f"/drainage did not return 400 for {short_text!r}")
            self.assertIn("at least 5 meaningful characters", res_d.data.decode("utf-8"))

        self.assertEqual(len(self.garbage_reports), 0)
        self.assertEqual(len(self.drainage_reports), 0)
        self.assertEqual(len(self.execute_calls), 0)

    # --------------------------------------------------------------------------
    # 3. Empty Descriptions Rejected
    # --------------------------------------------------------------------------
    def test_03_empty_and_missing_descriptions_rejected_on_garbage_and_drainage(self) -> None:
        """Empty or omitted description fields return HTTP 400 without inserting records."""
        for empty_val in ("", None):
            res_g = self._post_garbage(empty_val, "/report")
            self.assertEqual(res_g.status_code, 400, msg=f"/report allowed empty {empty_val!r}")
            self.assertIn("Description is required", res_g.data.decode("utf-8"))

            res_d = self._post_drainage(empty_val)
            self.assertEqual(res_d.status_code, 400, msg=f"/drainage allowed empty {empty_val!r}")
            self.assertIn("Description is required", res_d.data.decode("utf-8"))

        self.assertEqual(len(self.garbage_reports), 0)
        self.assertEqual(len(self.drainage_reports), 0)

    # --------------------------------------------------------------------------
    # 4. Whitespace-Only Descriptions Rejected
    # --------------------------------------------------------------------------
    def test_04_whitespace_only_descriptions_rejected(self) -> None:
        """Space-only and newline-only descriptions fail validation with HTTP 400."""
        for ws in (" ", "     ", "          ", "\n\n", "\r\n   \r\n"):
            res_g = self._post_garbage(ws, "/report")
            self.assertEqual(res_g.status_code, 400, msg=f"/report failed to reject {ws!r}")
            self.assertIn("cannot be empty or whitespace-only", res_g.data.decode("utf-8"))

            res_d = self._post_drainage(ws)
            self.assertEqual(res_d.status_code, 400, msg=f"/drainage failed to reject {ws!r}")
            self.assertIn("cannot be empty or whitespace-only", res_d.data.decode("utf-8"))

        self.assertEqual(len(self.garbage_reports), 0)
        self.assertEqual(len(self.drainage_reports), 0)

    # --------------------------------------------------------------------------
    # 5. Tabs and Mixed Whitespace Bypass Attempts Rejected
    # --------------------------------------------------------------------------
    def test_05_tabs_and_mixed_whitespace_padding_cannot_bypass_min_length(self) -> None:
        """Tabs and internal whitespace padding (< 5 meaningful chars) cannot bypass length check."""
        bypass_attempts = (
            "\t",
            "\t\t\t\t\t\t",
            " \t \n \r ",
            "\tabc\t",
            "ab\tcd",
            "a\tb\tc",
            "a   b   c   d",
            "  x \t y \n z  ",
        )
        for attempt in bypass_attempts:
            res_g = self._post_garbage(attempt, "/report")
            self.assertEqual(res_g.status_code, 400, msg=f"/report bypassed with {attempt!r}")

            res_d = self._post_drainage(attempt)
            self.assertEqual(res_d.status_code, 400, msg=f"/drainage bypassed with {attempt!r}")

        self.assertEqual(len(self.garbage_reports), 0)
        self.assertEqual(len(self.drainage_reports), 0)

        # Whereas tabs/whitespace framing >= 5 meaningful characters is accepted cleanly
        res_ok_g = self._post_garbage("\tTrash\tpile\n", "/report")
        self.assertEqual(res_ok_g.status_code, 302)
        self.assertEqual(self.garbage_reports[-1]["description"], "Trash\tpile")

    # --------------------------------------------------------------------------
    # 6. Garbage Form (/report & /reports) Validation & Frontend Alignment
    # --------------------------------------------------------------------------
    def test_06_garbage_report_form_html_js_and_route_alias_consistent(self) -> None:
        """
        Garbage form HTML/JS includes matching min-length rules and /reports alias
        enforces the exact same server-side validation.
        """
        res_form = self.client.get("/report")
        self.assertEqual(res_form.status_code, 200)
        html = res_form.data.decode("utf-8")
        self.assertIn('minlength="5"', html)
        self.assertIn('data-min-meaningful-chars="5"', html)

        js_path = os.path.join(PROJECT_ROOT, "static", "app.js")
        with open(js_path, "r", encoding="utf-8") as fh:
            js_src = fh.read()
        self.assertIn("setupDescriptionValidation", js_src)
        self.assertIn('trimmed.replace(/\\s+/g, "")', js_src)

        # Legacy /reports alias rejects short input with 400
        res_alias_bad = self._post_garbage("tiny", "/reports")
        self.assertEqual(res_alias_bad.status_code, 400)
        self.assertEqual(len(self.garbage_reports), 0)

        # Valid 5-char description succeeds on /reports alias and preserves submitted text
        res_alias_ok = self._post_garbage("  Smell  ", "/reports")
        self.assertEqual(res_alias_ok.status_code, 302)
        self.assertEqual(len(self.garbage_reports), 1)
        self.assertEqual(self.garbage_reports[0]["description"], "Smell")

    # --------------------------------------------------------------------------
    # 7. Drainage Form Validation & Frontend Alignment
    # --------------------------------------------------------------------------
    def test_07_drainage_form_html_and_submission_validation_consistent(self) -> None:
        """
        Drainage HTML form enforces minlength=5 & data-min-meaningful-chars=5
        and preserves legitimate formatted complaint descriptions.
        """
        res_form = self.client.get("/drainage")
        self.assertEqual(res_form.status_code, 200)
        html = res_form.data.decode("utf-8")
        self.assertIn('id="drainageDescription"', html)
        self.assertIn('minlength="5"', html)
        self.assertIn('data-min-meaningful-chars="5"', html)

        # Valid 5-character drainage description succeeds
        res_ok = self._post_drainage("  Flood  ")
        self.assertEqual(res_ok.status_code, 302)
        loc = res_ok.headers.get("Location", "")
        m = re.search(r"track=(DRN-2026-[A-F0-9]{6})", loc)
        self.assertIsNotNone(m, f"Expected DRN code in redirect '{loc}'")
        self.assertEqual(self.drainage_reports[0]["description"], "[Drainage blockage] Flood")

    # --------------------------------------------------------------------------
    # 8. Valid Report Submission, Tracking & Dharwad Exclusion Regressions
    # --------------------------------------------------------------------------
    def test_08_valid_submission_tracking_and_dharwad_exclusion_preserved(self) -> None:
        """End-to-end valid submission, tracking lookup, and Dharwad rejection remain intact."""
        res_g = self._post_garbage("Rotten food waste overflowing near bus shelter")
        self.assertEqual(res_g.status_code, 302)
        hbl_code = re.search(r"code=(HBL-2026-[A-F0-9]{6})", res_g.headers["Location"]).group(1)

        res_track = self.client.get(f"/track?code={hbl_code}")
        self.assertEqual(res_track.status_code, 200)
        html_track = res_track.data.decode("utf-8")
        self.assertIn(hbl_code, html_track)
        self.assertIn("Rotten food waste overflowing near bus shelter", html_track)
        self.assertIn("H******* R*******", html_track)
        self.assertNotIn("Hubballi Resident", html_track)

        # Dharwad locality still rejected on /report even with valid description
        csrf = self._get_csrf("/report")
        res_dhw = self.client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "reporter_name": "Test User",
                "area": "Saptapur",
                "location": "Saptapur Cross",
                "description": "Overflowing waste bin near Saptapur circle",
            },
        )
        self.assertEqual(res_dhw.status_code, 400)
        self.assertEqual(len(self.garbage_reports), 1)


if __name__ == "__main__":
    unittest.main()
