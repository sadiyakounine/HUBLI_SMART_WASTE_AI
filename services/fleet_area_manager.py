# ==============================================================================
# Hubballi Smart Waste AI — Collection Fleet Area Management Service
# Scope: Hubballi Urban Limits Only (Dharwad Strictly Excluded)
# Role-Garded Area Registration: User Submission (Pending) -> Admin Approval
# ==============================================================================

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from services.hubballi_localities import (
    HUBBALLI_LOCALITIES,
    is_dharwad_locality,
)

logger = logging.getLogger("HubliSmartWaste.FleetAreaManager")


class FleetAreaManager:
    """
    Thread-safe area management service for Hubballi Collection Fleet.
    Enforces Hubballi boundaries, Dharwad exclusions, duplicate prevention,
    and role-gated admin approval workflows.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._custom_areas: Dict[str, Dict[str, Any]] = {}
        self._counter = 0

    def add_area(
        self,
        name: str,
        description: str = "",
        location_details: str = "",
        submitted_by: str = "citizen",
        is_admin: bool = False,
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """
        Registers or submits a new collection area for the fleet.
        - If is_admin=True: directly activated as 'Approved'.
        - If is_admin=False: submitted as 'Pending Approval' for admin review.
        """
        clean_name = (name or "").strip()
        clean_desc = (description or "").strip()
        clean_details = (location_details or "").strip()

        # 1. Required validation
        if not clean_name:
            return False, "Area name is required.", None

        if len(clean_name) < 2 or len(clean_name) > 100:
            return False, "Area name must be between 2 and 100 characters.", None

        # 2. Dharwad jurisdiction check (Area Name and Location Details)
        if is_dharwad_locality(clean_name) or "dharwad" in clean_name.lower():
            return (
                False,
                f"Rejected: '{clean_name}' belongs to Dharwad jurisdiction. "
                "The fleet service is strictly restricted to Hubballi urban limits.",
                None,
            )

        if clean_details and (is_dharwad_locality(clean_details) or "dharwad" in clean_details.lower()):
            return (
                False,
                f"Rejected: Landmark details refer to Dharwad jurisdiction. "
                "The fleet service is strictly restricted to Hubballi urban limits.",
                None,
            )

        with self._lock:
            # 3. Duplicate check against existing 40 catalogue localities and aliases
            catalogue_names = {loc["name"].lower() for loc in HUBBALLI_LOCALITIES}
            all_aliases = {
                alias.lower()
                for loc in HUBBALLI_LOCALITIES
                for alias in loc.get("aliases", [])
            }

            clean_lower = clean_name.lower()
            if clean_lower in catalogue_names or clean_lower in all_aliases:
                return (
                    False,
                    f"Duplicate Error: '{clean_name}' is already an existing Hubballi catalogue locality.",
                    None,
                )

            # 4. Duplicate check against registered/submitted custom areas (case-insensitive)
            for existing in self._custom_areas.values():
                if existing["name"].lower() == clean_lower:
                    if existing["status"] == "Approved":
                        return (
                            False,
                            f"Duplicate Error: An approved area named '{clean_name}' already exists in the collection fleet.",
                            None,
                        )
                    elif existing["status"] == "Pending Approval":
                        return (
                            False,
                            f"Duplicate Error: An area named '{clean_name}' has already been submitted and is currently pending admin approval.",
                            None,
                        )

            # 5. Create new area record
            self._counter += 1
            area_id = f"AREA-HBL-{self._counter:04d}"
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

            status = "Approved" if is_admin else "Pending Approval"
            record: Dict[str, Any] = {
                "area_id": area_id,
                "name": clean_name,
                "description": clean_desc,
                "location_details": clean_details,
                "status": status,
                "submitted_by": submitted_by or ("admin" if is_admin else "citizen"),
                "submitted_at": now_iso,
                "approved_by": submitted_by if is_admin else None,
                "approved_at": now_iso if is_admin else None,
                "rejection_reason": None,
                "is_approved": (status == "Approved"),
                "source": "Directly Added by Admin" if is_admin else "User-Submitted",
            }

            self._custom_areas[area_id] = record

            if is_admin:
                msg = f"Area '{clean_name}' added successfully and activated for the collection fleet."
            else:
                msg = (
                    f"Area '{clean_name}' submitted successfully. "
                    "It will appear in the active collection fleet and live monitoring once reviewed and approved by an administrator."
                )

            logger.info("Fleet area '%s' registered with status '%s' (ID: %s)", clean_name, status, area_id)
            return True, msg, record

    def approve_area(
        self, area_id: str, admin_username: str = "admin"
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Approves a pending user-submitted area."""
        with self._lock:
            record = self._custom_areas.get(area_id)
            if not record:
                return False, f"Area ID '{area_id}' not found.", None

            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            record["status"] = "Approved"
            record["is_approved"] = True
            record["approved_by"] = admin_username
            record["approved_at"] = now_iso
            record["rejection_reason"] = None

            logger.info("Area '%s' (%s) approved by '%s'", record["name"], area_id, admin_username)
            return True, f"Area '{record['name']}' approved successfully and activated in the collection fleet.", record

    def reject_area(
        self, area_id: str, admin_username: str = "admin", reason: str = ""
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Rejects a pending user-submitted area."""
        with self._lock:
            record = self._custom_areas.get(area_id)
            if not record:
                return False, f"Area ID '{area_id}' not found.", None

            record["status"] = "Rejected"
            record["is_approved"] = False
            record["rejection_reason"] = reason or "Rejected by administrator."

            logger.info("Area '%s' (%s) rejected by '%s'", record["name"], area_id, admin_username)
            return True, f"Area '{record['name']}' has been rejected.", record

    def get_area_by_id(self, area_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves a single custom area record by ID."""
        with self._lock:
            record = self._custom_areas.get(area_id)
            return dict(record) if record else None

    def get_approved_custom_areas(self) -> List[Dict[str, Any]]:
        """Returns all approved custom areas."""
        with self._lock:
            return [dict(a) for a in self._custom_areas.values() if a["status"] == "Approved"]

    def get_pending_areas(self) -> List[Dict[str, Any]]:
        """Returns all pending user-submitted areas awaiting admin review."""
        with self._lock:
            return [dict(a) for a in self._custom_areas.values() if a["status"] == "Pending Approval"]

    def get_all_custom_areas(self) -> List[Dict[str, Any]]:
        """Returns all custom areas regardless of status."""
        with self._lock:
            return [dict(a) for a in self._custom_areas.values()]

    def get_active_fleet_and_monitoring_areas(self) -> List[Dict[str, Any]]:
        """
        Returns combined active collection fleet areas:
        - All 40 canonical Hubballi catalogue localities (immutable, preserved).
        - Plus all user-added areas that have been Approved.
        """
        combined: List[Dict[str, Any]] = []

        # 1. Base 40 Catalogue Localities (always preserved)
        for loc in HUBBALLI_LOCALITIES:
            combined.append({
                "area_id": f"CAT-{loc['name'].replace(' ', '_')}",
                "name": loc["name"],
                "ward_no": loc.get("ward_no"),
                "locality_type": loc.get("locality_type", "Neighbourhood"),
                "category": loc.get("category", "Residential"),
                "lat": loc.get("lat"),
                "lng": loc.get("lng"),
                "source": "HDMC Catalogue Locality",
                "status": "Approved",
                "is_approved": True,
            })

        # 2. Approved Custom Areas
        with self._lock:
            for custom in self._custom_areas.values():
                if custom["status"] == "Approved":
                    combined.append({
                        "area_id": custom["area_id"],
                        "name": custom["name"],
                        "ward_no": None,
                        "locality_type": "User/Admin Added Locality",
                        "category": "Collection Fleet Area",
                        "description": custom.get("description", ""),
                        "location_details": custom.get("location_details", ""),
                        "lat": 15.3647,
                        "lng": 75.1240,
                        "source": custom.get("source", "Approved Locality"),
                        "status": "Approved",
                        "is_approved": True,
                    })

        return combined

    def reset(self) -> None:
        """Resets custom areas (used for isolated unit testing)."""
        with self._lock:
            self._custom_areas.clear()
            self._counter = 0


# Default global instance
fleet_area_manager = FleetAreaManager()
