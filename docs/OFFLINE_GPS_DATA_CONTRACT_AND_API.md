# Offline Dual-Source GPS Data Contract & Backend API (Stage 2.2)

**Project:** Hubballi Smart Waste Management AI  
**Geographic Scope:** Hubballi urban operations only (Dharwad strictly excluded)  
**Stage 2.2 Implementation Status:** **NON-PRODUCTION DEMONSTRATION / CONTRACT LAYER ONLY.**  
Schema validation, SHA-256 device authentication boundary, bounded batch ingestion API, multi-device dual-source state preservation, adapter dispatch separation, JSON error handling, and Hubballi geographic review safeguards backed by volatile in-memory storage (`is_persistent = false`).

> **IMPORTANT PRE-PRODUCTION NOTICE (F-02):**  
> The current Stage 2.2 backend uses `InMemoryGpsTelemetryRepository` and `InMemoryTestDeviceAuthProvider`.  
> - **All registered device credentials, accepted telemetry fixes, and duplicate-detection keys are LOST immediately upon application restart.**  
> - **No persistent device registration database, admin provisioning UI, or key-rotation store exists yet.**  
> - **This API is NOT ready for real driver phones or production dedicated trackers** until Stage 3 implements persistent MySQL storage (with database unique constraints) and secure device provisioning.

---

## 1. Purpose & Dual-Source Architecture

Stage 2.2 establishes a vendor-neutral backend telemetry contract supporting two independent location feeds without hardware lock-in:

1. **`phone_gps`** — Driver's Android smartphone foreground service + Room offline queue (`FusedLocationProviderClient`). Multiple phones assigned to the same vehicle (e.g., shift handover or relief drivers) retain **independent per-device latest states** without colliding or averaging.
2. **`dedicated_tracker`** — Future dedicated vehicle GPS hardware tracker (model not yet selected). No physical tracker vendor or hardware protocol has been chosen; incoming feeds dispatch explicitly through `TrackerAdapterRegistry` using `CommonJsonTrackerAdapter` (`common_json_v1`) when speaking Common GPS v1.0 JSON, and unsupported protocols are rejected explicitly.

### Separation Policy (Zero Silent Coordinate Averaging)
The backend stores raw fix history keyed by record identity and maintains **separate latest states** keyed strictly by **`(vehicle_id, source_type, device_id)`**:
- Phone GPS and dedicated tracker states are **never merged, overwritten across sources/devices, or silently averaged**.
- When multiple devices of the same `source_type` (e.g. 2 phones) report for one vehicle, every device's latest state is preserved under `devices[device_id]` and `devices_by_source[source_type]`.
- For vehicle-level map display (`sources["phone_gps"]` / `sources["dedicated_tracker"]`), a deterministic non-averaging selector picks the primary pin by `(recorded_at, received_at, boot_epoch, sequence_no, device_id)`.
- When both source types report for a vehicle, `GET /api/gps/v1/vehicles/<vehicle_id>/latest` returns `concurrent_source_divergence_m` (Haversine distance in metres) and `averaging_applied: false`.

---

## 2. Common GPS Record Schema (`schema_version = "1.0"`)

Client uploads send fixes inside `"records": [ ... ]` (optionally declaring `"protocol": "common_json_v1"`). The server **never trusts client-supplied `received_at`** and always stamps its own authoritative UTC timestamp upon receipt.

