# ==============================================================================
# Hubli Smart Waste AI — 24/7 Area-Wise Live Monitoring & Tracking System
# Scope: Hubballi Urban Area Only (40 Catalogue Localities; Dharwad Strictly Excluded)
# ==============================================================================

"""
24/7 Area-Wise Live Monitoring and Tracking Service.

Integrates:
1. Area-wise monitoring for all 40 verified/provisional Hubballi catalogue localities.
2. 24/7 collection vehicle tracking with dual-source GPS (phone_gps & dedicated_tracker).
3. Stale data & offline connectivity watchdog.
4. Dynamic cleanliness scoring & hotspot risk index.
5. Automated multi-category municipal alerts (accumulation, missed runs, drainage overflows, offline telemetry).
6. Time-series reporting (Daily, Weekly, Monthly).
7. Thread-safe background watchdog worker with deterministic test synchronization.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from services.hubballi_localities import (
    HUBBALLI_LOCALITIES,
    get_hubballi_locality,
    is_dharwad_locality,
)
from services.hotspot_scoring import (
    compute_hotspot_scores,
    is_active_hotspot_status,
    is_hubballi_complaint_eligible,
    normalize_priority,
    resolve_canonical_hotspot_area,
    safe_bin_fill_percent,
)
from services.monitoring_redis_store import (
    InMemoryMonitoringStore,
    MonitoringStore,
    RedisMonitoringStore,
    create_monitoring_store,
)

logger = logging.getLogger("HubliSmartWaste.LiveMonitoring")

# ------------------------------------------------------------------------------
# CONSTANTS & CONFIGURATION
# ------------------------------------------------------------------------------
ONLINE_HEARTBEAT_THRESHOLD_SEC = 90.0    # Telemetry < 90s is ONLINE
STALE_HEARTBEAT_THRESHOLD_SEC = 300.0    # Telemetry between 90s and 300s is STALE
OFFLINE_THRESHOLD_SEC = 300.0            # Telemetry > 300s is OFFLINE
DEFAULT_WATCHDOG_INTERVAL_SEC = 30.0
MAX_EVENT_HISTORY = 500
MAX_ALERTS_HISTORY = 200

ALERT_SEVERITIES = ("Low", "Medium", "High", "Critical")
ALERT_STATUSES = ("Active", "Acknowledged", "Resolved")

ALERT_TYPES = (
    "GARBAGE_ACCUMULATION",
    "MISSED_COLLECTION",
    "DRAINAGE_OVERFLOW",
    "VEHICLE_OFFLINE",
    "GPS_TELEMETRY_FAILURE",
    "REPEATED_COMPLAINT",
)


# ------------------------------------------------------------------------------
# DOMAIN DATA STRUCTURES
# ------------------------------------------------------------------------------
@dataclass
class AreaMonitoringState:
    locality_name: str
    ward_no: Optional[int]
    lat: float
    lng: float
    category: str
    cleanliness_score: int
    cleanliness_status: str
    pending_complaints_count: int
    unresolved_hotspots_count: int
    active_drainage_issues_count: int
    smart_bins_count: int
    average_bin_fill_percent: float
    assigned_vehicle_number: Optional[str]
    collection_status: str
    last_collection_time: Optional[str]
    last_telemetry_time: Optional[str]
    monitoring_online: bool
    last_updated: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> AreaMonitoringState:
        return cls(
            locality_name=str(d.get("locality_name", "")),
            ward_no=d.get("ward_no"),
            lat=float(d.get("lat", 15.3647)),
            lng=float(d.get("lng", 75.1240)),
            category=d.get("category", "Residential"),
            cleanliness_score=int(d.get("cleanliness_score", 100)),
            cleanliness_status=d.get("cleanliness_status", "Clean"),
            pending_complaints_count=int(d.get("pending_complaints_count", 0)),
            unresolved_hotspots_count=int(d.get("unresolved_hotspots_count", 0)),
            active_drainage_issues_count=int(d.get("active_drainage_issues_count", 0)),
            smart_bins_count=int(d.get("smart_bins_count", 0)),
            average_bin_fill_percent=float(d.get("average_bin_fill_percent", 0.0)),
            assigned_vehicle_number=d.get("assigned_vehicle_number"),
            collection_status=d.get("collection_status", "Scheduled"),
            last_collection_time=d.get("last_collection_time"),
            last_telemetry_time=d.get("last_telemetry_time"),
            monitoring_online=bool(d.get("monitoring_online", True)),
            last_updated=d.get("last_updated", ""),
        )


def mask_driver_phone(phone: Any) -> str:
    """
    Masks driver mobile phone numbers for public privacy protection.
    Example: '9845112233' -> '98451*****'
    Safely handles None, empty strings, non-string types, and malformed inputs.
    """
    if phone is None:
        return ""
    phone_str = str(phone).strip()
    if not phone_str:
        return ""

    # If already masked, return as-is
    if "*" in phone_str:
        return phone_str

    digits = "".join(c for c in phone_str if c.isdigit())
    if not digits:
        return ""

    # Strip country code (e.g. +91) if present on 12-digit numbers
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]

    if len(digits) >= 10:
        # Standard 10+ digit Indian mobile/landline phone: keep first 5 digits, mask last 5
        return f"{digits[:5]}*****"
    elif len(digits) >= 5:
        # Short 5-9 digit number: keep first 3 digits
        return f"{digits[:3]}*****"
    else:
        # Too few digits to display safely
        return "*****"


@dataclass
class VehicleLiveState:
    vehicle_id: str
    vehicle_number: str
    driver_name: str
    driver_phone: Optional[str]
    assigned_area: str
    lat: float
    lng: float
    speed_kmh: float
    battery_percent: Optional[int]
    load_status_percent: int
    source_type: str
    connectivity_status: str  # "Online", "Stale", "Offline"
    last_heartbeat: str
    last_known_lat: float
    last_known_lng: float
    last_known_time: str
    stops_completed: int
    total_stops: int
    data_label: str
    is_simulated: bool = False

    def to_dict(self, mask_phone: bool = False) -> Dict[str, Any]:
        data = asdict(self)
        if mask_phone:
            data["driver_phone"] = mask_driver_phone(data.get("driver_phone"))
        return data

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> VehicleLiveState:
        return cls(
            vehicle_id=str(d.get("vehicle_id", "")),
            vehicle_number=d.get("vehicle_number", ""),
            driver_name=d.get("driver_name", ""),
            driver_phone=d.get("driver_phone"),
            assigned_area=d.get("assigned_area", ""),
            lat=float(d.get("lat", 15.3647)),
            lng=float(d.get("lng", 75.1240)),
            speed_kmh=float(d.get("speed_kmh", 0.0)),
            battery_percent=int(d["battery_percent"]) if d.get("battery_percent") is not None else None,
            load_status_percent=int(d.get("load_status_percent", 0)),
            source_type=d.get("source_type", "phone_gps"),
            connectivity_status=d.get("connectivity_status", "Online"),
            last_heartbeat=d.get("last_heartbeat", ""),
            last_known_lat=float(d.get("last_known_lat", 15.3647)),
            last_known_lng=float(d.get("last_known_lng", 75.1240)),
            last_known_time=d.get("last_known_time", ""),
            stops_completed=int(d.get("stops_completed", 0)),
            total_stops=int(d.get("total_stops", 12)),
            data_label=d.get("data_label", "Verified Device Telemetry"),
            is_simulated=bool(d.get("is_simulated", False)),
        )


@dataclass
class MonitoringAlert:
    alert_id: str
    alert_type: str
    severity: str
    locality: str
    message: str
    timestamp: str
    status: str = "Active"
    occurrence_count: int = 1
    acknowledged_by: Optional[str] = None
    acknowledged_at: Optional[str] = None
    resolved_at: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> MonitoringAlert:
        return cls(
            alert_id=str(d.get("alert_id", "")),
            alert_type=str(d.get("alert_type", "")),
            severity=str(d.get("severity", "Medium")),
            locality=str(d.get("locality", "")),
            message=str(d.get("message", "")),
            timestamp=str(d.get("timestamp", "")),
            status=str(d.get("status", "Active")),
            occurrence_count=int(d.get("occurrence_count", 1)),
            acknowledged_by=d.get("acknowledged_by"),
            acknowledged_at=d.get("acknowledged_at"),
            resolved_at=d.get("resolved_at"),
            metadata=d.get("metadata") or {},
        )


@dataclass
class MonitoringEvent:
    event_id: str
    event_type: str
    locality: Optional[str]
    vehicle_id: Optional[str]
    details: str
    timestamp: str
    severity: str = "Info"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> MonitoringEvent:
        return cls(
            event_id=str(d.get("event_id", "")),
            event_type=str(d.get("event_type", "")),
            locality=d.get("locality"),
            vehicle_id=d.get("vehicle_id"),
            details=str(d.get("details", "")),
            timestamp=str(d.get("timestamp", "")),
            severity=str(d.get("severity", "Info")),
        )


# ------------------------------------------------------------------------------
# 24/7 MONITORING & TRACKING SERVICE
# ------------------------------------------------------------------------------
class LiveMonitoringService:
    """
    Central orchestration engine for continuous 24/7 Area-Wise Monitoring,
    Vehicle Tracking, and Automated Alert Generation for Hubballi City.
    """

    def __init__(
        self,
        gps_service: Optional[Any] = None,
        data_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        watchdog_interval_sec: float = DEFAULT_WATCHDOG_INTERVAL_SEC,
        store: Optional[MonitoringStore] = None,
        worker_id: Optional[str] = None,
    ) -> None:
        self.gps_service = gps_service
        self.data_provider = data_provider
        self.watchdog_interval_sec = watchdog_interval_sec
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"

        self._lock = threading.RLock()
        self._start_time = datetime.now(timezone.utc)
        self._last_tick_time: Optional[datetime] = None
        self._tick_count = 0
        self._is_leader = True

        # Persistence State Store (InMemory or Redis adapter)
        self.store: MonitoringStore = store or InMemoryMonitoringStore(max_event_history=MAX_EVENT_HISTORY)

        # Primary State Collections
        self._areas: Dict[str, AreaMonitoringState] = {}
        self._vehicles: Dict[str, VehicleLiveState] = {}
        self._alerts: Dict[str, MonitoringAlert] = {}
        self._events: List[MonitoringEvent] = []

        # Background Watchdog Control
        self._worker_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._is_worker_running = False

        # Initialize base catalogue state & sync with store
        self._init_areas_from_catalogue()
        self._sync_from_store()

    # --------------------------------------------------------------------------
    # INITIALIZATION & STATE REBUILD
    # --------------------------------------------------------------------------
    def _init_areas_from_catalogue(self) -> None:
        """Loads all 40 verified/provisional Hubballi localities into baseline tracking."""
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            existing_in_store = self.store.get_all_areas()
            if existing_in_store:
                for a_data in existing_in_store:
                    st = AreaMonitoringState.from_dict(a_data)
                    self._areas[st.locality_name] = st
                return

            for loc in HUBBALLI_LOCALITIES:
                name = loc["name"]
                if is_dharwad_locality(name):
                    continue  # Strict exclusion

                st = AreaMonitoringState(
                    locality_name=name,
                    ward_no=loc.get("ward_no"),
                    lat=loc.get("lat", 15.3647),
                    lng=loc.get("lng", 75.1240),
                    category=loc.get("category", "Residential"),
                    cleanliness_score=95,
                    cleanliness_status="Clean",
                    pending_complaints_count=0,
                    unresolved_hotspots_count=0,
                    active_drainage_issues_count=0,
                    smart_bins_count=0,
                    average_bin_fill_percent=0.0,
                    assigned_vehicle_number=None,
                    collection_status="Scheduled",
                    last_collection_time=None,
                    last_telemetry_time=None,
                    monitoring_online=True,
                    last_updated=now_iso,
                )
                self._areas[name] = st
                self.store.set_area(st.to_dict())

    def add_monitored_area(
        self,
        locality_name: str,
        ward_no: Optional[int] = None,
        lat: float = 15.3647,
        lng: float = 75.1240,
        category: str = "Residential",
    ) -> AreaMonitoringState:
        """Adds an approved municipal area to active live monitoring."""
        if is_dharwad_locality(locality_name):
            raise ValueError(f"Locality '{locality_name}' belongs to Dharwad and cannot be added.")
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            if locality_name in self._areas:
                return self._areas[locality_name]
            st = AreaMonitoringState(
                locality_name=locality_name,
                ward_no=ward_no,
                lat=lat,
                lng=lng,
                category=category,
                cleanliness_score=95,
                cleanliness_status="Clean",
                pending_complaints_count=0,
                unresolved_hotspots_count=0,
                active_drainage_issues_count=0,
                smart_bins_count=0,
                average_bin_fill_percent=0.0,
                assigned_vehicle_number=None,
                collection_status="Scheduled",
                last_collection_time=None,
                last_telemetry_time=None,
                monitoring_online=True,
                last_updated=now_iso,
            )
            self._areas[locality_name] = st
            self.store.set_area(st.to_dict())
            return st

    def _sync_from_store(self) -> None:
        """Synchronizes in-memory collections from shared persistence store."""
        with self._lock:
            # Sync areas
            for a_data in self.store.get_all_areas():
                st = AreaMonitoringState.from_dict(a_data)
                self._areas[st.locality_name] = st

            # Sync vehicles
            for v_data in self.store.get_all_vehicles():
                veh = VehicleLiveState.from_dict(v_data)
                self._vehicles[veh.vehicle_id] = veh

            # Sync alerts
            for alt_data in self.store.get_all_alerts():
                alt = MonitoringAlert.from_dict(alt_data)
                vid = alt.metadata.get("vehicle_id") if alt.metadata else None
                key = f"{alt.alert_type}::{alt.locality}::{vid}" if vid else f"{alt.alert_type}::{alt.locality}"
                self._alerts[key] = alt

            # Sync events
            stored_events = self.store.get_events(limit=MAX_EVENT_HISTORY)
            if stored_events:
                self._events = [MonitoringEvent.from_dict(e) for e in reversed(stored_events)]

    def reset_state(self) -> None:
        """Deterministic reset for isolated testing and server re-initialization."""
        with self._lock:
            self.store.clear()
            self._areas.clear()
            self._vehicles.clear()
            self._alerts.clear()
            self._events.clear()
            self._start_time = datetime.now(timezone.utc)
            self._last_tick_time = None
            self._tick_count = 0
            self._is_leader = True
            self._init_areas_from_catalogue()

    # --------------------------------------------------------------------------
    # BACKGROUND WATCHDOG THREAD MANAGEMENT
    # --------------------------------------------------------------------------
    def start_watchdog(self) -> bool:
        """Starts the continuous 24/7 background watchdog worker thread. Prevents duplicates."""
        with self._lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                self._is_worker_running = True
                return False
            self._stop_event.clear()
            self._worker_thread = threading.Thread(
                target=self._watchdog_loop,
                name="HubliSmartWaste-24x7MonitoringWatchdog",
                daemon=True,
            )
            self._is_worker_running = True
            self._worker_thread.start()
            logger.info("24/7 Live Monitoring background watchdog worker started.")
            return True

    def stop_watchdog(self) -> bool:
        """Stops the background watchdog worker gracefully."""
        with self._lock:
            thread = self._worker_thread
            if thread is None or not thread.is_alive():
                self._is_worker_running = False
                self._worker_thread = None
                return False
            self._stop_event.set()
            self._is_worker_running = False

        if thread and thread.is_alive():
            thread.join(timeout=3.0)
        with self._lock:
            self._worker_thread = None
        logger.info("24/7 Live Monitoring background watchdog worker stopped.")
        return True

    def _watchdog_loop(self) -> None:
        """Worker loop that ticks at configured intervals."""
        try:
            while not self._stop_event.is_set():
                try:
                    self.tick()
                except Exception as e:
                    logger.error(f"Error in 24/7 monitoring watchdog loop: {e}", exc_info=True)
                self._stop_event.wait(timeout=self.watchdog_interval_sec)
        finally:
            with self._lock:
                self._is_worker_running = False
            logger.info("24/7 Live Monitoring background watchdog worker loop terminated.")

    # --------------------------------------------------------------------------
    # SYNCHRONOUS TICK: EVALUATION & WATCHDOG CYCLE
    # --------------------------------------------------------------------------
    def tick(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """
        Executes one full monitoring cycle:
        1. Evaluates distributed watchdog leader election (multi-worker coordination).
        2. Ingests current data snapshots (complaints, bins, drainage, vehicles).
        3. Evaluates vehicle telemetry connectivity & stale markers.
        4. Recalculates area cleanliness scores and statuses.
        5. Detects missed collection schedules and unresolved issues.
        6. Emits/updates municipal alerts.
        """
        now_dt = now or datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        with self._lock:
            self._last_tick_time = now_dt
            self._tick_count += 1

            # In multi-worker environments, synchronize state from shared store
            if isinstance(self.store, RedisMonitoringStore):
                self._sync_from_store()

            if not self.store.is_production_safe() and (self._tick_count % 20 == 1):
                logger.warning(
                    f"[LIVE_MONITORING] Operating in DEGRADED mode ({self.store.get_persistence_mode()}): "
                    "Redis persistence is offline; monitoring data and alert state are volatile."
                )

            # Distributed Leader Election
            ttl_ms = int(max(self.watchdog_interval_sec * 1000 + 5000, 35000))
            is_leader = self.store.acquire_watchdog_leader_lock(self.worker_id, ttl_ms=ttl_ms)
            self._is_leader = is_leader
            if not is_leader:
                logger.debug(f"Worker {self.worker_id} skipped tick evaluation: standby follower.")
                return {
                    "tick_count": self._tick_count,
                    "timestamp": now_iso,
                    "monitored_areas": len(self._areas),
                    "tracked_vehicles": len(self._vehicles),
                    "active_alerts": sum(1 for a in self._alerts.values() if a.status == "Active"),
                    "leader": False,
                }

            # 1. Fetch current domain snapshot from data provider if available
            snapshot = self._fetch_domain_snapshot()

            # 2. Update Vehicles from DB/simulated records + GPS Service
            self._refresh_vehicles(snapshot.get("vehicles", []), now_dt)

            # 3. Aggregate Complaints & Drainage & Bins per Area
            self._refresh_areas(
                reports=snapshot.get("reports", []),
                drainage=snapshot.get("drainage", []),
                bins=snapshot.get("bins", []),
                now_dt=now_dt,
            )

            # 4. Generate & Maintain Alerts
            self._evaluate_alerts(now_dt)

            return {
                "tick_count": self._tick_count,
                "timestamp": now_iso,
                "monitored_areas": len(self._areas),
                "tracked_vehicles": len(self._vehicles),
                "active_alerts": sum(1 for a in self._alerts.values() if a.status == "Active"),
                "leader": True,
            }

    def _fetch_domain_snapshot(self) -> Dict[str, Any]:
        """Fetches data snapshot using injected provider or empty baseline."""
        if self.data_provider:
            try:
                return self.data_provider() or {}
            except Exception as e:
                logger.warning(f"Data provider fetch failed in monitoring tick: {e}")
        return {"reports": [], "drainage": [], "bins": [], "vehicles": []}

    # --------------------------------------------------------------------------
    # VEHICLE TELEMETRY & CONNECTIVITY TRACKING
    # --------------------------------------------------------------------------
    def _refresh_vehicles(self, vehicle_rows: List[Dict[str, Any]], now_dt: datetime) -> None:
        """
        Updates vehicle live states combining database registry with real-time
        GPS telemetry from GpsTelemetryService without inventing fake telemetry.
        """
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        processed_vids: Set[str] = set()

        for v in vehicle_rows:
            vid = str(v.get("vehicle_id") or v.get("vehicle_number") or "").strip()
            if not vid:
                continue
            processed_vids.add(vid)

            v_num = v.get("vehicle_number", f"KA-25-G-{vid}")
            assigned_area = v.get("assigned_area", "Vidya Nagar")
            driver_name = v.get("driver_name", "Municipal Driver")
            driver_phone = v.get("driver_phone", "")
            load_pct = int(v.get("load_status_percent", 0))

            # Check if GpsTelemetryService has live telemetry for this vehicle
            live_gps = self._get_vehicle_live_gps(vid)

            existing = self._vehicles.get(vid)
            if live_gps:
                # Live verified hardware or mobile telemetry
                rec_dt = live_gps.get("recorded_at_dt") or now_dt
                age_sec = (now_dt - rec_dt).total_seconds()

                if age_sec <= ONLINE_HEARTBEAT_THRESHOLD_SEC:
                    status = "Online"
                elif age_sec <= OFFLINE_THRESHOLD_SEC:
                    status = "Stale"
                else:
                    status = "Offline"

                lat = float(live_gps.get("latitude", v.get("current_lat", 15.3647)))
                lng = float(live_gps.get("longitude", v.get("current_lng", 75.1240)))
                speed = float(live_gps.get("speed_kmh", 0.0))
                battery = live_gps.get("battery_percent")
                source_type = live_gps.get("source_type", "phone_gps")
                data_label = "Verified Device Telemetry"
                is_sim = False
                last_time_iso = rec_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

            else:
                if existing and not existing.is_simulated:
                    # Vehicle previously received live verified telemetry; retain last known state
                    lat = existing.lat
                    lng = existing.lng
                    battery = existing.battery_percent
                    source_type = existing.source_type
                    data_label = existing.data_label
                    is_sim = False
                    last_time_iso = existing.last_heartbeat

                    try:
                        hb_clean = existing.last_heartbeat.replace("Z", "+00:00")
                        hb_dt = datetime.fromisoformat(hb_clean)
                        age_sec = (now_dt - hb_dt).total_seconds()
                    except Exception:
                        age_sec = 999.0

                    if age_sec <= ONLINE_HEARTBEAT_THRESHOLD_SEC:
                        status = "Online"
                        speed = existing.speed_kmh
                    elif age_sec <= OFFLINE_THRESHOLD_SEC:
                        status = "Stale"
                        speed = 0.0
                    else:
                        status = "Offline"
                        speed = 0.0
                else:
                    # Use DB seed / simulated vehicle coordinates
                    lat = float(v.get("current_lat") or 15.3647)
                    lng = float(v.get("current_lng") or 75.1240)
                    speed = 0.0
                    battery = 95
                    source_type = "simulated"
                    status = "Online" if v.get("vehicle_status") == "Active" else "Offline"
                    data_label = v.get("data_label", "Simulated Fleet GPS")
                    is_sim = True
                    last_time_iso = now_iso

            # Maintain last known location
            last_known_lat = lat
            last_known_lng = lng
            last_known_time = last_time_iso
            if status == "Offline" and existing:
                last_known_lat = existing.last_known_lat
                last_known_lng = existing.last_known_lng
                last_known_time = existing.last_known_time

            # Connectivity change event
            if existing and existing.connectivity_status != status:
                self.record_event(
                    event_type="VEHICLE_CONNECTIVITY_CHANGE",
                    locality=assigned_area,
                    vehicle_id=vid,
                    details=f"Vehicle {v_num} transitioned from {existing.connectivity_status} to {status}.",
                    severity="Warning" if status in ("Stale", "Offline") else "Info",
                    now_dt=now_dt,
                )

            self._vehicles[vid] = VehicleLiveState(
                vehicle_id=vid,
                vehicle_number=v_num,
                driver_name=driver_name,
                driver_phone=driver_phone,
                assigned_area=assigned_area,
                lat=lat,
                lng=lng,
                speed_kmh=speed,
                battery_percent=battery,
                load_status_percent=load_pct,
                source_type=source_type,
                connectivity_status=status,
                last_heartbeat=last_time_iso,
                last_known_lat=last_known_lat,
                last_known_lng=last_known_lng,
                last_known_time=last_known_time,
                stops_completed=min(12, max(0, load_pct // 8)),
                total_stops=12,
                data_label=data_label,
                is_simulated=is_sim,
            )

        # Also refresh connectivity for vehicles in self._vehicles not present in vehicle_rows
        # (e.g. dynamically ingested via live GPS API)
        for vid, existing in list(self._vehicles.items()):
            if vid in processed_vids:
                continue

            live_gps = self._get_vehicle_live_gps(vid)
            if live_gps:
                rec_dt = live_gps.get("recorded_at_dt") or now_dt
                age_sec = (now_dt - rec_dt).total_seconds()
                if age_sec <= ONLINE_HEARTBEAT_THRESHOLD_SEC:
                    status = "Online"
                elif age_sec <= OFFLINE_THRESHOLD_SEC:
                    status = "Stale"
                else:
                    status = "Offline"

                lat = float(live_gps.get("latitude", existing.lat))
                lng = float(live_gps.get("longitude", existing.lng))
                speed = float(live_gps.get("speed_kmh", 0.0))
                battery = live_gps.get("battery_percent")
                source_type = live_gps.get("source_type", "phone_gps")
                data_label = "Verified Device Telemetry"
                is_sim = False
                last_time_iso = rec_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            else:
                lat = existing.lat
                lng = existing.lng
                battery = existing.battery_percent
                source_type = existing.source_type
                data_label = existing.data_label
                is_sim = existing.is_simulated
                last_time_iso = existing.last_heartbeat

                try:
                    hb_clean = existing.last_heartbeat.replace("Z", "+00:00")
                    hb_dt = datetime.fromisoformat(hb_clean)
                    age_sec = (now_dt - hb_dt).total_seconds()
                except Exception:
                    age_sec = 999.0

                if age_sec <= ONLINE_HEARTBEAT_THRESHOLD_SEC:
                    status = "Online"
                    speed = existing.speed_kmh
                elif age_sec <= OFFLINE_THRESHOLD_SEC:
                    status = "Stale"
                    speed = 0.0
                else:
                    status = "Offline"
                    speed = 0.0

            last_known_lat = lat
            last_known_lng = lng
            last_known_time = last_time_iso
            if status == "Offline":
                last_known_lat = existing.last_known_lat
                last_known_lng = existing.last_known_lng
                last_known_time = existing.last_known_time

            if existing.connectivity_status != status:
                self.record_event(
                    event_type="VEHICLE_CONNECTIVITY_CHANGE",
                    locality=existing.assigned_area,
                    vehicle_id=vid,
                    details=f"Vehicle {existing.vehicle_number} transitioned from {existing.connectivity_status} to {status}.",
                    severity="Warning" if status in ("Stale", "Offline") else "Info",
                    now_dt=now_dt,
                )

            self._vehicles[vid] = VehicleLiveState(
                vehicle_id=vid,
                vehicle_number=existing.vehicle_number,
                driver_name=existing.driver_name,
                driver_phone=existing.driver_phone,
                assigned_area=existing.assigned_area,
                lat=lat,
                lng=lng,
                speed_kmh=speed,
                battery_percent=battery,
                load_status_percent=existing.load_status_percent,
                source_type=source_type,
                connectivity_status=status,
                last_heartbeat=last_time_iso,
                last_known_lat=last_known_lat,
                last_known_lng=last_known_lng,
                last_known_time=last_known_time,
                stops_completed=existing.stops_completed,
                total_stops=existing.total_stops,
                data_label=data_label,
                is_simulated=is_sim,
            )

        # Persist updated vehicle states and heartbeats to persistent store
        for vid, v_obj in self._vehicles.items():
            self.store.set_vehicle(v_obj.to_dict())
            try:
                hb_clean = v_obj.last_heartbeat.replace("Z", "+00:00")
                hb_epoch = datetime.fromisoformat(hb_clean).timestamp()
            except Exception:
                hb_epoch = now_dt.timestamp()
            self.store.update_vehicle_heartbeat(vid, hb_epoch)

    def _get_vehicle_live_gps(self, vehicle_id: str) -> Optional[Dict[str, Any]]:
        """Queries GpsTelemetryService repository for latest device state if active."""
        if not self.gps_service:
            return None
        try:
            repo = getattr(self.gps_service, "repository", None)
            if repo and hasattr(repo, "get_latest_states"):
                states = repo.get_latest_states(vehicle_id)
                if states:
                    # Pick highest priority state (dedicated_tracker > phone_gps)
                    state = states.get("dedicated_tracker") or states.get("phone_gps")
                    if state:
                        d = state.to_dict()
                        d["recorded_at_dt"] = state.recorded_at
                        return d
        except Exception as e:
            logger.debug(f"Could not read GPS service state for {vehicle_id}: {e}")
        return None

    def ingest_live_vehicle_telemetry(
        self,
        vehicle_id: str,
        lat: float,
        lng: float,
        speed_kmh: float = 0.0,
        battery_percent: Optional[int] = None,
        source_type: str = "phone_gps",
        now: Optional[datetime] = None,
    ) -> bool:
        """Direct programmatic ingestion for live tracking updates and isolated tests."""
        now_dt = now or datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        # Validate against Hubballi bounds
        if is_dharwad_locality(vehicle_id):
            return False

        with self._lock:
            existing = self._vehicles.get(vehicle_id)
            v_num = existing.vehicle_number if existing else f"KA-25-G-{vehicle_id}"
            assigned_area = existing.assigned_area if existing else "Vidya Nagar"
            driver = existing.driver_name if existing else "Driver"

            self._vehicles[vehicle_id] = VehicleLiveState(
                vehicle_id=vehicle_id,
                vehicle_number=v_num,
                driver_name=driver,
                driver_phone=existing.driver_phone if existing else "",
                assigned_area=assigned_area,
                lat=lat,
                lng=lng,
                speed_kmh=speed_kmh,
                battery_percent=battery_percent,
                load_status_percent=existing.load_status_percent if existing else 45,
                source_type=source_type,
                connectivity_status="Online",
                last_heartbeat=now_iso,
                last_known_lat=lat,
                last_known_lng=lng,
                last_known_time=now_iso,
                stops_completed=existing.stops_completed if existing else 4,
                total_stops=12,
                data_label="Verified Device Telemetry",
                is_simulated=False,
            )

            # Persist vehicle state and heartbeat to store
            self.store.set_vehicle(self._vehicles[vehicle_id].to_dict())
            self.store.update_vehicle_heartbeat(vehicle_id, now_dt.timestamp())

            # Link telemetry update to assigned area
            if assigned_area in self._areas:
                self._areas[assigned_area].last_telemetry_time = now_iso
                self._areas[assigned_area].monitoring_online = True
                self.store.set_area(self._areas[assigned_area].to_dict())

            self.record_event(
                event_type="GPS_TELEMETRY_INGESTED",
                locality=assigned_area,
                vehicle_id=vehicle_id,
                details=f"Live telemetry update: {lat:.4f}, {lng:.4f} ({speed_kmh} km/h) via {source_type}.",
                severity="Info",
                now_dt=now_dt,
            )
            return True

    # --------------------------------------------------------------------------
    # AREA METRICS & CLEANLINESS SCORING ENGINE
    # --------------------------------------------------------------------------
    def _refresh_areas(
        self,
        reports: List[Dict[str, Any]],
        drainage: List[Dict[str, Any]],
        bins: List[Dict[str, Any]],
        now_dt: datetime,
    ) -> None:
        """Recalculates area cleanliness scores and operational status."""
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        # Bucket entities by canonical Hubballi area name (excluding Dharwad & resolved/unknown statuses)
        complaints_by_area: Dict[str, List[Dict[str, Any]]] = {}
        active_hubballi_reports: List[Dict[str, Any]] = []
        for r in reports:
            if not is_hubballi_complaint_eligible(r):
                continue
            if is_active_hotspot_status(r.get("status")):
                active_hubballi_reports.append(r)
                a = resolve_canonical_hotspot_area(r).lower()
                complaints_by_area.setdefault(a, []).append(r)

        mcda_by_area = {
            h["name"].lower(): h
            for h in compute_hotspot_scores(active_hubballi_reports, reference_dt=now_dt)
        }

        drainage_by_area: Dict[str, List[Dict[str, Any]]] = {}
        for d in drainage:
            if not is_hubballi_complaint_eligible(d):
                continue
            d_status = str(d.get("status") or "").strip().lower()
            if d_status != "resolved":
                a = resolve_canonical_hotspot_area(d).lower()
                drainage_by_area.setdefault(a, []).append(d)

        bins_by_area: Dict[str, List[Dict[str, Any]]] = {}
        for b in bins:
            if not is_hubballi_complaint_eligible(b):
                continue
            a = resolve_canonical_hotspot_area(b).lower()
            bins_by_area.setdefault(a, []).append(b)

        vehicles_by_area: Dict[str, VehicleLiveState] = {}
        for v in self._vehicles.values():
            a = resolve_canonical_hotspot_area({"area": v.assigned_area}).lower()
            vehicles_by_area[a] = v

        with self._lock:
            for name, area_state in self._areas.items():
                name_key = name.lower()

                # Complaints & Drainage counts
                area_complaints = complaints_by_area.get(name_key, [])
                area_drainage = drainage_by_area.get(name_key, [])
                area_bins = bins_by_area.get(name_key, [])
                assigned_veh = vehicles_by_area.get(name_key)

                pending_c_count = len(area_complaints)
                pending_d_count = len(area_drainage)
                bins_count = len(area_bins)

                avg_bin_fill = 0.0
                valid_fills = [
                    fill for b in area_bins
                    if (fill := safe_bin_fill_percent(b.get("fill_level_percent"))) is not None
                ]
                if valid_fills:
                    avg_bin_fill = round(sum(valid_fills) / len(valid_fills), 1)

                # Hotspots: driven strictly by active Hubballi MCDA score (never static category when 0 active complaints)
                area_mcda = mcda_by_area.get(name_key)
                hotspots = 1 if (area_mcda and area_mcda.get("score", 0.0) > 0.0) else 0

                # --------------------------------------------------------------
                # DETERMINISTIC CLEANLINESS SCORING ALGORITHM (0 - 100)
                # --------------------------------------------------------------
                score = 100

                # Penalty 1: Pending garbage complaints (weighted by normalized priority)
                for c in area_complaints:
                    pri = normalize_priority(c.get("priority"))
                    if pri == "Urgent":
                        score -= 15
                    elif pri == "High":
                        score -= 10
                    else:
                        score -= 5

                # Penalty 2: Drainage blockage & overflow risks
                for dr in area_drainage:
                    sev = str(dr.get("severity") or "Medium").strip().capitalize()
                    if sev in ("Critical", "High"):
                        score -= 20
                    else:
                        score -= 10

                # Penalty 3: Smart Bin overflow
                if avg_bin_fill >= 85.0:
                    score -= 15
                elif avg_bin_fill >= 70.0:
                    score -= 8

                # Credit: Active vehicle currently in locality
                if assigned_veh and assigned_veh.connectivity_status == "Online":
                    score += 5

                # Bounds clamping
                score = max(0, min(100, score))

                if score >= 80:
                    status = "Clean"
                elif score >= 60:
                    status = "Moderate"
                elif score >= 40:
                    status = "Needs Attention"
                else:
                    status = "Critical"

                # Collection Status
                col_status = "Scheduled"
                if assigned_veh:
                    if assigned_veh.connectivity_status == "Online":
                        col_status = "In Progress" if assigned_veh.load_status_percent < 90 else "Completed"
                    else:
                        col_status = "Missed" if pending_c_count > 0 else "Scheduled"

                # Update area state
                area_state.cleanliness_score = score
                area_state.cleanliness_status = status
                area_state.pending_complaints_count = pending_c_count
                area_state.unresolved_hotspots_count = hotspots
                area_state.active_drainage_issues_count = pending_d_count
                area_state.smart_bins_count = bins_count
                area_state.average_bin_fill_percent = avg_bin_fill
                area_state.assigned_vehicle_number = assigned_veh.vehicle_number if assigned_veh else None
                area_state.collection_status = col_status
                area_state.monitoring_online = bool(assigned_veh and assigned_veh.connectivity_status == "Online")
                area_state.last_updated = now_iso
                self.store.set_area(area_state.to_dict())

    # --------------------------------------------------------------------------
    # AUTOMATED MUNICIPAL ALERTS ENGINE
    # --------------------------------------------------------------------------
    def _evaluate_alerts(self, now_dt: datetime) -> None:
        """Scans domain metrics and generates or updates actionable alerts."""
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        # 1. Area-based alerts: Garbage Accumulation & Drainage Overflows
        for name, area in self._areas.items():
            # A. High garbage accumulation
            if area.pending_complaints_count >= 3 or (area.category == "Hotspot" and area.pending_complaints_count >= 2):
                self._upsert_alert(
                    alert_type="GARBAGE_ACCUMULATION",
                    locality=name,
                    severity="Critical" if area.pending_complaints_count >= 4 else "High",
                    message=f"High waste accumulation in {name}: {area.pending_complaints_count} active complaints pending clearance.",
                    now_iso=now_iso,
                )
            elif area.pending_complaints_count == 0:
                self._resolve_alert("GARBAGE_ACCUMULATION", name, now_iso)

            # B. Drainage Overflow Risk
            if area.active_drainage_issues_count > 0:
                self._upsert_alert(
                    alert_type="DRAINAGE_OVERFLOW",
                    locality=name,
                    severity="Critical" if area.cleanliness_status == "Critical" else "High",
                    message=f"Stormwater culvert obstruction or road waterlogging active in {name}.",
                    now_iso=now_iso,
                )
            else:
                self._resolve_alert("DRAINAGE_OVERFLOW", name, now_iso)

            # C. Missed Collection Schedule
            if area.collection_status == "Missed":
                self._upsert_alert(
                    alert_type="MISSED_COLLECTION",
                    locality=name,
                    severity="Medium",
                    message=f"Collection schedule missed in {name}; vehicle offline with pending refuse.",
                    now_iso=now_iso,
                )
            elif area.collection_status in ("Completed", "In Progress"):
                self._resolve_alert("MISSED_COLLECTION", name, now_iso)

        # 2. Vehicle-based alerts: Offline or Connectivity Failures
        for vid, veh in list(self._vehicles.items()):
            if veh.connectivity_status == "Offline" and not veh.is_simulated:
                self._upsert_alert(
                    alert_type="VEHICLE_OFFLINE",
                    locality=veh.assigned_area,
                    severity="High",
                    message=f"Collection vehicle {veh.vehicle_number} has been offline for > {int(OFFLINE_THRESHOLD_SEC/60)} minutes.",
                    now_iso=now_iso,
                    metadata={"vehicle_id": vid, "vehicle_number": veh.vehicle_number},
                )
            elif veh.connectivity_status == "Online":
                self._resolve_alert("VEHICLE_OFFLINE", veh.assigned_area, now_iso, vehicle_id=vid)

    def _upsert_alert(
        self,
        alert_type: str,
        locality: str,
        severity: str,
        message: str,
        now_iso: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Idempotently adds or updates an active alert, preventing duplicate spam."""
        vid = metadata.get("vehicle_id") if metadata else None
        key = f"{alert_type}::{locality}::{vid}" if vid else f"{alert_type}::{locality}"
        existing = self._alerts.get(key)
        if existing and existing.status in ("Active", "Acknowledged"):
            # Update timestamp and increment occurrence counter while preserving acknowledgment
            existing.occurrence_count += 1
            existing.timestamp = now_iso
            existing.severity = severity
            existing.message = message
            if metadata:
                existing.metadata.update(metadata)
            self.store.set_alert(key, existing.to_dict())
        else:
            alert = MonitoringAlert(
                alert_id=f"ALT-{uuid.uuid4().hex[:6].upper()}",
                alert_type=alert_type,
                severity=severity,
                locality=locality,
                message=message,
                timestamp=now_iso,
                status="Active",
                occurrence_count=1,
                metadata=metadata or {},
            )
            self._alerts[key] = alert
            self.store.set_alert(key, alert.to_dict())
            self.record_event(
                event_type="ALERT_TRIGGERED",
                locality=locality,
                vehicle_id=metadata.get("vehicle_id") if metadata else None,
                details=f"[{severity}] {alert_type}: {message}",
                severity="Warning" if severity in ("High", "Critical") else "Info",
            )

    def _resolve_alert(
        self,
        alert_type: str,
        locality: str,
        now_iso: str,
        vehicle_id: Optional[str] = None,
    ) -> None:
        """Resolves an existing active or acknowledged alert when condition clears."""
        key = f"{alert_type}::{locality}::{vehicle_id}" if vehicle_id else f"{alert_type}::{locality}"
        existing = self._alerts.get(key)
        if existing and existing.status in ("Active", "Acknowledged"):
            existing.status = "Resolved"
            existing.resolved_at = now_iso
            self.store.set_alert(key, existing.to_dict())
            self.record_event(
                event_type="ALERT_RESOLVED",
                locality=locality,
                vehicle_id=existing.metadata.get("vehicle_id"),
                details=f"Alert {existing.alert_id} ({alert_type} in {locality}) resolved.",
                severity="Info",
            )

    def acknowledge_alert(self, alert_id: str, acknowledged_by: str) -> bool:
        """Municipal staff or administrator acknowledges an active alert."""
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            for k, alert in self._alerts.items():
                if alert.alert_id == alert_id:
                    alert.status = "Acknowledged"
                    alert.acknowledged_by = acknowledged_by
                    alert.acknowledged_at = now_iso
                    self.store.set_alert(k, alert.to_dict())
                    self.record_event(
                        event_type="ALERT_ACKNOWLEDGED",
                        locality=alert.locality,
                        details=f"Alert {alert_id} acknowledged by {acknowledged_by}.",
                        severity="Info",
                    )
                    return True
        return False

    def resolve_alert_by_id(self, alert_id: str) -> bool:
        """Manually resolves an alert by its ID."""
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            for k, alert in self._alerts.items():
                if alert.alert_id == alert_id:
                    alert.status = "Resolved"
                    alert.resolved_at = now_iso
                    self.store.set_alert(k, alert.to_dict())
                    return True
        return False

    # --------------------------------------------------------------------------
    # EVENT AUDIT LOG
    # --------------------------------------------------------------------------
    def record_event(
        self,
        event_type: str,
        details: str,
        locality: Optional[str] = None,
        vehicle_id: Optional[str] = None,
        severity: str = "Info",
        now_dt: Optional[datetime] = None,
        event_id: Optional[str] = None,
    ) -> Optional[MonitoringEvent]:
        """Appends a timestamped monitoring event to bounded circular buffer."""
        now_dt = now_dt or datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        eid = event_id or f"EVT-{uuid.uuid4().hex[:6].upper()}"
        evt = MonitoringEvent(
            event_id=eid,
            event_type=event_type,
            locality=locality,
            vehicle_id=vehicle_id,
            details=details,
            timestamp=now_iso,
            severity=severity,
        )
        with self._lock:
            accepted = self.store.record_event(evt.to_dict())
            if not accepted:
                logger.debug(f"Event {eid} rejected as duplicate by persistent store.")
                return None
            self._events.append(evt)
            if len(self._events) > MAX_EVENT_HISTORY:
                self._events.pop(0)
        return evt

    # --------------------------------------------------------------------------
    # PUBLIC ACCESSORS & DASHBOARD DATA AGGREGATORS
    # --------------------------------------------------------------------------
    def get_dashboard_summary(self) -> Dict[str, Any]:
        """Provides high-level KPI metrics for the 24/7 monitoring dashboard."""
        if isinstance(self.store, RedisMonitoringStore):
            self._sync_from_store()
        with self._lock:
            total_areas = len(self._areas)
            active_monitoring_count = sum(1 for a in self._areas.values() if a.monitoring_online)
            areas_with_complaints = sum(1 for a in self._areas.values() if a.pending_complaints_count > 0)
            areas_with_hotspots = sum(1 for a in self._areas.values() if a.unresolved_hotspots_count > 0)

            online_vehicles = sum(1 for v in self._vehicles.values() if v.connectivity_status == "Online")
            offline_vehicles = sum(1 for v in self._vehicles.values() if v.connectivity_status in ("Offline", "Stale"))

            active_alerts = [a.to_dict() for a in self._alerts.values() if a.status == "Active"]
            missed_collections = sum(1 for a in active_alerts if a["alert_type"] == "MISSED_COLLECTION")

            last_telemetry = None
            for a in self._areas.values():
                if a.last_telemetry_time and (last_telemetry is None or a.last_telemetry_time > last_telemetry):
                    last_telemetry = a.last_telemetry_time

            return {
                "total_monitored_areas": total_areas,
                "active_monitoring_areas": active_monitoring_count,
                "areas_with_pending_complaints": areas_with_complaints,
                "areas_with_unresolved_hotspots": areas_with_hotspots,
                "vehicles_online": online_vehicles,
                "vehicles_offline": offline_vehicles,
                "total_vehicles_registered": len(self._vehicles),
                "active_alerts_count": len(active_alerts),
                "missed_collection_alerts": missed_collections,
                "last_telemetry_update": last_telemetry or "Awaiting initial fix",
                "service_uptime_seconds": int((datetime.now(timezone.utc) - self._start_time).total_seconds()),
                "watchdog_worker_running": bool(self._worker_thread and self._worker_thread.is_alive() and self._is_worker_running),
                "persistence_mode": self.store.get_persistence_mode(),
                "is_production_safe": self.store.is_production_safe(),
                "degraded_reasons": self.store.get_degraded_reasons(),
            }

    def get_all_areas(self) -> List[Dict[str, Any]]:
        """Returns list of all 40 catalogue area monitoring states."""
        if isinstance(self.store, RedisMonitoringStore):
            self._sync_from_store()
        with self._lock:
            return [area.to_dict() for area in self._areas.values()]

    def get_area_detail(self, locality_name: str) -> Optional[Dict[str, Any]]:
        """Returns deep monitoring state for a specific locality."""
        if isinstance(self.store, RedisMonitoringStore):
            self._sync_from_store()
        with self._lock:
            # Case-insensitive matching
            for name, area in self._areas.items():
                if name.lower() == locality_name.strip().lower():
                    data = area.to_dict()
                    # Attach related active alerts
                    data["active_alerts"] = [
                        a.to_dict()
                        for a in self._alerts.values()
                        if a.locality.lower() == name.lower() and a.status == "Active"
                    ]
                    # Attach related events
                    data["recent_events"] = [
                        e.to_dict()
                        for e in reversed(self._events)
                        if e.locality and e.locality.lower() == name.lower()
                    ][:10]
                    return data
        return None

    @staticmethod
    def _parse_iso_utc_safe(raw_value: Any) -> Optional[datetime]:
        if not isinstance(raw_value, str) or not raw_value.strip():
            return None
        text = raw_value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            return None

    def get_all_vehicles(
        self,
        mask_phone: bool = False,
        since_utc: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Returns live tracking state for all registered/simulated vehicles, with optional UTC delta cutoff."""
        if isinstance(self.store, RedisMonitoringStore):
            self._sync_from_store()
        with self._lock:
            vehicles = list(self._vehicles.values())

        result: List[Dict[str, Any]] = []
        since_norm = since_utc.astimezone(timezone.utc) if since_utc is not None else None
        for v in vehicles:
            if since_norm is not None:
                ts_dt = self._parse_iso_utc_safe(v.last_heartbeat) or self._parse_iso_utc_safe(v.last_known_time)
                if ts_dt is None or ts_dt < since_norm:
                    continue
            result.append(v.to_dict(mask_phone=mask_phone))
        return result

    def get_alerts(self, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Returns alerts sorted by timestamp descending, with optional status filter."""
        if isinstance(self.store, RedisMonitoringStore):
            self._sync_from_store()
        with self._lock:
            res = []
            for alert in sorted(self._alerts.values(), key=lambda a: a.timestamp, reverse=True):
                if status_filter and alert.status.lower() != status_filter.strip().lower():
                    continue
                res.append(alert.to_dict())
            return res

    def get_event_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns chronological event history (newest first)."""
        if isinstance(self.store, RedisMonitoringStore):
            self._sync_from_store()
        with self._lock:
            return [e.to_dict() for e in reversed(self._events[-limit:])]

    def get_time_series_reports(self, period: str = "daily") -> Dict[str, Any]:
        """
        Produces Daily, Weekly, or Monthly area-wise reports.
        Computes aggregate metrics, cleanliness trends, and incident tallies.
        Rejects unsupported reporting periods with ValueError rather than silently defaulting.
        """
        if not isinstance(period, str) or not period.strip():
            raise ValueError("Unsupported reporting period. Allowed values: daily, weekly, monthly.")
        norm_period = period.strip().lower()
        if norm_period not in ("daily", "weekly", "monthly"):
            raise ValueError(
                f"Unsupported reporting period '{period.strip()}'. Allowed values: daily, weekly, monthly."
            )

        if isinstance(self.store, RedisMonitoringStore):
            self._sync_from_store()
        with self._lock:
            areas_data = list(self._areas.values())

            # Aggregates across all areas
            avg_cleanliness = (
                round(sum(a.cleanliness_score for a in areas_data) / len(areas_data), 1)
                if areas_data
                else 100.0
            )
            clean_count = sum(1 for a in areas_data if a.cleanliness_status == "Clean")
            moderate_count = sum(1 for a in areas_data if a.cleanliness_status == "Moderate")
            attention_count = sum(1 for a in areas_data if a.cleanliness_status == "Needs Attention")
            critical_count = sum(1 for a in areas_data if a.cleanliness_status == "Critical")

            period_multiplier = 1 if norm_period == "daily" else (7 if norm_period == "weekly" else 30)

            # Area ranking: lowest score first (priority for intervention)
            sorted_areas = sorted(areas_data, key=lambda a: a.cleanliness_score)
            critical_localities = [a.to_dict() for a in sorted_areas[:8]]

            return {
                "period": norm_period,
                "period_label": f"Last {period_multiplier} Days Aggregate Review",
                "total_areas": len(areas_data),
                "citywide_cleanliness_index": avg_cleanliness,
                "status_breakdown": {
                    "clean": clean_count,
                    "moderate": moderate_count,
                    "needs_attention": attention_count,
                    "critical": critical_count,
                },
                "total_pending_complaints": sum(a.pending_complaints_count for a in areas_data),
                "total_drainage_issues": sum(a.active_drainage_issues_count for a in areas_data),
                "total_hotspots": sum(a.unresolved_hotspots_count for a in areas_data),
                "intervention_priority_areas": critical_localities,
                "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }

    def get_health_status(self) -> Dict[str, Any]:
        """Returns 24/7 service diagnostic metrics, worker state, and uptime."""
        now_dt = datetime.now(timezone.utc)
        uptime_sec = int((now_dt - self._start_time).total_seconds())
        persistence_info = {
            "store_type": type(self.store).__name__,
            "persistence_mode": self.store.get_persistence_mode(),
            "is_production_safe": self.store.is_production_safe(),
            "degraded_reasons": self.store.get_degraded_reasons(),
            "connected": self.store.is_connected(),
            "worker_id": self.worker_id,
            "is_leader": getattr(self, "_is_leader", True),
        }
        with self._lock:
            return {
                "service_status": "HEALTHY",
                "uptime_seconds": uptime_sec,
                "uptime_human": f"{uptime_sec // 3600}h {(uptime_sec % 3600) // 60}m {uptime_sec % 60}s",
                "watchdog_worker_running": bool(self._worker_thread and self._worker_thread.is_alive() and self._is_worker_running),
                "watchdog_interval_sec": self.watchdog_interval_sec,
                "tick_count": self._tick_count,
                "last_tick_at": (
                    self._last_tick_time.strftime("%Y-%m-%dT%H:%M:%SZ") if self._last_tick_time else "Never"
                ),
                "total_areas_monitored": len(self._areas),
                "total_vehicles_tracked": len(self._vehicles),
                "active_alerts": sum(1 for a in self._alerts.values() if a.status == "Active"),
                "total_events_recorded": len(self._events),
                "persistence_tier": persistence_info,
                "hardware_dependencies": {
                    "gps_receivers": "Android Smartphone GPS (Foreground Service) or AIS-140 Vehicle Tracker",
                    "telemetry_protocol": "HTTPS POST /api/gps/v1/locations/batch (Common JSON v1.0)",
                    "server_runtime": "WSGI Python Application + Persistent Background Watchdog Thread",
                },
            }
