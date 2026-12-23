# ==============================================================================
# Hubli Smart Waste AI — Vendor-Neutral Dual-Source Offline GPS Telemetry Service
# Stage 2: Common GPS Data Contract, Device Token Auth & Geospatial Safeguards
# Scope: Hubballi Urban Area Only (Dharwad Strictly Excluded)
# ==============================================================================

"""
Dual-Source Offline GPS Telemetry Service.

Supports two independent telemetry streams without silent coordinate averaging:
1. ``phone_gps``: Driver's Android smartphone foreground GPS service with local queue.
2. ``dedicated_tracker``: Future vendor-neutral dedicated vehicle GPS hardware tracker.

NOTE ON STAGE 2 STORAGE & AUTH:
This module defines repository and authentication interfaces alongside in-memory
test implementations (`InMemoryGpsTelemetryRepository`, `InMemoryTestDeviceAuthProvider`).
In-memory storage is strictly non-persistent and intended for isolated testing until
Stage 3+ database wiring is authorized. No real secrets or device credentials are
stored in this file.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import re
import threading
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple, Union

from services.hubballi_localities import is_dharwad_locality

logger = logging.getLogger("HubliSmartWaste.GpsTelemetry")

# ------------------------------------------------------------------------------
# CONTRACT CONSTANTS & GEOSPATIAL SAFEGUARD ENVELOPES
# ------------------------------------------------------------------------------
SUPPORTED_SCHEMA_VERSION = "1.0"
ALLOWED_SOURCE_TYPES = ("phone_gps", "dedicated_tracker")
DEFAULT_TRACKER_ADAPTER = "common_json_v1"
MAX_BATCH_SIZE = 100
MAX_BATCH_PAYLOAD_BYTES = 256 * 1024  # 256 KB raw HTTP body ceiling
MAX_FUTURE_SKEW_SECONDS = 300         # Reject device timestamps > 5 minutes in future
MIN_VALID_RECORD_YEAR = 2020          # Reject invalid uninitialized RTC / 1970 epoch dates
SERVER_BUFFER_DELAY_THRESHOLD_SEC = 60.0

DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
CLIENT_RECORD_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
PROVIDER_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
ADAPTER_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,40}$")

# Approximate UI viewport bounding box matching static/app.js.
# LIMITATION: This rectangle is NOT an official HDMC municipal boundary and must NEVER
# be used to hard-reject coordinates or infer wards.
APPROX_HUBBALLI_BOUNDS = {
    "min_lat": 15.2500,
    "max_lat": 15.4500,
    "min_lng": 75.0500,
    "max_lng": 75.2200,
}

# Disjoint northern-western central Dharwad reference sector (Malmaddi, Saptapur,
# Jubilee Circle, Kelgeri, Sadhankeri, Vidyagiri). Kept strictly disjoint from
# APPROX_HUBBALLI_BOUNDS and BORDER_CORRIDOR_ENVELOPE to avoid unsafe hard rejection
# inside ambiguous Hubballi-Dharwad border overlaps.
# LIMITATION: Heuristic reference sector only; replace with official HDMC GIS polygon.
DHARWAD_CORE_EXCLUSION_ENVELOPE = {
    "min_lat": 15.4551,
    "max_lat": 15.5600,
    "min_lng": 74.9200,
    "max_lng": 75.0399,
}
# Backward-compatible constant alias
DHARWAD_EXCLUSION_ENVELOPE = DHARWAD_CORE_EXCLUSION_ENVELOPE

# Transitional Hubballi-Dharwad border corridor (covers Rayapur, Sutagatti/Navalur
# corridor, and former NW bounding-box overlap). Coordinates here are NEVER hard
# rejected solely by rectangle and are accepted into review without claiming either city.
BORDER_CORRIDOR_ENVELOPE = {
    "min_lat": 15.4200,
    "max_lat": 15.4550,
    "min_lng": 75.0400,
    "max_lng": 75.0750,
}

UNVERIFIED_WARD_STATUS = "Unverified — No official HDMC GIS boundary dataset"


# ------------------------------------------------------------------------------
# HELPER FUNCTIONS (PURE VALIDATION & GEODESIC DISTANCE)
# ------------------------------------------------------------------------------
def hash_device_token(plaintext_token: str) -> str:
    """Computes SHA-256 hex digest for a device bearer token. Never stores plaintext."""
    if not isinstance(plaintext_token, str) or not plaintext_token:
        raise ValueError("Token must be a non-empty string.")
    return hashlib.sha256(plaintext_token.encode("utf-8")).hexdigest()


def mask_token_hash(token_hash: str) -> str:
    """Returns a non-sensitive truncated prefix of a SHA-256 digest for safe audit logs."""
    return f"sha256:{token_hash[:8]}..." if token_hash else "sha256:none"


def _is_valid_finite_number(value: Any) -> bool:
    """True for finite int/float values; explicitly excludes Python bool."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _normalize_vehicle_id(value: Any) -> Optional[str]:
    """
    Normalizes int (non-bool, > 0) or non-empty string vehicle identifier up to 36 chars.
    Consistent handling: numeric 0, negative ints, and numeric strings <= 0 ('0', '00', '-1')
    are all rejected uniformly as None.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return str(value) if value > 0 else None
    if isinstance(value, str):
        cleaned = value.strip()
        if not (1 <= len(cleaned) <= 36):
            return None
        # Reject purely numeric zero or negative strings consistently with numeric int rules
        if re.fullmatch(r"[+-]?[0-9]+", cleaned):
            try:
                num = int(cleaned)
            except ValueError:
                return None
            if num <= 0:
                return None
            return str(num) if cleaned.lstrip("+").startswith("0") and num > 0 else cleaned
        return cleaned
    return None


def _parse_iso8601_utc(raw_value: Any, received_at: datetime) -> Tuple[Optional[datetime], Optional[str]]:
    """
    Parses an ISO-8601 timestamp requiring explicit timezone awareness ('Z'/'z' or ±HH:MM).
    Supports lowercase 'z' consistently under Python 3.10+ and normalizes to UTC.
    """
    if not isinstance(raw_value, str) or not raw_value.strip():
        return None, "INVALID_TIMESTAMP_TYPE"

    text = raw_value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    if len(text) > 11 and text[10] == "t":
        text = text[:10] + "T" + text[11:]

    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None, "INVALID_TIMESTAMP_FORMAT"

    if dt.tzinfo is None:
        return None, "MISSING_TIMESTAMP_TIMEZONE"

    dt_utc = dt.astimezone(timezone.utc)
    if dt_utc.year < MIN_VALID_RECORD_YEAR:
        return None, "TIMESTAMP_BEFORE_MIN_YEAR"

    if dt_utc > received_at + timedelta(seconds=MAX_FUTURE_SKEW_SECONDS):
        return None, "TIMESTAMP_IN_FUTURE"

    return dt_utc, None


def haversine_distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Computes WGS-84 great-circle distance in metres between two coordinates."""
    if lat1 == lat2 and lng1 == lng2:
        return 0.0
    radius_m = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(radius_m * c, 2)


