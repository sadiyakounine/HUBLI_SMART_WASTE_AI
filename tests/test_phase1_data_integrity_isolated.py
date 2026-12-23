"""
Isolated Phase 1 Data Integrity Tests — Issue 1:
Drainage Validation, Mandatory Hubballi PIN Verification & Proper HTTP 400 Responses.

STRICT RESTRICTIONS ENFORCED:
- Zero database connections, zero SQL execution, zero practice_db access, zero Redis calls.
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
from services.hubballi_localities import (  # noqa: E402
    EVIDENCE_CLASSIFICATIONS,
    HUBBALLI_LOCALITIES,
    get_hubballi_locality,
    get_locality_verification_register,
    get_rural_postal_branch_office,
)


class IsolatedPhase1DrainageIntegrityTests(unittest.TestCase):
    """Isolated unit tests for Issue 1 drainage validation, PIN allowlist, and Hubballi-only enforcement."""

    APPROVED_HUBBALLI_PINS = (
        "580020",
        "580021",
        "580023",
        "580024",
        "580025",
        "580026",
        "580027",
        "580028",
        "580029",
        "580030",
        "580031",
        "580032",
    )

    DHARWAD_PINS = (
        "580001",
        "580002",
        "580003",
        "580004",
        "580005",
        "580006",
        "580007",
        "580008",
        "580009",
        "580010",
        "580011",
    )

    UNSUPPORTED_PINS = (
        "580022",
        "580033",
        "580034",
        "580012",
        "580112",
        "580099",
        "560001",
        "ABC123",
        "5800",
    )

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute

        self.drainage_records = []
        self.audit_events = []
        self._next_id = 1

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        def _mock_query_all(sql, params=()):
            if "FROM drainage_reports" in sql:
                return [dict(r) for r in reversed(self.drainage_records)]
            return []

        def _mock_query_one(sql, params=()):
            return None

        def _mock_execute(sql, params=()):
            if "INSERT INTO audit_logs" in sql:
                self.audit_events.append((sql, params))
                return len(self.audit_events)
            if "INSERT INTO drainage_reports" in sql:
                rec = {
                    "drainage_id": self._next_id,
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
                    "created_at": "2026-12-01 23:40:00",
                }
                self.drainage_records.append(rec)
                current_id = self._next_id
                self._next_id += 1
                return current_id
            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_all = _mock_query_all
        flask_module.query_one = _mock_query_one
        flask_module.execute = _mock_execute

        self.client = self.app.test_client()
        self._initial_locality_names = [loc["name"] for loc in HUBBALLI_LOCALITIES]

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_all = self._orig_query_all
        flask_module.query_one = self._orig_query_one
        flask_module.execute = self._orig_execute

    def _get_csrf_token(self) -> str:
        self.client.get("/drainage")
        with self.client.session_transaction() as sess:
            return sess.get("_csrf_token", "")

    def _assert_html_400_no_redirect(self, response, expected_text: str | None = None) -> None:
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(
            response.headers.get("Location"),
            "Validation error must return direct HTML 400, not a redirect.",
        )
        html = response.data.decode("utf-8")
        self.assertIn("Hubballi Stormwater Drain", html)
        if expected_text:
            self.assertIn(expected_text, html)

    # --------------------------------------------------------------------------
    # 1. HTML Form & Mandatory Complaint PIN Verification
    # --------------------------------------------------------------------------
    def test_01_complaint_form_contains_mandatory_pin_code_input(self) -> None:
        """The rendered #drainageComplaintForm HTML includes a required 6-digit pin_code input."""
        res = self.client.get("/drainage")
        self.assertEqual(res.status_code, 200)
        html = res.data.decode("utf-8")
        form_match = re.search(
            r'<form[^>]*id="drainageComplaintForm".*?</form>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(form_match, "drainageComplaintForm must exist in rendered HTML")
        form_html = form_match.group(0)
        self.assertRegex(
            form_html,
            r'<input[^>]*name="pin_code"[^>]*required',
            "Complaint HTML form must have a mandatory pin_code input field.",
        )

    def test_02_complaint_without_or_blank_pin_rejected_before_insert(self) -> None:
        """Submitting a complaint with omitted or blank PIN code returns HTML 400 and inserts nothing."""
        csrf = self._get_csrf_token()
        for payload_override in ({}, {"pin_code": ""}, {"pin_code": "   "}):
            data = {
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Anand Angadi",
                "area": "Keshwapur",
                "location": "Near Kusugal Road",
                "description": "Drain blocked near bridge.",
                **payload_override,
            }
            res = self.client.post("/drainage", data=data, follow_redirects=False)
            self._assert_html_400_no_redirect(res, "This service accepts complaints only from Hubballi.")
        self.assertEqual(len(self.drainage_records), 0)

    # --------------------------------------------------------------------------
    # 2. All Accepted Hubballi PINs, Dharwad PIN Exclusion, & Unsupported PINs
    # --------------------------------------------------------------------------
    def test_03_all_12_approved_hubballi_pins_accepted(self) -> None:
        """Every verified Hubballi Urban Area PIN (including 580027 Gokul S.O.) succeeds."""
        csrf = self._get_csrf_token()
        for idx, pin in enumerate(self.APPROVED_HUBBALLI_PINS, start=1):
            area_label = f"Hubballi Extension Test {idx}"
            res = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "register_area",
                    "area_name": area_label,
                    "street_landmark": "",
                    "pin_code": pin,
                    "additional_details": "",
                },
                follow_redirects=False,
            )
            self.assertEqual(res.status_code, 302, f"Expected register_area with PIN '{pin}' to succeed")

            comp_res = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "submit_complaint",
                    "reporter_name": "Anand Angadi",
                    "area": "Gokul Road" if pin == "580027" else "Keshwapur",
                    "location": "Main Cross",
                    "pin_code": pin,
                    "description": "Blocked stormwater culvert near road corner.",
                },
                follow_redirects=False,
            )
            self.assertEqual(comp_res.status_code, 302, f"Expected complaint with PIN '{pin}' to succeed")

        self.assertEqual(len(self.drainage_records), len(self.APPROVED_HUBBALLI_PINS))

    def test_04_all_dharwad_pins_rejected_in_register_and_complaint(self) -> None:
        """All Dharwad PIN codes (580001-580011) are rejected with clear Hubballi-only message."""
        csrf = self._get_csrf_token()
        for pin in self.DHARWAD_PINS:
            res_reg = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "register_area",
                    "area_name": "Koppikar Cross Extension",
                    "street_landmark": "Near Clock Tower",
                    "pin_code": pin,
                },
                follow_redirects=False,
            )
            self._assert_html_400_no_redirect(res_reg, "This service accepts complaints only from Hubballi.")

            res_comp = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "submit_complaint",
                    "reporter_name": "Citizen",
                    "area": "Court Circle",
                    "location": "Underpass",
                    "pin_code": pin,
                    "description": "Drain overflowing",
                },
                follow_redirects=False,
            )
            self._assert_html_400_no_redirect(res_comp, "This service accepts complaints only from Hubballi.")

        with self.client.session_transaction() as sess:
            self.assertEqual(sess.get("user_registered_drainage_areas", []), [])
        self.assertEqual(len(self.drainage_records), 0)

    def test_05_unsupported_and_malformed_pins_rejected(self) -> None:
        """Unverified/out-of-scope/malformed PINs (including 580022, 580033, 580034, 580012) are rejected."""
        csrf = self._get_csrf_token()
        for bad_pin in self.UNSUPPORTED_PINS:
            res = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "register_area",
                    "area_name": "Koppikar Cross Extension",
                    "pin_code": bad_pin,
                },
                follow_redirects=False,
            )
            self._assert_html_400_no_redirect(res, "This service accepts complaints only from Hubballi.")

            comp_res = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "submit_complaint",
                    "reporter_name": "Citizen",
                    "area": "Court Circle",
                    "location": "Main Cross",
                    "pin_code": bad_pin,
                    "description": "Blocked culvert",
                },
                follow_redirects=False,
            )
            self._assert_html_400_no_redirect(comp_res, "This service accepts complaints only from Hubballi.")

        self.assertEqual(len(self.drainage_records), 0)

    # --------------------------------------------------------------------------
    # 3. Dharwad references rejected across all text fields including description
    # --------------------------------------------------------------------------
    def test_06_register_area_rejects_dharwad_across_all_fields_and_keeps_optional_pin_safe(self) -> None:
        """Dharwad locality names, keywords, and embedded PINs are rejected; empty optional PIN in register_area stays allowed."""
        csrf = self._get_csrf_token()

        # Empty optional PIN in register_area stays allowed
        ok_res = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "register_area",
                "area_name": "Bengeri Layout Phase 2",
                "street_landmark": "",
                "pin_code": "",
                "additional_details": "",
            },
            follow_redirects=False,
        )
        self.assertEqual(ok_res.status_code, 302)

        cases = [
            {"area_name": "Saptapur", "street_landmark": "Main Road", "additional_details": ""},
            {"area_name": "Bengeri New Layout", "street_landmark": "Near Jubilee Circle, Dharwad", "additional_details": ""},
            {"area_name": "Bengeri New Layout", "street_landmark": "2nd Cross", "additional_details": "Overflow heading towards Malmaddi"},
            {"area_name": "Bengeri New Layout", "street_landmark": "2nd Cross 580001", "additional_details": ""},
        ]
        for payload in cases:
            res = self.client.post(
                "/drainage",
                data={"csrf_token": csrf, "form_action": "register_area", **payload},
                follow_redirects=False,
            )
            self._assert_html_400_no_redirect(res, "Dharwad")

    def test_07_submit_complaint_rejects_dharwad_in_location_fields_and_description(self) -> None:
        """Dharwad references in area, custom_area, location, and description return direct HTML 400."""
        csrf = self._get_csrf_token()
        cases = [
            {"area": "Saptapur", "custom_area": "", "location": "Main Cross", "description": "Drain overflow"},
            {"area": "Court Circle", "custom_area": "Kelgeri", "location": "Lake bund", "description": "Blocked nala"},
            {"area": "Court Circle", "custom_area": "", "location": "Near Jubilee Circle", "description": "Blocked nala"},
            {"area": "Court Circle", "custom_area": "", "location": "Main Road", "description": "Stormwater flooding near Dharwad bus stand."},
            {"area": "Court Circle", "custom_area": "", "location": "Main Road", "description": "Drain blocked near Saptapur cross."},
            {"area": "Court Circle", "custom_area": "", "location": "Main Road", "description": "Waterlogging opposite 580009 Sattur junction."},
        ]
        for fields in cases:
            res = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "submit_complaint",
                    "reporter_name": "Ramesh Patil",
                    "pin_code": "580020",
                    **fields,
                },
                follow_redirects=False,
            )
            self._assert_html_400_no_redirect(res, "This service accepts complaints only from Hubballi.")
        self.assertEqual(len(self.drainage_records), 0)

    # --------------------------------------------------------------------------
    # 4. Missing required fields & proper HTML 400 (no redirect)
    # --------------------------------------------------------------------------
    def test_08_missing_required_fields_return_html_400_without_redirect(self) -> None:
        """Missing area_name or complaint required fields return direct HTML 400."""
        csrf = self._get_csrf_token()

        r_area = self.client.post(
            "/drainage",
            data={"csrf_token": csrf, "form_action": "register_area", "area_name": "   "},
            follow_redirects=False,
        )
        self._assert_html_400_no_redirect(r_area, "Area / locality name is required.")

        r_loc = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Citizen",
                "area": "Court Circle",
                "location": "",
                "pin_code": "580020",
                "description": "Culvert blocked",
            },
            follow_redirects=False,
        )
        self._assert_html_400_no_redirect(r_loc, "Exact location landmark is required.")

    # --------------------------------------------------------------------------
    # 5. Uncatalogued Hubballi area pending verification & None, None coordinates
    # --------------------------------------------------------------------------
    def test_09_uncatalogued_hubballi_area_pending_and_none_coordinates(self) -> None:
        """Uncatalogued Hubballi area stays Pending Verification, badge-warning, None coords, canonical unchanged."""
        csrf = self._get_csrf_token()
        res = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Savita H",
                "area": "Court Circle",
                "custom_area": "Unlisted Hubballi Lane 9",
                "location": "Opposite Water Tank 4th Cross",
                "pin_code": "580021",
                "issue_type": "Road waterlogging",
                "severity": "High",
                "description": "Drain overflow along street corner.",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        html = res.data.decode("utf-8")
        self.assertIn("User-Submitted / Pending Verification", html)
        self.assertIn("badge-warning", html)

        self.assertEqual(len(self.drainage_records), 1)
        rec = self.drainage_records[0]
        self.assertEqual(rec["area"], "Unlisted Hubballi Lane 9")
        self.assertIsNone(rec["latitude"])
        self.assertIsNone(rec["longitude"])
        self.assertIn("User-Submitted / Pending Verification", rec["data_label"])

        self.assertEqual(len(HUBBALLI_LOCALITIES), 40)
        self.assertEqual([loc["name"] for loc in HUBBALLI_LOCALITIES], self._initial_locality_names)
        self.assertNotIn("Unlisted Hubballi Lane 9", [loc["name"] for loc in HUBBALLI_LOCALITIES])

    # --------------------------------------------------------------------------
    # 6. Valid catalogue Hubballi drainage submission preserved
    # --------------------------------------------------------------------------
    def test_10_valid_catalogue_drainage_submission_preserved(self) -> None:
        """Valid Hubballi catalogue area submission uses catalogue coords and succeeds."""
        csrf = self._get_csrf_token()
        res = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Anand Angadi",
                "area": "Keshwapur",
                "location": "Near Kusugal Road Railway Underbridge",
                "pin_code": "580023",
                "issue_type": "Drainage blockage",
                "severity": "Medium",
                "description": "Stormwater drain clogged with leaves and plastic.",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(self.drainage_records), 1)
        rec = self.drainage_records[0]
        self.assertEqual(rec["area"], "Keshwapur")
        self.assertAlmostEqual(rec["latitude"], 15.3621, places=4)
        self.assertAlmostEqual(rec["longitude"], 75.1482, places=4)
        self.assertIn("HDMC Catalogue Locality", rec["data_label"])

    # --------------------------------------------------------------------------
    # 7. Geographical Evidence Classifications & Official Gap Integrity
    # --------------------------------------------------------------------------
    def test_11_evidence_classification_register_and_pin_audit(self) -> None:
        """All 23 PINs and 40+11 localities carry VERIFIED/PARTIAL/UNVERIFIED/EXCLUDED classifications without unsupported claims."""
        self.assertEqual(EVIDENCE_CLASSIFICATIONS, ("VERIFIED", "PARTIAL", "UNVERIFIED", "EXCLUDED"))
        self.assertEqual(len(flask_module.APPROVED_HUBBALLI_PIN_CODES), 12)
        self.assertEqual(len(flask_module.DHARWAD_PIN_CODES), 11)
        self.assertEqual(len(flask_module.PIN_CODE_EVIDENCE_REGISTER), 23)

        summary = flask_module.get_geographical_verification_summary()
        self.assertEqual(summary["total_pins"], 23)
        self.assertEqual(summary["pin_counts"]["VERIFIED"], 0)
        self.assertEqual(summary["pin_counts"]["PARTIAL"], 10)
        self.assertEqual(summary["pin_counts"]["UNVERIFIED"], 2)
        self.assertEqual(summary["pin_counts"]["EXCLUDED"], 11)

        self.assertEqual(summary["total_localities"], 51)
        self.assertEqual(summary["locality_counts"]["VERIFIED"], 0)
        self.assertEqual(summary["locality_counts"]["PARTIAL"], 37)
        self.assertEqual(summary["locality_counts"]["UNVERIFIED"], 3)
        self.assertEqual(summary["locality_counts"]["EXCLUDED"], 11)

        # Specific PIN checks requested in Issue 1 audit
        pin_26 = flask_module.get_pin_code_evidence("580026")
        self.assertEqual(pin_26["evidence_classification"], "UNVERIFIED")
        self.assertIn("Hubli Tarihal Indl. Estate S.O.", pin_26["mirror_or_unverified_offices"])

        pin_27 = flask_module.get_pin_code_evidence("580027")
        self.assertEqual(pin_27["evidence_classification"], "UNVERIFIED")
        self.assertIn("Gokul S.O.", pin_27["mirror_or_unverified_offices"])

        pin_30 = flask_module.get_pin_code_evidence("580030")
        self.assertEqual(pin_30["evidence_classification"], "PARTIAL")
        self.assertIn("Hubballi Udyamanagar S.O.", pin_30["confirmed_official_offices"])
        self.assertTrue(any("Gokul B.O." in m for m in pin_30["mirror_or_unverified_offices"]))

        pin_10 = flask_module.get_pin_code_evidence("580010")
        self.assertEqual(pin_10["evidence_classification"], "EXCLUDED")
        self.assertEqual(pin_10["postal_record_status"], "UNVERIFIED")
        self.assertTrue(pin_10.get("no_active_india_post_office"))

    # --------------------------------------------------------------------------
    # 8. Rayapur Boundary Uncertain Safeguards & Drainage Rendering
    # --------------------------------------------------------------------------
    def test_12_rayapur_stays_boundary_uncertain_and_rejects_dharwad_pin(self) -> None:
        """Rayapur retains Boundary Uncertain status across register/drainage and rejects Dharwad PIN 580009."""
        rayapur = get_hubballi_locality("Rayapur")
        self.assertIsNotNone(rayapur)
        self.assertIsNone(rayapur["ward_no"])
        self.assertEqual(rayapur["boundary_verification"], "Boundary uncertain")
        self.assertTrue(rayapur["boundary_warning"])

        reg_entry = next(r for r in get_locality_verification_register() if r["locality_name"] == "Rayapur")
        self.assertEqual(reg_entry["evidence_classification"], "UNVERIFIED")
        self.assertTrue(reg_entry["is_boundary_uncertain"])

        csrf = self._get_csrf_token()
        # Dharwad PIN 580009 (which mirrors list for Rayapur B.O.) must still be rejected
        bad_res = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Citizen",
                "area": "Rayapur",
                "location": "BRTS Corridor Cross",
                "pin_code": "580009",
                "description": "Blocked culvert near highway",
            },
            follow_redirects=False,
        )
        self._assert_html_400_no_redirect(bad_res, "This service accepts complaints only from Hubballi.")
        self.assertEqual(len(self.drainage_records), 0)

        # Valid Hubballi PIN submission for Rayapur succeeds while keeping Boundary Uncertain badge visible
        ok_res = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Citizen",
                "area": "Rayapur",
                "location": "Rayapur Industrial Corridor Gate",
                "pin_code": "580025",
                "description": "Storm drain silted along border road.",
            },
            follow_redirects=True,
        )
        self.assertEqual(ok_res.status_code, 200)
        html = ok_res.data.decode("utf-8")
        self.assertIn("Boundary Uncertain", html)
        self.assertEqual(len(self.drainage_records), 1)
        self.assertIn("Boundary Uncertain", self.drainage_records[0]["data_label"])

    # --------------------------------------------------------------------------
    # 9. Rural Postal Branch Offices vs Approved Hubballi Urban Localities
    # --------------------------------------------------------------------------
    def test_13_rural_postal_branch_offices_never_become_approved_hubballi_urban_localities(self) -> None:
        """Rural B.O. names under shared Hubballi PINs stay Pending Verification (None coords) in /drainage and rejected in /report."""
        rural_cases = (
            ("Byahatti", "580023"),
            ("Kusugal", "580023"),
            ("Mantur", "580023"),
            ("Anchatageri", "580024"),
            ("Adaragunchi", "580028"),
            ("Ingalgi", "580028"),
        )
        csrf = self._get_csrf_token()

        for rural_name, pin in rural_cases:
            self.assertIsNotNone(get_rural_postal_branch_office(rural_name, pin))
            self.assertIsNone(get_hubballi_locality(rural_name))

            # /report intake (catalogue-only municipal reports) rejects rural B.O. villages
            is_valid, err_msg, _, _ = flask_module.validate_hubballi_report_intake(rural_name, "Near Panchayat Hall")
            self.assertFalse(is_valid, f"Rural B.O. '{rural_name}' must not be treated as approved urban locality")
            self.assertIn("not an approved Hubballi locality", err_msg)

            # /drainage complaint intake records pending verification, None coordinates, and Rural B.O. caveat
            res = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "submit_complaint",
                    "reporter_name": "Resident",
                    "area": "Court Circle",
                    "custom_area": rural_name,
                    "location": "Village Main Road Culvert",
                    "pin_code": pin,
                    "description": "Culvert silted during rain.",
                },
                follow_redirects=True,
            )
            self.assertEqual(res.status_code, 200)
            html = res.data.decode("utf-8")
            self.assertIn("User-Submitted / Pending Verification", html)
            self.assertIn("Rural Postal B.O.", html)

        self.assertEqual(len(self.drainage_records), len(rural_cases))
        for rec in self.drainage_records:
            self.assertIsNone(rec["latitude"])
            self.assertIsNone(rec["longitude"])
            self.assertIn("User-Submitted / Pending Verification", rec["data_label"])

        # Canonical 40 Hubballi localities remain strictly untouched
        self.assertEqual(len(HUBBALLI_LOCALITIES), 40)
        self.assertEqual([loc["name"] for loc in HUBBALLI_LOCALITIES], self._initial_locality_names)

        # Verify session entry persisted the submitted PIN code properly
        with self.client.session_transaction() as sess:
            stored = {item["name"]: item for item in sess.get("user_registered_drainage_areas", [])}
            for rural_name, pin in rural_cases:
                self.assertIn(rural_name, stored)
                self.assertEqual(stored[rural_name]["pin_code"], pin)
                self.assertTrue(stored[rural_name]["is_rural_postal_bo"])

    # --------------------------------------------------------------------------
    # 10. Report Intake Consistency for Dharwad PINs & Valid Hubballi Cases
    # --------------------------------------------------------------------------
    def test_14_report_intake_rejects_dharwad_pins_and_allows_valid_hubballi_locality(self) -> None:
        """/report validation rejects Dharwad PINs/keywords in location while keeping valid Hubballi complaints intact."""
        for dharwad_location in ("Near Saptapur 580001", "Dharwad Sattur 580009", "Dharwad Main Road"):
            is_valid, err_msg, _, _ = flask_module.validate_hubballi_report_intake("Vidya Nagar", dharwad_location)
            self.assertFalse(is_valid)
            self.assertIn("Dharwad", err_msg)

        ok, err, loc_meta, coords = flask_module.validate_hubballi_report_intake("Vidya Nagar", "Near KLE Tech Main Gate")
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertEqual(loc_meta["name"], "Vidya Nagar")
        self.assertIsNotNone(coords[0])
        self.assertIsNotNone(coords[1])

    # --------------------------------------------------------------------------
    # 11. Route Endpoints Caller Safety for Unresolvable Coordinates (Issue 2)
    # --------------------------------------------------------------------------
    def test_15_route_endpoints_handle_unknown_localities_safely_without_fallback(self) -> None:
        """/routes and /api/optimize-route safely exclude unknown localities without Chennamma Circle fallback or template crashes."""
        csrf = self._get_csrf_token()
        html_res = self.client.post(
            "/routes",
            data={
                "csrf_token": csrf,
                "stops": ["Vidya Nagar", "Phantom Unlisted Hubballi Block"],
                "start_depot": "CBT Area",
                "num_vehicles": "1",
                "vehicle_capacity": "3500",
                "algorithm": "2opt_tsp",
            },
            follow_redirects=False,
        )
        self.assertEqual(html_res.status_code, 200)
        html = html_res.data.decode("utf-8")
        self.assertIn("Phantom Unlisted Hubballi Block", html)
        self.assertIn("Unresolvable localities excluded", html)

        # Also test all-unknown stops on HTML /routes (verifies ZeroDivisionError guard on unoptimized_distance_km == 0)
        empty_html_res = self.client.post(
            "/routes",
            data={
                "csrf_token": csrf,
                "stops": ["Completely Unknown Node XYZ"],
                "start_depot": "CBT Area",
                "num_vehicles": "1",
                "vehicle_capacity": "3500",
                "algorithm": "2opt_tsp",
            },
            follow_redirects=False,
        )
        self.assertEqual(empty_html_res.status_code, 200)

        api_res = self.client.post(
            "/api/optimize-route",
            json={
                "stops": ["Vidya Nagar", "Phantom Unlisted Hubballi Block"],
                "start_depot": "CBT Area",
                "num_vehicles": 1,
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(api_res.status_code, 200)
        payload = api_res.get_json()
        self.assertTrue(payload["has_unresolvable_stops"])
        self.assertEqual(payload["unresolvable_localities"], ["Phantom Unlisted Hubballi Block"])
        self.assertEqual(payload["unresolvable_stops"][0]["status"], "Unresolvable Locality (Not Found in Hubballi Catalogue)")
        self.assertIsNone(payload["unresolvable_stops"][0]["latitude"])
        self.assertIsNone(payload["unresolvable_stops"][0]["longitude"])
        self.assertEqual(payload["stops"], ["Vidya Nagar"])

    # --------------------------------------------------------------------------
    # 12. Provisional Ward Transparency (Task 5 / P2-03 Item 13)
    # --------------------------------------------------------------------------
    def test_16_map_data_and_views_expose_provisional_ward_transparency(self) -> None:
        """All 40 Hubballi localities expose Unverified / Provisional ward metadata without Dharwad leakage or fake upgrades."""
        map_res = self.client.get("/api/map-data")
        self.assertEqual(map_res.status_code, 200)
        map_data = map_res.get_json()
        locs = map_data["localities"]
        self.assertEqual(len(locs), 40)

        by_name = {loc["name"]: loc for loc in locs}
        for loc in locs:
            self.assertEqual(loc["ward_status"], "Unverified / Provisional")
            self.assertIn("boundary_verification", loc)
            self.assertFalse(flask_module.is_dharwad_locality(loc["name"]))

        self.assertIsNone(by_name["Rayapur"]["ward_no"])
        self.assertTrue(by_name["Kusugal Road"]["boundary_warning"])
        self.assertTrue(by_name["Gopankoppa"]["boundary_warning"])

        # Public operational telemetry views stay accessible
        for route_path in ("/vehicles", "/monitoring"):
            page = self.client.get(route_path)
            self.assertEqual(page.status_code, 200, msg=f"Failed rendering {route_path}")
            html = page.data.decode("utf-8")
            self.assertTrue(
                ("Provisional Ward" in html) or ("Prov. Ward" in html) or ("Unverified / Provisional" in html),
                msg=f"Missing provisional ward disclaimer on {route_path}",
            )

        # Protected waste-management routes reject unauthenticated and unauthorized callers
        for protected_path in ("/rfid-verification", "/waste-quantity"):
            r_unauth = self.client.get(protected_path, follow_redirects=False)
            self.assertEqual(r_unauth.status_code, 302)
            self.assertIn("/login", r_unauth.headers.get("Location", ""))

        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 50,
                "username": "fleet_only",
                "full_name": "Fleet Only",
                "role": "fleet_admin",
                "locality": "Hubballi",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
        for protected_path in ("/rfid-verification", "/waste-quantity"):
            r_forb = self.client.get(protected_path, follow_redirects=False)
            self.assertEqual(r_forb.status_code, 302)
            self.assertEqual(r_forb.headers.get("Location"), "/")

        # Authorized waste_admin renders both views with provisional ward disclaimers
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 21,
                "username": "waste_admin_1",
                "full_name": "Waste Admin",
                "role": "waste_admin",
                "locality": "Hubballi",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
        for protected_path in ("/rfid-verification", "/waste-quantity"):
            page = self.client.get(protected_path)
            self.assertEqual(page.status_code, 200, msg=f"Failed rendering {protected_path}")
            html = page.data.decode("utf-8")
            self.assertTrue(
                ("Provisional Ward" in html) or ("Prov. Ward" in html) or ("Unverified / Provisional" in html),
                msg=f"Missing provisional ward disclaimer on {protected_path}",
            )


if __name__ == "__main__":
    unittest.main()
