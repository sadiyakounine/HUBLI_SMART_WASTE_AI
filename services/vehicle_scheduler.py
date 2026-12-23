# ==============================================================================
# Hubli Smart Waste AI — Garbage Vehicle Scheduling & Management Service
# Scope: Hubballi Urban Area Only (40 Canonical Localities; Dharwad Excluded)
# Approved Depots: CBT Central, Navanagar, Gabbur, Tarihal
# Delivery Channel: In-App Notifications Only (No External SMS Gateway)
# ==============================================================================

"""
Thread-safe, database-independent Garbage Vehicle Scheduling & Management Service.

Because the current MySQL schema (`database/schema.sql` and
`database/migration_complete.sql`) does not yet include `vehicle_schedules`,
`vehicle_collection_logs`, or `schedule_notifications` (see proposed DDL in
`database/migration_vehicle_scheduling_proposal.sql`), this service provides:

1. Full prototype schedule seeding across all 40 canonical Hubballi localities
   using simulated compactor vehicles (`KA-25-G-4401`..`KA-25-G-4404`),
   the 4 approved Hubballi depots, and seeded driver/staff identifiers.
2. Strict Hubballi-only validation (Dharwad explicitly rejected; uncatalogued
   non-Dharwad Hubballi localities labeled ``User-Submitted / Pending Verification``).
3. Duplicate and time-window conflict prevention per vehicle.
4. Schedule lifecycle operations (create, edit, pause, resume, cancel).
5. Driver daily route dashboard queries and assignment-restricted status updates
   (Pending / Completed / Missed with mandatory reason).
6. Admin missed-collection rescheduling with confirmed in-app citizen
   notifications (never claiming SMS delivery).
7. Citizen locality schedule lookup with strict separation between simulated
   prototype schedules and verified live GPS device telemetry.
8. Daily, weekly, 40-locality coverage, completed/missed, vehicle utilization,
   and driver assignment analytics.
"""

from __future__ import annotations

import copy
import re
import threading
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from services.hubballi_localities import (
    HUBBALLI_DEPOTS,
    HUBBALLI_LOCALITIES,
    get_hubballi_locality,
    is_dharwad_locality,
)

# ------------------------------------------------------------------------------
# CONSTANTS & CANONICAL ENUMERATIONS
# ------------------------------------------------------------------------------
WEEKDAY_CODES: Tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_WEEKDAY_ALIASES: Dict[str, str] = {
    "mon": "Mon",
    "monday": "Mon",
    "tue": "Tue",
    "tues": "Tue",
    "tuesday": "Tue",
    "wed": "Wed",
    "wednesday": "Wed",
    "thu": "Thu",
    "thur": "Thu",
    "thurs": "Thu",
    "thursday": "Thu",
    "fri": "Fri",
    "friday": "Fri",
    "sat": "Sat",
    "saturday": "Sat",
    "sun": "Sun",
    "sunday": "Sun",
}

APPROVED_SHIFTS: Tuple[str, ...] = ("Morning", "Evening")
APPROVED_SCHEDULE_STATUSES: Tuple[str, ...] = ("Active", "Paused", "Cancelled")
APPROVED_COLLECTION_STATUSES: Tuple[str, ...] = ("Pending", "Completed", "Missed", "Rescheduled")
DRIVER_UPDATE_STATUSES: Tuple[str, ...] = ("Completed", "Missed")

VERIFIED_LOCALITY_LABEL = "Canonical Hubballi"
UNVERIFIED_LOCALITY_LABEL = "User-Submitted / Pending Verification"

APPROVED_SCHEDULE_DEPOTS: Tuple[str, ...] = ("CBT Central", "Navanagar", "Gabbur", "Tarihal")
_DEPOT_ALIAS_MAP: Dict[str, str] = {
    "cbt central": "CBT Central",
    "cbt area": "CBT Central",
    "cbt": "CBT Central",
    "cbt / city bus terminal": "CBT Central",
    "navanagar": "Navanagar",
    "navanagar hdmc zonal yard": "Navanagar",
    "gabbur": "Gabbur",
    "gabbur solid waste yard": "Gabbur",
    "tarihal": "Tarihal",
}

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_VEHICLE_RE = re.compile(r"^[A-Z]{2}-\d{2}-[A-Z]{1,2}-\d{3,4}$")
_SAFE_LOCALITY_RE = re.compile(r"^[A-Za-z0-9\s,./()\-&]{3,100}$")
_DHARWAD_PIN_RE = re.compile(r"\b5800(0[1-9]|1[01])\b")

DEFAULT_SLOT_DURATION_MINUTES = 25
FRESH_LIVE_GPS_WINDOW_SECONDS = 900  # 15 minutes

DEFAULT_FLEET_ROSTER: Tuple[Dict[str, Any], ...] = (
    {
        "vehicle_id": 1,
        "vehicle_number": "KA-25-G-4401",
        "driver_name": "Basavaraj Hiremath",
        "driver_username": "staff_ramesh",
        "assigned_staff_id": 2,
        "driver_phone": "9845112233",
        "default_depot": "Navanagar",
        "capacity_tons": 3.0,
        "vehicle_type": "Compactor Truck",
        "is_simulated": True,
    },
    {
        "vehicle_id": 2,
        "vehicle_number": "KA-25-G-4402",
        "driver_name": "Somanna Lamani",
        "driver_username": "staff_manjunath",
        "assigned_staff_id": 3,
        "driver_phone": "9845223344",
        "default_depot": "CBT Central",
        "capacity_tons": 4.5,
        "vehicle_type": "Heavy Compactor",
        "is_simulated": True,
    },
    {
        "vehicle_id": 3,
        "vehicle_number": "KA-25-G-4403",
        "driver_name": "Irfan Sheikh",
        "driver_username": "staff_irfan",
        "assigned_staff_id": None,
        "driver_phone": "9845334455",
        "default_depot": "Gabbur",
        "capacity_tons": 3.0,
        "vehicle_type": "Auto Tipper",
        "is_simulated": True,
    },
    {
        "vehicle_id": 4,
        "vehicle_number": "KA-25-G-4404",
        "driver_name": "Anand Kulkarni",
        "driver_username": "staff_anand",
        "assigned_staff_id": None,
        "driver_phone": "9845445566",
        "default_depot": "Tarihal",
        "capacity_tons": 3.0,
        "vehicle_type": "Mini Compactor",
        "is_simulated": True,
    },
)


# ------------------------------------------------------------------------------
# VALIDATION & FORMATTING HELPERS
# ------------------------------------------------------------------------------

def mask_phone_number(phone: Any) -> str:
    """Mask phone numbers safely on public or unauthorized surfaces."""
    raw = str(phone or "").strip()
    if not raw:
        return "Protected"
    if len(raw) <= 4:
        return "****"
    return ("*" * max(4, len(raw) - 4)) + raw[-4:]


def _parse_iso_date(value: Any, field_name: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raw = str(value or "").strip()
    if not raw:
        raise ValueError(f"{field_name} is required (YYYY-MM-DD).")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name} '{raw}'. Use YYYY-MM-DD format.") from exc


def _parse_hhmm(value: Any, field_name: str) -> Tuple[str, int]:
    raw = str(value or "").strip()
    match = _TIME_RE.match(raw)
    if not match:
        raise ValueError(f"Invalid {field_name} '{raw}'. Use 24-hour HH:MM format (e.g., 08:00).")
    hh = int(match.group(1))
    mm = int(match.group(2))
    return f"{hh:02d}:{mm:02d}", (hh * 60) + mm


def _format_minutes_12h(hhmm: str) -> str:
    _, total_mins = _parse_hhmm(hhmm, "time")
    hh = total_mins // 60
    mm = total_mins % 60
    suffix = "AM" if hh < 12 else "PM"
    disp_hh = hh % 12
    if disp_hh == 0:
        disp_hh = 12
    return f"{disp_hh}:{mm:02d} {suffix}"


def _minutes_to_hhmm(total_mins: int) -> str:
    clamped = max(0, min(23 * 60 + 59, int(total_mins)))
    return f"{clamped // 60:02d}:{clamped % 60:02d}"