def evaluate_hubballi_geography(lat: float, lng: float, area_hint: Optional[str] = None) -> Dict[str, Any]:
    """
    Applies Hubballi-only geospatial safeguards without treating approximate
    rectangular bounds as official HDMC boundaries or inferring ward numbers.

    Design rules (F-09):
    - Explicit Dharwad locality names (area_hint matching EXCLUDED_DHARWAD_LOCALITIES)
      and the non-overlapping central Dharwad core sector trigger rejection.
    - Border/transition coordinates (including all areas where approximate Hubballi
      and Dharwad bounding boxes formerly overlapped) are NEVER hard-rejected by
      rectangle alone; they are accepted into a review state (`requires_review=True`)
      without classifying them as either Hubballi or Dharwad and without assigning wards.
    """
    if area_hint and is_dharwad_locality(area_hint):
        return {
            "excluded": True,
            "rejection_code": "DHARWAD_EXCLUDED_LOCALITY",
            "geo_status": "REJECTED_DHARWAD_TERRITORY",
            "requires_review": True,
        }

    in_dharwad_core = (
        DHARWAD_CORE_EXCLUSION_ENVELOPE["min_lat"] <= lat <= DHARWAD_CORE_EXCLUSION_ENVELOPE["max_lat"]
        and DHARWAD_CORE_EXCLUSION_ENVELOPE["min_lng"] <= lng <= DHARWAD_CORE_EXCLUSION_ENVELOPE["max_lng"]
    )
    if in_dharwad_core:
        return {
            "excluded": True,
            "rejection_code": "DHARWAD_EXCLUDED_TERRITORY",
            "geo_status": "REJECTED_DHARWAD_TERRITORY",
            "requires_review": True,
        }

    in_border_corridor = (
        BORDER_CORRIDOR_ENVELOPE["min_lat"] <= lat <= BORDER_CORRIDOR_ENVELOPE["max_lat"]
        and BORDER_CORRIDOR_ENVELOPE["min_lng"] <= lng <= BORDER_CORRIDOR_ENVELOPE["max_lng"]
    )
    if in_border_corridor:
        return {
            "excluded": False,
            "rejection_code": None,
            "geo_status": "BORDER_CORRIDOR_REVIEW",
            "requires_review": True,
        }

    in_approx_box = (
        APPROX_HUBBALLI_BOUNDS["min_lat"] <= lat <= APPROX_HUBBALLI_BOUNDS["max_lat"]
        and APPROX_HUBBALLI_BOUNDS["min_lng"] <= lng <= APPROX_HUBBALLI_BOUNDS["max_lng"]
    )
    if not in_approx_box:
        return {
            "excluded": False,
            "rejection_code": None,
            "geo_status": "OUTSIDE_APPROX_HUBBALLI_BOUNDS_REVIEW",
            "requires_review": True,
        }

    return {
        "excluded": False,
        "rejection_code": None,
        "geo_status": "WITHIN_APPROX_HUBBALLI_BOUNDS",
        "requires_review": False,
    }


# ------------------------------------------------------------------------------
# DOMAIN DATA MODELS
# ------------------------------------------------------------------------------
@dataclass(frozen=True)
class RegisteredDevice:
    """Registered phone GPS instance or vendor-neutral dedicated vehicle tracker."""

    device_id: str
    bound_vehicle_id: str
    allowed_source_type: str
    token_sha256: str
    is_active: bool = True
    vendor_adapter: str = DEFAULT_TRACKER_ADAPTER
    label: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.device_id, str) or not DEVICE_ID_PATTERN.match(self.device_id):
            raise ValueError(f"Invalid device_id: {self.device_id!r}")
        if self.allowed_source_type not in ALLOWED_SOURCE_TYPES:
            raise ValueError(f"Invalid allowed_source_type: {self.allowed_source_type}")
        if not isinstance(self.token_sha256, str) or len(self.token_sha256) != 64:
            raise ValueError("token_sha256 must be a 64-character SHA-256 hex digest.")
        if not isinstance(self.vendor_adapter, str) or not ADAPTER_NAME_PATTERN.match(self.vendor_adapter):
            raise ValueError(f"Invalid vendor_adapter: {self.vendor_adapter!r}")


@dataclass(frozen=True)
class NormalizedGpsRecord:
    """Canonical vendor-neutral GPS fix record stored separately per source."""

    schema_version: str
    device_id: str
    source_type: str
    vehicle_id: str
    boot_epoch: int
    sequence_no: int
    client_record_id: Optional[str]
    recorded_at: datetime
    received_at: datetime
    latitude: float
    longitude: float
    accuracy_m: Optional[float]
    speed_mps: Optional[float]
    heading_deg: Optional[float]
    altitude_m: Optional[float]
    location_provider: str
    reported_is_offline_buffered: bool
    server_detected_delay_sec: float
    server_flagged_buffered: bool
    geo_status: str
    requires_review: bool
    ward_no: Optional[int] = None
    ward_status: str = UNVERIFIED_WARD_STATUS

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["recorded_at"] = self.recorded_at.isoformat().replace("+00:00", "Z")
        payload["received_at"] = self.received_at.isoformat().replace("+00:00", "Z")
        return payload


@dataclass
class VehicleSourceLatestState:
    """Latest monotonic GPS state tracked independently per (vehicle_id, source_type)."""

    vehicle_id: str
    source_type: str
    device_id: str
    sequence_no: int
    boot_epoch: int
    latitude: float
    longitude: float
    accuracy_m: Optional[float]
    speed_mps: Optional[float]
    heading_deg: Optional[float]
    recorded_at: datetime
    received_at: datetime
    reported_is_offline_buffered: bool
    server_flagged_buffered: bool
    geo_status: str
    requires_review: bool
    ward_no: Optional[int] = None
    ward_status: str = UNVERIFIED_WARD_STATUS

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["recorded_at"] = self.recorded_at.isoformat().replace("+00:00", "Z")
        data["received_at"] = self.received_at.isoformat().replace("+00:00", "Z")
        return data


