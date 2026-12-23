"""
Isolated Drainage & Flood Reports Module Tests.
Validates:
1. Visible '+ Add Affected Area' registration and marking as 'User-Submitted / Pending Verification'.
2. Visible '+ Report Drainage/Flood Issue' complaint intake with issue type, area, description, optional photo, observation datetime.
3. Reference number generation (DRN-2026-XXXXXX) and submission confirmation.
4. Display of submitted complaints and 4-stage tracking status.
5. Strict protection of private reporter contact details and role-based status update authorization.
6. Dharwad locality rejection safeguards.

STRICT RESTRICTIONS ENFORCED:
- Zero database connections, zero SQL execution, zero `practice_db` access.
- `flask_module.get_db` is mocked to raise an AssertionError if called.
"""

from __future__ import annotations

import io
import os
import re
import sys
import time
import unittest
from unittest import mock

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402


class IsolatedDrainageModuleTestSuite(unittest.TestCase):
    """Isolated unit test suite for Hubballi Drainage & Flood Reports module."""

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
                # Return copies sorted by created_at DESC (reversed list)
                return [dict(r) for r in reversed(self.drainage_records)]
            return []

        def _mock_query_one(sql, params=()):
            if "FROM drainage_reports" in sql:
                if "WHERE drainage_id = %s" in sql:
                    did = int(params[0])
                    for r in self.drainage_records:
                        if r["drainage_id"] == did:
                            return dict(r)
                if "WHERE tracking_code = %s" in sql:
                    code = str(params[0])
                    for r in self.drainage_records:
                        if r.get("tracking_code") == code:
                            return dict(r)
            return None

        def _mock_execute(sql, params=()):
            if "INSERT INTO audit_logs" in sql:
                self.audit_events.append((sql, params))
                return len(self.audit_events)

            if "INSERT INTO drainage_reports" in sql:
                # Params: (reporter_name, location, area, lat, lng, severity, description, image_path, data_label)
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
                    "created_at": "2026-11-26 12:00:00",
                }
                self.drainage_records.append(rec)
                current_id = self._next_id
                self._next_id += 1
                return current_id

            if "UPDATE drainage_reports SET status" in sql:
                new_status = params[0]
                target_id = int(params[1])
                for r in self.drainage_records:
                    if r["drainage_id"] == target_id:
                        r["status"] = new_status
                return 1

            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_all = _mock_query_all
        flask_module.query_one = _mock_query_one
        flask_module.execute = _mock_execute

        self.client = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_all = self._orig_query_all
        flask_module.query_one = self._orig_query_one
        flask_module.execute = self._orig_execute

    def _get_csrf_token(self) -> str:
        self.client.get("/drainage")
        with self.client.session_transaction() as sess:
            return sess.get("_csrf_token", "")

    # --------------------------------------------------------------------------
    # TEST 1: Register valid affected area (User-Submitted / Pending Verification)
    # --------------------------------------------------------------------------
    def test_01_add_affected_area_valid(self):
        """User registers an unlisted Hubballi area -> marked as Pending Verification."""
        csrf = self._get_csrf_token()
        response = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "register_area",
                "area_name": "Koppikar Cross Extension",
                "street_landmark": "Near old police post",
                "pin_code": "580020",
                "additional_details": "Nala culvert gets silted up during rains",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        self.assertIn("Koppikar Cross Extension", html)
        self.assertIn("User-Submitted / Pending Verification", html)

        # Verify session registration
        with self.client.session_transaction() as sess:
            user_areas = sess.get("user_registered_drainage_areas", [])
            self.assertTrue(any(a["name"] == "Koppikar Cross Extension" for a in user_areas))

    # --------------------------------------------------------------------------
    # TEST 2: Submit valid drainage blockage complaint with reference code
    # --------------------------------------------------------------------------
    def test_02_submit_drainage_blockage_complaint(self):
        """Submit a drainage blockage complaint -> generates DRN-2026- reference code."""
        csrf = self._get_csrf_token()
        response = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Anand Angadi",
                "reporter_contact": "9845012345",
                "area": "Court Circle",
                "location": "Court Circle Underpass Channel",
                "pin_code": "580020",
                "issue_type": "Drainage blockage",
                "severity": "Medium",
                "description": "Heavy silt and plastic garbage blocking the main stormwater culvert.",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        self.assertIn("Drainage incident reported successfully!", html)
        self.assertIn("DRN-2026-", html)

        # Check in mock database
        self.assertEqual(len(self.drainage_records), 1)
        rec = self.drainage_records[0]
        self.assertEqual(rec["reporter_name"], "Anand Angadi")
        self.assertEqual(rec["area"], "Court Circle")
        self.assertIn("[Drainage blockage]", rec["description"])
        self.assertTrue(rec["data_label"].startswith("DRN-2026-"))
        self.assertIn("HDMC Catalogue Locality", rec["data_label"])

    # --------------------------------------------------------------------------
    # TEST 3: Submit flooding complaint with observation date & critical severity
    # --------------------------------------------------------------------------
    def test_03_submit_flooding_complaint(self):
        """Submit flooding complaint -> correct issue classification and Critical severity."""
        csrf = self._get_csrf_token()
        response = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Basavaraj Patil",
                "area": "Gokul Road",
                "location": "Near 3rd Cross Industrial Gate",
                "pin_code": "580030",
                "issue_type": "Flooding / Property risk",
                "severity": "Critical",
                "observation_datetime": "2026-11-26T10:30",
                "description": "Storm drain overflowing into factory compound with 2 feet water.",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        self.assertIn("Flooding / Property risk", html)
        self.assertIn("Critical", html)

        rec = self.drainage_records[-1]
        self.assertEqual(rec["severity"], "Critical")
        self.assertIn("[Flooding / Property risk]", rec["description"])
        self.assertIn("[Observed: 2026-11-26T10:30]", rec["description"])

    # --------------------------------------------------------------------------
    # TEST 4: Submit complaint with user-submitted area
    # --------------------------------------------------------------------------
    def test_04_submit_with_user_submitted_area(self):
        """Complaint with user-submitted area is recorded as User-Submitted / Pending Verification."""
        csrf = self._get_csrf_token()
        response = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Savita H",
                "area": "Ganesh Nagar Block B",
                "location": "Opposite Water Tank 4th Cross",
                "pin_code": "580021",
                "issue_type": "Road waterlogging",
                "severity": "High",
                "description": "Entire road submerged due to uncleaned storm drain.",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        rec = self.drainage_records[-1]
        self.assertEqual(rec["area"], "Ganesh Nagar Block B")
        self.assertIn("User-Submitted / Pending Verification", rec["data_label"])

    # --------------------------------------------------------------------------
    # TEST 5: Missing required fields rejected with 400
    # --------------------------------------------------------------------------
    def test_05_missing_required_fields(self):
        """Submitting with missing required fields returns 400 error."""
        csrf = self._get_csrf_token()

        # Missing reporter_name
        res1 = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "",
                "area": "Court Circle",
                "location": "Underpass",
                "pin_code": "580020",
                "description": "Culvert blocked",
            },
        )
        self.assertEqual(res1.status_code, 400)

        # Missing area
        res2 = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Citizen",
                "area": "",
                "location": "Underpass",
                "pin_code": "580020",
                "description": "Culvert blocked",
            },
        )
        self.assertEqual(res2.status_code, 400)

        # Missing description
        res3 = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Citizen",
                "area": "Court Circle",
                "location": "Underpass",
                "pin_code": "580020",
                "description": "",
            },
        )
        self.assertEqual(res3.status_code, 400)

    # --------------------------------------------------------------------------
    # TEST 6: Invalid image upload rejected
    # --------------------------------------------------------------------------
    def test_06_invalid_image_upload(self):
        """Submitting non-image files (.pdf, .exe) is rejected with 400."""
        csrf = self._get_csrf_token()
        bad_file = (io.BytesIO(b"%PDF-1.4 simulated pdf content"), "drainage_report.pdf")
        response = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Rohan Deshpande",
                "area": "Vidyanagar",
                "location": "Shirur Park",
                "pin_code": "580021",
                "description": "Drain overflowing with silt",
                "drainage_photo": bad_file,
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)

    # --------------------------------------------------------------------------
    # TEST 7: Reference number format and tracking stepper verification
    # --------------------------------------------------------------------------
    def test_07_reference_number_generation(self):
        """Verifies DRN-2026-XXXXXX format and tracking stepper view."""
        csrf = self._get_csrf_token()
        res = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Praveen Kulkarni",
                "area": "Old Hubli",
                "location": "Durgad Bail Nala",
                "pin_code": "580024",
                "issue_type": "Overflowing stormwater channel",
                "severity": "High",
                "description": "Severe channel overflow near market",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        location_header = res.headers.get("Location", "")
        self.assertIn("track=DRN-2026-", location_header)

        # Extract code
        match = re.search(r"track=(DRN-2026-[A-F0-9]{6})", location_header)
        self.assertIsNotNone(match)
        tracking_code = match.group(1)

        # GET tracking view
        track_res = self.client.get(f"/drainage?track={tracking_code}")
        self.assertEqual(track_res.status_code, 200)
        html = track_res.data.decode("utf-8")
        self.assertIn(tracking_code, html)
        self.assertIn("Inspection Scheduled", html)
        self.assertIn("Clearing In Progress", html)
        self.assertIn("Resolved", html)

    # --------------------------------------------------------------------------
    # TEST 8: Display submitted complaints and status badges
    # --------------------------------------------------------------------------
    def test_08_complaint_status_display(self):
        """GET /drainage displays status badges and active complaints list."""
        # Seed mock database with various statuses
        self.drainage_records = [
            {
                "drainage_id": 101,
                "reporter_name": "Citizen 1",
                "location": "Court Circle Underpass",
                "area": "Court Circle",
                "latitude": 15.3510,
                "longitude": 75.1340,
                "severity": "Medium",
                "description": "[Drainage blockage] Silt and garbage",
                "image_path": None,
                "status": "Reported",
                "data_label": "DRN-2026-AAA111 | HDMC Catalogue Locality",
                "created_at": "2026-11-26 09:00:00",
            },
            {
                "drainage_id": 102,
                "reporter_name": "Citizen 2",
                "location": "Vidyanagar 2nd Cross",
                "area": "Vidyanagar",
                "latitude": 15.3647,
                "longitude": 75.1240,
                "severity": "High",
                "description": "[Road waterlogging] Submerged road lane",
                "image_path": None,
                "status": "Clearing In Progress",
                "data_label": "DRN-2026-BBB222 | HDMC Catalogue Locality",
                "created_at": "2026-11-26 10:00:00",
            },
            {
                "drainage_id": 103,
                "reporter_name": "Citizen 3",
                "location": "Ganesh Nagar Main Road",
                "area": "Ganesh Nagar",
                "latitude": 15.3510,
                "longitude": 75.1340,
                "severity": "Low",
                "description": "[Damaged drainage culvert] Cracked slab",
                "image_path": None,
                "status": "Resolved",
                "data_label": "DRN-2026-CCC333 | User-Submitted / Pending Verification",
                "created_at": "2026-11-26 11:00:00",
            },
        ]

        response = self.client.get("/drainage")
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        self.assertIn("DRN-2026-AAA111", html)
        self.assertIn("DRN-2026-BBB222", html)
        self.assertIn("DRN-2026-CCC333", html)
        self.assertIn("Clearing In Progress", html)
        self.assertIn("Resolved", html)
        self.assertIn("User-Submitted / Pending Verification", html)

    # --------------------------------------------------------------------------
    # TEST 9: Dharwad localities rejected (Jurisdiction safeguard)
    # --------------------------------------------------------------------------
    def test_09_dharwad_area_rejected(self):
        """Registering or reporting with Dharwad area is strictly rejected."""
        csrf = self._get_csrf_token()

        # Try to register Dharwad area (e.g. Malmaddi)
        res1 = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "register_area",
                "area_name": "Malmaddi Dharwad",
                "street_landmark": "Station Road",
            },
        )
        self.assertEqual(res1.status_code, 400)

        # Try to submit complaint with Dharwad area (e.g. Saptapur)
        res2 = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Citizen",
                "area": "Saptapur",
                "location": "Near Karnatak College",
                "pin_code": "580020",
                "description": "Drain overflow",
            },
        )
        self.assertEqual(res2.status_code, 400)

    # --------------------------------------------------------------------------
    # TEST 10: Private reporter contact information never exposed publicly
    # --------------------------------------------------------------------------
    def test_10_reporter_contact_not_exposed(self):
        """Confidential reporter phone number and email are NEVER rendered in public HTML."""
        secret_phone = "9845099887"
        secret_email = "citizen.private@example.com"
        csrf = self._get_csrf_token()

        # Submit complaint with private contact
        self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Anand Confidential",
                "reporter_contact": f"{secret_phone} | {secret_email}",
                "area": "Keshwapur",
                "location": "Near Railway Underbridge",
                "pin_code": "580023",
                "issue_type": "Road waterlogging",
                "severity": "Medium",
                "description": "Water collecting after light shower.",
            },
            follow_redirects=True,
        )

        # 1. Inspect public list view
        list_res = self.client.get("/drainage")
        self.assertEqual(list_res.status_code, 200)
        html_list = list_res.data.decode("utf-8")
        self.assertNotIn(secret_phone, html_list)
        self.assertNotIn(secret_email, html_list)

        # 2. Inspect tracking view
        rec = self.drainage_records[-1]
        code = rec["data_label"].split("|")[0].strip()
        track_res = self.client.get(f"/drainage?track={code}")
        self.assertEqual(track_res.status_code, 200)
        html_track = track_res.data.decode("utf-8")
        self.assertNotIn(secret_phone, html_track)
        self.assertNotIn(secret_email, html_track)

    # --------------------------------------------------------------------------
    # TEST 11: Status update authorization (Admin/Staff only)
    # --------------------------------------------------------------------------
    def test_11_status_update_authorization(self):
        """Unauthorized users receive 403; staff/admin can update complaint status."""
        self.drainage_records = [
            {
                "drainage_id": 201,
                "reporter_name": "Citizen",
                "location": "Court Circle",
                "area": "Court Circle",
                "latitude": 15.3510,
                "longitude": 75.1340,
                "severity": "Medium",
                "description": "Blocked culvert",
                "image_path": None,
                "status": "Reported",
                "data_label": "DRN-2026-X1Y2Z3 | HDMC Catalogue Locality",
                "created_at": "2026-11-26 10:00:00",
            }
        ]

        csrf = self._get_csrf_token()

        # 1. Unauthenticated request -> 403 Forbidden
        res_unauth = self.client.post(
            "/drainage/status/201",
            data={"csrf_token": csrf, "status": "Inspection Scheduled"},
        )
        self.assertEqual(res_unauth.status_code, 403)

        # 2. Authenticated Citizen user -> 403 Forbidden
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {"user_id": 10, "username": "citizen_user", "role": "citizen"}
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

        res_citizen = self.client.post(
            "/drainage/status/201",
            data={"csrf_token": csrf, "status": "Inspection Scheduled"},
        )
        self.assertEqual(res_citizen.status_code, 403)

        # 3. Authenticated Staff user -> 302 Success
        with self.client.session_transaction() as sess:
            sess["user"] = {"user_id": 2, "username": "staff_ramesh", "role": "staff"}
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

        res_staff = self.client.post(
            "/drainage/status/201",
            data={"csrf_token": csrf, "status": "Inspection Scheduled"},
            follow_redirects=True,
        )
        self.assertEqual(res_staff.status_code, 200)
        self.assertEqual(self.drainage_records[0]["status"], "Inspection Scheduled")

    # --------------------------------------------------------------------------
    # TEST 12: Public tracking route redirect for DRN- codes
    # --------------------------------------------------------------------------
    def test_12_public_track_redirect_for_drn_code(self):
        """GET /track?code=DRN-2026-ABC123 redirects seamlessly to /drainage?track=DRN-2026-ABC123."""
        res = self.client.get("/track?code=DRN-2026-ABC123", follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn("/drainage?track=DRN-2026-ABC123", res.headers.get("Location", ""))

    # --------------------------------------------------------------------------
    # TEST 13: RBAC UI & Backend parity (super_admin, field_ops_admin, admin, staff)
    # --------------------------------------------------------------------------
    def test_13_rbac_template_controls_match_backend_permissions(self):
        """Authorized drainage_status_update roles see UI controls and can update; others cannot."""
        self.drainage_records = [
            {
                "drainage_id": 301,
                "reporter_name": "Citizen",
                "location": "Court Circle",
                "area": "Court Circle",
                "latitude": 15.3510,
                "longitude": 75.1340,
                "severity": "Medium",
                "description": "[Drainage blockage] Blocked grate",
                "image_path": None,
                "status": "Reported",
                "data_label": "DRN-2026-RBAC01 | HDMC Catalogue Locality",
                "created_at": "2026-11-26 10:00:00",
            }
        ]
        now_ts = time.time()
        for role in ("super_admin", "field_ops_admin", "admin", "staff"):
            with self.subTest(authorized_role=role):
                self.drainage_records[0]["status"] = "Reported"
                with self.client.session_transaction() as sess:
                    sess["user"] = {"user_id": 31, "username": f"u_{role}", "role": role}
                    sess["auth_issued_at"] = now_ts
                    sess["last_activity_at"] = now_ts
                get_res = self.client.get("/drainage?track=DRN-2026-RBAC01")
                self.assertEqual(get_res.status_code, 200)
                html = get_res.data.decode("utf-8")
                self.assertIn('action="/drainage/status/301"', html)

                csrf = self._get_csrf_token()
                post_res = self.client.post(
                    "/drainage/status/301",
                    data={"csrf_token": csrf, "status": "Inspection Scheduled"},
                    follow_redirects=False,
                )
                self.assertEqual(post_res.status_code, 302)
                self.assertEqual(self.drainage_records[0]["status"], "Inspection Scheduled")

        for denied_role in ("waste_admin", "fleet_admin", "complaint_admin", "citizen", "resident"):
            with self.subTest(denied_role=denied_role):
                with self.client.session_transaction() as sess:
                    sess["user"] = {"user_id": 32, "username": f"u_{denied_role}", "role": denied_role}
                    sess["auth_issued_at"] = now_ts
                    sess["last_activity_at"] = now_ts
                get_res = self.client.get("/drainage")
                self.assertEqual(get_res.status_code, 200)
                self.assertNotIn('action="/drainage/status/301"', get_res.data.decode("utf-8"))

                csrf = self._get_csrf_token()
                post_res = self.client.post(
                    "/drainage/status/301",
                    data={"csrf_token": csrf, "status": "Clearing In Progress"},
                    follow_redirects=False,
                )
                self.assertEqual(post_res.status_code, 403)

    # --------------------------------------------------------------------------
    # TEST 14: Drainage severity validation
    # --------------------------------------------------------------------------
    def test_14_severity_validation_enforced(self):
        """Accepts Low/Medium/High/Critical and rejects invalid severities with HTTP 400."""
        csrf = self._get_csrf_token()
        for bad_sev in ("", "Extreme", "Urgent", "999", "<script>"):
            with self.subTest(bad_severity=bad_sev):
                res = self.client.post(
                    "/drainage",
                    data={
                        "csrf_token": csrf,
                        "form_action": "submit_complaint",
                        "reporter_name": "Citizen",
                        "area": "Court Circle",
                        "location": "Main Cross",
                        "pin_code": "580020",
                        "severity": bad_sev,
                        "description": "Blocked stormwater channel near junction.",
                    },
                    follow_redirects=False,
                )
                self.assertEqual(res.status_code, 400)
                self.assertNotIn("Location", res.headers)
        self.assertEqual(len(self.drainage_records), 0)

        # Case-insensitive valid severity normalizes cleanly
        res_ok = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Citizen",
                "area": "Court Circle",
                "location": "Main Cross",
                "pin_code": "580020",
                "severity": "critical",
                "description": "Severe flood risk near underpass.",
            },
            follow_redirects=False,
        )
        self.assertEqual(res_ok.status_code, 302)
        self.assertEqual(self.drainage_records[-1]["severity"], "Critical")

    # --------------------------------------------------------------------------
    # TEST 15: Nonexistent drainage ID -> 404; invalid status -> 400 without Location
    # --------------------------------------------------------------------------
    def test_15_nonexistent_id_and_invalid_status_no_redirect(self):
        """Missing IDs fail with 404 (no audit log); invalid statuses return 400 without Location."""
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {"user_id": 2, "username": "field_admin", "role": "field_ops_admin"}
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
        csrf = self._get_csrf_token()

        for missing_id in (99999, 0):
            res_missing = self.client.post(
                f"/drainage/status/{missing_id}",
                data={"csrf_token": csrf, "status": "Inspection Scheduled"},
                follow_redirects=False,
            )
            self.assertEqual(res_missing.status_code, 404)
            self.assertNotIn("Location", res_missing.headers)
        self.assertEqual(len(self.audit_events), 0)

        self.drainage_records = [
            {
                "drainage_id": 401,
                "reporter_name": "Citizen",
                "location": "Court Circle",
                "area": "Court Circle",
                "latitude": 15.3510,
                "longitude": 75.1340,
                "severity": "Low",
                "description": "Blocked drain",
                "image_path": None,
                "status": "Reported",
                "data_label": "DRN-2026-INV001 | HDMC Catalogue Locality",
                "created_at": "2026-11-26 10:00:00",
            }
        ]
        res_bad_status = self.client.post(
            "/drainage/status/401",
            data={"csrf_token": csrf, "status": "Closed"},
            follow_redirects=False,
        )
        self.assertEqual(res_bad_status.status_code, 400)
        self.assertNotIn("Location", res_bad_status.headers)
        self.assertEqual(self.drainage_records[0]["status"], "Reported")

    # --------------------------------------------------------------------------
    # TEST 16: Status workflow blocks backward and post-Resolved transitions
    # --------------------------------------------------------------------------
    def test_16_status_workflow_blocks_backward_and_resolved_transitions(self):
        """Workflow advances forward cleanly and blocks backward/reopened transitions from Resolved."""
        self.drainage_records = [
            {
                "drainage_id": 501,
                "reporter_name": "Citizen",
                "location": "Vidya Nagar Cross",
                "area": "Vidya Nagar",
                "latitude": 15.3687,
                "longitude": 75.1226,
                "severity": "High",
                "description": "Blocked culvert",
                "image_path": None,
                "status": "Reported",
                "data_label": "DRN-2026-WFL501 | HDMC Catalogue Locality",
                "created_at": "2026-11-26 10:00:00",
            }
        ]
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {"user_id": 2, "username": "staff_ramesh", "role": "staff"}
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
        csrf = self._get_csrf_token()

        for next_status in ("Inspection Scheduled", "Clearing In Progress"):
            res = self.client.post(
                "/drainage/status/501",
                data={"csrf_token": csrf, "status": next_status},
                follow_redirects=False,
            )
            self.assertEqual(res.status_code, 302)
            self.assertEqual(self.drainage_records[0]["status"], next_status)

        # Backward move (Clearing In Progress -> Reported) blocked
        res_back = self.client.post(
            "/drainage/status/501",
            data={"csrf_token": csrf, "status": "Reported"},
            follow_redirects=False,
        )
        self.assertEqual(res_back.status_code, 400)
        self.assertNotIn("Location", res_back.headers)
        self.assertEqual(self.drainage_records[0]["status"], "Clearing In Progress")

        # Complete -> Resolved
        res_done = self.client.post(
            "/drainage/status/501",
            data={"csrf_token": csrf, "status": "Resolved"},
            follow_redirects=False,
        )
        self.assertEqual(res_done.status_code, 302)
        self.assertEqual(self.drainage_records[0]["status"], "Resolved")

        # Resolved cannot move backwards or change
        for post_resolved in ("Reported", "Inspection Scheduled", "Clearing In Progress", "Resolved"):
            res_closed = self.client.post(
                "/drainage/status/501",
                data={"csrf_token": csrf, "status": post_resolved},
                follow_redirects=False,
            )
            self.assertEqual(res_closed.status_code, 400)
            self.assertNotIn("Location", res_closed.headers)
            self.assertEqual(self.drainage_records[0]["status"], "Resolved")

    # --------------------------------------------------------------------------
    # TEST 17: Locality and PIN consistency checks
    # --------------------------------------------------------------------------
    def test_17_locality_and_pin_consistency_validated(self):
        """Rejects mismatched Rural B.O., session-area, and embedded-text PIN conflicts."""
        csrf = self._get_csrf_token()

        # 1. Rural B.O. Byahatti belongs to 580023, not 580032
        res_bo = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Resident",
                "area": "Court Circle",
                "custom_area": "Byahatti",
                "location": "Village Main Culvert",
                "pin_code": "580032",
                "description": "Blocked drain near school.",
            },
            follow_redirects=False,
        )
        self.assertEqual(res_bo.status_code, 400)

        # 2. User-registered custom area with 580020 conflicts with 580021 on complaint
        res_reg = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "register_area",
                "area_name": "New Unkal Lane",
                "street_landmark": "Near tank",
                "pin_code": "580020",
            },
            follow_redirects=False,
        )
        self.assertEqual(res_reg.status_code, 302)
        res_area_mismatch = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Resident",
                "area": "New Unkal Lane",
                "location": "Near tank",
                "pin_code": "580021",
                "description": "Waterlogging on lane.",
            },
            follow_redirects=False,
        )
        self.assertEqual(res_area_mismatch.status_code, 400)

        # 3. Embedded 580xxx PIN in landmark conflicts with pin_code field
        res_embedded = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Resident",
                "area": "Vidya Nagar",
                "location": "Shirur Park 580021 Gate",
                "pin_code": "580024",
                "description": "Choked drain near gate.",
            },
            follow_redirects=False,
        )
        self.assertEqual(res_embedded.status_code, 400)
        self.assertEqual(len(self.drainage_records), 0)

    # --------------------------------------------------------------------------
    # TEST 18: Dynamic year tracking IDs & non-truncated data_label
    # --------------------------------------------------------------------------
    def test_18_dynamic_year_tracking_id_and_data_label_integrity(self):
        """Tracking IDs use current UTC year dynamically and data_label fits safely <= 60 chars."""
        class _FakeDatetime:
            @classmethod
            def now(cls, tz=None):
                from datetime import datetime as _real_dt
                return _real_dt(2027, 1, 15, tzinfo=tz)

        csrf = self._get_csrf_token()
        with mock.patch("app.datetime", _FakeDatetime):
            res = self.client.post(
                "/drainage",
                data={
                    "csrf_token": csrf,
                    "form_action": "submit_complaint",
                    "reporter_name": "Meera",
                    "area": "Unregistered Colony",
                    "location": "North Culvert",
                    "pin_code": "580021",
                    "description": "Drain overflowing onto lane.",
                },
                follow_redirects=False,
            )
        self.assertEqual(res.status_code, 302)
        self.assertIn("track=DRN-2027-", res.headers.get("Location", ""))
        rec = self.drainage_records[-1]
        self.assertTrue(rec["data_label"].startswith("DRN-2027-"))
        self.assertLessEqual(len(rec["data_label"]), 60)
        self.assertIn("User-Submitted / Pending Verification", rec["data_label"])

        # Tracking page resolves DRN-2027- without falling back to DRN-2026-
        view_res = self.client.get("/drainage")
        self.assertEqual(view_res.status_code, 200)
        self.assertIn("DRN-2027-", view_res.data.decode("utf-8"))

    # --------------------------------------------------------------------------
    # TEST 19: Identical active drainage complaint detection
    # --------------------------------------------------------------------------
    def test_19_duplicate_drainage_complaint_detection(self):
        """Identical unresolved drainage complaint triggers non-destructive duplicate flagging."""
        csrf = self._get_csrf_token()
        payload = {
            "csrf_token": csrf,
            "form_action": "submit_complaint",
            "reporter_name": "Kiran",
            "area": "Keshwapur",
            "location": "Keshwapur Main Cross Culvert",
            "pin_code": "580023",
            "issue_type": "Drainage blockage",
            "severity": "High",
            "description": "Heavy silt and plastic blocking main storm drain.",
        }
        first = self.client.post("/drainage", data=payload, follow_redirects=True)
        self.assertEqual(first.status_code, 200)
        self.assertNotIn("Duplicate Notice:", first.data.decode("utf-8"))

        second = self.client.post("/drainage", data=payload, follow_redirects=True)
        self.assertEqual(second.status_code, 200)
        self.assertIn("Duplicate Notice:", second.data.decode("utf-8"))
        self.assertTrue(any("DUPLICATE_DRAINAGE_FLAGGED" in str(ev) for ev in self.audit_events))

    # --------------------------------------------------------------------------
    # TEST 20: Read-only schema limitations confirmed & zero PII persistence
    # --------------------------------------------------------------------------
    def test_20_schema_limitations_and_zero_pii_in_persisted_fields(self):
        """Confirms schema.sql lacks drainage_reports and private contact is never stuffed into persisted text."""
        schema_path = os.path.join(PROJECT_ROOT, "database", "schema.sql")
        with open(schema_path, encoding="utf-8") as fh:
            schema_txt = fh.read()
        self.assertNotIn("drainage_reports", schema_txt)

        csrf = self._get_csrf_token()
        res = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Private Citizen",
                "reporter_contact": "9845001122",
                "area": "Court Circle",
                "location": "Court Underpass",
                "pin_code": "580020",
                "description": "Blocked drain pipe.",
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 302)
        rec = self.drainage_records[-1]
        self.assertNotIn("9845001122", rec["description"])
        self.assertNotIn("9845001122", rec["data_label"])


if __name__ == "__main__":
    unittest.main()