| Field | Type | Required | Constraints / Rules |
|---|---|---|---|
| `schema_version` | `string` | Yes | Must equal `"1.0"`. |
| `device_id` | `string` | Yes | 1–64 chars matching `^[A-Za-z0-9._:-]{1,64}$`. Must match authenticated device token's bound `device_id`. |
| `source_type` | `string` | Yes | `"phone_gps"` or `"dedicated_tracker"`. Must match device token's `allowed_source_type`. |
| `vehicle_id` | `int` or `string` | Yes | Positive integer (`> 0`) or trimmed non-empty string (1–36 chars). Numeric `0`, negative numbers, and numeric strings `<= 0` (`"0"`, `"00"`, `"-1"`) are consistently rejected. Checked against `bound_vehicle_id`. |
| `boot_epoch` | `int` | Yes | Strictly non-bool integer in `[0, 4294967295]` incremented on app reinstall or hardware power cycle. |
| `sequence_no` | `int` | Yes | Strictly non-bool 64-bit integer in `[0, 9223372036854775807]` monotonically increasing per `boot_epoch`. |
| `client_record_id` | `string` \| `null` | Conditional | **Required** for `phone_gps` (1–64 chars matching `^[A-Za-z0-9._:-]{1,64}$`, e.g., UUID). **Optional** for `dedicated_tracker`; deduplicated when provided. |
| `recorded_at` | `string` (ISO-8601) | Yes | Client GNSS acquisition timestamp with explicit timezone offset (`Z`, `z`, or `±HH:MM`). Normalized to UTC. Rejected if year `< 2020` (uninitialized RTC guard) or `> server_received_at + 300s`. |
| `latitude` | `float` / `int` | Yes | Finite non-bool number in `[-90.0, 90.0]`, rounded to 7 decimals (`(0.0, 0.0)` rejected as unacquired GNSS fix). |
| `longitude` | `float` / `int` | Yes | Finite non-bool number in `[-180.0, 180.0]`, rounded to 7 decimals (`(0.0, 0.0)` rejected as unacquired GNSS fix). |
| `accuracy_m` | `float` \| `null` | Conditional | **Required** non-negative finite number for `phone_gps`. **Optional** (non-negative finite or `null`) for `dedicated_tracker`. |
| `speed_mps` | `float` \| `null` | Optional | Non-negative finite number (m/s) or `null`. |
| `heading_deg` | `float` \| `null` | Optional | Finite number in `[0.0, 360.0]` or `null`. |
| `altitude_m` | `float` \| `null` | Optional | Finite number in `[-500.0, 10000.0]` metres or `null`. |
| `location_provider` | `string` | Yes | 1–40 chars matching `^[A-Za-z0-9_.-]{1,40}$` (normalized lowercase, e.g., `fused`, `gps`, `gnss`, `galileo_gps`). |
| `is_offline_buffered` | `boolean` | Yes | Strict JSON boolean. Preserved as `reported_is_offline_buffered`. Server also computes `server_detected_delay_sec = max(0.0, received_at - recorded_at)` and `server_flagged_buffered = delay_sec > 60.0`. |

### Optional Server-Evaluated Context Field
- `area_hint` (`string`, optional): Checked via `is_dharwad_locality()` to reject explicitly named excluded Dharwad localities.

### Authoritative Server-Generated Fields
- `received_at`: Server-generated UTC timestamp (`YYYY-MM-DDTHH:MM:SS[.ffffff]Z` depending on microsecond presence).
- `server_detected_delay_sec` / `server_flagged_buffered`: Delay heuristic independent of client claims.
- `geo_status` & `requires_review`: Hubballi-only geospatial screening result (see Section 5).
- `ward_no`: Always `null`.
- `ward_status`: Always `"Unverified — No official HDMC GIS boundary dataset"`.

---

## 3. Device Authentication, Binding & Adapter Dispatch

- GPS ingestion is **isolated from browser user cookie sessions** (`@login_required` is not used on device APIs).
- Devices authenticate with HTTP header `Authorization: Bearer <token>` (optionally paired with `X-Device-Id: <device_id>`).
- Tokens are verified in constant time (`hmac.compare_digest`) against stored **SHA-256 hex digests** (`hash_device_token`). Plaintext tokens are never persisted and never written to logs (only `sha256:<8-char-prefix>...` appears in rejection warnings).
- Revoking a `device_id` (`revoke_device()`) revokes **every** active and rotated token registered to that `device_id`, leaving other devices unaffected.
- **Adapter Dispatch (`TrackerAdapterRegistry`):**
  - `CommonJsonTrackerAdapter` (`vendor_adapter = "common_json_v1"`) handles normalized Common GPS v1.0 JSON requests.
  - Future vendor-specific hardware adapters remain separate subclasses of `BaseTrackerAdapter`.
  - Requests specifying an unsupported `"protocol"` field (`400 UNSUPPORTED_TRACKER_PROTOCOL`) or devices bound to an unregistered `vendor_adapter` (`501 UNSUPPORTED_TRACKER_PROTOCOL`) are explicitly rejected.

---

## 4. API Endpoints & Protection

### `POST /api/gps/v1/locations/batch`

Ingests up to **100 records** per request (`MAX_BATCH_SIZE = 100`) and enforces a strict **262,144-byte (256 KB)** HTTP body ceiling (`MAX_BATCH_PAYLOAD_BYTES`), **including chunked transfers without `Content-Length`** via incremental bounded chunk reads. Header size checks and Bearer authentication execute before reading/parsing the JSON body stream.