# ------------------------------------------------------------------------------
# VENDOR-NEUTRAL TRACKER ADAPTER INTERFACE & REGISTRY
# ------------------------------------------------------------------------------
class TrackerAdapterError(Exception):
    """Structured error raised when payload framing or protocol adapter selection fails."""

    def __init__(self, error_code: str, http_status: int, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.http_status = http_status
        self.message = message


class BaseTrackerAdapter(ABC):
    """
    Interface for adapting future vendor-specific dedicated tracker payloads into
    Common GPS Record JSON dicts without coupling core validation to any hardware model.
    """

    adapter_name: str = "base"
    is_vendor_specific: bool = True

    @abstractmethod
    def normalize_payload(self, raw_payload: Any, registered_device: RegisteredDevice) -> List[Dict[str, Any]]:
        """Translates vendor payload into a list of Common GPS Record v1.0 dicts."""


class CommonJsonTrackerAdapter(BaseTrackerAdapter):
    """
    Default vendor-neutral adapter for clients speaking Common GPS v1.0 JSON directly
    (both Android `phone_gps` and vendor-neutral `dedicated_tracker` JSON gateways).
    Distinct from future hardware-specific binary/proprietary protocol integrations.
    """

    adapter_name: str = DEFAULT_TRACKER_ADAPTER
    is_vendor_specific: bool = False

    def normalize_payload(self, raw_payload: Any, registered_device: RegisteredDevice) -> List[Dict[str, Any]]:
        if not isinstance(raw_payload, dict):
            raise TrackerAdapterError("MALFORMED_REQUEST", 400, "Request body must be a JSON object.")
        if not isinstance(raw_payload.get("records"), list):
            raise TrackerAdapterError("MALFORMED_RECORDS_FIELD", 400, "'records' field must be a JSON array.")
        return list(raw_payload["records"])


class TrackerAdapterRegistry:
    """
    Explicit dispatch registry separating Common JSON normalization from future
    dedicated hardware protocol integrations. Rejects unregistered/unsupported protocols.
    """

    def __init__(self, adapters: Optional[List[BaseTrackerAdapter]] = None) -> None:
        self._adapters: Dict[str, BaseTrackerAdapter] = {}
        default_list = adapters if adapters is not None else [CommonJsonTrackerAdapter()]
        for adapter in default_list:
            self.register(adapter)

    def register(self, adapter: BaseTrackerAdapter) -> None:
        if not ADAPTER_NAME_PATTERN.match(adapter.adapter_name):
            raise ValueError(f"Invalid adapter_name: {adapter.adapter_name!r}")
        self._adapters[adapter.adapter_name] = adapter

    def resolve(self, adapter_name: str) -> BaseTrackerAdapter:
        adapter = self._adapters.get(adapter_name)
        if adapter is None:
            raise TrackerAdapterError(
                "UNSUPPORTED_TRACKER_PROTOCOL",
                501,
                f"Tracker protocol adapter '{adapter_name}' is not implemented or registered.",
            )
        return adapter

    def dispatch(self, raw_payload: Any, registered_device: RegisteredDevice) -> List[Dict[str, Any]]:
        if not isinstance(raw_payload, dict):
            raise TrackerAdapterError("MALFORMED_REQUEST", 400, "Request body must be a JSON object.")

        declared_protocol = raw_payload.get("protocol")
        if declared_protocol is not None:
            if not isinstance(declared_protocol, str) or not declared_protocol.strip():
                raise TrackerAdapterError(
                    "UNSUPPORTED_TRACKER_PROTOCOL",
                    400,
                    "Optional 'protocol' field must be a non-empty adapter identifier string.",
                )
            declared_clean = declared_protocol.strip()
            if declared_clean not in self._adapters:
                raise TrackerAdapterError(
                    "UNSUPPORTED_TRACKER_PROTOCOL",
                    400,
                    f"Unsupported tracker protocol '{declared_clean}'. Supported: {sorted(self._adapters.keys())}.",
                )
            if declared_clean != registered_device.vendor_adapter:
                raise TrackerAdapterError(
                    "UNSUPPORTED_TRACKER_PROTOCOL",
                    400,
                    (
                        f"Payload protocol '{declared_clean}' does not match device "
                        f"adapter '{registered_device.vendor_adapter}'."
                    ),
                )

        adapter = self.resolve(registered_device.vendor_adapter)
        return adapter.normalize_payload(raw_payload, registered_device)


# ------------------------------------------------------------------------------
# AUTHENTICATION PROVIDER INTERFACE & TEST-ONLY IN-MEMORY PROVIDER
# ------------------------------------------------------------------------------
@dataclass(frozen=True)
class AuthOutcome:
    authenticated: bool
    http_status: int
    error_code: Optional[str]
    message: str
    device: Optional[RegisteredDevice] = None


class GpsDeviceAuthProvider(ABC):
    """Interface for device-level Bearer token verification (independent of Flask user sessions)."""

    @abstractmethod
    def authenticate_token(self, plaintext_token: str) -> AuthOutcome:
        """Hashes plaintext token with SHA-256 and validates active device binding."""


class InMemoryTestDeviceAuthProvider(GpsDeviceAuthProvider):
    """
    Test-only device authentication provider storing SHA-256 token digests in memory.
    Starts empty with zero hardcoded credentials or secrets.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._devices_by_hash: Dict[str, RegisteredDevice] = {}

    def register_test_device(
        self,
        device_id: str,
        bound_vehicle_id: Union[int, str],
        allowed_source_type: str,
        plaintext_token: str,
        is_active: bool = True,
        label: str = "",
        vendor_adapter: str = DEFAULT_TRACKER_ADAPTER,
        revoke_existing: bool = False,
    ) -> RegisteredDevice:
        if not isinstance(device_id, str) or not DEVICE_ID_PATTERN.match(device_id.strip()):
            raise ValueError("device_id must match allowed 1-64 char identifier pattern.")
        clean_device_id = device_id.strip()

        norm_vehicle = _normalize_vehicle_id(bound_vehicle_id)
        if not norm_vehicle:
            raise ValueError("bound_vehicle_id must be a positive int or non-empty non-zero string.")
        digest = hash_device_token(plaintext_token)
        device = RegisteredDevice(
            device_id=clean_device_id,
            bound_vehicle_id=norm_vehicle,
            allowed_source_type=allowed_source_type,
            token_sha256=digest,
            is_active=is_active,
            vendor_adapter=vendor_adapter,
            label=label,
        )
        with self._lock:
            existing_holder = self._devices_by_hash.get(digest)
            if existing_holder is not None and existing_holder.device_id != clean_device_id:
                raise ValueError("Token digest is already assigned to a different device_id.")
            if revoke_existing:
                for old_digest, old_dev in list(self._devices_by_hash.items()):
                    if old_dev.device_id == clean_device_id and old_digest != digest:
                        self._devices_by_hash[old_digest] = RegisteredDevice(
                            device_id=old_dev.device_id,
                            bound_vehicle_id=old_dev.bound_vehicle_id,
                            allowed_source_type=old_dev.allowed_source_type,
                            token_sha256=old_dev.token_sha256,
                            is_active=False,
                            vendor_adapter=old_dev.vendor_adapter,
                            label=old_dev.label,
                        )
            self._devices_by_hash[digest] = device
        return device

    def revoke_device(self, device_id: str) -> bool:
        """
        Revokes EVERY registered token (active or rotated) belonging to `device_id`.
        Other devices' tokens remain unaffected. Returns True if at least one token matched.
        """
        if not isinstance(device_id, str) or not device_id.strip():
            return False
        target_id = device_id.strip()
        revoked_any = False
        with self._lock:
            for digest, dev in list(self._devices_by_hash.items()):
                if dev.device_id == target_id:
                    self._devices_by_hash[digest] = RegisteredDevice(
                        device_id=dev.device_id,
                        bound_vehicle_id=dev.bound_vehicle_id,
                        allowed_source_type=dev.allowed_source_type,
                        token_sha256=dev.token_sha256,
                        is_active=False,
                        vendor_adapter=dev.vendor_adapter,
                        label=dev.label,
                    )
                    revoked_any = True
        return revoked_any

    def revoke_token(self, plaintext_token: str) -> bool:
        """Revokes a single specific bearer token digest (e.g. after token rotation)."""
        if not isinstance(plaintext_token, str) or not plaintext_token.strip():
            return False
        target_digest = hash_device_token(plaintext_token.strip())
        with self._lock:
            dev = self._devices_by_hash.get(target_digest)
            if dev is None:
                return False
            self._devices_by_hash[target_digest] = RegisteredDevice(
                device_id=dev.device_id,
                bound_vehicle_id=dev.bound_vehicle_id,
                allowed_source_type=dev.allowed_source_type,
                token_sha256=dev.token_sha256,
                is_active=False,
                vendor_adapter=dev.vendor_adapter,
                label=dev.label,
            )
            return True

    def authenticate_token(self, plaintext_token: str) -> AuthOutcome:
        if not isinstance(plaintext_token, str) or not plaintext_token.strip():
            return AuthOutcome(False, 401, "MISSING_TOKEN", "Missing device bearer token.")

        incoming_hash = hash_device_token(plaintext_token.strip())
        matched: Optional[RegisteredDevice] = None
        with self._lock:
            for stored_hash, dev in self._devices_by_hash.items():
                if hmac.compare_digest(incoming_hash, stored_hash):
                    matched = dev
                    break

        if matched is None:
            logger.warning("Rejected unknown GPS device token (%s)", mask_token_hash(incoming_hash))
            return AuthOutcome(False, 401, "UNKNOWN_DEVICE", "Unrecognized device credentials.")

        if not matched.is_active:
            logger.warning("Rejected revoked GPS device '%s'", matched.device_id)
            return AuthOutcome(False, 403, "DEVICE_REVOKED", f"Device '{matched.device_id}' has been revoked.")

        return AuthOutcome(True, 200, None, "Authenticated", matched)


# ------------------------------------------------------------------------------
# REPOSITORY INTERFACE & VOLATILE IN-MEMORY STAGE-2 STORAGE
# ------------------------------------------------------------------------------
def _is_newer_device_state(
    candidate: NormalizedGpsRecord,
    existing: VehicleSourceLatestState,
) -> bool:
    """
    Deterministic monotonic comparison for updating a single device's latest state.
    Uses (recorded_at, boot_epoch, sequence_no, received_at) so equal timestamps
    with older or equal sequence numbers never regress a newer live position.
    """
    cand_key = (candidate.recorded_at, candidate.boot_epoch, candidate.sequence_no, candidate.received_at)
    curr_key = (existing.recorded_at, existing.boot_epoch, existing.sequence_no, existing.received_at)
    return cand_key > curr_key


def _display_selection_key(state: VehicleSourceLatestState) -> Tuple[datetime, datetime, int, int, str]:
    """
    Deterministic selection key when choosing a primary vehicle-level display pin
    within one source_type (without discarding or averaging other devices' records).
    """
    return (state.recorded_at, state.received_at, state.boot_epoch, state.sequence_no, state.device_id)


class GpsTelemetryRepository(ABC):
    """Persistence contract separating telemetry domain logic from storage backend."""

    is_persistent: bool = False
    storage_mode: str = "abstract"

    @abstractmethod
    def check_duplicate(
        self,
        device_id: str,
        boot_epoch: int,
        sequence_no: int,
        client_record_id: Optional[str],
    ) -> Optional[str]:
        """Returns duplicate reason code if record already exists, else None."""

    @abstractmethod
    def save_record_and_update_state(self, record: NormalizedGpsRecord) -> bool:
        """
        Appends record to history and conditionally updates per-(vehicle_id, source_type, device_id)
        latest state using deterministic ordering. Never merges or averages across sources or devices.
        """

    @abstractmethod
    def get_latest_states(self, vehicle_id: str) -> Dict[str, VehicleSourceLatestState]:
        """Returns deterministic primary state keyed by source_type ('phone_gps', 'dedicated_tracker')."""

    @abstractmethod
    def get_latest_device_states(self, vehicle_id: str) -> Dict[str, VehicleSourceLatestState]:
        """Returns independent latest state for every reporting device_id assigned to vehicle_id."""

    @abstractmethod
    def get_history(self, vehicle_id: str, source_type: Optional[str] = None) -> List[NormalizedGpsRecord]:
        """Returns stored historical records for audit/testing."""


class InMemoryGpsTelemetryRepository(GpsTelemetryRepository):
    """
    Volatile Stage 2 in-memory repository for isolated unit tests and schema validation.
    NOT persistent across process restarts and NOT a substitute for database storage.
    """

    is_persistent: bool = False
    storage_mode: str = "in_memory_non_persistent_stage2"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: List[NormalizedGpsRecord] = []
        self._seen_seq_keys: set[Tuple[str, int, int]] = set()
        self._seen_client_ids: set[Tuple[str, str]] = set()
        # Independent latest state per (vehicle_id, source_type, device_id)
        self._latest_by_device: Dict[Tuple[str, str, str], VehicleSourceLatestState] = {}

    def check_duplicate(
        self,
        device_id: str,
        boot_epoch: int,
        sequence_no: int,
        client_record_id: Optional[str],
    ) -> Optional[str]:
        with self._lock:
            if (device_id, boot_epoch, sequence_no) in self._seen_seq_keys:
                return "DUPLICATE_SEQUENCE_NO"
            if client_record_id and (device_id, client_record_id) in self._seen_client_ids:
                return "DUPLICATE_CLIENT_RECORD_ID"
        return None

    def save_record_and_update_state(self, record: NormalizedGpsRecord) -> bool:
        with self._lock:
            self._records.append(record)
            self._seen_seq_keys.add((record.device_id, record.boot_epoch, record.sequence_no))
            if record.client_record_id:
                self._seen_client_ids.add((record.device_id, record.client_record_id))

            device_key = (record.vehicle_id, record.source_type, record.device_id)
            existing = self._latest_by_device.get(device_key)
            if existing is not None and not _is_newer_device_state(record, existing):
                # Out-of-order / older-sequence replay preserves history without regressing latest pin
                return False

            self._latest_by_device[device_key] = VehicleSourceLatestState(
                vehicle_id=record.vehicle_id,
                source_type=record.source_type,
                device_id=record.device_id,
                sequence_no=record.sequence_no,
                boot_epoch=record.boot_epoch,
                latitude=record.latitude,
                longitude=record.longitude,
                accuracy_m=record.accuracy_m,
                speed_mps=record.speed_mps,
                heading_deg=record.heading_deg,
                recorded_at=record.recorded_at,
                received_at=record.received_at,
                reported_is_offline_buffered=record.reported_is_offline_buffered,
                server_flagged_buffered=record.server_flagged_buffered,
                geo_status=record.geo_status,
                requires_review=record.requires_review,
                ward_no=None,
                ward_status=UNVERIFIED_WARD_STATUS,
            )
            return True

    def get_latest_device_states(self, vehicle_id: str) -> Dict[str, VehicleSourceLatestState]:
        norm_vid = _normalize_vehicle_id(vehicle_id) or str(vehicle_id).strip()
        with self._lock:
            matching = [
                state
                for (vid, _, _), state in self._latest_by_device.items()
                if vid == norm_vid
            ]
        matching.sort(key=lambda s: s.device_id)
        return {state.device_id: state for state in matching}

    def get_latest_states(self, vehicle_id: str) -> Dict[str, VehicleSourceLatestState]:
        norm_vid = _normalize_vehicle_id(vehicle_id) or str(vehicle_id).strip()
        with self._lock:
            by_source: Dict[str, List[VehicleSourceLatestState]] = {}
            for (vid, src, _), state in self._latest_by_device.items():
                if vid == norm_vid:
                    by_source.setdefault(src, []).append(state)

        return {
            src: max(candidates, key=_display_selection_key)
            for src, candidates in by_source.items()
        }

    def get_history(self, vehicle_id: str, source_type: Optional[str] = None) -> List[NormalizedGpsRecord]:
        norm_vid = _normalize_vehicle_id(vehicle_id) or str(vehicle_id).strip()
        with self._lock:
            return [
                r
                for r in self._records
                if r.vehicle_id == norm_vid and (source_type is None or r.source_type == source_type)
            ]


# ------------------------------------------------------------------------------
# RECORD VALIDATION ENGINE
# ------------------------------------------------------------------------------
def _validation_error(code: str, field_name: str, message: str, auth_mismatch: bool = False) -> Dict[str, Any]:
    return {
        "code": code,
        "field": field_name,
        "message": message,
        "auth_mismatch": auth_mismatch,
    }


def validate_and_normalize_gps_record(
    raw: Any,
    auth_device: RegisteredDevice,
    received_at: datetime,
) -> Tuple[Optional[NormalizedGpsRecord], Optional[Dict[str, Any]]]:
    """
    Validates a single incoming Common GPS Record against schema rules, device bindings,
    physical bounds, timestamps, and Hubballi-only geographic safeguards.
    """
    if not isinstance(raw, dict):
        return None, _validation_error("MALFORMED_RECORD", "record", "Record item must be a JSON object.")

    # 1. schema_version
    schema_version = raw.get("schema_version")
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        return None, _validation_error(
            "UNSUPPORTED_SCHEMA_VERSION",
            "schema_version",
            f"Expected schema_version '{SUPPORTED_SCHEMA_VERSION}'.",
        )

    # 2. device_id & strict token binding
    device_id = raw.get("device_id")
    if not isinstance(device_id, str) or not DEVICE_ID_PATTERN.match(device_id.strip()):
        return None, _validation_error("INVALID_DEVICE_ID", "device_id", "Missing or invalid device_id format.")
    device_id = device_id.strip()
    if device_id != auth_device.device_id:
        return None, _validation_error(
            "DEVICE_ID_MISMATCH",
            "device_id",
            "Record device_id does not match authenticated device credentials.",
            auth_mismatch=True,
        )

    # 3. source_type & strict device binding
    source_type = raw.get("source_type")
    if source_type not in ALLOWED_SOURCE_TYPES:
        return None, _validation_error(
            "INVALID_SOURCE_TYPE",
            "source_type",
            f"source_type must be one of {ALLOWED_SOURCE_TYPES}.",
        )
    if source_type != auth_device.allowed_source_type:
        return None, _validation_error(
            "SOURCE_TYPE_MISMATCH",
            "source_type",
            f"Device '{auth_device.device_id}' is bound to '{auth_device.allowed_source_type}', not '{source_type}'.",
            auth_mismatch=True,
        )

    # 4. vehicle_id & strict device binding
    norm_vehicle_id = _normalize_vehicle_id(raw.get("vehicle_id"))
    if norm_vehicle_id is None:
        return None, _validation_error("INVALID_VEHICLE_ID", "vehicle_id", "Missing or invalid vehicle_id.")
    if norm_vehicle_id != auth_device.bound_vehicle_id:
        return None, _validation_error(
            "DEVICE_VEHICLE_MISMATCH",
            "vehicle_id",
            f"Device '{auth_device.device_id}' is bound to vehicle '{auth_device.bound_vehicle_id}', not '{norm_vehicle_id}'.",
            auth_mismatch=True,
        )

    # 5. boot_epoch and sequence_no
    boot_epoch = raw.get("boot_epoch")
    if isinstance(boot_epoch, bool) or not isinstance(boot_epoch, int) or boot_epoch < 0 or boot_epoch > 4294967295:
        return None, _validation_error("INVALID_BOOT_EPOCH", "boot_epoch", "boot_epoch must be a non-negative 32-bit integer.")

    sequence_no = raw.get("sequence_no")
    if isinstance(sequence_no, bool) or not isinstance(sequence_no, int) or sequence_no < 0 or sequence_no > 9223372036854775807:
        return None, _validation_error("INVALID_SEQUENCE_NO", "sequence_no", "sequence_no must be a non-negative 64-bit integer.")

    # 6. client_record_id (required for phone_gps, optional string for dedicated_tracker)
    raw_cid = raw.get("client_record_id")
    client_record_id: Optional[str] = None
    if raw_cid is None:
        if source_type == "phone_gps":
            return None, _validation_error("MISSING_CLIENT_RECORD_ID", "client_record_id", "client_record_id is required for phone_gps records.")
    else:
        if not isinstance(raw_cid, str) or not CLIENT_RECORD_ID_PATTERN.match(raw_cid.strip()):
            return None, _validation_error("INVALID_CLIENT_RECORD_ID", "client_record_id", "client_record_id must be a 1-64 char identifier string.")
        client_record_id = raw_cid.strip()

    # 7. recorded_at (preserve client time as reported; never accept client received_at)
    recorded_at, ts_err = _parse_iso8601_utc(raw.get("recorded_at"), received_at)
    if recorded_at is None:
        return None, _validation_error(ts_err or "INVALID_TIMESTAMP", "recorded_at", "Invalid, naive, or out-of-range ISO-8601 recorded_at timestamp.")

    # 8. latitude & longitude (WGS-84 checks + Null Island guard)
    raw_lat, raw_lng = raw.get("latitude"), raw.get("longitude")
    if not _is_valid_finite_number(raw_lat) or not _is_valid_finite_number(raw_lng):
        return None, _validation_error("INVALID_COORDINATE_TYPE", "latitude/longitude", "Latitude and longitude must be finite numbers.")
    lat, lng = round(float(raw_lat), 7), round(float(raw_lng), 7)
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        return None, _validation_error("COORDINATE_OUT_OF_RANGE", "latitude/longitude", "Latitude must be in [-90, 90] and longitude in [-180, 180].")
    if lat == 0.0 and lng == 0.0:
        return None, _validation_error("UNACQUIRED_GNSS_ZERO_COORDINATE", "latitude/longitude", "Coordinate (0.0, 0.0) indicates unacquired GNSS fix.")

    # 9. accuracy_m (required non-negative for phone_gps; optional non-negative for dedicated_tracker)
    raw_acc = raw.get("accuracy_m")
    accuracy_m: Optional[float] = None
    if raw_acc is None:
        if source_type == "phone_gps":
            return None, _validation_error("MISSING_ACCURACY", "accuracy_m", "accuracy_m is required for phone_gps records.")
    else:
        if not _is_valid_finite_number(raw_acc) or float(raw_acc) < 0.0:
            return None, _validation_error("INVALID_ACCURACY", "accuracy_m", "accuracy_m must be a non-negative finite number.")
        accuracy_m = round(float(raw_acc), 2)

    # 10. Optional telemetry metrics: speed_mps, heading_deg, altitude_m
    raw_speed = raw.get("speed_mps")
    speed_mps: Optional[float] = None
    if raw_speed is not None:
        if not _is_valid_finite_number(raw_speed) or float(raw_speed) < 0.0:
            return None, _validation_error("INVALID_SPEED", "speed_mps", "speed_mps must be a non-negative finite number.")
        speed_mps = round(float(raw_speed), 2)

    raw_heading = raw.get("heading_deg")
    heading_deg: Optional[float] = None
    if raw_heading is not None:
        if not _is_valid_finite_number(raw_heading) or not (0.0 <= float(raw_heading) <= 360.0):
            return None, _validation_error("INVALID_HEADING", "heading_deg", "heading_deg must be within [0.0, 360.0].")
        heading_deg = round(float(raw_heading), 2)

    raw_alt = raw.get("altitude_m")
    altitude_m: Optional[float] = None
    if raw_alt is not None:
        if not _is_valid_finite_number(raw_alt) or not (-500.0 <= float(raw_alt) <= 10000.0):
            return None, _validation_error("INVALID_ALTITUDE", "altitude_m", "altitude_m must be finite and within [-500, 10000] metres.")
        altitude_m = round(float(raw_alt), 2)

    # 11. location_provider
    provider = raw.get("location_provider")
    if not isinstance(provider, str) or not PROVIDER_PATTERN.match(provider.strip()):
        return None, _validation_error("INVALID_LOCATION_PROVIDER", "location_provider", "location_provider must be a 1-40 character identifier string.")
    provider = provider.strip().lower()

    # 12. is_offline_buffered (strict boolean reported metadata; server also detects delay)
    raw_buffered = raw.get("is_offline_buffered")
    if not isinstance(raw_buffered, bool):
        return None, _validation_error("INVALID_OFFLINE_FLAG", "is_offline_buffered", "is_offline_buffered must be a strict boolean.")

    # 13. Hubballi-only safeguard check (Keep Dharwad excluded; flag outer coordinates for review)
    area_hint = raw.get("area_hint") if isinstance(raw.get("area_hint"), str) else None
    geo_eval = evaluate_hubballi_geography(lat, lng, area_hint=area_hint)
    if geo_eval["excluded"]:
        return None, _validation_error(
            geo_eval["rejection_code"],
            "latitude/longitude",
            "Rejected: Coordinate or locality falls inside excluded Dharwad municipal zone.",
        )

    delay_sec = max(0.0, round((received_at - recorded_at).total_seconds(), 2))
    server_flagged_buffered = delay_sec > SERVER_BUFFER_DELAY_THRESHOLD_SEC

    record = NormalizedGpsRecord(
        schema_version=SUPPORTED_SCHEMA_VERSION,
        device_id=device_id,
        source_type=source_type,
        vehicle_id=norm_vehicle_id,
        boot_epoch=boot_epoch,
        sequence_no=sequence_no,
        client_record_id=client_record_id,
        recorded_at=recorded_at,
        received_at=received_at,
        latitude=lat,
        longitude=lng,
        accuracy_m=accuracy_m,
        speed_mps=speed_mps,
        heading_deg=heading_deg,
        altitude_m=altitude_m,
        location_provider=provider,
        reported_is_offline_buffered=raw_buffered,
        server_detected_delay_sec=delay_sec,
        server_flagged_buffered=server_flagged_buffered,
        geo_status=geo_eval["geo_status"],
        requires_review=bool(geo_eval["requires_review"]),
        ward_no=None,
        ward_status=UNVERIFIED_WARD_STATUS,
    )
    return record, None


# ------------------------------------------------------------------------------
# ORCHESTRATION SERVICE
# ------------------------------------------------------------------------------
class GpsTelemetryService:
    """High-level batch validation, authentication, deduplication, and state coordinator."""

    def __init__(
        self,
        repository: GpsTelemetryRepository,
        auth_provider: GpsDeviceAuthProvider,
        adapter_registry: Optional[TrackerAdapterRegistry] = None,
    ) -> None:
        self.repository = repository
        self.auth_provider = auth_provider
        self.adapter_registry = adapter_registry or TrackerAdapterRegistry()

    def authenticate_http_request(
        self,
        authorization_header: Optional[str],
        header_device_id: Optional[str] = None,
    ) -> AuthOutcome:
        if not authorization_header or not isinstance(authorization_header, str):
            return AuthOutcome(False, 401, "MISSING_AUTH_HEADER", "Authorization Bearer header is required.")

        parts = authorization_header.strip().split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            return AuthOutcome(False, 401, "INVALID_AUTH_SCHEME", "Authorization header must use Bearer <token>.")

        outcome = self.auth_provider.authenticate_token(parts[1].strip())
        if not outcome.authenticated or outcome.device is None:
            return outcome

        if header_device_id is not None and header_device_id.strip() != outcome.device.device_id:
            return AuthOutcome(
                False,
                403,
                "DEVICE_HEADER_MISMATCH",
                "X-Device-Id header does not match authenticated token.",
            )

        return outcome

    def ingest_batch(
        self,
        payload: Any,
        auth_device: RegisteredDevice,
        now_utc: Optional[datetime] = None,
    ) -> Tuple[Dict[str, Any], int]:
        """
        Dispatches payload through registered vendor-neutral adapter and validates/ingests
        a bounded batch of Common GPS records for an authenticated device.
        """
        try:
            raw_records = self.adapter_registry.dispatch(payload, auth_device)
        except TrackerAdapterError as exc:
            return {"error": exc.error_code, "message": exc.message}, exc.http_status

        if len(raw_records) == 0:
            return {"error": "EMPTY_BATCH", "message": "'records' batch cannot be empty."}, 400

        if len(raw_records) > MAX_BATCH_SIZE:
            return {
                "error": "BATCH_SIZE_EXCEEDED",
                "message": f"Batch size {len(raw_records)} exceeds maximum allowed {MAX_BATCH_SIZE}.",
            }, 400

        received_at = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)

        accepted_count = 0
        duplicate_count = 0
        rejected_count = 0
        review_flagged_count = 0
        auth_mismatch_rejections = 0
        results: List[Dict[str, Any]] = []

        for idx, raw_item in enumerate(raw_records):
            normalized, err = validate_and_normalize_gps_record(raw_item, auth_device, received_at)
            if err is not None or normalized is None:
                rejected_count += 1
                if err and err.get("auth_mismatch"):
                    auth_mismatch_rejections += 1
                results.append({
                    "index": idx,
                    "sequence_no": raw_item.get("sequence_no") if isinstance(raw_item, dict) else None,
                    "client_record_id": raw_item.get("client_record_id") if isinstance(raw_item, dict) else None,
                    "status": "rejected",
                    "error_code": err["code"],
                    "field": err["field"],
                    "message": err["message"],
                })
                continue

            dup_reason = self.repository.check_duplicate(
                normalized.device_id,
                normalized.boot_epoch,
                normalized.sequence_no,
                normalized.client_record_id,
            )
            if dup_reason is not None:
                duplicate_count += 1
                results.append({
                    "index": idx,
                    "sequence_no": normalized.sequence_no,
                    "client_record_id": normalized.client_record_id,
                    "status": "duplicate",
                    "reason": dup_reason,
                })
                continue

            latest_updated = self.repository.save_record_and_update_state(normalized)
            accepted_count += 1
            if normalized.requires_review:
                review_flagged_count += 1

            results.append({
                "index": idx,
                "sequence_no": normalized.sequence_no,
                "client_record_id": normalized.client_record_id,
                "status": "accepted",
                "latest_state_updated": latest_updated,
                "geo_status": normalized.geo_status,
                "requires_review": normalized.requires_review,
                "ward_no": normalized.ward_no,
                "ward_status": normalized.ward_status,
                "reported_is_offline_buffered": normalized.reported_is_offline_buffered,
                "server_flagged_buffered": normalized.server_flagged_buffered,
                "server_detected_delay_sec": normalized.server_detected_delay_sec,
            })

        # If every record in the batch failed strict device/vehicle/source binding, return 403 JSON
        http_status = 403 if (rejected_count == len(raw_records) and auth_mismatch_rejections == len(raw_records)) else 200

        response_body = {
            "status": "forbidden" if http_status == 403 else "ok",
            "schema_version": SUPPORTED_SCHEMA_VERSION,
            "device_id": auth_device.device_id,
            "vehicle_id": auth_device.bound_vehicle_id,
            "source_type": auth_device.allowed_source_type,
            "vendor_adapter": auth_device.vendor_adapter,
            "received_at": received_at.isoformat().replace("+00:00", "Z"),
            "storage_mode": self.repository.storage_mode,
            "is_persistent": self.repository.is_persistent,
            "summary": {
                "total_received": len(raw_records),
                "accepted_count": accepted_count,
                "duplicate_count": duplicate_count,
                "rejected_count": rejected_count,
                "review_flagged_count": review_flagged_count,
            },
            "results": results,
        }
        return response_body, http_status

    def get_vehicle_latest_states(self, vehicle_id: Union[int, str]) -> Dict[str, Any]:
        """
        Returns independent per-device states alongside deterministic primary display state
        per `source_type` (`phone_gps` vs `dedicated_tracker`), strictly without coordinate averaging.
        """
        norm_vid = _normalize_vehicle_id(vehicle_id) or str(vehicle_id).strip()
        device_states = self.repository.get_latest_device_states(norm_vid)

        by_source_raw: Dict[str, List[VehicleSourceLatestState]] = {src: [] for src in ALLOWED_SOURCE_TYPES}
        for state in device_states.values():
            by_source_raw.setdefault(state.source_type, []).append(state)

        sources_payload: Dict[str, Any] = {}
        for src, candidates in by_source_raw.items():
            if candidates:
                primary = max(candidates, key=_display_selection_key)
                sources_payload[src] = primary.to_dict()

        devices_payload = {dev_id: state.to_dict() for dev_id, state in device_states.items()}
        devices_by_source = {
            src: [s.to_dict() for s in sorted(candidates, key=_display_selection_key, reverse=True)]
            for src, candidates in by_source_raw.items()
        }
        source_device_counts = {src: len(candidates) for src, candidates in by_source_raw.items()}

        divergence_m: Optional[float] = None
        if "phone_gps" in sources_payload and "dedicated_tracker" in sources_payload:
            p = sources_payload["phone_gps"]
            t = sources_payload["dedicated_tracker"]
            divergence_m = haversine_distance_m(p["latitude"], p["longitude"], t["latitude"], t["longitude"])

        return {
            "vehicle_id": norm_vid,
            "storage_mode": self.repository.storage_mode,
            "is_persistent": self.repository.is_persistent,
            "sources": sources_payload,
            "devices": devices_payload,
            "devices_by_source": devices_by_source,
            "source_device_counts": source_device_counts,
            "multiple_phone_devices_active": source_device_counts.get("phone_gps", 0) > 1,
            "display_selection_policy": "latest_recorded_at_desc_tiebreak_received_epoch_seq_device_id",
            "concurrent_source_divergence_m": divergence_m,
            "averaging_applied": False,
        }



# ------------------------------------------------------------------------------
# TASK 3: PERSISTENT MYSQL GPS REPOSITORY & AUTH PROVIDER (SCHEMA-READY)
# ------------------------------------------------------------------------------
class MySqlDeviceAuthProvider(GpsDeviceAuthProvider):
    """
    Persistent MySQL-backed GPS device Bearer token authenticator.
    Uses parameterized lookups on SHA-256 token digests and constant-time comparison.
    Requires explicit DB connection factory (no hardcoded credentials or live startup queries).
    """

    def __init__(self, db_conn_factory: Callable[[], Any]) -> None:
        self._db_conn_factory = db_conn_factory

    def authenticate_token(self, plaintext_token: str) -> AuthOutcome:
        if not isinstance(plaintext_token, str) or not plaintext_token.strip():
            return AuthOutcome(False, 401, "MISSING_TOKEN", "Missing device bearer token.")

        incoming_hash = hash_device_token(plaintext_token.strip())
        conn = None
        cursor = None
        try:
            conn = self._db_conn_factory()
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT device_id, bound_vehicle_id, allowed_source_type, token_sha256,
                       is_active, vendor_adapter, label
                FROM gps_devices
                WHERE token_sha256 = %s
                LIMIT 1
                """,
                (incoming_hash,),
            )
            row = cursor.fetchone()
        except Exception:
            logger.exception("Database error during GPS device Bearer token verification.")
            return AuthOutcome(False, 503, "AUTH_STORAGE_UNAVAILABLE", "Device authentication store unavailable.")
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        if not row:
            logger.warning("Rejected unknown GPS device token (%s)", mask_token_hash(incoming_hash))
            return AuthOutcome(False, 401, "UNKNOWN_DEVICE", "Unrecognized device credentials.")

        stored_hash = str(row.get("token_sha256") or "").strip().lower()
        if not stored_hash or not hmac.compare_digest(incoming_hash, stored_hash):
            return AuthOutcome(False, 401, "UNKNOWN_DEVICE", "Unrecognized device credentials.")

        if not bool(row.get("is_active")):
            return AuthOutcome(False, 403, "DEVICE_REVOKED", f"Device '{row.get('device_id')}' has been revoked.")

        norm_vid = _normalize_vehicle_id(row.get("bound_vehicle_id")) or str(row.get("bound_vehicle_id") or "")
        device = RegisteredDevice(
            device_id=str(row["device_id"]),
            bound_vehicle_id=norm_vid,
            allowed_source_type=str(row["allowed_source_type"]),
            token_sha256=stored_hash,
            is_active=True,
            vendor_adapter=str(row.get("vendor_adapter") or DEFAULT_TRACKER_ADAPTER),
            label=str(row.get("label") or ""),
        )
        return AuthOutcome(True, 200, None, "Authenticated", device)


class MySqlGpsTelemetryRepository(GpsTelemetryRepository):
    """
    Persistent MySQL Stage-3 implementation of GpsTelemetryRepository.
    Designed for schema-migrated environments (`gps_telemetry_logs`, `gps_device_latest_state`).
    Preserves strict source_type and device_id separation and handles MySQL 1062 duplicates cleanly.
    """

    is_persistent: bool = True
    storage_mode: str = "mysql_persistent_stage3"

    def __init__(self, db_conn_factory: Callable[[], Any]) -> None:
        self._db_conn_factory = db_conn_factory

    @staticmethod
    def _row_to_state(row: Dict[str, Any]) -> VehicleSourceLatestState:
        recorded_at = row["recorded_at"]
        received_at = row["received_at"]
        if isinstance(recorded_at, datetime) and recorded_at.tzinfo is None:
            recorded_at = recorded_at.replace(tzinfo=timezone.utc)
        if isinstance(received_at, datetime) and received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=timezone.utc)
        return VehicleSourceLatestState(
            vehicle_id=str(row["vehicle_id"]),
            source_type=str(row["source_type"]),
            device_id=str(row["device_id"]),
            sequence_no=int(row["sequence_no"]),
            boot_epoch=int(row["boot_epoch"]),
            latitude=float(row["latitude"]),
            longitude=float(row["longitude"]),
            accuracy_m=float(row["accuracy_m"]),
            speed_mps=float(row["speed_mps"]) if row.get("speed_mps") is not None else None,
            heading_deg=float(row["heading_deg"]) if row.get("heading_deg") is not None else None,
            recorded_at=recorded_at,
            received_at=received_at,
            reported_is_offline_buffered=bool(row.get("reported_is_offline_buffered")),
            server_flagged_buffered=bool(row.get("server_flagged_buffered")),
            geo_status=str(row["geo_status"]),
            requires_review=bool(row.get("requires_review")),
            ward_no=row.get("ward_no"),
            ward_status=str(row.get("ward_status") or UNVERIFIED_WARD_STATUS),
        )

    @staticmethod
    def _row_to_record(row: Dict[str, Any]) -> NormalizedGpsRecord:
        recorded_at = row["recorded_at"]
        received_at = row["received_at"]
        if isinstance(recorded_at, datetime) and recorded_at.tzinfo is None:
            recorded_at = recorded_at.replace(tzinfo=timezone.utc)
        if isinstance(received_at, datetime) and received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=timezone.utc)
        return NormalizedGpsRecord(
            schema_version=str(row.get("schema_version") or SUPPORTED_SCHEMA_VERSION),
            device_id=str(row["device_id"]),
            source_type=str(row["source_type"]),
            vehicle_id=str(row["vehicle_id"]),
            boot_epoch=int(row["boot_epoch"]),
            sequence_no=int(row["sequence_no"]),
            client_record_id=row.get("client_record_id"),
            recorded_at=recorded_at,
            received_at=received_at,
            latitude=float(row["latitude"]),
            longitude=float(row["longitude"]),
            accuracy_m=float(row["accuracy_m"]),
            speed_mps=float(row["speed_mps"]) if row.get("speed_mps") is not None else None,
            heading_deg=float(row["heading_deg"]) if row.get("heading_deg") is not None else None,
            altitude_m=float(row["altitude_m"]) if row.get("altitude_m") is not None else None,
            location_provider=str(row.get("location_provider") or "gps"),
            reported_is_offline_buffered=bool(row.get("reported_is_offline_buffered")),
            server_detected_delay_sec=float(row.get("server_detected_delay_sec") or 0.0),
            server_flagged_buffered=bool(row.get("server_flagged_buffered")),
            geo_status=str(row["geo_status"]),
            requires_review=bool(row.get("requires_review")),
            ward_no=row.get("ward_no"),
            ward_status=str(row.get("ward_status") or UNVERIFIED_WARD_STATUS),
        )

    def check_duplicate(
        self,
        device_id: str,
        boot_epoch: int,
        sequence_no: int,
        client_record_id: Optional[str],
    ) -> Optional[str]:
        conn = self._db_conn_factory()
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                SELECT 1 FROM gps_telemetry_logs
                WHERE device_id = %s AND boot_epoch = %s AND sequence_no = %s
                LIMIT 1
                """,
                (device_id, int(boot_epoch), int(sequence_no)),
            )
            if cursor.fetchone() is not None:
                return "DUPLICATE_SEQUENCE_NO"

            if client_record_id:
                cursor.execute(
                    """
                    SELECT 1 FROM gps_telemetry_logs
                    WHERE device_id = %s AND client_record_id = %s
                    LIMIT 1
                    """,
                    (device_id, client_record_id),
                )
                if cursor.fetchone() is not None:
                    return "DUPLICATE_CLIENT_RECORD_ID"
            return None
        finally:
            cursor.close()
            conn.close()

    def save_record_and_update_state(self, record: NormalizedGpsRecord) -> bool:
        conn = self._db_conn_factory()
        cursor = conn.cursor(dictionary=True)
        try:
            try:
                cursor.execute(
                    """
                    INSERT INTO gps_telemetry_logs (
                        schema_version, vehicle_id, device_id, source_type,
                        sequence_no, boot_epoch, client_record_id,
                        latitude, longitude, accuracy_m, speed_mps, heading_deg, altitude_m,
                        location_provider, recorded_at, received_at,
                        reported_is_offline_buffered, server_detected_delay_sec, server_flagged_buffered,
                        geo_status, requires_review, ward_no, ward_status
                    ) VALUES (
                        %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s, %s
                    )
                    """,
                    (
                        record.schema_version,
                        record.vehicle_id,
                        record.device_id,
                        record.source_type,
                        record.sequence_no,
                        record.boot_epoch,
                        record.client_record_id,
                        record.latitude,
                        record.longitude,
                        record.accuracy_m,
                        record.speed_mps,
                        record.heading_deg,
                        record.altitude_m,
                        record.location_provider,
                        record.recorded_at,
                        record.received_at,
                        int(record.reported_is_offline_buffered),
                        record.server_detected_delay_sec,
                        int(record.server_flagged_buffered),
                        record.geo_status,
                        int(record.requires_review),
                        record.ward_no,
                        record.ward_status,
                    ),
                )
            except Exception as exc:
                if getattr(exc, "errno", None) == 1062:
                    conn.rollback()
                    return False
                raise

            cursor.execute(
                """
                SELECT vehicle_id, source_type, device_id, sequence_no, boot_epoch,
                       latitude, longitude, accuracy_m, speed_mps, heading_deg,
                       recorded_at, received_at, reported_is_offline_buffered,
                       server_flagged_buffered, geo_status, requires_review,
                       ward_no, ward_status
                FROM gps_device_latest_state
                WHERE vehicle_id = %s AND source_type = %s AND device_id = %s
                LIMIT 1
                """,
                (record.vehicle_id, record.source_type, record.device_id),
            )
            existing_row = cursor.fetchone()
            if existing_row is not None:
                existing_state = self._row_to_state(existing_row)
                if not _is_newer_device_state(record, existing_state):
                    conn.commit()
                    return False
                cursor.execute(
                    """
                    UPDATE gps_device_latest_state
                    SET sequence_no = %s, boot_epoch = %s, latitude = %s, longitude = %s,
                        accuracy_m = %s, speed_mps = %s, heading_deg = %s,
                        recorded_at = %s, received_at = %s,
                        reported_is_offline_buffered = %s, server_flagged_buffered = %s,
                        geo_status = %s, requires_review = %s, ward_no = %s, ward_status = %s
                    WHERE vehicle_id = %s AND source_type = %s AND device_id = %s
                    """,
                    (
                        record.sequence_no,
                        record.boot_epoch,
                        record.latitude,
                        record.longitude,
                        record.accuracy_m,
                        record.speed_mps,
                        record.heading_deg,
                        record.recorded_at,
                        record.received_at,
                        int(record.reported_is_offline_buffered),
                        int(record.server_flagged_buffered),
                        record.geo_status,
                        int(record.requires_review),
                        record.ward_no,
                        record.ward_status,
                        record.vehicle_id,
                        record.source_type,
                        record.device_id,
                    ),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO gps_device_latest_state (
                        vehicle_id, source_type, device_id, sequence_no, boot_epoch,
                        latitude, longitude, accuracy_m, speed_mps, heading_deg,
                        recorded_at, received_at, reported_is_offline_buffered,
                        server_flagged_buffered, geo_status, requires_review,
                        ward_no, ward_status
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s,
                        %s, %s
                    )
                    """,
                    (
                        record.vehicle_id,
                        record.source_type,
                        record.device_id,
                        record.sequence_no,
                        record.boot_epoch,
                        record.latitude,
                        record.longitude,
                        record.accuracy_m,
                        record.speed_mps,
                        record.heading_deg,
                        record.recorded_at,
                        record.received_at,
                        int(record.reported_is_offline_buffered),
                        int(record.server_flagged_buffered),
                        record.geo_status,
                        int(record.requires_review),
                        record.ward_no,
                        record.ward_status,
                    ),
                )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            conn.close()

    def get_latest_device_states(self, vehicle_id: str) -> Dict[str, VehicleSourceLatestState]:
        norm_vid = _normalize_vehicle_id(vehicle_id) or str(vehicle_id).strip()
        conn = self._db_conn_factory()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                SELECT vehicle_id, source_type, device_id, sequence_no, boot_epoch,
                       latitude, longitude, accuracy_m, speed_mps, heading_deg,
                       recorded_at, received_at, reported_is_offline_buffered,
                       server_flagged_buffered, geo_status, requires_review,
                       ward_no, ward_status
                FROM gps_device_latest_state
                WHERE vehicle_id = %s
                ORDER BY device_id ASC
                """,
                (norm_vid,),
            )
            states = [self._row_to_state(r) for r in cursor.fetchall()]
            return {s.device_id: s for s in states}
        finally:
            cursor.close()
            conn.close()

    def get_latest_states(self, vehicle_id: str) -> Dict[str, VehicleSourceLatestState]:
        states = self.get_latest_device_states(vehicle_id)
        by_source: Dict[str, List[VehicleSourceLatestState]] = {}
        for state in states.values():
            by_source.setdefault(state.source_type, []).append(state)
        return {
            src: max(candidates, key=_display_selection_key)
            for src, candidates in by_source.items()
        }

    def get_history(self, vehicle_id: str, source_type: Optional[str] = None) -> List[NormalizedGpsRecord]:
        norm_vid = _normalize_vehicle_id(vehicle_id) or str(vehicle_id).strip()
        conn = self._db_conn_factory()
        cursor = conn.cursor(dictionary=True)
        try:
            if source_type is not None:
                cursor.execute(
                    """
                    SELECT * FROM gps_telemetry_logs
                    WHERE vehicle_id = %s AND source_type = %s
                    ORDER BY recorded_at ASC, boot_epoch ASC, sequence_no ASC
                    """,
                    (norm_vid, source_type),
                )
            else:
                cursor.execute(
                    """
                    SELECT * FROM gps_telemetry_logs
                    WHERE vehicle_id = %s
                    ORDER BY recorded_at ASC, boot_epoch ASC, sequence_no ASC
                    """,
                    (norm_vid,),
                )
            return [self._row_to_record(r) for r in cursor.fetchall()]
        finally:
            cursor.close()
            conn.close()


def format_provenance_vehicle_rows(
    simulated_vehicles: Sequence[Dict[str, Any]],
    gps_service: Optional["GpsTelemetryService"] = None,
) -> List[Dict[str, Any]]:
    """
    Tag simulated fleet rows cleanly (`is_simulated=True`) and expose any
    independent verified live GPS device pins (`is_simulated=False`) alongside
    them without averaging or conflating telemetry sources or exposing raw PII.
    """
    enriched: List[Dict[str, Any]] = []
    for row in simulated_vehicles:
        item = dict(row)
        item["is_simulated"] = True
        item["telemetry_source"] = item.get("telemetry_source") or "simulated_fleet_demo"
        item["data_label"] = item.get("data_label") or "Simulated Fleet Telemetry (Demonstration Data)"
        enriched.append(item)

        if gps_service is not None:
            vid_key = str(item.get("vehicle_id") or item.get("vehicle_number") or item.get("vehicle_no") or "").strip()
            if vid_key:
                live_by_source = gps_service.repository.get_latest_states(vid_key)
                veh_label = item.get("vehicle_number") or item.get("vehicle_no") or state_vid_fallback(vid_key)
                area_label = item.get("assigned_area") or item.get("assigned_locality") or "Hubballi Zone"
                status_label = item.get("vehicle_status") or item.get("status") or "Active"
                for src_type, state in live_by_source.items():
                    enriched.append({
                        "vehicle_id": state.vehicle_id,
                        "vehicle_no": veh_label,
                        "vehicle_number": veh_label,
                        "driver_name": item.get("driver_name") or f"Device {state.device_id}",
                        "driver_phone": "",
                        "is_masked": True,
                        "assigned_locality": area_label,
                        "assigned_area": area_label,
                        "status": status_label,
                        "vehicle_status": status_label,
                        "load_status_percent": item.get("load_status_percent", 0),
                        "current_lat": state.latitude,
                        "current_lng": state.longitude,
                        "last_ping": state.recorded_at.isoformat(),
                        "is_simulated": False,
                        "telemetry_source": src_type,
                        "device_id": state.device_id,
                        "geo_status": state.geo_status,
                        "recorded_at_utc": state.recorded_at.isoformat(),
                        "data_label": f"Verified Device Telemetry ({src_type})",
                    })
    return enriched


def state_vid_fallback(vid_key: str) -> str:
    return vid_key
