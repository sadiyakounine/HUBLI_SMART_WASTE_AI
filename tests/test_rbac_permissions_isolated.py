# ==============================================================================
# Isolated Unit Tests for Central RBAC Permissions Foundation (Phase 1)
# Verifies canonical roles, department isolation, dashboard access, legacy admin
# non-promotion, user/staff creation boundaries, and pure-Python isolation.
# Zero database, Redis, or live Flask server dependencies.
# ==============================================================================

from __future__ import annotations

import ast
import os
import sys
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from services.rbac_permissions import (
    ADMIN_PANEL_ROLES,
    ALL_ADMIN_DEPARTMENTS,
    CANONICAL_ROLES,
    DEPARTMENT_ADMIN_ROLES,
    DEPT_COMPLAINT_MANAGEMENT,
    DEPT_FIELD_OPERATIONS,
    DEPT_FLEET_MANAGEMENT,
    DEPT_LEGACY_ADMIN,
    DEPT_SUPER_ADMIN,
    DEPT_WASTE_MANAGEMENT,
    OPERATIONAL_DEPARTMENTS,
    PRIVILEGED_ROLES,
    PUBLIC_ROLES,
    ROLE_CITIZEN,
    ROLE_COMPLAINT_ADMIN,
    ROLE_FIELD_OPS_ADMIN,
    ROLE_FLEET_ADMIN,
    ROLE_LEGACY_ADMIN,
    ROLE_RESIDENT,
    ROLE_SHOPKEEPER,
    ROLE_STAFF,
    ROLE_SUPER_ADMIN,
    ROLE_WASTE_ADMIN,
    VALID_ROLE_SET,
    can_access_dashboard,
    can_access_department,
    can_assign_role,
    can_create_user,
    can_manage_users,
    get_accessible_departments,
    get_creatable_roles,
    get_dashboard_endpoint_for_role,
    get_dashboard_route_for_role,
    get_role_permissions,
    has_permission,
    is_admin_role,
    is_legacy_admin,
    is_role_allowed,
    is_super_admin,
    is_valid_role,
    normalize_department,
    normalize_role,
)


