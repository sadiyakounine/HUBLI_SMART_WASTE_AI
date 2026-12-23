# ==============================================================================
# Hubballi Smart Waste AI — Central RBAC Permissions & Department Policy Module
# Pure-Python, database-independent role, department, dashboard, and user-creation
# authorization policy definitions.
# ==============================================================================

"""
Central Role-Based Access Control (RBAC) policy foundation for Hubballi Smart Waste AI.

Policy invariants:
1. Canonical roles are fixed to exactly the 10 approved platform roles:
   super_admin, admin, waste_admin, field_ops_admin, fleet_admin,
   complaint_admin, staff, citizen, shopkeeper, resident.
2. Existing legacy `admin` remains separate from `super_admin` and is NEVER
   automatically promoted to `super_admin` or granted cross-department governance.
3. `super_admin` holds cross-department administrative visibility and authorized
   user/role governance (creating department admins and field staff).
4. `field_ops_admin` is scoped to Field Operations and may create `staff` accounts only.
5. `waste_admin`, `fleet_admin`, and `complaint_admin` are strictly isolated to
   their respective departments and cannot create accounts.
6. `staff` retains assigned-task execution permissions only.
7. Public roles (`citizen`, `shopkeeper`, `resident`) have zero administrative access;
   public self-registration remains `citizen`-only outside privileged creation flows.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import FrozenSet, Iterable, Mapping, Optional, Tuple

# ------------------------------------------------------------------------------
# 1. CANONICAL ROLES
# ------------------------------------------------------------------------------
ROLE_SUPER_ADMIN = "super_admin"
ROLE_LEGACY_ADMIN = "admin"
ROLE_WASTE_ADMIN = "waste_admin"
ROLE_FIELD_OPS_ADMIN = "field_ops_admin"
ROLE_FLEET_ADMIN = "fleet_admin"
ROLE_COMPLAINT_ADMIN = "complaint_admin"
ROLE_STAFF = "staff"
ROLE_CITIZEN = "citizen"
ROLE_SHOPKEEPER = "shopkeeper"
ROLE_RESIDENT = "resident"

CANONICAL_ROLES: Tuple[str, ...] = (
    ROLE_SUPER_ADMIN,
    ROLE_LEGACY_ADMIN,
    ROLE_WASTE_ADMIN,
    ROLE_FIELD_OPS_ADMIN,
    ROLE_FLEET_ADMIN,
    ROLE_COMPLAINT_ADMIN,
    ROLE_STAFF,
    ROLE_CITIZEN,
    ROLE_SHOPKEEPER,
    ROLE_RESIDENT,
)

VALID_ROLE_SET: FrozenSet[str] = frozenset(CANONICAL_ROLES)

DEPARTMENT_ADMIN_ROLES: FrozenSet[str] = frozenset({
    ROLE_WASTE_ADMIN,
    ROLE_FIELD_OPS_ADMIN,
    ROLE_FLEET_ADMIN,
    ROLE_COMPLAINT_ADMIN,
})

ADMIN_PANEL_ROLES: FrozenSet[str] = (
    frozenset({ROLE_SUPER_ADMIN, ROLE_LEGACY_ADMIN}) | DEPARTMENT_ADMIN_ROLES
)

PRIVILEGED_ROLES: FrozenSet[str] = ADMIN_PANEL_ROLES | frozenset({ROLE_STAFF})

PUBLIC_ROLES: FrozenSet[str] = frozenset({
    ROLE_CITIZEN,
    ROLE_SHOPKEEPER,
    ROLE_RESIDENT,
})

# ------------------------------------------------------------------------------
# 2. CANONICAL DEPARTMENTS & DASHBOARD ROUTE MAPPING
# ------------------------------------------------------------------------------
DEPT_SUPER_ADMIN = "super_admin"
DEPT_LEGACY_ADMIN = "legacy_admin"
DEPT_WASTE_MANAGEMENT = "waste_management"
DEPT_FIELD_OPERATIONS = "field_operations"
DEPT_FLEET_MANAGEMENT = "fleet_management"
DEPT_COMPLAINT_MANAGEMENT = "complaint_management"

OPERATIONAL_DEPARTMENTS: FrozenSet[str] = frozenset({
    DEPT_WASTE_MANAGEMENT,
    DEPT_FIELD_OPERATIONS,
    DEPT_FLEET_MANAGEMENT,
    DEPT_COMPLAINT_MANAGEMENT,
})

ALL_ADMIN_DEPARTMENTS: FrozenSet[str] = OPERATIONAL_DEPARTMENTS | frozenset({
    DEPT_SUPER_ADMIN,
    DEPT_LEGACY_ADMIN,
})

_DEPARTMENT_ALIASES: Mapping[str, str] = MappingProxyType({
    "super_admin": DEPT_SUPER_ADMIN,
    "super": DEPT_SUPER_ADMIN,
    "governance": DEPT_SUPER_ADMIN,
    "legacy_admin": DEPT_LEGACY_ADMIN,
    "legacy": DEPT_LEGACY_ADMIN,
    "admin": DEPT_LEGACY_ADMIN,
    "waste_management": DEPT_WASTE_MANAGEMENT,
    "waste": DEPT_WASTE_MANAGEMENT,
    "field_operations": DEPT_FIELD_OPERATIONS,
    "field_ops": DEPT_FIELD_OPERATIONS,
    "field": DEPT_FIELD_OPERATIONS,
    "fleet_management": DEPT_FLEET_MANAGEMENT,
    "fleet": DEPT_FLEET_MANAGEMENT,
    "complaint_management": DEPT_COMPLAINT_MANAGEMENT,
    "complaints": DEPT_COMPLAINT_MANAGEMENT,
    "complaint": DEPT_COMPLAINT_MANAGEMENT,
})

DEPARTMENT_DEFINITIONS: Mapping[str, Mapping[str, str]] = MappingProxyType({
    DEPT_SUPER_ADMIN: MappingProxyType({
        "label": "Super Admin Governance",
        "dashboard_endpoint": "super_admin_dashboard",
        "dashboard_path": "/admin/super",
    }),
    DEPT_LEGACY_ADMIN: MappingProxyType({
        "label": "Legacy HDMC Admin Portal",
        "dashboard_endpoint": "admin_portal",
        "dashboard_path": "/admin/portal",
    }),
    DEPT_WASTE_MANAGEMENT: MappingProxyType({
        "label": "Waste Management",
        "dashboard_endpoint": "waste_admin_dashboard",
        "dashboard_path": "/admin/waste",
    }),
    DEPT_FIELD_OPERATIONS: MappingProxyType({
        "label": "Field Operations",
        "dashboard_endpoint": "field_ops_admin_dashboard",
        "dashboard_path": "/admin/field",
    }),
    DEPT_FLEET_MANAGEMENT: MappingProxyType({
        "label": "Fleet Management",
        "dashboard_endpoint": "fleet_admin_dashboard",
        "dashboard_path": "/admin/fleet",
    }),
    DEPT_COMPLAINT_MANAGEMENT: MappingProxyType({
        "label": "Complaint Management",
        "dashboard_endpoint": "complaint_admin_dashboard",
        "dashboard_path": "/admin/complaints",
    }),
})

ROLE_DASHBOARD_ROUTES: Mapping[str, Mapping[str, Optional[str]]] = MappingProxyType({
    ROLE_SUPER_ADMIN: MappingProxyType({
        "endpoint": "super_admin_dashboard",
        "path": "/admin/super",
        "department": DEPT_SUPER_ADMIN,
    }),
    ROLE_LEGACY_ADMIN: MappingProxyType({
        "endpoint": "admin_portal",
        "path": "/admin/portal",
        "department": DEPT_LEGACY_ADMIN,
    }),
    ROLE_WASTE_ADMIN: MappingProxyType({
        "endpoint": "waste_admin_dashboard",
        "path": "/admin/waste",
        "department": DEPT_WASTE_MANAGEMENT,
    }),
    ROLE_FIELD_OPS_ADMIN: MappingProxyType({
        "endpoint": "field_ops_admin_dashboard",
        "path": "/admin/field",
        "department": DEPT_FIELD_OPERATIONS,
    }),
    ROLE_FLEET_ADMIN: MappingProxyType({
        "endpoint": "fleet_admin_dashboard",
        "path": "/admin/fleet",
        "department": DEPT_FLEET_MANAGEMENT,
    }),
    ROLE_COMPLAINT_ADMIN: MappingProxyType({
        "endpoint": "complaint_admin_dashboard",
        "path": "/admin/complaints",
        "department": DEPT_COMPLAINT_MANAGEMENT,
    }),
    ROLE_STAFF: MappingProxyType({
        "endpoint": "staff_tasks",
        "path": "/staff/tasks",
        "department": None,
    }),
    ROLE_CITIZEN: MappingProxyType({
        "endpoint": "dashboard",
        "path": "/",
        "department": None,
    }),
    ROLE_SHOPKEEPER: MappingProxyType({
        "endpoint": "dashboard",
        "path": "/",
        "department": None,
    }),
    ROLE_RESIDENT: MappingProxyType({
        "endpoint": "dashboard",
        "path": "/",
        "department": None,
    }),
})

# ------------------------------------------------------------------------------
# 3. EXPLICIT DEPARTMENT, PERMISSION & USER-CREATION MATRICES
# ------------------------------------------------------------------------------
DEPARTMENT_ACCESS_MATRIX: Mapping[str, FrozenSet[str]] = MappingProxyType({
    ROLE_SUPER_ADMIN: ALL_ADMIN_DEPARTMENTS,
    ROLE_LEGACY_ADMIN: frozenset({DEPT_LEGACY_ADMIN}),
    ROLE_WASTE_ADMIN: frozenset({DEPT_WASTE_MANAGEMENT}),
    ROLE_FIELD_OPS_ADMIN: frozenset({DEPT_FIELD_OPERATIONS}),
    ROLE_FLEET_ADMIN: frozenset({DEPT_FLEET_MANAGEMENT}),
    ROLE_COMPLAINT_ADMIN: frozenset({DEPT_COMPLAINT_MANAGEMENT}),
    ROLE_STAFF: frozenset(),
    ROLE_CITIZEN: frozenset(),
    ROLE_SHOPKEEPER: frozenset(),
    ROLE_RESIDENT: frozenset(),
})

DASHBOARD_ACCESS_MATRIX: Mapping[str, FrozenSet[str]] = MappingProxyType({
    ROLE_SUPER_ADMIN: ALL_ADMIN_DEPARTMENTS | frozenset({"staff_tasks"}),
    ROLE_LEGACY_ADMIN: frozenset({DEPT_LEGACY_ADMIN, "staff_tasks"}),
    ROLE_WASTE_ADMIN: frozenset({DEPT_WASTE_MANAGEMENT}),
    ROLE_FIELD_OPS_ADMIN: frozenset({DEPT_FIELD_OPERATIONS, "staff_tasks"}),
    ROLE_FLEET_ADMIN: frozenset({DEPT_FLEET_MANAGEMENT}),
    ROLE_COMPLAINT_ADMIN: frozenset({DEPT_COMPLAINT_MANAGEMENT}),
    ROLE_STAFF: frozenset({"staff_tasks"}),
    ROLE_CITIZEN: frozenset(),
    ROLE_SHOPKEEPER: frozenset(),
    ROLE_RESIDENT: frozenset(),
})

ROLE_CREATABLE_ROLES: Mapping[str, FrozenSet[str]] = MappingProxyType({
    ROLE_SUPER_ADMIN: DEPARTMENT_ADMIN_ROLES | frozenset({ROLE_STAFF}),
    ROLE_FIELD_OPS_ADMIN: frozenset({ROLE_STAFF}),
    ROLE_LEGACY_ADMIN: frozenset(),
    ROLE_WASTE_ADMIN: frozenset(),
    ROLE_FLEET_ADMIN: frozenset(),
    ROLE_COMPLAINT_ADMIN: frozenset(),
    ROLE_STAFF: frozenset(),
    ROLE_CITIZEN: frozenset(),
    ROLE_SHOPKEEPER: frozenset(),
    ROLE_RESIDENT: frozenset(),
})

_WASTE_PERMISSIONS: FrozenSet[str] = frozenset({
    "dashboard:waste",
    "waste:view_bins",
    "waste:view_rfid",
    "waste:record_rfid",
    "waste:view_quantity",
    "waste:record_weighbridge",
    "waste:view_segregation",
})

_FIELD_OPS_PERMISSIONS: FrozenSet[str] = frozenset({
    "dashboard:field_ops",
    "tasks:view_all",
    "tasks:reassign",
    "tasks:manage_assigned",
    "drainage:update_status",
    "monitoring:ack_alert",
    "monitoring:resolve_alert",
    "cctv:review_events",
    "users:create_staff",
})

_FLEET_PERMISSIONS: FrozenSet[str] = frozenset({
    "dashboard:fleet",
    "fleet:view_vehicles",
    "fleet:view_replay",
    "fleet:approve_area",
    "fleet:reject_area",
    "fleet:view_pending_areas",
    "routes:optimize",
})

_COMPLAINT_PERMISSIONS: FrozenSet[str] = frozenset({
    "dashboard:complaint",
    "complaints:view_all",
    "complaints:verify",
    "complaints:assign",
    "complaints:export_csv",
    "complaints:view_feedback",
    "violations:view",
})

_SUPER_ADMIN_GOVERNANCE_PERMISSIONS: FrozenSet[str] = frozenset({
    "dashboard:super",
    "dashboard:legacy_admin",
    "users:manage",
    "users:view",
    "users:create_dept_admin",
    "users:create_staff",
    "users:assign_role",
    "audit:view",
    "backup:trigger",
    "webauthn:admin_manage",
})

ROLE_PERMISSIONS: Mapping[str, FrozenSet[str]] = MappingProxyType({
    ROLE_SUPER_ADMIN: (
        _SUPER_ADMIN_GOVERNANCE_PERMISSIONS
        | _WASTE_PERMISSIONS
        | _FIELD_OPS_PERMISSIONS
        | _FLEET_PERMISSIONS
        | _COMPLAINT_PERMISSIONS
    ),
    ROLE_LEGACY_ADMIN: frozenset({
        "dashboard:legacy_admin",
        "complaints:view_all",
        "complaints:verify",
        "complaints:assign",
        "complaints:export_csv",
        "tasks:view_all",
        "tasks:manage_assigned",
        "drainage:update_status",
        "monitoring:ack_alert",
        "monitoring:resolve_alert",
        "cctv:review_events",
        "fleet:approve_area",
        "fleet:reject_area",
        "fleet:view_pending_areas",
        "audit:view",
        "backup:trigger",
        "webauthn:admin_manage",
    }),
    ROLE_WASTE_ADMIN: _WASTE_PERMISSIONS,
    ROLE_FIELD_OPS_ADMIN: _FIELD_OPS_PERMISSIONS,
    ROLE_FLEET_ADMIN: _FLEET_PERMISSIONS,
    ROLE_COMPLAINT_ADMIN: _COMPLAINT_PERMISSIONS,
    ROLE_STAFF: frozenset({
        "tasks:assigned_only",
        "drainage:update_status",
        "monitoring:ack_alert",
        "monitoring:resolve_alert",
        "cctv:review_events",
    }),
    ROLE_CITIZEN: frozenset(),
    ROLE_SHOPKEEPER: frozenset(),
    ROLE_RESIDENT: frozenset(),
})

# ------------------------------------------------------------------------------
# 4. PURE PERMISSION HELPERS
# ------------------------------------------------------------------------------
def normalize_role(role: object) -> Optional[str]:
    """Return canonical lowercase role string when valid, otherwise None."""
    if not isinstance(role, str):
        return None
    cleaned = role.strip().lower()
    return cleaned if cleaned in VALID_ROLE_SET else None


def is_valid_role(role: object) -> bool:
    """Return True only when `role` is one of the 10 canonical platform roles."""
    return normalize_role(role) is not None


def normalize_department(department: object) -> Optional[str]:
    """Normalize a department identifier or alias to a canonical department key."""
    if not isinstance(department, str):
        return None
    cleaned = department.strip().lower()
    return _DEPARTMENT_ALIASES.get(cleaned)


def is_admin_role(role: object) -> bool:
    """Return True if `role` belongs to any administrative panel role."""
    norm = normalize_role(role)
    return bool(norm and norm in ADMIN_PANEL_ROLES)


def is_super_admin(role: object) -> bool:
    """Return True strictly for the `super_admin` role (never legacy `admin`)."""
    return normalize_role(role) == ROLE_SUPER_ADMIN


def is_legacy_admin(role: object) -> bool:
    """Return True strictly for the legacy `admin` role."""
    return normalize_role(role) == ROLE_LEGACY_ADMIN


def is_role_allowed(role: object, allowed_roles: Iterable[str]) -> bool:
    """
    Strictly check whether `role` appears in `allowed_roles`.
    Never grants an implicit wildcard to legacy `admin`.
    """
    norm = normalize_role(role)
    if norm is None:
        return False
    allowed_set = {normalize_role(r) for r in allowed_roles}
    allowed_set.discard(None)
    return norm in allowed_set


def get_role_permissions(role: object) -> FrozenSet[str]:
    """Return explicit immutable permission set for `role` (empty if invalid)."""
    norm = normalize_role(role)
    if norm is None:
        return frozenset()
    return ROLE_PERMISSIONS.get(norm, frozenset())


def has_permission(role: object, permission: object) -> bool:
    """Return True if canonical `role` explicitly grants `permission`."""
    if not isinstance(permission, str) or not permission.strip():
        return False
    return permission.strip() in get_role_permissions(role)


def get_accessible_departments(role: object) -> FrozenSet[str]:
    """Return immutable set of admin departments accessible to `role`."""
    norm = normalize_role(role)
    if norm is None:
        return frozenset()
    return DEPARTMENT_ACCESS_MATRIX.get(norm, frozenset())


def can_access_department(role: object, department: object) -> bool:
    """
    Determine whether `role` may access the given administrative `department`.
    Legacy `admin` is confined to `legacy_admin` and is NOT granted `super_admin`
    or department-exclusive portals automatically.
    """
    norm_role = normalize_role(role)
    norm_dept = normalize_department(department)
    if norm_role is None or norm_dept is None:
        return False
    return norm_dept in get_accessible_departments(norm_role)


def can_access_dashboard(role: object, dashboard: object) -> bool:
    """
    Determine whether `role` may access a named dashboard or workstation.
    Accepts canonical department keys/aliases, `'staff_tasks'`, or dashboard paths.
    """
    norm_role = normalize_role(role)
    if norm_role is None or not isinstance(dashboard, str):
        return False
    cleaned = dashboard.strip().lower()
    if not cleaned:
        return False

    path_to_key = {
        "/admin/super": DEPT_SUPER_ADMIN,
        "/admin/portal": DEPT_LEGACY_ADMIN,
        "/admin/waste": DEPT_WASTE_MANAGEMENT,
        "/admin/field": DEPT_FIELD_OPERATIONS,
        "/admin/fleet": DEPT_FLEET_MANAGEMENT,
        "/admin/complaints": DEPT_COMPLAINT_MANAGEMENT,
        "/staff/tasks": "staff_tasks",
        "staff_tasks": "staff_tasks",
    }
    target_key = path_to_key.get(cleaned) or normalize_department(cleaned)
    if target_key is None:
        return False
    return target_key in DASHBOARD_ACCESS_MATRIX.get(norm_role, frozenset())


def can_manage_users(role: object) -> bool:
    """
    Return True only for roles authorized to perform user and role governance
    (`super_admin` only). `field_ops_admin` has staff creation only, not full governance.
    """
    return normalize_role(role) == ROLE_SUPER_ADMIN


def get_creatable_roles(actor_role: object) -> FrozenSet[str]:
    """Return immutable set of privileged/operational roles `actor_role` may create."""
    norm = normalize_role(actor_role)
    if norm is None:
        return frozenset()
    return ROLE_CREATABLE_ROLES.get(norm, frozenset())


def can_create_user(actor_role: object, target_role: object) -> bool:
    """
    Enforce policy-compliant account creation permissions:
    - `super_admin`: may create department administrators (`waste_admin`,
      `field_ops_admin`, `fleet_admin`, `complaint_admin`) and `staff`.
    - `field_ops_admin`: may create `staff` only.
    - Legacy `admin`, other department admins, `staff`, and public roles:
      cannot create any privileged or operational accounts.
    (Public citizen self-registration remains `citizen`-only outside this helper.)
    """
    norm_actor = normalize_role(actor_role)
    norm_target = normalize_role(target_role)
    if norm_actor is None or norm_target is None:
        return False
    return norm_target in get_creatable_roles(norm_actor)


def can_assign_role(
    actor_role: object,
    target_role: object,
    current_target_role: object = None,
) -> bool:
    """
    Validate role assignment / update governance:
    - Only `super_admin` may perform role assignment changes (`can_manage_users`).
    - Existing legacy `admin` accounts MUST NEVER be promoted automatically or via
      standard assignment into `super_admin`.
    """
    if not can_manage_users(actor_role):
        return False
    norm_target = normalize_role(target_role)
    if norm_target is None:
        return False
    if current_target_role is not None:
        norm_current = normalize_role(current_target_role)
        if norm_current == ROLE_LEGACY_ADMIN and norm_target == ROLE_SUPER_ADMIN:
            return False
    return norm_target in get_creatable_roles(actor_role)


def get_dashboard_route_for_role(role: object) -> str:
    """Return default dashboard URL path for `role`, falling back to `/`."""
    norm = normalize_role(role)
    if norm is None:
        return "/"
    return str(ROLE_DASHBOARD_ROUTES[norm]["path"] or "/")


def get_dashboard_endpoint_for_role(role: object) -> str:
    """Return default Flask endpoint name for `role`, falling back to `'dashboard'`."""
    norm = normalize_role(role)
    if norm is None:
        return "dashboard"
    return str(ROLE_DASHBOARD_ROUTES[norm]["endpoint"] or "dashboard")
