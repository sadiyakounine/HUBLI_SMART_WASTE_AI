"""
Physical IoT Telemetry Service for Hubballi Smart Waste AI.

Architectural implementation for ESP32 municipal bin and drainage nodes:
- Ultrasonic bin fill-level sensors (distance_cm / calibrated fill_level_percent)
- HX711 load-cell weight sensors (weight_kg)
- MQ-135 air-quality / gas sensors (gas_ppm)
- Drainage water-level sensors (water_level_cm / block_risk_percent)

Safety & Integrity Guarantees:
1. Strict separation between simulated dashboard/demo readings (`is_simulated=True`)
   and verified physical hardware telemetry (`is_simulated=False`).
2. Zero hardware claims by default: in software-only environments without connected
   physical ESP32 nodes, hardware readiness reports `0` online physical devices.
3. Constant-time SHA-256 device Bearer token + `X-Device-Id` authentication.
4. Bounded validation, timestamp skew checks, outlier quarantine, idempotent batch
   handling, online/stale/offline heartbeat tracking, and threshold alert generation.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


SUPPORTED_IOT_SCHEMA_VERSION = "1.0"
MAX_IOT_BATCH_SIZE = 100
MAX_IOT_PAYLOAD_BYTES = 256 * 1024

ALLOWED_NODE_PROFILES = frozenset({"bin_node", "drainage_node"})
ALLOWED_IOT_SOURCE_TYPES = frozenset({"physical_esp32", "simulated_bin_demo"})

# Physical sensor sanity bounds
DEFAULT_BIN_HEIGHT_CM = 120.0
MIN_BIN_HEIGHT_CM = 20.0
MAX_BIN_HEIGHT_CM = 300.0
MAX_ULTRASONIC_CM = 400.0
MAX_WEIGHT_KG = 2500.0
MAX_GAS_PPM = 5000.0
MAX_WATER_LEVEL_CM = 500.0

# Threshold alert triggers
HIGH_FILL_ALERT_PERCENT = 85.0
HIGH_GAS_ALERT_PPM = 400.0
HIGH_WATER_ALERT_CM = 80.0
HIGH_WEIGHT_ALERT_KG = 250.0


def hash_iot_device_token(plaintext_token: str) -> str:
    """Return lowercase SHA-256 hex digest of a device Bearer token."""
    return hashlib.sha256((plaintext_token or "").encode("utf-8")).hexdigest()


def parse_utc_iso(value: Any) -> datetime:
    """Parse an ISO-8601 UTC timestamp string into an aware UTC datetime."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp must be a non-empty ISO-8601 string.")
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include an explicit timezone offset (UTC preferred).")
    return dt.astimezone(timezone.utc)


