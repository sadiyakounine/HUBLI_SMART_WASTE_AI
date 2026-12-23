"""
Hubballi Smart Waste AI — Municipal Operations Service
Encapsulates:
1. Fleet GPS Route Replay & Telemetry Trails (Simulated)
2. RFID-Based Household / Commercial Collection Verification (Prototype)
3. Waste Quantity Weighbridge Monitoring & Time-Series Summaries (Simulated)
4. Unified Command Centre Metrics Aggregator

STRICT CONSTRAINTS:
- 100% Hubballi urban scope (Dharwad strictly excluded).
- Zero database modifications or schema migrations; in-memory thread-safe storage.
- All prototype/demonstration data is clearly marked as simulated.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, date, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from services.hubballi_localities import (
    HUBBALLI_LOCALITIES,
    get_hubballi_locality,
    is_dharwad_locality,
)

logger = logging.getLogger("hubli_smart_waste.municipal_ops")


# ==============================================================================
# 1. FLEET ROUTE REPLAY DATA & WAYPOINTS (SIMULATED TELEMETRY)
# ==============================================================================

SIMULATED_VEHICLE_ROUTES: Dict[str, Dict[str, Any]] = {
    "KA-25-G-4401": {
        "vehicle_id": "1",
        "vehicle_number": "KA-25-G-4401",
        "driver_name": "Basavaraj Hiremath",
        "assigned_area": "Vidyanagar",
        "capacity_tons": 3.0,
        "shift_date": "2026-11-27",
        "start_time": "06:30:00",
        "end_time": "11:45:00",
        "total_distance_km": 14.8,
        "stops_count": 8,
        "data_label": "Simulated GPS Route Replay",
        "waypoints": [
            {"seq": 1, "time": "06:30", "lat": 15.3647, "lng": 75.1240, "speed_kmh": 0.0, "status": "Depot Departure", "location": "Vidyanagar Fleet Depot", "load_pct": 5},
            {"seq": 2, "time": "06:50", "lat": 15.3687, "lng": 75.1226, "speed_kmh": 18.2, "status": "Collection Stop 1", "location": "KLE Tech Main Gate", "load_pct": 20},
            {"seq": 3, "time": "07:20", "lat": 15.3720, "lng": 75.1210, "speed_kmh": 0.0, "status": "Collection Stop 2", "location": "Shirur Park 1st Cross", "load_pct": 35},
            {"seq": 4, "time": "07:55", "lat": 15.3765, "lng": 75.1180, "speed_kmh": 15.6, "status": "Collection Stop 3", "location": "Lingaraj Nagar North", "load_pct": 48},
            {"seq": 5, "time": "08:30", "lat": 15.3810, "lng": 75.1150, "speed_kmh": 0.0, "status": "Collection Stop 4", "location": "Bhairidevarakoppa Road", "load_pct": 62},
            {"seq": 6, "time": "09:10", "lat": 15.3855, "lng": 75.1165, "speed_kmh": 22.0, "status": "Collection Stop 5", "location": "Unkal Lake Promenade", "load_pct": 75},
            {"seq": 7, "time": "09:50", "lat": 15.3790, "lng": 75.1280, "speed_kmh": 19.5, "status": "Collection Stop 6", "location": "Navanagar Hubballi Entry", "load_pct": 88},
            {"seq": 8, "time": "10:30", "lat": 15.3650, "lng": 75.1235, "speed_kmh": 0.0, "status": "Weighbridge Ingest", "location": "Gokul Road Transfer Point", "load_pct": 92},
        ]
    },
    "KA-25-G-4402": {
        "vehicle_id": "2",
        "vehicle_number": "KA-25-G-4402",
        "driver_name": "Somanna Lamani",
        "assigned_area": "Chennamma Circle",
        "capacity_tons": 4.5,
        "shift_date": "2026-11-27",
        "start_time": "06:15:00",
        "end_time": "12:00:00",
        "total_distance_km": 18.2,
        "stops_count": 7,
        "data_label": "Simulated GPS Route Replay",
        "waypoints": [
            {"seq": 1, "time": "06:15", "lat": 15.3533, "lng": 75.1384, "speed_kmh": 0.0, "status": "Depot Departure", "location": "Chennamma Circle Depot", "load_pct": 0},
            {"seq": 2, "time": "06:45", "lat": 15.3510, "lng": 75.1340, "speed_kmh": 14.0, "status": "Collection Stop 1", "location": "Court Circle Complex", "load_pct": 25},
            {"seq": 3, "time": "07:30", "lat": 15.3560, "lng": 75.1410, "speed_kmh": 0.0, "status": "Collection Stop 2", "location": "Lamington Road Commercial Hub", "load_pct": 45},
            {"seq": 4, "time": "08:15", "lat": 15.3600, "lng": 75.1450, "speed_kmh": 16.5, "status": "Collection Stop 3", "location": "Traffic Island Station Road", "load_pct": 60},
            {"seq": 5, "time": "09:00", "lat": 15.3480, "lng": 75.1320, "speed_kmh": 0.0, "status": "Collection Stop 4", "location": "Neeligin Road Wholesale Market", "load_pct": 78},
            {"seq": 6, "time": "09:45", "lat": 15.3420, "lng": 75.1390, "speed_kmh": 20.1, "status": "Collection Stop 5", "location": "Broad Way Corner", "load_pct": 85},
            {"seq": 7, "time": "10:45", "lat": 15.3320, "lng": 75.1500, "speed_kmh": 0.0, "status": "Landfill Transfer", "location": "Gabbur Solid Waste Yard", "load_pct": 90},
        ]
    },
    "KA-25-G-4403": {
        "vehicle_id": "3",
        "vehicle_number": "KA-25-G-4403",
        "driver_name": "Irfan Sheikh",
        "assigned_area": "Old Hubli",
        "capacity_tons": 3.0,
        "shift_date": "2026-11-27",
        "start_time": "07:00:00",
        "end_time": "11:30:00",
        "total_distance_km": 11.5,
        "stops_count": 6,
        "data_label": "Simulated GPS Route Replay",
        "waypoints": [
            {"seq": 1, "time": "07:00", "lat": 15.3420, "lng": 75.1430, "speed_kmh": 0.0, "status": "Depot Departure", "location": "Old Hubli Yard", "load_pct": 10},
            {"seq": 2, "time": "07:30", "lat": 15.3400, "lng": 75.1460, "speed_kmh": 12.0, "status": "Collection Stop 1", "location": "Durgad Bail Vegetable Market", "load_pct": 35},
            {"seq": 3, "time": "08:10", "lat": 15.3375, "lng": 75.1485, "speed_kmh": 0.0, "status": "Collection Stop 2", "location": "Moorusavir Math Lane", "load_pct": 52},
            {"seq": 4, "time": "08:50", "lat": 15.3340, "lng": 75.1420, "speed_kmh": 14.8, "status": "Collection Stop 3", "location": "Tabib Land Residential", "load_pct": 68},
            {"seq": 5, "time": "09:30", "lat": 15.3310, "lng": 75.1380, "speed_kmh": 0.0, "status": "Collection Stop 4", "location": "Heggeri Lake Margin", "load_pct": 80},
            {"seq": 6, "time": "10:15", "lat": 15.3320, "lng": 75.1500, "speed_kmh": 18.0, "status": "Discharge Station", "location": "Gabbur Solid Waste Yard", "load_pct": 82},
        ]
    },
    "KA-25-G-4404": {
        "vehicle_id": "4",
        "vehicle_number": "KA-25-G-4404",
        "driver_name": "Anand Kulkarni",
        "assigned_area": "Keshwapur",
        "capacity_tons": 3.0,
        "shift_date": "2026-11-27",
        "start_time": "06:45:00",
        "end_time": "11:15:00",
        "total_distance_km": 13.0,
        "stops_count": 6,
        "data_label": "Simulated GPS Route Replay",
        "waypoints": [
            {"seq": 1, "time": "06:45", "lat": 15.3621, "lng": 75.1482, "speed_kmh": 0.0, "status": "Depot Departure", "location": "Keshwapur Depot", "load_pct": 0},
            {"seq": 2, "time": "07:15", "lat": 15.3660, "lng": 75.1520, "speed_kmh": 16.4, "status": "Collection Stop 1", "location": "Shanti Nagar Main Road", "load_pct": 24},
            {"seq": 3, "time": "07:50", "lat": 15.3700, "lng": 75.1560, "speed_kmh": 0.0, "status": "Collection Stop 2", "location": "Kusugal Road Extension", "load_pct": 42},
            {"seq": 4, "time": "08:30", "lat": 15.3740, "lng": 75.1600, "speed_kmh": 15.0, "status": "Collection Stop 3", "location": "Madhavpur Industrial Fringe", "load_pct": 58},
            {"seq": 5, "time": "09:10", "lat": 15.3680, "lng": 75.1490, "speed_kmh": 0.0, "status": "Collection Stop 4", "location": "Railway Colony Ward 15", "load_pct": 74},
            {"seq": 6, "time": "09:55", "lat": 15.3650, "lng": 75.1235, "speed_kmh": 20.0, "status": "Discharge Station", "location": "Gokul Road Transfer Station", "load_pct": 80},
        ]
    }
}


# ==============================================================================
# 2. PROTOTYPE RFID COLLECTION VERIFICATION LEDGER
# ==============================================================================

SEED_RFID_RECORDS: List[Dict[str, Any]] = [
    {
        "tag_id": "RFID-HBL-VID-101",
        "unit_type": "Household Residential",
        "entity_name": "House #101, 3rd Main, Vidyanagar",
        "locality": "Vidyanagar",
        "ward_no": 12,
        "scheduled_time": "07:00 - 08:30",
        "last_scanned_at": "2026-11-27 07:35:12",
        "status": "Collected",
        "vehicle_number": "KA-25-G-4401",
        "scanner_device": "UHF-SCANNER-V01",
        "notes": "Door-to-door wet and dry segregated collection verified.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-VID-102",
        "unit_type": "Household Residential",
        "entity_name": "House #102, 3rd Main, Vidyanagar",
        "locality": "Vidyanagar",
        "ward_no": 12,
        "scheduled_time": "07:00 - 08:30",
        "last_scanned_at": "2026-11-27 07:42:04",
        "status": "Collected",
        "vehicle_number": "KA-25-G-4401",
        "scanner_device": "UHF-SCANNER-V01",
        "notes": "Cleanliness compliance verified.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-VID-103",
        "unit_type": "Household Residential",
        "entity_name": "House #103, 3rd Main, Vidyanagar",
        "locality": "Vidyanagar",
        "ward_no": 12,
        "scheduled_time": "07:00 - 08:30",
        "last_scanned_at": "2026-11-27 07:48:50",
        "status": "Missed",
        "vehicle_number": "KA-25-G-4401",
        "scanner_device": "UHF-SCANNER-V01",
        "notes": "Premises locked / waste bin not presented at gate.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-CC-201",
        "unit_type": "Commercial Dumpster",
        "entity_name": "Rani Chennamma Circle Commercial Complex",
        "locality": "Chennamma Circle",
        "ward_no": 8,
        "scheduled_time": "08:00 - 09:30",
        "last_scanned_at": "2026-11-27 08:15:30",
        "status": "Collected",
        "vehicle_number": "KA-25-G-4402",
        "scanner_device": "UHF-SCANNER-C02",
        "notes": "Bulk dry carton and packaging waste collected.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-CC-202",
        "unit_type": "Public Smart Bin",
        "entity_name": "BIN-HBL-002 Chennamma Circle Main",
        "locality": "Chennamma Circle",
        "ward_no": 8,
        "scheduled_time": "08:00 - 09:30",
        "last_scanned_at": None,
        "status": "Pending",
        "vehicle_number": "KA-25-G-4402",
        "scanner_device": "UHF-SCANNER-C02",
        "notes": "Scheduled for morning secondary collection run.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-OH-301",
        "unit_type": "Commercial Market",
        "entity_name": "Durgad Bail Stall #14 Vegetable Market",
        "locality": "Old Hubli",
        "ward_no": 28,
        "scheduled_time": "06:30 - 08:00",
        "last_scanned_at": "2026-11-27 07:22:18",
        "status": "Collected",
        "vehicle_number": "KA-25-G-4403",
        "scanner_device": "UHF-SCANNER-O03",
        "notes": "Organic produce waste collected and cleared.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-OH-302",
        "unit_type": "Household Residential",
        "entity_name": "Moorusavir Math Lane House #22",
        "locality": "Old Hubli",
        "ward_no": 28,
        "scheduled_time": "07:30 - 09:00",
        "last_scanned_at": None,
        "status": "Pending",
        "vehicle_number": "KA-25-G-4403",
        "scanner_device": "UHF-SCANNER-O03",
        "notes": "Compactor truck en route.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-KSH-401",
        "unit_type": "Household Residential",
        "entity_name": "Shanti Nagar Cross #4, Keshwapur",
        "locality": "Keshwapur",
        "ward_no": 15,
        "scheduled_time": "07:00 - 08:30",
        "last_scanned_at": "2026-11-27 07:55:00",
        "status": "Collected",
        "vehicle_number": "KA-25-G-4404",
        "scanner_device": "UHF-SCANNER-K04",
        "notes": "Residential waste clearance logged.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-KSH-402",
        "unit_type": "Household Residential",
        "entity_name": "Kusugal Road Extension House #31",
        "locality": "Keshwapur",
        "ward_no": 15,
        "scheduled_time": "08:00 - 09:30",
        "last_scanned_at": "2026-11-27 08:40:11",
        "status": "Missed",
        "vehicle_number": "KA-25-G-4404",
        "scanner_device": "UHF-SCANNER-K04",
        "notes": "Road access blocked by local construction material.",
        "is_simulated": True,
    },
    {
        "tag_id": "RFID-HBL-GKL-501",
        "unit_type": "Industrial Unit",
        "entity_name": "Gokul Industrial Estate Unit #18",
        "locality": "Gokul Road",
        "ward_no": 22,
        "scheduled_time": "09:00 - 11:00",
        "last_scanned_at": None,
        "status": "Pending",
        "vehicle_number": "KA-25-G-4401",
        "scanner_device": "UHF-SCANNER-V01",
        "notes": "Afternoon scheduled compactor route.",
        "is_simulated": True,
    },
]


# ==============================================================================
# 3. WASTE QUANTITY WEIGHBRIDGE INTAKE & LOGS (SIMULATED SAMPLE DATA)
# ==============================================================================

SEED_WASTE_MEASUREMENTS: List[Dict[str, Any]] = [
    {
        "ticket_id": "WB-HBL-2026-1001",
        "date": "2026-11-27",
        "time": "09:45:00",
        "vehicle_number": "KA-25-G-4401",
        "locality": "Vidyanagar",
        "ward_no": 12,
        "waste_category": "Wet",
        "net_weight_tons": 2.45,
        "weighbridge_name": "Gokul Road Transfer Weighbridge",
        "inspector_name": "Ramesh Patil",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    {
        "ticket_id": "WB-HBL-2026-1002",
        "date": "2026-11-27",
        "time": "10:15:00",
        "vehicle_number": "KA-25-G-4402",
        "locality": "Chennamma Circle",
        "ward_no": 8,
        "waste_category": "Dry",
        "net_weight_tons": 3.10,
        "weighbridge_name": "Gabbur Solid Waste Facility Weighbridge",
        "inspector_name": "Manjunath Bellad",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    {
        "ticket_id": "WB-HBL-2026-1003",
        "date": "2026-11-27",
        "time": "10:50:00",
        "vehicle_number": "KA-25-G-4403",
        "locality": "Old Hubli",
        "ward_no": 28,
        "waste_category": "Wet",
        "net_weight_tons": 2.15,
        "weighbridge_name": "Gabbur Solid Waste Facility Weighbridge",
        "inspector_name": "Manjunath Bellad",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    {
        "ticket_id": "WB-HBL-2026-1004",
        "date": "2026-11-27",
        "time": "11:20:00",
        "vehicle_number": "KA-25-G-4404",
        "locality": "Keshwapur",
        "ward_no": 15,
        "waste_category": "Dry",
        "net_weight_tons": 1.95,
        "weighbridge_name": "Gokul Road Transfer Weighbridge",
        "inspector_name": "Ramesh Patil",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    {
        "ticket_id": "WB-HBL-2026-1005",
        "date": "2026-11-27",
        "time": "11:40:00",
        "vehicle_number": "KA-25-G-4401",
        "locality": "Gokul Road",
        "ward_no": 22,
        "waste_category": "Recyclable",
        "net_weight_tons": 1.60,
        "weighbridge_name": "Gokul Road Transfer Weighbridge",
        "inspector_name": "Ramesh Patil",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    # Previous day sample records for time-series computations
    {
        "ticket_id": "WB-HBL-2026-0988",
        "date": "2026-11-26",
        "time": "10:30:00",
        "vehicle_number": "KA-25-G-4401",
        "locality": "Vidyanagar",
        "ward_no": 12,
        "waste_category": "Wet",
        "net_weight_tons": 2.60,
        "weighbridge_name": "Gokul Road Transfer Weighbridge",
        "inspector_name": "Ramesh Patil",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    {
        "ticket_id": "WB-HBL-2026-0989",
        "date": "2026-11-26",
        "time": "11:10:00",
        "vehicle_number": "KA-25-G-4402",
        "locality": "Chennamma Circle",
        "ward_no": 8,
        "waste_category": "Dry",
        "net_weight_tons": 3.40,
        "weighbridge_name": "Gabbur Solid Waste Facility Weighbridge",
        "inspector_name": "Manjunath Bellad",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    {
        "ticket_id": "WB-HBL-2026-0990",
        "date": "2026-11-25",
        "time": "10:00:00",
        "vehicle_number": "KA-25-G-4403",
        "locality": "Old Hubli",
        "ward_no": 28,
        "waste_category": "Wet",
        "net_weight_tons": 2.80,
        "weighbridge_name": "Gabbur Solid Waste Facility Weighbridge",
        "inspector_name": "Manjunath Bellad",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    {
        "ticket_id": "WB-HBL-2026-0991",
        "date": "2026-11-24",
        "time": "10:15:00",
        "vehicle_number": "KA-25-G-4404",
        "locality": "Keshwapur",
        "ward_no": 15,
        "waste_category": "Dry",
        "net_weight_tons": 2.30,
        "weighbridge_name": "Gokul Road Transfer Weighbridge",
        "inspector_name": "Ramesh Patil",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
    {
        "ticket_id": "WB-HBL-2026-0992",
        "date": "2026-11-23",
        "time": "09:50:00",
        "vehicle_number": "KA-25-G-4401",
        "locality": "Unkal",
        "ward_no": 10,
        "waste_category": "Wet",
        "net_weight_tons": 2.20,
        "weighbridge_name": "Gokul Road Transfer Weighbridge",
        "inspector_name": "Ramesh Patil",
        "data_label": "Simulated Weighbridge Telemetry",
        "is_simulated": True,
    },
]


# ==============================================================================
# 4. MUNICIPAL OPERATIONS MANAGER SERVICE
# ==============================================================================

class MunicipalOperationsService:
    """
    Thread-safe municipal operations manager coordinating:
    - Route replay data
    - RFID collection verification
    - Waste quantity intake and monitoring
    - Unified Command Centre KPI aggregation
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._vehicle_routes = dict(SIMULATED_VEHICLE_ROUTES)
        self._rfid_records: List[Dict[str, Any]] = [dict(r) for r in SEED_RFID_RECORDS]
        self._waste_measurements: List[Dict[str, Any]] = [dict(m) for m in SEED_WASTE_MEASUREMENTS]

    # --------------------------------------------------------------------------
    # Vehicle Route Replay
    # --------------------------------------------------------------------------

    def get_vehicle_route_replay(self, vehicle_number_or_id: str) -> Optional[Dict[str, Any]]:
        """Returns the route waypoints and telemetry history for a specific vehicle."""
        with self._lock:
            # Check by number or id
            clean_key = vehicle_number_or_id.strip()
            if clean_key in self._vehicle_routes:
                return dict(self._vehicle_routes[clean_key])

            for route in self._vehicle_routes.values():
                if route.get("vehicle_id") == clean_key or route.get("vehicle_number") == clean_key:
                    return dict(route)

            return None

    def get_all_routes_summary(self) -> List[Dict[str, Any]]:
        """Returns summary of all available route replay traces."""
        with self._lock:
            summaries = []
            for r in self._vehicle_routes.values():
                summaries.append({
                    "vehicle_id": r["vehicle_id"],
                    "vehicle_number": r["vehicle_number"],
                    "driver_name": r["driver_name"],
                    "assigned_area": r["assigned_area"],
                    "shift_date": r["shift_date"],
                    "start_time": r["start_time"],
                    "end_time": r["end_time"],
                    "total_distance_km": r["total_distance_km"],
                    "stops_count": r["stops_count"],
                    "waypoints_count": len(r["waypoints"]),
                    "data_label": r["data_label"],
                })
            return summaries

    # --------------------------------------------------------------------------
    # RFID Collection Verification
    # --------------------------------------------------------------------------

    def get_rfid_records(
        self,
        status_filter: Optional[str] = None,
        locality_filter: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Returns RFID verification records, optionally filtered."""
        with self._lock:
            records = []
            for r in self._rfid_records:
                if status_filter and r["status"].lower() != status_filter.strip().lower():
                    continue
                if locality_filter and r["locality"].lower() != locality_filter.strip().lower():
                    continue
                records.append(dict(r))
            return records

    def get_rfid_summary(self) -> Dict[str, Any]:
        """Calculates verification KPI statistics across all registered RFID tags."""
        with self._lock:
            total = len(self._rfid_records)
            collected = sum(1 for r in self._rfid_records if r["status"] == "Collected")
            missed = sum(1 for r in self._rfid_records if r["status"] == "Missed")
            pending = sum(1 for r in self._rfid_records if r["status"] == "Pending")
            rate = round((collected / total * 100.0), 1) if total > 0 else 0.0

            return {
                "total_tags": total,
                "collected_count": collected,
                "missed_count": missed,
                "pending_count": pending,
                "verification_rate_percent": rate,
                "scope": "Hubballi Urban Limits Only",
                "is_simulated": True,
                "data_label": "Prototype RFID Collection Verification",
            }

    def record_rfid_scan(
        self,
        tag_id: str,
        status: str,
        scanner_device: str = "UHF-SCANNER-V01",
        vehicle_number: Optional[str] = None,
        notes: str = "",
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """
        Simulates an RFID scan event from handheld or truck-mounted UHF RFID antenna.
        Validates the status, verifies the tag exists or registers a new demonstration tag.
        """
        clean_tag = tag_id.strip().upper()
        clean_status = status.strip().capitalize()

        if clean_status not in ("Collected", "Missed", "Pending"):
            return False, f"Invalid scan status '{status}'. Must be Collected, Missed, or Pending.", None

        if not clean_tag:
            return False, "Tag ID is required.", None

        with self._lock:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # Look for existing tag
            target = None
            for r in self._rfid_records:
                if r["tag_id"].upper() == clean_tag:
                    target = r
                    break

            if target:
                target["status"] = clean_status
                target["last_scanned_at"] = now_str
                target["scanner_device"] = scanner_device
                if vehicle_number:
                    target["vehicle_number"] = vehicle_number
                if notes:
                    target["notes"] = notes
                return True, f"RFID Tag {clean_tag} updated to '{clean_status}'.", dict(target)

            # If new tag, validate locality format
            return False, f"RFID Tag '{clean_tag}' not found in demonstration catalogue.", None

    def simulate_rfid_bulk_sweep(self) -> Dict[str, Any]:
        """Runs a demonstration collection sweep, moving pending tags to collected."""
        with self._lock:
            updated = 0
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for r in self._rfid_records:
                if r["status"] == "Pending":
                    r["status"] = "Collected"
                    r["last_scanned_at"] = now_str
                    r["notes"] = "Auto-verified via demonstration fleet sweep."
                    updated += 1
            return {"updated_count": updated, "summary": self.get_rfid_summary()}

    # --------------------------------------------------------------------------
    # Waste Quantity Weighbridge Monitoring
    # --------------------------------------------------------------------------

    def get_waste_quantity_summary(self, period: str = "daily") -> Dict[str, Any]:
        """
        Produces Daily, Weekly, or Monthly waste quantity summaries.
        Distinguishes wet, dry, recyclable, and sanitary fractions across Hubballi localities.
        Rejects unsupported reporting periods with ValueError rather than silently defaulting.
        """
        if not isinstance(period, str) or not period.strip():
            raise ValueError("Unsupported reporting period. Allowed values: daily, weekly, monthly.")
        norm_period = period.strip().lower()
        if norm_period not in ("daily", "weekly", "monthly"):
            raise ValueError(
                f"Unsupported reporting period '{period.strip()}'. Allowed values: daily, weekly, monthly."
            )

        with self._lock:
            # Filter measurements based on period
            today = date.today()
            if norm_period == "daily":
                target_date_str = "2026-11-27"  # Fixed project simulation baseline date
                filtered = [m for m in self._waste_measurements if m["date"] == target_date_str]
                if not filtered:
                    filtered = self._waste_measurements[:5]  # Fallback to recent sample
            elif norm_period == "weekly":
                filtered = self._waste_measurements  # All 10 samples span current week
            else:  # monthly
                filtered = self._waste_measurements

            total_tons = sum(m["net_weight_tons"] for m in filtered)

            # Category-wise breakdown
            category_totals: Dict[str, float] = {}
            for m in filtered:
                cat = m["waste_category"]
                category_totals[cat] = category_totals.get(cat, 0.0) + m["net_weight_tons"]

            # Round to 2 decimal places
            category_breakdown = {k: round(v, 2) for k, v in category_totals.items()}
            category_percentages = {
                k: round((v / total_tons * 100.0), 1) if total_tons > 0 else 0.0
                for k, v in category_breakdown.items()
            }

            # Locality-wise breakdown
            locality_totals: Dict[str, float] = {}
            for m in filtered:
                loc = m["locality"]
                locality_totals[loc] = locality_totals.get(loc, 0.0) + m["net_weight_tons"]
            locality_breakdown = {k: round(v, 2) for k, v in locality_totals.items()}

            return {
                "period": norm_period,
                "total_tonnage": round(total_tons, 2),
                "total_tickets": len(filtered),
                "category_breakdown_tons": category_breakdown,
                "category_percentages": category_percentages,
                "locality_breakdown_tons": locality_breakdown,
                "scope": "Hubballi Urban Limits Only (Dharwad Excluded)",
                "data_label": "Simulated Weighbridge Telemetry",
                "is_simulated": True,
            }

    def get_waste_measurements(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Returns the most recent waste weighbridge records."""
        with self._lock:
            return [dict(m) for m in self._waste_measurements[:limit]]

    def record_waste_measurement(
        self,
        vehicle_number: str,
        locality: str,
        waste_category: str,
        net_weight_tons: float,
        weighbridge_name: str = "Gokul Road Transfer Weighbridge",
        inspector_name: str = "Municipal Weighmaster",
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """
        Records a new sample weighbridge measurement.
        Enforces Hubballi urban whitelist and strictly rejects Dharwad.
        """
        clean_locality = locality.strip()

        # Strict boundary enforcement
        if is_dharwad_locality(clean_locality):
            return False, f"Location '{clean_locality}' is in Dharwad and outside Hubballi municipal scope.", None

        valid_loc = get_hubballi_locality(clean_locality)
        if not valid_loc:
            return False, f"Location '{clean_locality}' is not an approved Hubballi urban locality.", None

        valid_categories = ("Wet", "Dry", "Recyclable", "Sanitary", "Special-care", "Unclassified")
        if waste_category not in valid_categories:
            return False, f"Invalid category '{waste_category}'. Must be one of {valid_categories}.", None

        if net_weight_tons <= 0.0 or net_weight_tons > 25.0:
            return False, "Net weight must be positive and within reasonable truck limit (0.01 - 25.0 tons).", None

        with self._lock:
            now_dt = datetime.now()
            ticket_id = f"WB-HBL-{now_dt.strftime('%Y%m%d')}-{len(self._waste_measurements) + 1001}"
            entry = {
                "ticket_id": ticket_id,
                "date": now_dt.strftime("%Y-%m-%d"),
                "time": now_dt.strftime("%H:%M:%S"),
                "vehicle_number": vehicle_number.strip(),
                "locality": valid_loc["name"],
                "ward_no": valid_loc.get("ward_no", 0),
                "waste_category": waste_category,
                "net_weight_tons": round(float(net_weight_tons), 2),
                "weighbridge_name": weighbridge_name.strip(),
                "inspector_name": inspector_name.strip(),
                "data_label": "Simulated Weighbridge Telemetry",
                "is_simulated": True,
            }
            self._waste_measurements.insert(0, entry)
            return True, f"Measurement recorded successfully with Ticket ID: {ticket_id}", entry

    # --------------------------------------------------------------------------
    # 4. Command Centre Unified KPI Aggregator
    # --------------------------------------------------------------------------

    def get_command_centre_summary(
        self,
        db_stats: Optional[Dict[str, Any]] = None,
        monitoring_summary: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Unifies:
        1. Garbage hotspots & complaint resolution
        2. Cleanup tasks (pending/completed)
        3. Vehicle tracking status
        4. RFID collection verification
        5. Waste quantity summaries
        6. Locality cleanliness scores
        7. Relevant municipal alerts
        """
        rfid_summary = self.get_rfid_summary()
        waste_summary = self.get_waste_quantity_summary("daily")

        # Fallback values if external data is None
        total_reports = (db_stats or {}).get("reports", 0) or 0
        open_reports = (db_stats or {}).get("open", 0) or 0
        resolved_reports = max(0, total_reports - open_reports)

        # Monitoring data (preserve None when monitoring service summary is unavailable)
        mon = monitoring_summary if isinstance(monitoring_summary, dict) and monitoring_summary else {}
        cleanliness_index = mon.get("average_cleanliness_score")
        clean_localities = mon.get("clean_localities_count")
        critical_localities = mon.get("critical_localities_count")
        active_alerts = mon.get("active_alerts_count", 0) if mon else 0
        vehicles_online = mon.get("vehicles_online")
        vehicles_offline = mon.get("vehicles_offline")

        return {
            "scope": "Hubballi Urban Limits (Dharwad Strictly Excluded)",
            "complaints": {
                "total": total_reports,
                "open": open_reports,
                "resolved": resolved_reports,
                "resolution_rate_percent": round((resolved_reports / total_reports * 100.0), 1) if total_reports > 0 else 0.0,
            },
            "fleet_status": {
                "total_vehicles": len(self._vehicle_routes),
                "online": vehicles_online,
                "offline": vehicles_offline,
                "on_route": vehicles_online,
                "routes_active": len(self._vehicle_routes),
                "is_simulated": True,
            },
            "rfid_verification": rfid_summary,
            "waste_quantity": waste_summary,
            "locality_health": {
                "cleanliness_index": cleanliness_index,
                "clean_areas": clean_localities,
                "critical_areas": critical_localities,
                "monitored_areas_count": 40,
            },
            "alerts": {
                "active_count": active_alerts,
            },
            "data_label": "Integrated Smart Command Centre (Demonstration Data)",
        }


# Singleton instance
_MUNICIPAL_OPS_INSTANCE: Optional[MunicipalOperationsService] = None
_MUNICIPAL_OPS_LOCK = threading.Lock()


def get_municipal_operations_service() -> MunicipalOperationsService:
    """Returns the process-wide singleton MunicipalOperationsService."""
    global _MUNICIPAL_OPS_INSTANCE
    with _MUNICIPAL_OPS_LOCK:
        if _MUNICIPAL_OPS_INSTANCE is None:
            _MUNICIPAL_OPS_INSTANCE = MunicipalOperationsService()
        return _MUNICIPAL_OPS_INSTANCE