class TestRbacPermissionsIsolated(unittest.TestCase):
    """Pure isolated verification of Phase 1 central RBAC foundation."""

    def test_01_canonical_roles_exact_definition_and_invalid_rejection(self) -> None:
        """Exact 10 canonical roles are defined and non-canonical names (incl. field_admin) are rejected."""
        expected = {
            "super_admin",
            "admin",
            "waste_admin",
            "field_ops_admin",
            "fleet_admin",
            "complaint_admin",
            "staff",
            "citizen",
            "shopkeeper",
            "resident",
        }
        self.assertEqual(len(CANONICAL_ROLES), 10)
        self.assertEqual(VALID_ROLE_SET, expected)
        self.assertNotIn("field_admin", VALID_ROLE_SET)
        self.assertFalse(is_valid_role("field_admin"))
        self.assertIsNone(normalize_role("field_admin"))
        self.assertFalse(is_valid_role(""))
        self.assertFalse(is_valid_role(None))
        self.assertFalse(is_valid_role(123))

        self.assertEqual(normalize_role("  SUPER_ADMIN  "), ROLE_SUPER_ADMIN)
        self.assertEqual(normalize_role("Field_Ops_Admin"), ROLE_FIELD_OPS_ADMIN)

        self.assertEqual(
            DEPARTMENT_ADMIN_ROLES,
            {ROLE_WASTE_ADMIN, ROLE_FIELD_OPS_ADMIN, ROLE_FLEET_ADMIN, ROLE_COMPLAINT_ADMIN},
        )
        self.assertEqual(PUBLIC_ROLES, {ROLE_CITIZEN, ROLE_SHOPKEEPER, ROLE_RESIDENT})
        self.assertEqual(
            ADMIN_PANEL_ROLES,
            {
                ROLE_SUPER_ADMIN,
                ROLE_LEGACY_ADMIN,
                ROLE_WASTE_ADMIN,
                ROLE_FIELD_OPS_ADMIN,
                ROLE_FLEET_ADMIN,
                ROLE_COMPLAINT_ADMIN,
            },
        )
        self.assertEqual(PRIVILEGED_ROLES, ADMIN_PANEL_ROLES | {ROLE_STAFF})

    def test_02_admin_and_public_role_classification(self) -> None:
        """Admin roles, staff, and public roles classify strictly without leakage."""
        for role in ADMIN_PANEL_ROLES:
            self.assertTrue(is_admin_role(role), msg=f"Expected admin panel role: {role}")

        for role in (ROLE_STAFF, ROLE_CITIZEN, ROLE_SHOPKEEPER, ROLE_RESIDENT, "field_admin", None):
            self.assertFalse(is_admin_role(role), msg=f"Expected non-admin role: {role!r}")

    def test_03_department_permission_boundaries(self) -> None:
        """Super Admin spans all admin departments; each dept admin is isolated to its own department."""
        for dept in ALL_ADMIN_DEPARTMENTS:
            self.assertTrue(can_access_department(ROLE_SUPER_ADMIN, dept))
        for dept in OPERATIONAL_DEPARTMENTS:
            self.assertTrue(can_access_department(ROLE_SUPER_ADMIN, dept))

        dept_matrix = {
            ROLE_WASTE_ADMIN: DEPT_WASTE_MANAGEMENT,
            ROLE_FIELD_OPS_ADMIN: DEPT_FIELD_OPERATIONS,
            ROLE_FLEET_ADMIN: DEPT_FLEET_MANAGEMENT,
            ROLE_COMPLAINT_ADMIN: DEPT_COMPLAINT_MANAGEMENT,
            ROLE_LEGACY_ADMIN: DEPT_LEGACY_ADMIN,
        }
        for role, owned_dept in dept_matrix.items():
            self.assertEqual(get_accessible_departments(role), frozenset({owned_dept}))
            for target_dept in ALL_ADMIN_DEPARTMENTS:
                expected_allowed = target_dept == owned_dept
                self.assertEqual(
                    can_access_department(role, target_dept),
                    expected_allowed,
                    msg=f"Role {role} access to {target_dept} mismatch",
                )

        # Staff and public roles have zero admin department access
        for role in (ROLE_STAFF, ROLE_CITIZEN, ROLE_SHOPKEEPER, ROLE_RESIDENT):
            self.assertEqual(get_accessible_departments(role), frozenset())
            for dept in ALL_ADMIN_DEPARTMENTS:
                self.assertFalse(can_access_department(role, dept))

        # Department aliases normalize properly without creating forbidden roles
        self.assertEqual(normalize_department("waste"), DEPT_WASTE_MANAGEMENT)
        self.assertEqual(normalize_department("field_ops"), DEPT_FIELD_OPERATIONS)
        self.assertEqual(normalize_department("fleet"), DEPT_FLEET_MANAGEMENT)
        self.assertEqual(normalize_department("complaints"), DEPT_COMPLAINT_MANAGEMENT)
        self.assertTrue(can_access_department(ROLE_WASTE_ADMIN, "waste"))
        self.assertFalse(can_access_department(ROLE_WASTE_ADMIN, "fleet"))
        self.assertFalse(can_access_department(ROLE_SUPER_ADMIN, "nonexistent_dept"))

    def test_04_dashboard_access_and_route_mapping(self) -> None:
        """Dashboard paths/keys map strictly per role; public roles and staff cannot open admin dashboards."""
        self.assertEqual(get_dashboard_route_for_role(ROLE_SUPER_ADMIN), "/admin/super")
        self.assertEqual(get_dashboard_endpoint_for_role(ROLE_SUPER_ADMIN), "super_admin_dashboard")

        self.assertEqual(get_dashboard_route_for_role(ROLE_LEGACY_ADMIN), "/admin/portal")
        self.assertEqual(get_dashboard_endpoint_for_role(ROLE_LEGACY_ADMIN), "admin_portal")

        self.assertEqual(get_dashboard_route_for_role(ROLE_WASTE_ADMIN), "/admin/waste")
        self.assertEqual(get_dashboard_route_for_role(ROLE_FIELD_OPS_ADMIN), "/admin/field")
        self.assertEqual(get_dashboard_route_for_role(ROLE_FLEET_ADMIN), "/admin/fleet")
        self.assertEqual(get_dashboard_route_for_role(ROLE_COMPLAINT_ADMIN), "/admin/complaints")
        self.assertEqual(get_dashboard_route_for_role(ROLE_STAFF), "/staff/tasks")

        for pub_role in PUBLIC_ROLES:
            self.assertEqual(get_dashboard_route_for_role(pub_role), "/")
            self.assertEqual(get_dashboard_endpoint_for_role(pub_role), "dashboard")

        self.assertEqual(get_dashboard_route_for_role("unknown"), "/")
        self.assertEqual(get_dashboard_endpoint_for_role("unknown"), "dashboard")

        # Dashboard access matrix checks (by path and canonical key)
        self.assertTrue(can_access_dashboard(ROLE_SUPER_ADMIN, "/admin/super"))
        self.assertTrue(can_access_dashboard(ROLE_SUPER_ADMIN, "/admin/waste"))
        self.assertTrue(can_access_dashboard(ROLE_WASTE_ADMIN, "/admin/waste"))
        self.assertFalse(can_access_dashboard(ROLE_WASTE_ADMIN, "/admin/fleet"))
        self.assertFalse(can_access_dashboard(ROLE_FLEET_ADMIN, "/admin/complaints"))
        self.assertFalse(can_access_dashboard(ROLE_COMPLAINT_ADMIN, "/admin/field"))

        # Staff accesses staff_tasks only; never any admin dashboard
        self.assertTrue(can_access_dashboard(ROLE_STAFF, "staff_tasks"))
        self.assertTrue(can_access_dashboard(ROLE_STAFF, "/staff/tasks"))
        for admin_path in ("/admin/super", "/admin/portal", "/admin/waste", "/admin/field", "/admin/fleet", "/admin/complaints"):
            self.assertFalse(can_access_dashboard(ROLE_STAFF, admin_path))
            for pub_role in PUBLIC_ROLES:
                self.assertFalse(can_access_dashboard(pub_role, admin_path))
                self.assertFalse(can_access_dashboard(pub_role, "/staff/tasks"))

    def test_05_legacy_admin_separation_and_no_auto_promotion(self) -> None:
        """Legacy `admin` remains isolated from `super_admin` and is never auto-promoted."""
        self.assertTrue(is_legacy_admin(ROLE_LEGACY_ADMIN))
        self.assertFalse(is_super_admin(ROLE_LEGACY_ADMIN))
        self.assertTrue(is_super_admin(ROLE_SUPER_ADMIN))
        self.assertFalse(is_legacy_admin(ROLE_SUPER_ADMIN))

        # Explicit allowed-role checking never treats legacy `admin` as a wildcard
        self.assertFalse(is_role_allowed(ROLE_LEGACY_ADMIN, (ROLE_SUPER_ADMIN,)))
        self.assertFalse(is_role_allowed(ROLE_LEGACY_ADMIN, (ROLE_WASTE_ADMIN,)))
        self.assertTrue(is_role_allowed(ROLE_LEGACY_ADMIN, (ROLE_LEGACY_ADMIN,)))

        # Legacy admin retains legacy portal/operations, lacks super_admin dashboard & user governance
        self.assertTrue(can_access_dashboard(ROLE_LEGACY_ADMIN, "/admin/portal"))
        self.assertFalse(can_access_dashboard(ROLE_LEGACY_ADMIN, "/admin/super"))
        self.assertFalse(can_access_department(ROLE_LEGACY_ADMIN, DEPT_SUPER_ADMIN))
        self.assertFalse(can_manage_users(ROLE_LEGACY_ADMIN))
        self.assertTrue(has_permission(ROLE_LEGACY_ADMIN, "dashboard:legacy_admin"))
        self.assertFalse(has_permission(ROLE_LEGACY_ADMIN, "dashboard:super"))
        self.assertFalse(has_permission(ROLE_LEGACY_ADMIN, "users:manage"))

        # Existing legacy admin accounts cannot be promoted to super_admin via assignment helper
        self.assertFalse(
            can_assign_role(
                ROLE_SUPER_ADMIN,
                ROLE_SUPER_ADMIN,
                current_target_role=ROLE_LEGACY_ADMIN,
            )
        )
        self.assertFalse(can_assign_role(ROLE_LEGACY_ADMIN, ROLE_SUPER_ADMIN, current_target_role=ROLE_LEGACY_ADMIN))

    def test_06_super_admin_account_creation_and_governance(self) -> None:
        """Super Admin holds user governance and may create department admins and staff only."""
        self.assertTrue(can_manage_users(ROLE_SUPER_ADMIN))
        self.assertEqual(
            get_creatable_roles(ROLE_SUPER_ADMIN),
            DEPARTMENT_ADMIN_ROLES | {ROLE_STAFF},
        )

        for target in (
            ROLE_WASTE_ADMIN,
            ROLE_FIELD_OPS_ADMIN,
            ROLE_FLEET_ADMIN,
            ROLE_COMPLAINT_ADMIN,
            ROLE_STAFF,
        ):
            self.assertTrue(
                can_create_user(ROLE_SUPER_ADMIN, target),
                msg=f"super_admin should be allowed to create {target}",
            )

        # Cannot create non-canonical roles, legacy admin, or super_admin via standard factory
        for disallowed in ("field_admin", ROLE_SUPER_ADMIN, ROLE_LEGACY_ADMIN, "invalid", None):
            self.assertFalse(can_create_user(ROLE_SUPER_ADMIN, disallowed))

    def test_07_field_ops_admin_staff_only_creation(self) -> None:
        """Field Operations Admin may create `staff` only and lacks broader user/admin governance."""
        self.assertFalse(can_manage_users(ROLE_FIELD_OPS_ADMIN))
        self.assertEqual(get_creatable_roles(ROLE_FIELD_OPS_ADMIN), frozenset({ROLE_STAFF}))
        self.assertTrue(can_create_user(ROLE_FIELD_OPS_ADMIN, ROLE_STAFF))
        self.assertTrue(has_permission(ROLE_FIELD_OPS_ADMIN, "users:create_staff"))
        self.assertFalse(has_permission(ROLE_FIELD_OPS_ADMIN, "users:create_dept_admin"))

        for forbidden_target in (
            ROLE_SUPER_ADMIN,
            ROLE_LEGACY_ADMIN,
            ROLE_WASTE_ADMIN,
            ROLE_FIELD_OPS_ADMIN,
            ROLE_FLEET_ADMIN,
            ROLE_COMPLAINT_ADMIN,
            ROLE_CITIZEN,
            ROLE_SHOPKEEPER,
            ROLE_RESIDENT,
            "field_admin",
        ):
            self.assertFalse(
                can_create_user(ROLE_FIELD_OPS_ADMIN, forbidden_target),
                msg=f"field_ops_admin must NOT be allowed to create {forbidden_target}",
            )

    def test_08_denial_of_unauthorized_account_creation(self) -> None:
        """All other roles (legacy admin, waste/fleet/complaint admins, staff, public roles) cannot create accounts."""
        non_creators = (
            ROLE_LEGACY_ADMIN,
            ROLE_WASTE_ADMIN,
            ROLE_FLEET_ADMIN,
            ROLE_COMPLAINT_ADMIN,
            ROLE_STAFF,
            ROLE_CITIZEN,
            ROLE_SHOPKEEPER,
            ROLE_RESIDENT,
            "field_admin",
            "",
            None,
        )
        for actor in non_creators:
            self.assertFalse(can_manage_users(actor), msg=f"{actor!r} must not manage users")
            self.assertEqual(get_creatable_roles(actor), frozenset())
            for target in CANONICAL_ROLES:
                self.assertFalse(
                    can_create_user(actor, target),
                    msg=f"{actor!r} must not create {target}",
                )
                self.assertFalse(can_assign_role(actor, target))

    def test_09_explicit_permissions_and_isolation_checks(self) -> None:
        """Explicit permissions match department scope and public/invalid roles get zero permissions."""
        self.assertTrue(has_permission(ROLE_WASTE_ADMIN, "waste:record_rfid"))
        self.assertFalse(has_permission(ROLE_WASTE_ADMIN, "fleet:approve_area"))
        self.assertTrue(has_permission(ROLE_FLEET_ADMIN, "fleet:approve_area"))
        self.assertFalse(has_permission(ROLE_FLEET_ADMIN, "complaints:verify"))
        self.assertTrue(has_permission(ROLE_COMPLAINT_ADMIN, "complaints:verify"))
        self.assertFalse(has_permission(ROLE_COMPLAINT_ADMIN, "waste:record_weighbridge"))
        self.assertTrue(has_permission(ROLE_STAFF, "tasks:assigned_only"))
        self.assertFalse(has_permission(ROLE_STAFF, "tasks:view_all"))

        for role in (ROLE_CITIZEN, ROLE_SHOPKEEPER, ROLE_RESIDENT, "field_admin", None):
            self.assertEqual(get_role_permissions(role), frozenset())
            self.assertFalse(has_permission(role, "dashboard:super"))
            self.assertFalse(has_permission(role, ""))

    def test_10_module_purity_zero_db_flask_or_app_imports(self) -> None:
        """services/rbac_permissions.py remains pure Python with zero DB, Redis, Flask, or app imports."""
        module_path = os.path.join(PROJECT_ROOT, "services", "rbac_permissions.py")
        with open(module_path, "r", encoding="utf-8") as fh:
            source = fh.read()
        tree = ast.parse(source, filename=module_path)

        imported_roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_roots.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_roots.add(node.module.split(".")[0])

        forbidden = {"mysql", "redis", "flask", "app", "database", "sqlite3"}
        self.assertEqual(imported_roots & forbidden, set())


if __name__ == "__main__":
    unittest.main()