def normalize_collection_days(days_input: Any) -> Tuple[str, ...]:
    """Validate and canonically order Monday-Sunday day codes."""
    if isinstance(days_input, str):
        raw_items = [part.strip() for part in days_input.split(",") if part.strip()]
    elif isinstance(days_input, (list, tuple, set)):
        raw_items = [str(part or "").strip() for part in days_input if str(part or "").strip()]
    else:
        raise ValueError("Collection days must be provided as a list or comma-separated days (Mon-Sun).")

    if not raw_items:
        raise ValueError("Select at least one collection day (Monday to Sunday).")

    normalized = set()
    for token in raw_items:
        mapped = _WEEKDAY_ALIASES.get(token.lower())
        if mapped is None:
            raise ValueError(f"Invalid collection day '{token}'. Allowed values: Mon, Tue, Wed, Thu, Fri, Sat, Sun.")
        normalized.add(mapped)

    return tuple(day for day in WEEKDAY_CODES if day in normalized)


def normalize_depot(depot_name: Any) -> str:
    """Validate depot strictly against the 4 approved Hubballi depots."""
    raw = str(depot_name or "").strip()
    if not raw:
        raise ValueError("Depot selection is required (CBT Central, Navanagar, Gabbur, or Tarihal).")
    if is_dharwad_locality(raw) or "dharwad" in raw.lower():
        raise ValueError("Dharwad depots are strictly excluded. Select an approved Hubballi depot.")
    canonical = _DEPOT_ALIAS_MAP.get(raw.lower())
    if canonical is None:
        raise ValueError(
            f"Unsupported depot '{raw}'. Approved Hubballi depots are: {', '.join(APPROVED_SCHEDULE_DEPOTS)}."
        )
    return canonical


def validate_schedule_locality(locality_name: Any) -> Tuple[str, str, bool]:
    """
    Validate locality strictly for Hubballi Urban Area.
    - Rejects blank/invalid/Dharwad localities or Dharwad postal PINs.
    - Matches any of the 40 canonical Hubballi localities as `Canonical Hubballi`.
    - Marks uncatalogued non-Dharwad Hubballi areas as `User-Submitted / Pending Verification`.
    """
    raw = str(locality_name or "").strip()
    if not raw:
        raise ValueError("Collection locality is required.")
    if is_dharwad_locality(raw) or "dharwad" in raw.lower() or _DHARWAD_PIN_RE.search(raw):
        raise ValueError("Dharwad localities are strictly excluded from Hubballi Smart Waste AI.")

    canonical = get_hubballi_locality(raw)
    if canonical is not None:
        return canonical["name"], VERIFIED_LOCALITY_LABEL, True

    if not _SAFE_LOCALITY_RE.match(raw):
        raise ValueError("Locality name contains invalid characters or is shorter than 3 characters.")

    return raw, UNVERIFIED_LOCALITY_LABEL, False


def normalize_shift_and_times(
    shift_name: Any,
    expected_time: Any,
    window_end_time: Any = None,
) -> Tuple[str, str, str, int, int]:
    """Validate Morning/Evening shift and 24-hour HH:MM start/end collection window."""
    raw_shift = str(shift_name or "").strip().lower()
    if raw_shift == "morning":
        shift = "Morning"
    elif raw_shift == "evening":
        shift = "Evening"
    else:
        raise ValueError("Shift must be either 'Morning' or 'Evening'.")

    exp_str, start_mins = _parse_hhmm(expected_time, "expected collection time")
    if shift == "Morning" and not (5 * 60 <= start_mins <= 12 * 60 + 59):
        raise ValueError("Morning shift collection time must be between 05:00 and 12:59.")
    if shift == "Evening" and not (13 * 60 <= start_mins <= 22 * 60 + 30):
        raise ValueError("Evening shift collection time must be between 13:00 and 22:30.")

    if window_end_time is None or not str(window_end_time).strip():
        end_mins = start_mins + DEFAULT_SLOT_DURATION_MINUTES
        if shift == "Morning":
            end_mins = min(end_mins, 13 * 60)
        else:
            end_mins = min(end_mins, 23 * 60)
        end_str = _minutes_to_hhmm(end_mins)
    else:
        end_str, end_mins = _parse_hhmm(window_end_time, "window end time")
        if end_mins <= start_mins:
            raise ValueError("Collection window end time must be after expected collection time.")

    return shift, exp_str, end_str, start_mins, end_mins


def _weekday_code_for_date(target: date) -> str:
    return WEEKDAY_CODES[target.weekday()]


# ------------------------------------------------------------------------------
# SERVICE IMPLEMENTATION
# ------------------------------------------------------------------------------