#### Headers
- `Authorization: Bearer <device-token>` (required)
- `X-Device-Id: <device-id>` (optional; returns `403 DEVICE_HEADER_MISMATCH` if inconsistent with token)
- `Content-Type: application/json`

#### Example Request (`phone_gps`)
```json
{
  "records": [
    {
      "schema_version": "1.0",
      "device_id": "android-driver-ka25g4401",
      "source_type": "phone_gps",
      "vehicle_id": "KA-25-G-4401",
      "boot_epoch": 3,
      "sequence_no": 42,
      "client_record_id": "9f7d24f8-8c4a-4b88-b4d0-15b6d3f73a01",
      "recorded_at": "2026-11-25T14:20:00Z",
      "latitude": 15.3647,
      "longitude": 75.1240,
      "accuracy_m": 6.5,
      "speed_mps": 7.2,
      "heading_deg": 180.0,
      "altitude_m": 612.0,
      "location_provider": "fused",
      "is_offline_buffered": true
    }
  ]
}
```

#### Example Response (`200 OK`)
```json
{
  "status": "ok",
  "schema_version": "1.0",
  "device_id": "android-driver-ka25g4401",
  "vehicle_id": "KA-25-G-4401",
  "source_type": "phone_gps",
  "vendor_adapter": "common_json_v1",
  "received_at": "2026-11-25T14:25:12.104512Z",
  "storage_mode": "in_memory_non_persistent_stage2",
  "is_persistent": false,
  "summary": {
    "total_received": 1,
    "accepted_count": 1,
    "duplicate_count": 0,
    "rejected_count": 0,
    "review_flagged_count": 0
  },
  "results": [
    {
      "index": 0,
      "sequence_no": 42,
      "client_record_id": "9f7d24f8-8c4a-4b88-b4d0-15b6d3f73a01",
      "status": "accepted",
      "latest_state_updated": true,
      "geo_status": "WITHIN_APPROX_HUBBALLI_BOUNDS",
      "requires_review": false,
      "ward_no": null,
      "ward_status": "Unverified — No official HDMC GIS boundary dataset",
      "reported_is_offline_buffered": true,
      "server_flagged_buffered": true,
      "server_detected_delay_sec": 312.1
    }
  ]
}
```

#### Idempotency & Deterministic Out-of-Order Replay Behavior
- Duplicate check order (per `device_id`):
  1. `(device_id, boot_epoch, sequence_no)` -> `"status": "duplicate", "reason": "DUPLICATE_SEQUENCE_NO"`
  2. `(device_id, client_record_id)` (when `client_record_id` is non-null) -> `"status": "duplicate", "reason": "DUPLICATE_CLIENT_RECORD_ID"`
- Latest-state regression prevention per `(vehicle_id, source_type, device_id)` uses deterministic comparison `(recorded_at, boot_epoch, sequence_no, received_at)`. Both strictly older timestamps and equal timestamps carrying lower/equal `sequence_no` preserve history with `"latest_state_updated": false` without overwriting newer live positions.

#### Scoped JSON Error Responses (`/api/gps/v1/*`)
All `/api/gps/v1/*` routes return structured JSON errors (including `404` and `405`) without altering HTML error pages on unrelated website routes:

| Code | Error Code / Meaning |
|---|---|
| `200` | Batch processed (full acceptance, duplicates, or mixed valid/invalid per-record breakdown). |
| `400` | `INVALID_JSON`, `BAD_REQUEST`, `MALFORMED_REQUEST`, `MALFORMED_RECORDS_FIELD`, `EMPTY_BATCH`, `BATCH_SIZE_EXCEEDED` (`> 100`), `UNSUPPORTED_TRACKER_PROTOCOL` (unsupported payload protocol). |
| `401` | `MISSING_AUTH_HEADER`, `INVALID_AUTH_SCHEME`, `MISSING_TOKEN`, `UNKNOWN_DEVICE`. |
| `403` | `DEVICE_REVOKED`, `DEVICE_HEADER_MISMATCH`, or batch rejected completely due to `DEVICE_ID_MISMATCH` / `DEVICE_VEHICLE_MISMATCH` / `SOURCE_TYPE_MISMATCH`. |
| `404` | `ENDPOINT_NOT_FOUND` (missing route under `/api/gps/v1/*`). |
| `405` | `METHOD_NOT_ALLOWED` (wrong HTTP method on `/api/gps/v1/*`). |
| `413` | `PAYLOAD_TOO_LARGE` (`> 262144` bytes, header or chunked stream). |
| `501` | `UNSUPPORTED_TRACKER_PROTOCOL` (device provisioned with an unimplemented `vendor_adapter`). |

