# ==============================================================================
# Isolated Unit Tests for Collection Fleet Area Management Module
# Validates: + Add Area UI, Role Workflows, Hubballi Limits, Dharwad Rejections,
# Duplicate Prevention, Admin Approval/Rejection, and Strict DB Isolation
# ==============================================================================

from __future__ import annotations

import os
import sys
import time
import unittest
from typing import Any, Dict

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.fleet_area_manager import FleetAreaManager, fleet_area_manager
from services.hubballi_localities import HUBBALLI_LOCALITIES


class IsolatedFleetAreaModuleTestSuite(unittest.TestCase):
    """
    Isolated test suite for Collection Fleet Area addition, validation,
    and role-gated admin approval workflows.
    """

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False  # Tested in separate CSRF security suite
        self.client = self.app.test_client()

        # Enforce zero database access rule
        self._orig_get_db = flask_module.get_db
        self._orig_query_all = flask_module.query_all

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        def _mock_query_all(sql, params=()):
            if "collection_vehicles" in sql:
                return [
                    {
                        "vehicle_id": 1,
                        "vehicle_number": "KA-25-G-4401",
                        "driver_name": "Ramesh Pujar",
                        "driver_phone": "9845012345",
                        "assigned_area": "Vidya Nagar",
                        "load_status_percent": 65,
                        "vehicle_status": "On Route",
                        "current_lat": 15.3687,
                        "current_lng": 75.1226,
                        "last_ping": "10s ago",
                    }
                ]
            return []

        flask_module.get_db = _forbid_get_db
        flask_module.query_all = _mock_query_all

        # Fresh isolated fleet area manager for each test
        self.manager = FleetAreaManager()
        self.app.config["FLEET_AREA_MANAGER"] = self.manager

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_all = self._orig_query_all
        self.manager.reset()

    def _set_authenticated_session(self, user_id: int, username: str, role: str) -> None:
        """Sets up a hardened authenticated session that passes session expiry checks."""
        now_ts = time.time()
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": user_id,
                "username": username,
                "full_name": f"Test {username}",
                "role": role,
                "locality": "Hubballi",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
            sess["auth_method"] = "password"

    # --------------------------------------------------------------------------
    # 1. UI: + Add Area Button & Modal Visibility
    # --------------------------------------------------------------------------
    def test_01_add_area_button_and_modal_visible_in_fleet_view(self):
        """GET /vehicles renders the + Add Area button and the Add Area modal form."""
        resp = self.client.get("/vehicles")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        # Check button visibility
        self.assertIn("+ Add Area", html)
        self.assertIn("openAddAreaBtn", html)
        self.assertIn("toggleAddAreaModal", html)

        # Check modal form fields
        self.assertIn('id="addAreaModal"', html)
        self.assertIn('name="area_name"', html)
        self.assertIn('name="area_description"', html)
        self.assertIn('name="location_details"', html)
        self.assertIn("/fleet/areas/add", html)

    # --------------------------------------------------------------------------
    # 2. Form Validation: Empty and Length Limits
    # --------------------------------------------------------------------------
    def test_02_form_validation_rejects_empty_and_short_names(self):
        """Validates that empty or 1-character area names are rejected with 400."""
        # Empty name
        resp = self.client.post("/fleet/areas/add", data={"area_name": "   "})
        self.assertEqual(resp.status_code, 400)

        # 1-character name
        resp = self.client.post("/fleet/areas/add", data={"area_name": "X"})
        self.assertEqual(resp.status_code, 400)

        # Manager direct validation
        ok, msg, _ = self.manager.add_area(name="")
        self.assertFalse(ok)
        self.assertIn("Area name is required", msg)

        ok, msg, _ = self.manager.add_area(name="A")
        self.assertFalse(ok)
        self.assertIn("between 2 and 100 characters", msg)

    # --------------------------------------------------------------------------
    # 3. Duplicate Rejection: 40 Canonical Localities & Aliases
    # --------------------------------------------------------------------------
    def test_03_duplicate_rejection_against_canonical_catalogue_and_aliases(self):
        """Submitting an existing catalogue locality (or alias) is rejected as duplicate."""
        # Case-insensitive duplicate of canonical locality
        resp = self.client.post("/fleet/areas/add", data={"area_name": "vidya nagar"})
        self.assertEqual(resp.status_code, 400)

        # Duplicate of alias
        resp = self.client.post("/fleet/areas/add", data={"area_name": "Vidyanagar Hubli"})
        self.assertEqual(resp.status_code, 400)

        # Manager check
        ok, msg, _ = self.manager.add_area(name="Keshwapur")
        self.assertFalse(ok)
        self.assertIn("already an existing Hubballi catalogue locality", msg)

    # --------------------------------------------------------------------------
    # 4. Duplicate Rejection: Already Submitted Custom Areas
    # --------------------------------------------------------------------------
    def test_04_duplicate_rejection_against_custom_areas(self):
        """Submitting the same custom area name twice is rejected as duplicate."""
        # First submission
        ok, msg, _ = self.manager.add_area(name="Bhairidevarakoppa Extension", is_admin=False)
        self.assertTrue(ok)

        # Second submission (case-insensitive)
        resp = self.client.post("/fleet/areas/add", data={"area_name": "bhairidevarakoppa extension"})
        self.assertEqual(resp.status_code, 400)

        ok2, msg2, _ = self.manager.add_area(name="Bhairidevarakoppa Extension", is_admin=False)
        self.assertFalse(ok2)
        self.assertIn("already been submitted", msg2)

    # --------------------------------------------------------------------------
    # 5. Dharwad Exclusion: Areas and Landmarks
    # --------------------------------------------------------------------------
    def test_05_dharwad_exclusion_rejects_dharwad_localities(self):
        """Strictly rejects any locality in Dharwad municipal jurisdiction."""
        # Dharwad locality name
        resp = self.client.post("/fleet/areas/add", data={"area_name": "Malmaddi"})
        self.assertEqual(resp.status_code, 400)

        resp2 = self.client.post("/fleet/areas/add", data={"area_name": "Saptapur Layout"})
        self.assertEqual(resp2.status_code, 400)

        # Dharwad landmark
        resp3 = self.client.post(
            "/fleet/areas/add",
            data={
                "area_name": "New Industrial Zone",
                "location_details": "Near Jubilee Circle, Dharwad",
            },
        )
        self.assertEqual(resp3.status_code, 400)

        # Manager direct verification
        ok, msg, _ = self.manager.add_area(name="Karnatak University Campus")
        self.assertFalse(ok)
        self.assertIn("Dharwad jurisdiction", msg)

    # --------------------------------------------------------------------------
    # 6. User Submission Workflow: Pending Approval
    # --------------------------------------------------------------------------
    def test_06_user_submission_workflow_marks_pending_and_hides_from_active_list(self):
        """Citizen submission marks area as Pending Approval and does NOT activate it in fleet."""
        self._set_authenticated_session(101, "citizen_ravi", "citizen")

        resp = self.client.post(
            "/fleet/areas/add",
            data={
                "area_name": "Gokul Road Industrial Estate Block C",
                "area_description": "New packaging units and small warehouses",
                "location_details": "Behind Gokul cross feeder road",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)

        # Check in manager
        pending = self.manager.get_pending_areas()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["name"], "Gokul Road Industrial Estate Block C")
        self.assertEqual(pending[0]["status"], "Pending Approval")
        self.assertEqual(pending[0]["submitted_by"], "citizen_ravi")
        self.assertFalse(pending[0]["is_approved"])

        # Must NOT appear in active fleet areas
        active_areas = self.manager.get_active_fleet_and_monitoring_areas()
        active_names = [a["name"] for a in active_areas]
        self.assertNotIn("Gokul Road Industrial Estate Block C", active_names)
        self.assertEqual(len(active_areas), 40)  # Exactly the 40 catalogue localities

    # --------------------------------------------------------------------------
    # 7. Admin Direct Addition Workflow
    # --------------------------------------------------------------------------
    def test_07_admin_direct_addition_immediately_approves_and_activates(self):
        """Admin submission directly approves the area and activates it in the fleet."""
        self._set_authenticated_session(1, "admin_hdmc", "admin")

        resp = self.client.post(
            "/fleet/areas/add",
            data={
                "area_name": "Tarihal Industrial Growth Centre Zone B",
                "area_description": "Heavy machinery and metal scrap collection zone",
                "location_details": "Tarihal bypass entry",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)

        # Check in manager
        approved = self.manager.get_approved_custom_areas()
        self.assertEqual(len(approved), 1)
        self.assertEqual(approved[0]["name"], "Tarihal Industrial Growth Centre Zone B")
        self.assertEqual(approved[0]["status"], "Approved")
        self.assertEqual(approved[0]["approved_by"], "admin_hdmc")
        self.assertTrue(approved[0]["is_approved"])

        # Must appear in active fleet areas
        active_areas = self.manager.get_active_fleet_and_monitoring_areas()
        active_names = [a["name"] for a in active_areas]
        self.assertIn("Tarihal Industrial Growth Centre Zone B", active_names)
        self.assertEqual(len(active_areas), 41)  # 40 catalogue + 1 approved custom area

    # --------------------------------------------------------------------------
    # 8. Admin Approval of Pending Submissions
    # --------------------------------------------------------------------------
    def test_08_admin_approval_activates_pending_area(self):
        """Admin approves a pending area -> state transitions to Approved and enters fleet."""
        # 1. Citizen submits
        ok, _, record = self.manager.add_area(
            name="Navanagar Extension Phase 2",
            description="Residential layout with 120 households",
            submitted_by="citizen_sneha",
            is_admin=False,
        )
        self.assertTrue(ok)
        area_id = record["area_id"]
        self.assertEqual(self.manager.get_area_by_id(area_id)["status"], "Pending Approval")

        # 2. Admin logs in and approves
        self._set_authenticated_session(1, "admin_hdmc", "admin")

        resp = self.client.post(f"/admin/fleet/areas/{area_id}/approve", follow_redirects=True)
        self.assertEqual(resp.status_code, 200)

        # 3. Verify state transition
        updated = self.manager.get_area_by_id(area_id)
        self.assertEqual(updated["status"], "Approved")
        self.assertTrue(updated["is_approved"])
        self.assertEqual(updated["approved_by"], "admin_hdmc")

        # 4. Verify presence in active collection fleet list
        active_names = [a["name"] for a in self.manager.get_active_fleet_and_monitoring_areas()]
        self.assertIn("Navanagar Extension Phase 2", active_names)

    # --------------------------------------------------------------------------
    # 9. Admin Rejection of Pending Submissions
    # --------------------------------------------------------------------------
    def test_09_admin_rejection_marks_rejected_and_excludes_from_fleet(self):
        """Admin rejects a pending area -> state transitions to Rejected, excluded from fleet."""
        # 1. Citizen submits
        ok, _, record = self.manager.add_area(
            name="Unverified Farmland Path",
            description="Private road",
            submitted_by="citizen_unknown",
            is_admin=False,
        )
        self.assertTrue(ok)
        area_id = record["area_id"]

        # 2. Admin logs in and rejects
        self._set_authenticated_session(1, "admin_hdmc", "admin")

        resp = self.client.post(
            f"/admin/fleet/areas/{area_id}/reject",
            data={"reason": "Outside authorized municipal road access."},
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)

        # 3. Verify state transition
        updated = self.manager.get_area_by_id(area_id)
        self.assertEqual(updated["status"], "Rejected")
        self.assertFalse(updated["is_approved"])
        self.assertIn("Outside authorized", updated["rejection_reason"])

        # 4. Must NOT appear in active collection fleet list
        active_names = [a["name"] for a in self.manager.get_active_fleet_and_monitoring_areas()]
        self.assertNotIn("Unverified Farmland Path", active_names)

    # --------------------------------------------------------------------------
    # 10. Unauthorized Access Protection: Non-Admin Cannot Approve or Reject
    # --------------------------------------------------------------------------
    def test_10_unauthorized_users_forbidden_from_admin_actions(self):
        """Non-admin (citizen) or unauthenticated user cannot approve or reject areas."""
        # Citizen submits
        ok, _, record = self.manager.add_area(name="Kusugal Road Bypass Layout", is_admin=False)
        self.assertTrue(ok)
        area_id = record["area_id"]

        # A. Unauthenticated user
        resp = self.client.post(f"/admin/fleet/areas/{area_id}/approve")
        # Should redirect to login (302) or return 401/403
        self.assertIn(resp.status_code, (302, 401, 403))

        # B. Logged in citizen
        self._set_authenticated_session(105, "citizen_priya", "citizen")

        resp2 = self.client.post(f"/admin/fleet/areas/{area_id}/approve")
        self.assertIn(resp2.status_code, (302, 403))

        resp3 = self.client.post(f"/admin/fleet/areas/{area_id}/reject")
        self.assertIn(resp3.status_code, (302, 403))

        # Status must remain unchanged
        self.assertEqual(self.manager.get_area_by_id(area_id)["status"], "Pending Approval")

    # --------------------------------------------------------------------------
    # 11. Existing 40 Catalogue Localities Remain Unchanged
    # --------------------------------------------------------------------------
    def test_11_existing_40_catalogue_localities_strictly_preserved(self):
        """Guarantees all 40 Hubballi catalogue localities remain intact and immutable."""
        # Check base catalogue length
        self.assertEqual(len(HUBBALLI_LOCALITIES), 40)

        # Active areas without additions
        base_active = self.manager.get_active_fleet_and_monitoring_areas()
        self.assertEqual(len(base_active), 40)

        # Add 3 custom areas (2 approved, 1 pending)
        self.manager.add_area(name="Custom Approved Area 1", is_admin=True)
        self.manager.add_area(name="Custom Approved Area 2", is_admin=True)
        self.manager.add_area(name="Custom Pending Area 3", is_admin=False)

        # Active areas must contain 42 (40 catalogue + 2 approved)
        updated_active = self.manager.get_active_fleet_and_monitoring_areas()
        self.assertEqual(len(updated_active), 42)

        # Check all 40 original names are still present
        catalogue_names = {loc["name"] for loc in HUBBALLI_LOCALITIES}
        active_names = {a["name"] for a in updated_active}
        for orig_name in catalogue_names:
            self.assertIn(orig_name, active_names)

    # --------------------------------------------------------------------------
    # 12. Strict Database Isolation: Zero MySQL or practice_db Connections
    # --------------------------------------------------------------------------
    def test_12_isolated_tests_forbid_real_mysql_and_practice_db(self):
        """Guarantees real get_db is never called in isolated tests."""
        with self.assertRaises(AssertionError) as ctx:
            flask_module.get_db()
        self.assertIn("MUST NOT be called in isolated tests", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