class VehicleScheduleService:
    """Thread-safe in-memory manager for Hubballi vehicle collection schedules."""

    def __init__(
        self,
        fleet_roster: Optional[Sequence[Dict[str, Any]]] = None,
        seed_all_canonical: bool = True,
    ) -> None:
        self._lock = threading.RLock()
        self._fleet_roster: Dict[str, Dict[str, Any]] = {}
        roster_source = fleet_roster if fleet_roster is not None else DEFAULT_FLEET_ROSTER
        for item in roster_source:
            v_num = str(item.get("vehicle_number") or "").strip().upper()
            if not v_num:
                continue
            self._fleet_roster[v_num] = dict(item, vehicle_number=v_num)

        self._schedules: Dict[int, Dict[str, Any]] = {}
        self._next_schedule_id: int = 1
        # Keyed by (schedule_id, service_date_iso) -> collection status record
        self._collection_logs: Dict[Tuple[int, str], Dict[str, Any]] = {}
        self._next_log_id: int = 1
        # Persisted in-app notifications (explicit schedule changes, completions, announcements)
        self._notifications: List[Dict[str, Any]] = []
        self._next_notification_id: int = 1

        if seed_all_canonical:
            self._seed_canonical_hubballi_schedules()

    # ------------------------------------------------------------------
    # INITIAL PROTOTYPE SEEDING (40 CANONICAL HUBBALLI LOCALITIES)
    # ------------------------------------------------------------------
    def _seed_canonical_hubballi_schedules(self) -> None:
        """
        Populate clearly labeled simulated baseline schedules covering all
        40 canonical Hubballi localities without any vehicle slot conflicts.
        """
        vehicles = [self._fleet_roster[k] for k in sorted(self._fleet_roster.keys())]
        if not vehicles:
            return

        today = date.today()
        start_iso = (today - timedelta(days=30)).isoformat()
        end_iso = (today + timedelta(days=180)).isoformat()

        # Assign 10 localities per vehicle across 4 vehicles = 40 localities.
        # Group A (even index per vehicle): Mon,Wed,Fri,Sun Morning (staggered 35-min slots)
        # Group B (odd index per vehicle): Tue,Thu,Sat Morning (staggered 35-min slots)
        # No single vehicle ever runs overlapping windows on the same day.
        slot_times_a = ("06:30", "07:05", "07:40", "08:15", "08:50", "09:25")
        slot_times_b = ("06:30", "07:05", "07:40", "08:15", "08:50", "09:25")
        per_vehicle_a = {v["vehicle_number"]: 0 for v in vehicles}
        per_vehicle_b = {v["vehicle_number"]: 0 for v in vehicles}

        # Map each locality to nearest approved depot cleanly by rough sector or round-robin
        depot_cycle = APPROVED_SCHEDULE_DEPOTS

        for idx, loc in enumerate(HUBBALLI_LOCALITIES):
            v_idx = idx // 10
            if v_idx >= len(vehicles):
                v_idx = idx % len(vehicles)
            veh = vehicles[v_idx]
            v_num = veh["vehicle_number"]
            depot_name = veh.get("default_depot") or depot_cycle[v_idx % len(depot_cycle)]

            local_pos = idx % 10
            if local_pos < 5:
                days = ("Mon", "Wed", "Fri", "Sun")
                slot_idx = per_vehicle_a[v_num]
                per_vehicle_a[v_num] += 1
                expected_time = slot_times_a[slot_idx % len(slot_times_a)]
            else:
                days = ("Tue", "Thu", "Sat")
                slot_idx = per_vehicle_b[v_num]
                per_vehicle_b[v_num] += 1
                expected_time = slot_times_b[slot_idx % len(slot_times_b)]

            self.create_schedule(
                vehicle_number=v_num,
                driver_name=veh["driver_name"],
                driver_username=veh.get("driver_username"),
                assigned_staff_id=veh.get("assigned_staff_id"),
                depot_name=depot_name,
                locality=loc["name"],
                collection_days=days,
                shift="Morning",
                expected_time=expected_time,
                start_date=start_iso,
                end_date=end_iso,
                is_simulated=True,
                data_label="Simulated Schedule Prototype (Demonstration Data)",
                created_by="system_seed",
                check_conflicts=True,
            )

        # Add 2 clearly labeled Evening secondary high-volume market rounds
        # (non-conflicting evening windows demonstrating multiple vehicles per busy locality)
        secondary_evening = [
            ("KA-25-G-4402", "Chennamma Circle", ("Mon", "Wed", "Fri"), "17:00"),
            ("KA-25-G-4403", "Durgad Bail", ("Tue", "Thu", "Sat"), "17:30"),
        ]
        for v_num, loc_name, ev_days, ev_time in secondary_evening:
            if v_num in self._fleet_roster and get_hubballi_locality(loc_name):
                veh = self._fleet_roster[v_num]
                self.create_schedule(
                    vehicle_number=v_num,
                    driver_name=veh["driver_name"],
                    driver_username=veh.get("driver_username"),
                    assigned_staff_id=veh.get("assigned_staff_id"),
                    depot_name=veh.get("default_depot", "CBT Central"),
                    locality=loc_name,
                    collection_days=ev_days,
                    shift="Evening",
                    expected_time=ev_time,
                    start_date=start_iso,
                    end_date=end_iso,
                    is_simulated=True,
                    data_label="Simulated Schedule Prototype (Demonstration Data)",
                    created_by="system_seed",
                    check_conflicts=True,
                )

        # Seed a transparent simulated Missed -> Pending Reschedule sample for dashboard realism
        # without mutating live DB data.
        today_iso = today.isoformat()
        today_wd = _weekday_code_for_date(today)
        first_today = next(
            (
                s for s in self._schedules.values()
                if today_wd in s["collection_days"]
                and s["locality"] == "Keshwapur"
            ),
            next((s for s in self._schedules.values() if today_wd in s["collection_days"]), None),
        )
        if first_today is not None:
            self._collection_logs[(first_today["schedule_id"], today_iso)] = {
                "log_id": self._next_log_id,
                "schedule_id": first_today["schedule_id"],
                "schedule_code": first_today["schedule_code"],
                "service_date": today_iso,
                "locality": first_today["locality"],
                "vehicle_number": first_today["vehicle_number"],
                "assigned_staff_id": first_today["assigned_staff_id"],
                "driver_username": first_today["driver_username"],
                "driver_name": first_today["driver_name"],
                "collection_status": "Missed",
                "missed_reason": "Simulated Demo: Temporary road barricading for storm drain maintenance",
                "rescheduled_date": None,
                "rescheduled_time": None,
                "rescheduled_vehicle_number": None,
                "reschedule_notes": None,
                "updated_by_username": first_today["driver_username"],
                "is_simulated": True,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            self._next_log_id += 1

    # ------------------------------------------------------------------
    # INTERNAL HELPERS
    # ------------------------------------------------------------------
    def _resolve_vehicle(self, vehicle_number: Any) -> Dict[str, Any]:
        v_num = str(vehicle_number or "").strip().upper()
        if not v_num:
            raise ValueError("Vehicle selection is required.")
        if v_num in self._fleet_roster:
            return dict(self._fleet_roster[v_num])
        if not _VEHICLE_RE.match(v_num):
            raise ValueError(
                f"Invalid vehicle registration '{v_num}'. Select an active Hubballi fleet unit (e.g., KA-25-G-4401)."
            )
        return {
            "vehicle_id": None,
            "vehicle_number": v_num,
            "driver_name": "",
            "driver_username": None,
            "assigned_staff_id": None,
            "driver_phone": "",
            "default_depot": "CBT Central",
            "capacity_tons": 3.0,
            "vehicle_type": "Municipal Collection Unit",
            "is_simulated": True,
        }

    def _find_conflict(
        self,
        vehicle_number: str,
        locality: str,
        collection_days: Sequence[str],
        start_minutes: int,
        end_minutes: int,
        start_date_obj: date,
        end_date_obj: date,
        exclude_schedule_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Detect duplicate locality/time or overlapping vehicle schedule conflicts."""
        req_days = set(collection_days)
        for existing in self._schedules.values():
            if exclude_schedule_id is not None and existing["schedule_id"] == exclude_schedule_id:
                continue
            if existing["schedule_status"] != "Active":
                continue
            if existing["vehicle_number"] != vehicle_number:
                continue

            ex_start = date.fromisoformat(existing["start_date"])
            ex_end = date.fromisoformat(existing["end_date"])
            if not (start_date_obj <= ex_end and ex_start <= end_date_obj):
                continue

            overlap_days = req_days & set(existing["collection_days"])
            if not overlap_days:
                continue

            # Check overlapping time window
            _, ex_s_min = _parse_hhmm(existing["expected_time"], "existing start")
            _, ex_e_min = _parse_hhmm(existing["window_end_time"], "existing end")
            if start_minutes < ex_e_min and ex_s_min < end_minutes:
                return existing

            # Duplicate exact locality assignment for same vehicle on same day/shift
            if existing["locality"].lower() == locality.lower() and existing["expected_time"] == _minutes_to_hhmm(start_minutes):
                return existing

        return None

    def _sanitize_schedule_view(
        self,
        sched: Dict[str, Any],
        include_driver_contact: bool = False,
    ) -> Dict[str, Any]:
        out = copy.deepcopy(sched)
        out["expected_time_12h"] = _format_minutes_12h(out["expected_time"])
        out["days_display"] = ", ".join(out["collection_days"])
        if not include_driver_contact:
            out.pop("driver_phone", None)
        else:
            out["driver_phone"] = out.get("driver_phone") or ""
        return out

    def _add_notification(
        self,
        locality: str,
        notification_type: str,
        title: str,
        message: str,
        service_date: str,
        schedule_id: Optional[int] = None,
        created_by_role: Optional[str] = None,
        is_simulated: bool = True,
    ) -> Dict[str, Any]:
        item = {
            "notification_id": self._next_notification_id,
            "locality": locality,
            "schedule_id": schedule_id,
            "service_date": service_date,
            "notification_type": notification_type,
            "title": title,
            "message": message,
            "delivery_channel": "In-App Only",
            "sms_sent": False,
            "is_simulated": bool(is_simulated),
            "created_by_role": created_by_role or "system",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self._next_notification_id += 1
        self._notifications.insert(0, item)
        # Keep memory bounded in long runs
        if len(self._notifications) > 500:
            self._notifications = self._notifications[:500]
        return copy.deepcopy(item)

    # ------------------------------------------------------------------
    # FLEET & LOCALITY CATALOGUE ACCESSORS
    # ------------------------------------------------------------------
    def get_fleet_roster(self, include_contact: bool = False) -> List[Dict[str, Any]]:
        with self._lock:
            items = []
            for key in sorted(self._fleet_roster.keys()):
                row = copy.deepcopy(self._fleet_roster[key])
                if not include_contact:
                    row["driver_phone"] = mask_phone_number(row.get("driver_phone"))
                    row["is_masked"] = True
                else:
                    row["is_masked"] = False
                items.append(row)
            return items

    def get_canonical_locality_names(self) -> List[str]:
        return [loc["name"] for loc in HUBBALLI_LOCALITIES]

    # ------------------------------------------------------------------
    # ADMIN SCHEDULE CRUD & LIFECYCLE
    # ------------------------------------------------------------------
    def create_schedule(
        self,
        *,
        vehicle_number: Any,
        driver_name: Any,
        locality: Any,
        collection_days: Any,
        shift: Any,
        expected_time: Any,
        start_date: Any,
        end_date: Any,
        depot_name: Any = "CBT Central",
        window_end_time: Any = None,
        driver_username: Any = None,
        assigned_staff_id: Any = None,
        is_simulated: bool = True,
        data_label: str = "Admin Configured Schedule",
        created_by: str = "admin",
        check_conflicts: bool = True,
    ) -> Dict[str, Any]:
        with self._lock:
            veh = self._resolve_vehicle(vehicle_number)
            clean_driver = str(driver_name or veh.get("driver_name") or "").strip()
            if len(clean_driver) < 2:
                raise ValueError("Driver name is required (minimum 2 characters).")

            clean_driver_user = str(driver_username or veh.get("driver_username") or "").strip() or None
            staff_id_val = assigned_staff_id if assigned_staff_id is not None else veh.get("assigned_staff_id")
            if staff_id_val is not None and str(staff_id_val).strip() != "":
                try:
                    staff_id_val = int(staff_id_val)
                except (TypeError, ValueError) as exc:
                    raise ValueError("assigned_staff_id must be an integer.") from exc
            else:
                staff_id_val = None

            canon_depot = normalize_depot(depot_name or veh.get("default_depot") or "CBT Central")
            canon_locality, loc_status, is_verified_loc = validate_schedule_locality(locality)
            days_tuple = normalize_collection_days(collection_days)
            clean_shift, exp_str, end_str, start_mins, end_mins = normalize_shift_and_times(
                shift, expected_time, window_end_time
            )
            s_date = _parse_iso_date(start_date, "start_date")
            e_date = _parse_iso_date(end_date, "end_date")
            if e_date < s_date:
                raise ValueError("end_date cannot be earlier than start_date.")

            if check_conflicts:
                conflict = self._find_conflict(
                    vehicle_number=veh["vehicle_number"],
                    locality=canon_locality,
                    collection_days=days_tuple,
                    start_minutes=start_mins,
                    end_minutes=end_mins,
                    start_date_obj=s_date,
                    end_date_obj=e_date,
                )
                if conflict is not None:
                    raise ValueError(
                        f"Schedule conflict: Vehicle {veh['vehicle_number']} is already assigned to "
                        f"{conflict['locality']} ({conflict['schedule_code']}) at {conflict['expected_time']}–"
                        f"{conflict['window_end_time']} on overlapping days ({', '.join(conflict['collection_days'])})."
                    )

            sched_id = self._next_schedule_id
            self._next_schedule_id += 1
            now_iso = datetime.now(timezone.utc).isoformat()

            record: Dict[str, Any] = {
                "schedule_id": sched_id,
                "schedule_code": f"SCH-HBL-{sched_id:04d}",
                "vehicle_id": veh.get("vehicle_id"),
                "vehicle_number": veh["vehicle_number"],
                "driver_name": clean_driver,
                "driver_username": clean_driver_user,
                "assigned_staff_id": staff_id_val,
                "driver_phone": veh.get("driver_phone") or "",
                "depot_name": canon_depot,
                "locality": canon_locality,
                "locality_verification_status": loc_status,
                "is_verified_locality": is_verified_loc,
                "collection_days": list(days_tuple),
                "shift": clean_shift,
                "expected_time": exp_str,
                "window_end_time": end_str,
                "start_date": s_date.isoformat(),
                "end_date": e_date.isoformat(),
                "schedule_status": "Active",
                "is_simulated": bool(is_simulated),
                "data_label": str(data_label or "Admin Configured Schedule").strip(),
                "created_by": str(created_by or "admin").strip(),
                "created_at": now_iso,
                "updated_at": now_iso,
            }
            self._schedules[sched_id] = record
            return self._sanitize_schedule_view(record, include_driver_contact=False)

    def update_schedule(
        self,
        schedule_id: int,
        *,
        vehicle_number: Any = None,
        driver_name: Any = None,
        driver_username: Any = None,
        assigned_staff_id: Any = None,
        depot_name: Any = None,
        locality: Any = None,
        collection_days: Any = None,
        shift: Any = None,
        expected_time: Any = None,
        window_end_time: Any = None,
        start_date: Any = None,
        end_date: Any = None,
        updated_by: str = "admin",
        actor_role: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            existing = self._schedules.get(int(schedule_id))
            if existing is None:
                raise KeyError(f"Schedule #{schedule_id} not found.")
            if existing["schedule_status"] == "Cancelled":
                raise ValueError("Cancelled schedules cannot be edited. Create a new schedule instead.")

            veh = self._resolve_vehicle(vehicle_number if vehicle_number is not None else existing["vehicle_number"])
            clean_driver = str(
                driver_name if driver_name is not None else existing["driver_name"]
            ).strip()
            if len(clean_driver) < 2:
                raise ValueError("Driver name is required (minimum 2 characters).")

            clean_driver_user = (
                str(driver_username).strip() or None
                if driver_username is not None
                else (veh.get("driver_username") if vehicle_number is not None and driver_username is None else existing.get("driver_username"))
            )
            staff_id_val = (
                assigned_staff_id
                if assigned_staff_id is not None
                else existing.get("assigned_staff_id")
            )
            if staff_id_val is not None and str(staff_id_val).strip() != "":
                try:
                    staff_id_val = int(staff_id_val)
                except (TypeError, ValueError) as exc:
                    raise ValueError("assigned_staff_id must be an integer.") from exc
            else:
                staff_id_val = None

            canon_depot = normalize_depot(depot_name if depot_name is not None else existing["depot_name"])
            canon_locality, loc_status, is_verified_loc = validate_schedule_locality(
                locality if locality is not None else existing["locality"]
            )
            days_tuple = normalize_collection_days(
                collection_days if collection_days is not None else existing["collection_days"]
            )
            clean_shift, exp_str, end_str, start_mins, end_mins = normalize_shift_and_times(
                shift if shift is not None else existing["shift"],
                expected_time if expected_time is not None else existing["expected_time"],
                window_end_time,
            )
            s_date = _parse_iso_date(start_date if start_date is not None else existing["start_date"], "start_date")
            e_date = _parse_iso_date(end_date if end_date is not None else existing["end_date"], "end_date")
            if e_date < s_date:
                raise ValueError("end_date cannot be earlier than start_date.")

            if existing["schedule_status"] == "Active":
                conflict = self._find_conflict(
                    vehicle_number=veh["vehicle_number"],
                    locality=canon_locality,
                    collection_days=days_tuple,
                    start_minutes=start_mins,
                    end_minutes=end_mins,
                    start_date_obj=s_date,
                    end_date_obj=e_date,
                    exclude_schedule_id=existing["schedule_id"],
                )
                if conflict is not None:
                    raise ValueError(
                        f"Schedule conflict: Vehicle {veh['vehicle_number']} is already assigned to "
                        f"{conflict['locality']} ({conflict['schedule_code']}) at {conflict['expected_time']}–"
                        f"{conflict['window_end_time']}."
                    )

            time_or_days_changed = (
                exp_str != existing["expected_time"]
                or list(days_tuple) != list(existing["collection_days"])
                or canon_locality != existing["locality"]
            )

            existing.update({
                "vehicle_id": veh.get("vehicle_id"),
                "vehicle_number": veh["vehicle_number"],
                "driver_name": clean_driver,
                "driver_username": clean_driver_user,
                "assigned_staff_id": staff_id_val,
                "driver_phone": veh.get("driver_phone") or existing.get("driver_phone") or "",
                "depot_name": canon_depot,
                "locality": canon_locality,
                "locality_verification_status": loc_status,
                "is_verified_locality": is_verified_loc,
                "collection_days": list(days_tuple),
                "shift": clean_shift,
                "expected_time": exp_str,
                "window_end_time": end_str,
                "start_date": s_date.isoformat(),
                "end_date": e_date.isoformat(),
                "is_simulated": False if updated_by != "system_seed" else existing.get("is_simulated", True),
                "data_label": "Verified Admin Schedule Update" if updated_by != "system_seed" else existing["data_label"],
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })

            if time_or_days_changed:
                self._add_notification(
                    locality=canon_locality,
                    notification_type="ANNOUNCEMENT",
                    title=f"Schedule Updated for {canon_locality}",
                    message=(
                        f"Collection schedule {existing['schedule_code']} updated: "
                        f"Vehicle {veh['vehicle_number']} on {', '.join(days_tuple)} at {_format_minutes_12h(exp_str)} ({clean_shift})."
                    ),
                    service_date=date.today().isoformat(),
                    schedule_id=existing["schedule_id"],
                    created_by_role=actor_role or "admin",
                    is_simulated=False,
                )

            return self._sanitize_schedule_view(existing, include_driver_contact=False)

    def set_schedule_status(
        self,
        schedule_id: int,
        new_status: str,
        actor_username: str = "admin",
        actor_role: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            existing = self._schedules.get(int(schedule_id))
            if existing is None:
                raise KeyError(f"Schedule #{schedule_id} not found.")

            clean_status = str(new_status or "").strip().title()
            if clean_status not in APPROVED_SCHEDULE_STATUSES:
                raise ValueError(f"Invalid schedule status '{new_status}'. Allowed: Active, Paused, Cancelled.")

            if existing["schedule_status"] == "Cancelled" and clean_status != "Cancelled":
                raise ValueError("Cancelled schedules cannot be reactivated.")

            if clean_status == "Active" and existing["schedule_status"] == "Paused":
                _, start_mins = _parse_hhmm(existing["expected_time"], "expected_time")
                _, end_mins = _parse_hhmm(existing["window_end_time"], "window_end_time")
                conflict = self._find_conflict(
                    vehicle_number=existing["vehicle_number"],
                    locality=existing["locality"],
                    collection_days=existing["collection_days"],
                    start_minutes=start_mins,
                    end_minutes=end_mins,
                    start_date_obj=date.fromisoformat(existing["start_date"]),
                    end_date_obj=date.fromisoformat(existing["end_date"]),
                    exclude_schedule_id=existing["schedule_id"],
                )
                if conflict is not None:
                    raise ValueError(
                        f"Cannot resume schedule: Vehicle {existing['vehicle_number']} now conflicts with "
                        f"{conflict['schedule_code']} ({conflict['locality']})."
                    )

            existing["schedule_status"] = clean_status
            existing["updated_at"] = datetime.now(timezone.utc).isoformat()

            if clean_status in ("Paused", "Cancelled"):
                self._add_notification(
                    locality=existing["locality"],
                    notification_type="NOT_SCHEDULED_TODAY",
                    title=f"Collection Schedule {clean_status}: {existing['locality']}",
                    message=(
                        f"Garbage collection schedule {existing['schedule_code']} for {existing['locality']} "
                        f"has been marked {clean_status} by administration."
                    ),
                    service_date=date.today().isoformat(),
                    schedule_id=existing["schedule_id"],
                    created_by_role=actor_role or "admin",
                    is_simulated=False,
                )

            return self._sanitize_schedule_view(existing, include_driver_contact=False)

    def get_schedule(self, schedule_id: int, include_driver_contact: bool = False) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._schedules.get(int(schedule_id))
            if row is None:
                return None
            return self._sanitize_schedule_view(row, include_driver_contact=include_driver_contact)

    def list_schedules(
        self,
        *,
        locality: Optional[str] = None,
        vehicle_number: Optional[str] = None,
        status: Optional[str] = None,
        shift: Optional[str] = None,
        day: Optional[str] = None,
        include_driver_contact: bool = False,
    ) -> List[Dict[str, Any]]:
        with self._lock:
            norm_loc = locality.strip().lower() if locality else None
            norm_veh = vehicle_number.strip().upper() if vehicle_number else None
            norm_stat = status.strip().title() if status else None
            norm_shift = shift.strip().title() if shift else None
            norm_day = _WEEKDAY_ALIASES.get(day.strip().lower()) if day and day.strip() else None

            results = []
            for row in self._schedules.values():
                if norm_loc and norm_loc not in row["locality"].lower():
                    continue
                if norm_veh and row["vehicle_number"] != norm_veh:
                    continue
                if norm_stat and row["schedule_status"] != norm_stat:
                    continue
                if norm_shift and row["shift"] != norm_shift:
                    continue
                if norm_day and norm_day not in row["collection_days"]:
                    continue
                results.append(self._sanitize_schedule_view(row, include_driver_contact=include_driver_contact))

            results.sort(key=lambda item: (item["locality"], item["expected_time"], item["schedule_id"]))
            return results

    # ------------------------------------------------------------------
    # DRIVER ASSIGNMENT & EXECUTION WORKFLOW
    # ------------------------------------------------------------------
    @staticmethod
    def is_user_assigned_to_schedule(schedule: Dict[str, Any], user: Optional[Dict[str, Any]]) -> bool:
        """Verify whether `user` owns/drives the given schedule."""
        if not user or not schedule:
            return False
        uid = user.get("user_id")
        uname = str(user.get("username") or "").strip().lower()
        sched_uid = schedule.get("assigned_staff_id")
        sched_uname = str(schedule.get("driver_username") or "").strip().lower()

        if uname and sched_uname and uname == sched_uname:
            return True
        if uid is not None and sched_uid is not None:
            try:
                if int(uid) == int(sched_uid):
                    return True
            except (TypeError, ValueError):
                pass
        return False

    def get_driver_dashboard_data(
        self,
        *,
        user: Optional[Dict[str, Any]],
        target_date: Optional[Any] = None,
        view_all_drivers: bool = False,
    ) -> Dict[str, Any]:
        """Return today's driver route stops, timings, completed/pending/missed counts."""
        with self._lock:
            target = _parse_iso_date(target_date, "target_date") if target_date else date.today()
            target_iso = target.isoformat()
            weekday = _weekday_code_for_date(target)

            assigned_schedules: List[Dict[str, Any]] = []
            for row in self._schedules.values():
                if not view_all_drivers and not self.is_user_assigned_to_schedule(row, user):
                    continue
                if row["schedule_status"] != "Active":
                    continue
                s_date = date.fromisoformat(row["start_date"])
                e_date = date.fromisoformat(row["end_date"])
                if not (s_date <= target <= e_date):
                    continue
                if weekday not in row["collection_days"]:
                    continue

                view = self._sanitize_schedule_view(row, include_driver_contact=False)
                log = self._collection_logs.get((row["schedule_id"], target_iso))
                view["service_date"] = target_iso
                if log is not None:
                    view["collection_status"] = log["collection_status"]
                    view["missed_reason"] = log.get("missed_reason")
                    view["rescheduled_date"] = log.get("rescheduled_date")
                    view["rescheduled_time"] = log.get("rescheduled_time")
                    view["log_id"] = log.get("log_id")
                else:
                    view["collection_status"] = "Pending"
                    view["missed_reason"] = None
                    view["rescheduled_date"] = None
                    view["rescheduled_time"] = None
                    view["log_id"] = None
                assigned_schedules.append(view)

            # Include rescheduled jobs moving TO `target_iso`
            assigned_ids = {s["schedule_id"] for s in assigned_schedules}
            for log in self._collection_logs.values():
                if log["collection_status"] == "Rescheduled" and log.get("rescheduled_date") == target_iso:
                    base_sched = self._schedules.get(log["schedule_id"])
                    if base_sched is None:
                        continue
                    if not view_all_drivers and not self.is_user_assigned_to_schedule(base_sched, user):
                        continue
                    if base_sched["schedule_id"] in assigned_ids and any(
                        item.get("is_rescheduled_followup") for item in assigned_schedules
                    ):
                        continue
                    res_view = self._sanitize_schedule_view(base_sched, include_driver_contact=False)
                    res_view["service_date"] = target_iso
                    res_view["expected_time"] = log.get("rescheduled_time") or base_sched["expected_time"]
                    res_view["expected_time_12h"] = _format_minutes_12h(res_view["expected_time"])
                    res_view["vehicle_number"] = log.get("rescheduled_vehicle_number") or base_sched["vehicle_number"]
                    res_view["collection_status"] = "Pending"
                    res_view["is_rescheduled_followup"] = True
                    res_view["reschedule_notes"] = log.get("reschedule_notes")
                    assigned_schedules.append(res_view)

            assigned_schedules.sort(key=lambda item: (item["expected_time"], item["locality"]))

            completed = [s for s in assigned_schedules if s["collection_status"] == "Completed"]
            missed = [s for s in assigned_schedules if s["collection_status"] == "Missed"]
            rescheduled = [s for s in assigned_schedules if s["collection_status"] == "Rescheduled"]
            pending = [s for s in assigned_schedules if s["collection_status"] == "Pending"]

            vehicles_used = sorted({s["vehicle_number"] for s in assigned_schedules})
            vehicle_cards = [
                {
                    "vehicle_number": v_num,
                    "depot": self._fleet_roster.get(v_num, {}).get("default_depot", "Hubballi"),
                    "vehicle_type": self._fleet_roster.get(v_num, {}).get("vehicle_type", "Compactor"),
                    "capacity_tons": self._fleet_roster.get(v_num, {}).get("capacity_tons", 3.0),
                    "is_simulated": self._fleet_roster.get(v_num, {}).get("is_simulated", True),
                }
                for v_num in vehicles_used
            ]

            return {
                "service_date": target_iso,
                "weekday": weekday,
                "view_all_drivers": view_all_drivers,
                "assigned_routes": assigned_schedules,
                "completed_localities": completed,
                "pending_localities": pending,
                "missed_collections": missed,
                "rescheduled_collections": rescheduled,
                "vehicle_assignments": vehicle_cards,
                "counts": {
                    "total": len(assigned_schedules),
                    "completed": len(completed),
                    "pending": len(pending),
                    "missed": len(missed),
                    "rescheduled": len(rescheduled),
                },
            }

    def record_collection_status(
        self,
        *,
        schedule_id: int,
        collection_status: str,
        service_date: Optional[Any] = None,
        missed_reason: str = "",
        actor_user: Optional[Dict[str, Any]] = None,
        is_admin_override: bool = False,
    ) -> Dict[str, Any]:
        with self._lock:
            sched = self._schedules.get(int(schedule_id))
            if sched is None:
                raise KeyError(f"Schedule #{schedule_id} not found.")

            if not is_admin_override and not self.is_user_assigned_to_schedule(sched, actor_user):
                raise PermissionError("You are only authorized to update collection stops assigned to your account.")

            clean_status = str(collection_status or "").strip().title()
            if clean_status not in DRIVER_UPDATE_STATUSES:
                raise ValueError(f"Invalid collection status '{collection_status}'. Allowed: Completed, Missed.")

            target = _parse_iso_date(service_date, "service_date") if service_date else date.today()
            target_iso = target.isoformat()

            clean_reason = str(missed_reason or "").strip()
            if clean_status == "Missed":
                if len(clean_reason) < 3:
                    raise ValueError("A clear reason (at least 3 characters) is required when recording a missed collection.")
                if len(clean_reason) > 250:
                    raise ValueError("Missed collection reason must not exceed 250 characters.")

            actor_uname = str((actor_user or {}).get("username") or "driver").strip()
            actor_role = str((actor_user or {}).get("role") or "staff").strip()
            now_iso = datetime.now(timezone.utc).isoformat()

            key = (sched["schedule_id"], target_iso)
            existing_log = self._collection_logs.get(key)
            log_id = existing_log["log_id"] if existing_log else self._next_log_id
            if existing_log is None:
                self._next_log_id += 1

            record = {
                "log_id": log_id,
                "schedule_id": sched["schedule_id"],
                "schedule_code": sched["schedule_code"],
                "service_date": target_iso,
                "locality": sched["locality"],
                "vehicle_number": sched["vehicle_number"],
                "assigned_staff_id": sched.get("assigned_staff_id"),
                "driver_username": sched.get("driver_username"),
                "driver_name": sched["driver_name"],
                "collection_status": clean_status,
                "missed_reason": clean_reason if clean_status == "Missed" else None,
                "rescheduled_date": None,
                "rescheduled_time": None,
                "rescheduled_vehicle_number": None,
                "reschedule_notes": None,
                "updated_by_username": actor_uname,
                "is_simulated": False,
                "updated_at": now_iso,
            }
            self._collection_logs[key] = record

            if clean_status == "Completed":
                self._add_notification(
                    locality=sched["locality"],
                    notification_type="COMPLETED",
                    title=f"Collection Completed: {sched['locality']}",
                    message=f"Your locality's garbage collection has been completed ({sched['locality']}, Vehicle {sched['vehicle_number']}).",
                    service_date=target_iso,
                    schedule_id=sched["schedule_id"],
                    created_by_role=actor_role,
                    is_simulated=False,
                )
            elif clean_status == "Missed":
                self._add_notification(
                    locality=sched["locality"],
                    notification_type="ANNOUNCEMENT",
                    title=f"Missed Collection Reported: {sched['locality']}",
                    message=f"Collection stop {sched['schedule_code']} was marked missed ({clean_reason}). Pending municipal rescheduling.",
                    service_date=target_iso,
                    schedule_id=sched["schedule_id"],
                    created_by_role=actor_role,
                    is_simulated=False,
                )

            return copy.deepcopy(record)

    def reschedule_missed_collection(
        self,
        *,
        schedule_id: int,
        service_date: Any,
        new_date: Any,
        new_time: Any,
        new_vehicle_number: Any = None,
        notes: str = "",
        actor_username: str = "admin",
        actor_role: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            sched = self._schedules.get(int(schedule_id))
            if sched is None:
                raise KeyError(f"Schedule #{schedule_id} not found.")

            orig_date = _parse_iso_date(service_date, "service_date")
            target_date = _parse_iso_date(new_date, "new_date")
            if target_date < orig_date:
                raise ValueError("Rescheduled date cannot be earlier than the missed service date.")

            time_str, start_mins = _parse_hhmm(new_time, "new_time")
            veh_num = str(new_vehicle_number or sched["vehicle_number"]).strip().upper()
            veh = self._resolve_vehicle(veh_num)

            # Check conflict on rescheduled date/time for the target vehicle
            target_weekday = _weekday_code_for_date(target_date)
            conflict = self._find_conflict(
                vehicle_number=veh["vehicle_number"],
                locality=sched["locality"],
                collection_days=(target_weekday,),
                start_minutes=start_mins,
                end_minutes=start_mins + DEFAULT_SLOT_DURATION_MINUTES,
                start_date_obj=target_date,
                end_date_obj=target_date,
                exclude_schedule_id=sched["schedule_id"] if veh["vehicle_number"] == sched["vehicle_number"] else None,
            )
            if conflict is not None:
                raise ValueError(
                    f"Cannot reschedule: Vehicle {veh['vehicle_number']} is already occupied by "
                    f"{conflict['schedule_code']} ({conflict['locality']}) at {conflict['expected_time']}."
                )

            key = (sched["schedule_id"], orig_date.isoformat())
            existing = self._collection_logs.get(key)
            log_id = existing["log_id"] if existing else self._next_log_id
            if existing is None:
                self._next_log_id += 1

            clean_notes = str(notes or "").strip()[:250] or "Rescheduled by Fleet Administration"
            now_iso = datetime.now(timezone.utc).isoformat()

            record = {
                "log_id": log_id,
                "schedule_id": sched["schedule_id"],
                "schedule_code": sched["schedule_code"],
                "service_date": orig_date.isoformat(),
                "locality": sched["locality"],
                "vehicle_number": sched["vehicle_number"],
                "assigned_staff_id": sched.get("assigned_staff_id"),
                "driver_username": sched.get("driver_username"),
                "driver_name": veh.get("driver_name") or sched["driver_name"],
                "collection_status": "Rescheduled",
                "missed_reason": existing.get("missed_reason") if existing else "Administrative adjustment",
                "rescheduled_date": target_date.isoformat(),
                "rescheduled_time": time_str,
                "rescheduled_vehicle_number": veh["vehicle_number"],
                "reschedule_notes": clean_notes,
                "updated_by_username": str(actor_username or "admin"),
                "is_simulated": False,
                "updated_at": now_iso,
            }
            self._collection_logs[key] = record

            new_time_12h = _format_minutes_12h(time_str)
            self._add_notification(
                locality=sched["locality"],
                notification_type="RESCHEDULED",
                title=f"Collection Rescheduled: {sched['locality']}",
                message=(
                    f"Today's collection has been rescheduled. New confirmed slot for {sched['locality']}: "
                    f"{target_date.isoformat()} at {new_time_12h} (Vehicle {veh['vehicle_number']})."
                ),
                service_date=target_date.isoformat(),
                schedule_id=sched["schedule_id"],
                created_by_role=actor_role or "admin",
                is_simulated=False,
            )

            return copy.deepcopy(record)

    def list_collection_logs(
        self,
        *,
        status: Optional[str] = None,
        locality: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        with self._lock:
            norm_stat = status.strip().title() if status else None
            norm_loc = locality.strip().lower() if locality else None
            rows = []
            for log in self._collection_logs.values():
                if norm_stat and log["collection_status"] != norm_stat:
                    continue
                if norm_loc and norm_loc not in log["locality"].lower():
                    continue
                rows.append(copy.deepcopy(log))
            rows.sort(key=lambda r: (r["service_date"], r["log_id"]), reverse=True)
            return rows

    # ------------------------------------------------------------------
    # CITIZEN SCHEDULE VISIBILITY & IN-APP NOTIFICATIONS
    # ------------------------------------------------------------------
    def _check_live_gps_confirmed(
        self,
        vehicle_number: str,
        gps_service: Optional[Any],
    ) -> Tuple[bool, Optional[str]]:
        """
        Verify whether actual, non-simulated, fresh GPS telemetry confirms the vehicle
        is live on Hubballi roads. Never claims simulated rows as live.
        """
        if gps_service is None:
            return False, None
        try:
            roster = self._fleet_roster.get(vehicle_number, {})
            candidate_keys = [vehicle_number]
            if roster.get("vehicle_id") is not None:
                candidate_keys.append(str(roster["vehicle_id"]))

            now_utc = datetime.now(timezone.utc)
            for key in candidate_keys:
                states = gps_service.repository.get_latest_states(key)
                for state in states.values():
                    if getattr(state, "is_simulated", False):
                        continue
                    age_sec = abs((now_utc - state.recorded_at).total_seconds())
                    if age_sec <= FRESH_LIVE_GPS_WINDOW_SECONDS and getattr(state, "geo_status", "") != "EXCLUDED_OUT_OF_HUBBALLI":
                        return True, state.recorded_at.isoformat()
        except Exception:
            return False, None
        return False, None

    def get_citizen_locality_schedule(
        self,
        *,
        locality: str,
        target_date: Optional[Any] = None,
        gps_service: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Return citizen-safe schedule view & in-app notifications for a Hubballi locality.
        Zero driver phone numbers or PII exposed; simulated tracking clearly labeled.
        """
        with self._lock:
            canon_locality, loc_status, is_verified = validate_schedule_locality(locality)
            target = _parse_iso_date(target_date, "target_date") if target_date else date.today()
            target_iso = target.isoformat()
            weekday = _weekday_code_for_date(target)

            all_for_locality = [
                self._sanitize_schedule_view(s, include_driver_contact=False)
                for s in self._schedules.values()
                if s["locality"].lower() == canon_locality.lower()
            ]
            all_for_locality.sort(key=lambda item: (item["expected_time"], item["schedule_id"]))

            today_schedules: List[Dict[str, Any]] = []
            for sched in all_for_locality:
                if sched["schedule_status"] != "Active":
                    continue
                if not (date.fromisoformat(sched["start_date"]) <= target <= date.fromisoformat(sched["end_date"])):
                    continue
                if weekday not in sched["collection_days"]:
                    continue

                log = self._collection_logs.get((sched["schedule_id"], target_iso))
                is_live, last_live_at = self._check_live_gps_confirmed(sched["vehicle_number"], gps_service)
                item = dict(sched)
                item["today_collection_status"] = log["collection_status"] if log else "Pending"
                item["missed_reason"] = log.get("missed_reason") if log else None
                item["rescheduled_date"] = log.get("rescheduled_date") if log else None
                item["rescheduled_time"] = log.get("rescheduled_time") if log else None
                item["is_live_gps_confirmed"] = is_live
                item["live_gps_recorded_at"] = last_live_at
                item["tracking_label"] = (
                    "Verified Live Vehicle GPS Confirmed"
                    if is_live
                    else "Simulated Schedule Only (No Live GPS Signal Confirmed)"
                )
                today_schedules.append(item)

            # Check if a missed stop from earlier was rescheduled specifically TO target_iso
            rescheduled_incoming = [
                copy.deepcopy(log)
                for log in self._collection_logs.values()
                if log["locality"].lower() == canon_locality.lower()
                and log["collection_status"] == "Rescheduled"
                and log.get("rescheduled_date") == target_iso
            ]

            # Generate clear, honest in-app notifications (no SMS claims)
            generated_notifications: List[Dict[str, Any]] = []
            if rescheduled_incoming:
                for res in rescheduled_incoming:
                    r_time = _format_minutes_12h(res.get("rescheduled_time") or "08:00")
                    generated_notifications.append({
                        "notification_type": "RESCHEDULED",
                        "title": "Collection Rescheduled Today",
                        "message": f"Today's collection has been rescheduled to {r_time} (Vehicle {res.get('rescheduled_vehicle_number') or res['vehicle_number']}).",
                        "delivery_channel": "In-App Only",
                        "sms_sent": False,
                        "service_date": target_iso,
                    })

            if today_schedules:
                for item in today_schedules:
                    stat = item["today_collection_status"]
                    if stat == "Completed":
                        generated_notifications.append({
                            "notification_type": "COMPLETED",
                            "title": "Collection Completed",
                            "message": f"Your locality's garbage collection has been completed ({canon_locality}, {item['expected_time_12h']}).",
                            "delivery_channel": "In-App Only",
                            "sms_sent": False,
                            "service_date": target_iso,
                        })
                    elif stat == "Rescheduled":
                        r_date = item.get("rescheduled_date") or "later date"
                        r_time = _format_minutes_12h(item.get("rescheduled_time") or item["expected_time"])
                        generated_notifications.append({
                            "notification_type": "RESCHEDULED",
                            "title": "Collection Rescheduled",
                            "message": f"Today's collection has been rescheduled to {r_date} at {r_time}.",
                            "delivery_channel": "In-App Only",
                            "sms_sent": False,
                            "service_date": target_iso,
                        })
                    elif stat == "Missed":
                        generated_notifications.append({
                            "notification_type": "NOT_SCHEDULED_TODAY",
                            "title": "Collection Missed / Pending Reschedule",
                            "message": f"Collection in {canon_locality} was reported missed ({item.get('missed_reason') or 'Operational delay'}). Watch for reschedule announcement.",
                            "delivery_channel": "In-App Only",
                            "sms_sent": False,
                            "service_date": target_iso,
                        })
                    else:
                        generated_notifications.append({
                            "notification_type": "SCHEDULED_TODAY",
                            "title": "Scheduled Today",
                            "message": f"Your garbage collection is scheduled today at {item['expected_time_12h']}.",
                            "delivery_channel": "In-App Only",
                            "sms_sent": False,
                            "service_date": target_iso,
                        })
            elif not rescheduled_incoming:
                generated_notifications.append({
                    "notification_type": "NOT_SCHEDULED_TODAY",
                    "title": "Vehicle Not Scheduled Today",
                    "message": f"Garbage collection is not scheduled in your locality today ({canon_locality}, {weekday}).",
                    "delivery_channel": "In-App Only",
                    "sms_sent": False,
                    "service_date": target_iso,
                })

            announcements = [
                copy.deepcopy(n)
                for n in self._notifications
                if n["locality"].lower() in (canon_locality.lower(), "all hubballi wards")
            ][:10]

            scheduled_today = bool(today_schedules or rescheduled_incoming)
            next_expected = (
                today_schedules[0]["expected_time_12h"]
                if today_schedules
                else (_format_minutes_12h(rescheduled_incoming[0]["rescheduled_time"]) if rescheduled_incoming else None)
            )
            any_live_gps = any(item["is_live_gps_confirmed"] for item in today_schedules)

            return {
                "locality": canon_locality,
                "locality_verification_status": loc_status,
                "is_verified_locality": is_verified,
                "service_date": target_iso,
                "weekday": weekday,
                "scheduled_today": scheduled_today,
                "expected_collection_time_12h": next_expected,
                "today_schedules": today_schedules,
                "all_locality_schedules": all_for_locality,
                "rescheduled_incoming": rescheduled_incoming,
                "notifications": generated_notifications,
                "announcements": announcements,
                "is_live_gps_confirmed": any_live_gps,
                "tracking_disclosure": (
                    "Verified Live GPS confirmation active for assigned vehicle."
                    if any_live_gps
                    else "Simulated Prototype Schedule: Expected times are scheduled estimates only; no physical GPS arrival signal is active."
                ),
                "notification_channel_notice": "In-App Notifications Only (No SMS Gateway Configured)",
            }

    # ------------------------------------------------------------------
    # REPORTS & ANALYTICS
    # ------------------------------------------------------------------
    def get_reports(
        self,
        *,
        target_date: Optional[Any] = None,
        period: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generate daily, weekly, coverage, completed/missed, utilization, and driver assignment reports."""
        if period is not None and period.strip().lower() not in ("daily", "weekly", "coverage", "missed", "utilization", "drivers", "all"):
            raise ValueError(
                f"Invalid schedule report period '{period}'. Allowed: daily, weekly, coverage, missed, utilization, drivers, all."
            )

        with self._lock:
            target = _parse_iso_date(target_date, "target_date") if target_date else date.today()
            target_iso = target.isoformat()
            weekday = _weekday_code_for_date(target)

            all_schedules = [self._sanitize_schedule_view(s, include_driver_contact=False) for s in self._schedules.values()]
            active_schedules = [s for s in all_schedules if s["schedule_status"] == "Active"]

            # 1. Daily Vehicle Schedules
            daily_schedules = []
            for s in active_schedules:
                if not (date.fromisoformat(s["start_date"]) <= target <= date.fromisoformat(s["end_date"])):
                    continue
                if weekday not in s["collection_days"]:
                    continue
                log = self._collection_logs.get((s["schedule_id"], target_iso))
                entry = dict(s)
                entry["today_status"] = log["collection_status"] if log else "Pending"
                daily_schedules.append(entry)
            daily_schedules.sort(key=lambda r: (r["expected_time"], r["vehicle_number"]))

            # 2. Weekly Collection Schedules (Mon-Sun)
            weekly_by_day: Dict[str, int] = {d: 0 for d in WEEKDAY_CODES}
            for s in active_schedules:
                for d in s["collection_days"]:
                    if d in weekly_by_day:
                        weekly_by_day[d] += 1

            # 3. Locality-wise Coverage across 40 canonical Hubballi localities
            canonical_names = self.get_canonical_locality_names()
            covered_map: Dict[str, List[str]] = {}
            unverified_areas: List[str] = []
            for s in active_schedules:
                covered_map.setdefault(s["locality"], []).append(s["vehicle_number"])
                if not s["is_verified_locality"] and s["locality"] not in unverified_areas:
                    unverified_areas.append(s["locality"])

            covered_canonical = [name for name in canonical_names if name in covered_map]
            uncovered_canonical = [name for name in canonical_names if name not in covered_map]
            multi_vehicle_localities = sorted(
                [loc for loc, vlist in covered_map.items() if len(set(vlist)) > 1]
            )
            coverage_pct = round((len(covered_canonical) / len(canonical_names)) * 100.0, 1) if canonical_names else 0.0

            # 4. Completed & Missed Collections
            logs_list = [copy.deepcopy(l) for l in self._collection_logs.values()]
            status_counts = {"Completed": 0, "Missed": 0, "Rescheduled": 0, "Pending": 0}
            for item in daily_schedules:
                status_counts[item["today_status"]] = status_counts.get(item["today_status"], 0) + 1
            total_logged_completed = sum(1 for l in logs_list if l["collection_status"] == "Completed")
            total_logged_missed = sum(1 for l in logs_list if l["collection_status"] == "Missed")
            total_logged_rescheduled = sum(1 for l in logs_list if l["collection_status"] == "Rescheduled")

            # 5. Vehicle Utilization
            veh_stats: Dict[str, Dict[str, Any]] = {}
            for v_num, v_info in sorted(self._fleet_roster.items()):
                veh_stats[v_num] = {
                    "vehicle_number": v_num,
                    "depot_name": v_info.get("default_depot", "CBT Central"),
                    "capacity_tons": v_info.get("capacity_tons", 3.0),
                    "active_schedules": 0,
                    "weekly_runs": 0,
                    "localities_count": 0,
                    "localities": set(),
                }
            for s in active_schedules:
                v_num = s["vehicle_number"]
                bucket = veh_stats.setdefault(
                    v_num,
                    {
                        "vehicle_number": v_num,
                        "depot_name": s["depot_name"],
                        "capacity_tons": 3.0,
                        "active_schedules": 0,
                        "weekly_runs": 0,
                        "localities_count": 0,
                        "localities": set(),
                    },
                )
                bucket["active_schedules"] += 1
                bucket["weekly_runs"] += len(s["collection_days"])
                bucket["localities"].add(s["locality"])

            vehicle_utilization = []
            for v_num in sorted(veh_stats.keys()):
                row = dict(veh_stats[v_num])
                locs = sorted(row.pop("localities"))
                row["localities_count"] = len(locs)
                row["sample_localities"] = locs[:5]
                vehicle_utilization.append(row)

            # 6. Driver Assignments (No Phone PII Exposed)
            drv_stats: Dict[str, Dict[str, Any]] = {}
            for s in active_schedules:
                d_key = s.get("driver_username") or s["driver_name"]
                bucket = drv_stats.setdefault(
                    d_key,
                    {
                        "driver_name": s["driver_name"],
                        "driver_username": s.get("driver_username") or "Unlinked",
                        "vehicles": set(),
                        "active_schedules": 0,
                        "weekly_stops": 0,
                    },
                )
                bucket["vehicles"].add(s["vehicle_number"])
                bucket["active_schedules"] += 1
                bucket["weekly_stops"] += len(s["collection_days"])

            driver_assignments = []
            for item in drv_stats.values():
                row = dict(item)
                row["vehicles"] = sorted(row["vehicles"])
                driver_assignments.append(row)
            driver_assignments.sort(key=lambda r: r["driver_name"])

            return {
                "service_date": target_iso,
                "weekday": weekday,
                "period": (period or "all").strip().lower(),
                "total_schedules": len(all_schedules),
                "active_schedules": len(active_schedules),
                "paused_schedules": sum(1 for s in all_schedules if s["schedule_status"] == "Paused"),
                "cancelled_schedules": sum(1 for s in all_schedules if s["schedule_status"] == "Cancelled"),
                "daily_schedules": daily_schedules,
                "daily_count": len(daily_schedules),
                "weekly_by_day": weekly_by_day,
                "locality_coverage": {
                    "covered_canonical_count": len(covered_canonical),
                    "total_canonical_localities": len(canonical_names),
                    "coverage_percent": coverage_pct,
                    "uncovered_localities": uncovered_canonical,
                    "unverified_pending_localities": unverified_areas,
                    "multi_vehicle_localities": multi_vehicle_localities,
                },
                "collection_outcomes": {
                    "today": status_counts,
                    "total_completed": total_logged_completed,
                    "total_missed": total_logged_missed,
                    "total_rescheduled": total_logged_rescheduled,
                },
                "vehicle_utilization": vehicle_utilization,
                "driver_assignments": driver_assignments,
                "data_label": "Prototype Schedule Analytics (In-Memory / Simulated Seed + Session Updates)",
            }


_default_vehicle_schedule_service: Optional[VehicleScheduleService] = None


def get_vehicle_schedule_service() -> VehicleScheduleService:
    """Return process singleton VehicleScheduleService."""
    global _default_vehicle_schedule_service
    if _default_vehicle_schedule_service is None:
        _default_vehicle_schedule_service = VehicleScheduleService()
    return _default_vehicle_schedule_service