---

### `GET /api/gps/v1/vehicles/<vehicle_id>/latest`

Returns independent per-device telemetry states alongside deterministic primary display states per `source_type` (`403 DEVICE_VEHICLE_MISMATCH` if `<vehicle_id>` differs from the token's `bound_vehicle_id`).

#### Example Response (`200 OK`)
```json
{
  "vehicle_id": "KA-25-G-4401",
  "storage_mode": "in_memory_non_persistent_stage2",
  "is_persistent": false,
  "averaging_applied": false,
  "display_selection_policy": "latest_recorded_at_desc_tiebreak_received_epoch_seq_device_id",
  "multiple_phone_devices_active": true,
  "source_device_counts": {
    "phone_gps": 2,
    "dedicated_tracker": 1
  },
  "concurrent_source_divergence_m": 1543.21,
  "sources": {
    "phone_gps": { "...": "Primary VehicleSourceLatestState" },
    "dedicated_tracker": { "...": "Primary VehicleSourceLatestState" }
  },
  "devices": {
    "android-driver-a": { "...": "Independent Phone A State" },
    "android-driver-b": { "...": "Independent Phone B State" },
    "tracker-box-1": { "...": "Independent Tracker State" }
  },
  "devices_by_source": {
    "phone_gps": [ "...all phone device states..." ],
    "dedicated_tracker": [ "...all tracker device states..." ]
  }
}
```

---

## 5. Hubballi-Only Geospatial Safeguards & Known Limitations

1. **No Rectangular Box Treated as Official Municipal Boundary:**
   - `APPROX_HUBBALLI_BOUNDS` (`15.2500..15.4500° N`, `75.0500..75.2200° E`) is solely an indicative UI/screening envelope matching `static/app.js`. Coordinates outside it are **never** rejected solely for being outside the box (`OUTSIDE_APPROX_HUBBALLI_BOUNDS_REVIEW`, `requires_review = true`).
2. **Non-Overlapping Transition Review Zone (`F-09` Fix):**
   - `BORDER_CORRIDOR_ENVELOPE` (`15.4200..15.4550° N`, `75.0400..75.0750° E`) covers the Rayapur–Sutagatti–Navalur–Sattur border corridor (including former overlapping NW coordinates). Points here are **never hard-rejected by rectangle**; they are accepted with `geo_status = "BORDER_CORRIDOR_REVIEW"`, `requires_review = true`, `ward_no = null`, and `ward_status = "Unverified — No official HDMC GIS boundary dataset"`, without auto-classifying them as either Hubballi or Dharwad.
3. **Disjoint Dharwad Safeguards:**
   - Explicit `area_hint` matching `is_dharwad_locality()` (`DHARWAD_EXCLUDED_LOCALITY`) and the **strictly disjoint** central Dharwad reference sector `DHARWAD_CORE_EXCLUSION_ENVELOPE` (`15.4551..15.5600° N`, `74.9200..75.0399° E`, `DHARWAD_EXCLUDED_TERRITORY`) remain rejected to uphold the Hubballi-only project scope.
   - **Geographic Limitation:** Even `DHARWAD_CORE_EXCLUSION_ENVELOPE` and `BORDER_CORRIDOR_ENVELOPE` are interim coordinate heuristics pending acquisition of an official HDMC municipal GIS boundary polygon dataset.
4. **Never Infer `ward_no` from GPS Coordinates:** All GPS records and responses strictly emit `"ward_no": null` and `"ward_status": "Unverified — No official HDMC GIS boundary dataset"`.

---

## 6. Mandatory Future Pre-Production Work (Stage 3+)

Before connecting real driver phones or production dedicated trackers:
1. Implement persistent MySQL-backed subclasses of `GpsTelemetryRepository` (enforcing unique constraints on `(device_id, boot_epoch, sequence_no)` and `(device_id, client_record_id)`) and `GpsDeviceAuthProvider` so device credentials and deduplication survive restarts.
2. Build secure device provisioning, admin enrollment, and token-rotation/revocation management workflows.
3. Implement vendor-specific `BaseTrackerAdapter` subclass(es) only after a physical dedicated GPS tracker model and protocol are selected.
4. Integrate verified official HDMC municipal & 82-ward GIS boundary polygons once legally/administratively obtained.