def _require_finite_float(
    raw_value: Any,
    field_name: str,
    minimum: float,
    maximum: float,
) -> float:
    if isinstance(raw_value, bool) or raw_value is None:
        raise ValueError(f"Field '{field_name}' must be a finite number.")
    try:
        numeric = float(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Field '{field_name}' must be numeric.") from exc
    if not math.isfinite(numeric):
        raise ValueError(f"Field '{field_name}' must be finite (NaN/Inf rejected).")
    if numeric < minimum or numeric > maximum:
        raise ValueError(f"Field '{field_name}' ({numeric}) outside valid physical range [{minimum}, {maximum}].")
    return round(numeric, 3)


def compute_fill_percent_from_ultrasonic(
    distance_cm: float,
    bin_height_cm: float = DEFAULT_BIN_HEIGHT_CM,
) -> float:
    """Convert ultrasonic top-clearance reading into bounded [0, 100] fill percentage."""
    if bin_height_cm < MIN_BIN_HEIGHT_CM or bin_height_cm > MAX_BIN_HEIGHT_CM:
        raise ValueError("bin_height_cm outside physical range [20, 300].")
    if distance_cm < 0.0 or distance_cm > MAX_ULTRASONIC_CM:
        raise ValueError("ultrasonic_distance_cm outside physical range [0, 400].")
    clamped_clearance = min(distance_cm, bin_height_cm)
    fill_ratio = (bin_height_cm - clamped_clearance) / bin_height_cm
    return round(max(0.0, min(100.0, fill_ratio * 100.0)), 2)


@dataclass(frozen=True)
class RegisteredIotDevice:
    """Registered ESP32 telemetry node metadata (never exposes plaintext secret)."""

    device_id: str
    node_profile: str  # "bin_node" | "drainage_node"
    target_entity_id: str  # e.g., bin_code "BIN-HBL-01" or drain_code "DRN-CBT-01"
    locality: str
    token_sha256: str
    status: str = "active"  # "active" | "revoked"
    hardware_model: str = "ESP32-WROOM-32"
    bin_height_cm: float = DEFAULT_BIN_HEIGHT_CM
    is_simulated_device: bool = False


@dataclass(frozen=True)
class NormalizedIotReading:
    """Validated, provenance-tagged IoT reading ready for persistence or quarantine."""

    ingestion_id: str
    device_id: str
    node_profile: str
    target_entity_id: str
    locality: str
    recorded_at_utc: datetime
    received_at_utc: datetime
    reading_seq: int
    telemetry_source: str
    is_simulated: bool
    ultrasonic_distance_cm: Optional[float]
    fill_level_percent: Optional[float]
    weight_kg: Optional[float]
    gas_ppm: Optional[float]
    water_level_cm: Optional[float]
    battery_voltage: Optional[float]
    rssi_dbm: Optional[int]
    validation_status: str  # "accepted" | "quarantined"
    quarantine_reason: Optional[str] = None
    alerts: Tuple[str, ...] = field(default_factory=tuple)


class IotDeviceAuthProvider(ABC):
    @abstractmethod
    def get_device(self, device_id: str) -> Optional[RegisteredIotDevice]:
        raise NotImplementedError


class IotTelemetryRepository(ABC):
    @abstractmethod
    def save_readings(self, readings: List[NormalizedIotReading]) -> Tuple[int, int]:
        """Persist readings idempotently, returning (inserted_count, duplicate_count)."""
        raise NotImplementedError

    @abstractmethod
    def get_latest_by_device(self, device_id: str) -> Optional[NormalizedIotReading]:
        raise NotImplementedError

    @abstractmethod
    def list_latest_devices(self, include_simulated: bool = False) -> List[NormalizedIotReading]:
        raise NotImplementedError


class InMemoryIotDeviceAuthProvider(IotDeviceAuthProvider):
    """Thread-safe in-memory IoT device registry for isolated testing & dev scaffolding."""

    def __init__(self, devices: Optional[List[RegisteredIotDevice]] = None) -> None:
        self._lock = threading.Lock()
        self._devices: Dict[str, RegisteredIotDevice] = {
            d.device_id: d for d in (devices or [])
        }

    def register_device(self, device: RegisteredIotDevice) -> None:
        with self._lock:
            self._devices[device.device_id] = device

    def get_device(self, device_id: str) -> Optional[RegisteredIotDevice]:
        with self._lock:
            return self._devices.get(device_id)

    def list_devices(self) -> List[RegisteredIotDevice]:
        with self._lock:
            return list(self._devices.values())


class InMemoryIotRepository(IotTelemetryRepository):
    """Thread-safe idempotent repository separating physical vs simulated IoT readings."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seen_keys: set = set()
        self._records: List[NormalizedIotReading] = []
        self._latest_by_device: Dict[str, NormalizedIotReading] = {}

    def save_readings(self, readings: List[NormalizedIotReading]) -> Tuple[int, int]:
        inserted = 0
        duplicates = 0
        with self._lock:
            for item in readings:
                dedup_key = (
                    item.device_id,
                    item.recorded_at_utc.isoformat(),
                    item.reading_seq,
                )
                if dedup_key in self._seen_keys:
                    duplicates += 1
                    continue
                self._seen_keys.add(dedup_key)
                self._records.append(item)
                prev = self._latest_by_device.get(item.device_id)
                if prev is None or item.recorded_at_utc >= prev.recorded_at_utc:
                    self._latest_by_device[item.device_id] = item
                inserted += 1
        return inserted, duplicates

    def get_latest_by_device(self, device_id: str) -> Optional[NormalizedIotReading]:
        with self._lock:
            return self._latest_by_device.get(device_id)

    def list_latest_devices(self, include_simulated: bool = False) -> List[NormalizedIotReading]:
        with self._lock:
            values = list(self._latest_by_device.values())
        if not include_simulated:
            return [r for r in values if not r.is_simulated]
        return values

    def count_records(self) -> int:
        with self._lock:
            return len(self._records)


class IotAuthError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class IotValidationError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class IotTelemetryService:
    """
    Validates, authenticates, quarantines outliers, detects alerts, and tracks
    online/stale/offline status for ESP32 IoT sensor nodes.
    """

    def __init__(
        self,
        auth_provider: IotDeviceAuthProvider,
        repository: IotTelemetryRepository,
        stale_after_seconds: int = 300,
        offline_after_seconds: int = 900,
        max_future_skew_seconds: int = 120,
        max_past_age_seconds: int = 86400,
    ) -> None:
        self.auth_provider = auth_provider
        self.repository = repository
        self.stale_after_seconds = stale_after_seconds
        self.offline_after_seconds = offline_after_seconds
        self.max_future_skew_seconds = max_future_skew_seconds
        self.max_past_age_seconds = max_past_age_seconds

    def authenticate_request(
        self,
        header_device_id: Optional[str],
        authorization_header: Optional[str],
    ) -> RegisteredIotDevice:
        device_id = (header_device_id or "").strip()
        auth_val = (authorization_header or "").strip()
        if not device_id or not auth_val.lower().startswith("bearer "):
            raise IotAuthError("UNAUTHORIZED", "Missing X-Device-Id or Bearer token.", 401)

        token = auth_val[7:].strip()
        if not token:
            raise IotAuthError("UNAUTHORIZED", "Empty Bearer token.", 401)

        device = self.auth_provider.get_device(device_id)
        if device is None:
            raise IotAuthError("UNAUTHORIZED", "Unknown IoT device identifier.", 401)

        presented_digest = hash_iot_device_token(token)
        if not hmac.compare_digest(presented_digest, device.token_sha256.lower()):
            raise IotAuthError("UNAUTHORIZED", "Invalid IoT device token.", 401)

        if device.status != "active":
            raise IotAuthError("DEVICE_REVOKED", f"IoT device '{device_id}' is not active.", 403)

        if device.node_profile not in ALLOWED_NODE_PROFILES:
            raise IotAuthError("INVALID_DEVICE_PROFILE", "Unsupported IoT node profile.", 403)
        return device

    def _detect_alerts(
        self,
        fill_pct: Optional[float],
        weight_kg: Optional[float],
        gas_ppm: Optional[float],
        water_cm: Optional[float],
    ) -> Tuple[str, ...]:
        alerts: List[str] = []
        if fill_pct is not None and fill_pct >= HIGH_FILL_ALERT_PERCENT:
            alerts.append("HIGH_FILL_ALERT")
        if weight_kg is not None and weight_kg >= HIGH_WEIGHT_ALERT_KG:
            alerts.append("OVERLOAD_WEIGHT_ALERT")
        if gas_ppm is not None and gas_ppm >= HIGH_GAS_ALERT_PPM:
            alerts.append("GAS_HAZARD_ALERT")
        if water_cm is not None and water_cm >= HIGH_WATER_ALERT_CM:
            alerts.append("DRAINAGE_OVERFLOW_ALERT")
        return tuple(alerts)

    def _validate_single_reading(
        self,
        device: RegisteredIotDevice,
        raw: Any,
        now_utc: datetime,
    ) -> NormalizedIotReading:
        if not isinstance(raw, dict):
            raise IotValidationError("INVALID_READING", "Each IoT reading entry must be a JSON object.")

        recorded_at = parse_utc_iso(raw.get("recorded_at_utc"))
        skew_sec = (recorded_at - now_utc).total_seconds()
        if skew_sec > self.max_future_skew_seconds:
            raise IotValidationError(
                "TIMESTAMP_FUTURE_SKEW",
                f"Reading timestamp exceeds future skew limit ({self.max_future_skew_seconds}s).",
            )
        if skew_sec < -self.max_past_age_seconds:
            raise IotValidationError(
                "TIMESTAMP_TOO_OLD",
                f"Reading timestamp exceeds max accepted age ({self.max_past_age_seconds}s).",
            )

        seq_raw = raw.get("reading_seq", 0)
        if isinstance(seq_raw, bool) or not isinstance(seq_raw, int) or seq_raw < 0:
            raise IotValidationError("INVALID_READING_SEQ", "reading_seq must be a non-negative integer.")

        source = str(raw.get("telemetry_source") or "physical_esp32").strip()
        if source not in ALLOWED_IOT_SOURCE_TYPES:
            raise IotValidationError("INVALID_TELEMETRY_SOURCE", f"Unsupported telemetry_source '{source}'.")

        is_sim_flag = raw.get("is_simulated")
        if is_sim_flag is not None and not isinstance(is_sim_flag, bool):
            raise IotValidationError("INVALID_PROVENANCE", "is_simulated must be a boolean if provided.")

        # Enforce strict provenance separation: simulated device/source cannot masquerade as physical
        effective_simulated = bool(
            device.is_simulated_device or source == "simulated_bin_demo" or (is_sim_flag is True)
        )
        if not effective_simulated and is_sim_flag is True:
            effective_simulated = True
        if device.is_simulated_device and is_sim_flag is False:
            raise IotValidationError(
                "PROVENANCE_CONFLICT",
                "Simulated device registry entry cannot submit is_simulated=false readings.",
                422,
            )

        sensors = raw.get("sensors")
        if not isinstance(sensors, dict) or not sensors:
            raise IotValidationError("MISSING_SENSORS", "Reading must contain a non-empty 'sensors' object.")

        ultrasonic_cm: Optional[float] = None
        fill_pct: Optional[float] = None
        weight_kg: Optional[float] = None
        gas_ppm: Optional[float] = None
        water_cm: Optional[float] = None
        quarantine_reasons: List[str] = []

        if "ultrasonic_distance_cm" in sensors and sensors["ultrasonic_distance_cm"] is not None:
            ultrasonic_cm = _require_finite_float(
                sensors["ultrasonic_distance_cm"],
                "ultrasonic_distance_cm",
                0.0,
                MAX_ULTRASONIC_CM,
            )
            if ultrasonic_cm > device.bin_height_cm + 50.0:
                quarantine_reasons.append("ultrasonic_exceeds_bin_geometry")
            fill_pct = compute_fill_percent_from_ultrasonic(ultrasonic_cm, device.bin_height_cm)
        elif "fill_level_percent" in sensors and sensors["fill_level_percent"] is not None:
            fill_pct = _require_finite_float(sensors["fill_level_percent"], "fill_level_percent", 0.0, 100.0)

        if "weight_kg" in sensors and sensors["weight_kg"] is not None:
            weight_kg = _require_finite_float(sensors["weight_kg"], "weight_kg", 0.0, MAX_WEIGHT_KG)

        if "gas_ppm" in sensors and sensors["gas_ppm"] is not None:
            gas_ppm = _require_finite_float(sensors["gas_ppm"], "gas_ppm", 0.0, MAX_GAS_PPM)

        if "water_level_cm" in sensors and sensors["water_level_cm"] is not None:
            water_cm = _require_finite_float(sensors["water_level_cm"], "water_level_cm", 0.0, MAX_WATER_LEVEL_CM)

        if device.node_profile == "bin_node" and fill_pct is None and weight_kg is None and gas_ppm is None:
            raise IotValidationError(
                "EMPTY_BIN_TELEMETRY",
                "bin_node reading requires ultrasonic_distance_cm/fill_level_percent, weight_kg, or gas_ppm.",
            )
        if device.node_profile == "drainage_node" and water_cm is None and gas_ppm is None:
            raise IotValidationError(
                "EMPTY_DRAINAGE_TELEMETRY",
                "drainage_node reading requires water_level_cm or gas_ppm.",
            )

        battery_v: Optional[float] = None
        if raw.get("battery_voltage") is not None:
            battery_v = _require_finite_float(raw["battery_voltage"], "battery_voltage", 0.0, 24.0)

        rssi_dbm: Optional[int] = None
        if raw.get("rssi_dbm") is not None:
            rssi_val = raw["rssi_dbm"]
            if isinstance(rssi_val, bool) or not isinstance(rssi_val, int) or rssi_val < -130 or rssi_val > 0:
                raise IotValidationError("INVALID_RSSI", "rssi_dbm must be an integer within [-130, 0].")
            rssi_dbm = rssi_val

        validation_status = "quarantined" if quarantine_reasons else "accepted"
        alerts = (
            self._detect_alerts(fill_pct, weight_kg, gas_ppm, water_cm)
            if validation_status == "accepted"
            else ()
        )

        return NormalizedIotReading(
            ingestion_id=uuid.uuid4().hex,
            device_id=device.device_id,
            node_profile=device.node_profile,
            target_entity_id=device.target_entity_id,
            locality=device.locality,
            recorded_at_utc=recorded_at,
            received_at_utc=now_utc,
            reading_seq=seq_raw,
            telemetry_source="simulated_bin_demo" if effective_simulated else "physical_esp32",
            is_simulated=effective_simulated,
            ultrasonic_distance_cm=ultrasonic_cm,
            fill_level_percent=fill_pct,
            weight_kg=weight_kg,
            gas_ppm=gas_ppm,
            water_level_cm=water_cm,
            battery_voltage=battery_v,
            rssi_dbm=rssi_dbm,
            validation_status=validation_status,
            quarantine_reason=",".join(quarantine_reasons) if quarantine_reasons else None,
            alerts=alerts,
        )

    def ingest_batch(
        self,
        header_device_id: Optional[str],
        authorization_header: Optional[str],
        payload: Any,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        device = self.authenticate_request(header_device_id, authorization_header)

        if not isinstance(payload, dict):
            raise IotValidationError("INVALID_JSON", "Payload must be a JSON object.")

        schema_version = payload.get("schema_version")
        if schema_version != SUPPORTED_IOT_SCHEMA_VERSION:
            raise IotValidationError(
                "UNSUPPORTED_SCHEMA",
                f"schema_version must be '{SUPPORTED_IOT_SCHEMA_VERSION}'.",
            )

        body_device_id = payload.get("device_id")
        if body_device_id and str(body_device_id).strip() != device.device_id:
            raise IotAuthError(
                "DEVICE_MISMATCH",
                "Body device_id does not match X-Device-Id header.",
                403,
            )

        readings_raw = payload.get("readings")
        if not isinstance(readings_raw, list) or not readings_raw:
            raise IotValidationError("EMPTY_BATCH", "'readings' must be a non-empty list.")
        if len(readings_raw) > MAX_IOT_BATCH_SIZE:
            raise IotValidationError(
                "BATCH_TOO_LARGE",
                f"Batch exceeds maximum of {MAX_IOT_BATCH_SIZE} readings.",
                413,
            )

        ts_now = now_utc or datetime.now(timezone.utc)
        normalized = [self._validate_single_reading(device, entry, ts_now) for entry in readings_raw]
        inserted, duplicates = self.repository.save_readings(normalized)

        accepted_count = sum(1 for r in normalized if r.validation_status == "accepted")
        quarantined_count = sum(1 for r in normalized if r.validation_status == "quarantined")
        alert_items = sorted({a for r in normalized for a in r.alerts})

        return {
            "status": "ok",
            "device_id": device.device_id,
            "node_profile": device.node_profile,
            "target_entity_id": device.target_entity_id,
            "received_count": len(normalized),
            "accepted_count": accepted_count,
            "quarantined_count": quarantined_count,
            "inserted_count": inserted,
            "duplicate_count": duplicates,
            "alerts_triggered": alert_items,
            "provenance": "simulated" if any(r.is_simulated for r in normalized) else "physical_hardware",
        }

    def compute_device_health(
        self,
        latest: Optional[NormalizedIotReading],
        now_utc: Optional[datetime] = None,
    ) -> str:
        if latest is None:
            return "offline"
        ts_now = now_utc or datetime.now(timezone.utc)
        age = max(0.0, (ts_now - latest.recorded_at_utc).total_seconds())
        if age <= self.stale_after_seconds:
            return "online"
        if age <= self.offline_after_seconds:
            return "stale"
        return "offline"

    def get_device_latest_status(
        self,
        device_id: str,
        now_utc: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        latest = self.repository.get_latest_by_device(device_id)
        if latest is None:
            return None
        health = self.compute_device_health(latest, now_utc=now_utc)
        return {
            "device_id": latest.device_id,
            "node_profile": latest.node_profile,
            "target_entity_id": latest.target_entity_id,
            "locality": latest.locality,
            "health_status": health,
            "is_simulated": latest.is_simulated,
            "telemetry_source": latest.telemetry_source,
            "data_label": (
                "Simulated Smart Bin Telemetry"
                if latest.is_simulated
                else "Verified Physical IoT Telemetry"
            ),
            "recorded_at_utc": latest.recorded_at_utc.isoformat(),
            "fill_level_percent": latest.fill_level_percent,
            "ultrasonic_distance_cm": latest.ultrasonic_distance_cm,
            "weight_kg": latest.weight_kg,
            "gas_ppm": latest.gas_ppm,
            "water_level_cm": latest.water_level_cm,
            "validation_status": latest.validation_status,
            "quarantine_reason": latest.quarantine_reason,
            "alerts": list(latest.alerts),
        }

    def get_fleet_overview(self, now_utc: Optional[datetime] = None) -> Dict[str, Any]:
        ts_now = now_utc or datetime.now(timezone.utc)
        physical_latest = self.repository.list_latest_devices(include_simulated=False)
        online_physical = 0
        stale_physical = 0
        offline_physical = 0
        serialized_physical = []
        for item in physical_latest:
            health = self.compute_device_health(item, now_utc=ts_now)
            if health == "online":
                online_physical += 1
            elif health == "stale":
                stale_physical += 1
            else:
                offline_physical += 1
            serialized_physical.append(self.get_device_latest_status(item.device_id, now_utc=ts_now))

        return {
            "physical_hardware_connected": online_physical > 0,
            "hardware_connection_state": "CONNECTED" if online_physical > 0 else "DISCONNECTED",
            "physical_device_counts": {
                "total_reporting": len(physical_latest),
                "online": online_physical,
                "stale": stale_physical,
                "offline": offline_physical,
            },
            "supported_sensors": [
                "ESP32-WROOM-32",
                "HC-SR04 / Ultrasonic Bin-Level",
                "HX711 Load Cell Weight",
                "MQ-135 Gas / Ammonia & VOC",
                "Drainage Water-Level Sensor",
            ],
            "physical_devices": serialized_physical,
        }
