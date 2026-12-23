"""
Isolated Stage 2 unit & Flask HTTP tests for dual-source offline GPS telemetry.
Zero database connections, zero SQL execution, zero real credentials.
"""

from __future__ import annotations

import io
import json
import logging
import math
import os
import secrets
import sys
import threading
import unittest
from datetime import datetime, timedelta, timezone

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.hubballi_localities import HUBBALLI_LOCALITIES  # noqa: E402
from services.gps_telemetry import (  # noqa: E402
    APPROX_HUBBALLI_BOUNDS,
    CommonJsonTrackerAdapter,
    DHARWAD_CORE_EXCLUSION_ENVELOPE,
    GpsTelemetryService,
    InMemoryGpsTelemetryRepository,
    InMemoryTestDeviceAuthProvider,
    MAX_BATCH_PAYLOAD_BYTES,
    MAX_BATCH_SIZE,
    SUPPORTED_SCHEMA_VERSION,
    TrackerAdapterError,
    TrackerAdapterRegistry,
    UNVERIFIED_WARD_STATUS,
    _normalize_vehicle_id,
    _parse_iso8601_utc,
    evaluate_hubballi_geography,
    hash_device_token,
)


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class TestGpsTelemetryIsolated(unittest.TestCase):
    """Comprehensive isolated verification of Stage 2 GPS contract, auth, batching & Hubballi guards."""

    def setUp(self) -> None:
        self.repo = InMemoryGpsTelemetryRepository()
        self.auth_provider = InMemoryTestDeviceAuthProvider()
        self.service = GpsTelemetryService(repository=self.repo, auth_provider=self.auth_provider)

        # Generate ephemeral runtime-only test tokens (never stored as static literals)
        self.phone_token = f"test-phone-{secrets.token_urlsafe(16)}"
        self.tracker_token = f"test-tracker-{secrets.token_urlsafe(16)}"
        self.revoked_token = f"test-revoked-{secrets.token_urlsafe(16)}"

        self.phone_device = self.auth_provider.register_test_device(
            device_id="android-driver-ka25g4401",
            bound_vehicle_id="KA-25-G-4401",
            allowed_source_type="phone_gps",
            plaintext_token=self.phone_token,
            is_active=True,
            label="Test Driver Phone #1",
        )
        self.tracker_device = self.auth_provider.register_test_device(
            device_id="tracker-box-ka25g4401",
            bound_vehicle_id="KA-25-G-4401",
            allowed_source_type="dedicated_tracker",
            plaintext_token=self.tracker_token,
            is_active=True,
            label="Test Vendor-Neutral OBD/Hardwired Box #1",
        )
        self.revoked_device = self.auth_provider.register_test_device(
            device_id="revoked-phone-99",
            bound_vehicle_id="KA-25-G-4402",
            allowed_source_type="phone_gps",
            plaintext_token=self.revoked_token,
            is_active=False,
            label="Decommissioned Device",
        )

        # Preserve Flask app state and assert zero DB calls during all HTTP tests
        self._orig_gps_service = flask_module.app.config.get("GPS_TELEMETRY_SERVICE")
        self._orig_get_db = flask_module.get_db
        self._orig_testing = flask_module.app.config.get("TESTING")

        def _forbid_db_access():
            raise AssertionError("Database get_db() must NOT be called during Stage 2 isolated GPS tests.")

        flask_module.get_db = _forbid_db_access
        flask_module.app.config["GPS_TELEMETRY_SERVICE"] = self.service
        flask_module.app.config["TESTING"] = True
        self.client = flask_module.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.app.config["TESTING"] = self._orig_testing
        if self._orig_gps_service is None:
            flask_module.app.config.pop("GPS_TELEMETRY_SERVICE", None)
        else:
            flask_module.app.config["GPS_TELEMETRY_SERVICE"] = self._orig_gps_service

    def _make_phone_record(self, seq: int = 1, **overrides):
        now = datetime.now(timezone.utc) - timedelta(seconds=10)
        rec = {
            "schema_version": SUPPORTED_SCHEMA_VERSION,
            "device_id": self.phone_device.device_id,
            "source_type": "phone_gps",
            "vehicle_id": "KA-25-G-4401",
            "boot_epoch": 3,
            "sequence_no": seq,
            "client_record_id": f"uuid-phone-{seq}",
            "recorded_at": _iso_utc(now),
            "latitude": 15.3647,   # Channamma Circle / Hubballi core
            "longitude": 75.1240,
            "accuracy_m": 6.5,
            "speed_mps": 7.2,
            "heading_deg": 180.0,
            "altitude_m": 612.0,
            "location_provider": "fused",
            "is_offline_buffered": False,
        }
        rec.update(overrides)
        return rec

    def _make_tracker_record(self, seq: int = 1, **overrides):
        now = datetime.now(timezone.utc) - timedelta(seconds=15)
        rec = {
            "schema_version": SUPPORTED_SCHEMA_VERSION,
            "device_id": self.tracker_device.device_id,
            "source_type": "dedicated_tracker",
            "vehicle_id": "KA-25-G-4401",
            "boot_epoch": 12,
            "sequence_no": seq,
            "client_record_id": None,  # allowed to be omitted/null for generic tracker hardware
            "recorded_at": _iso_utc(now),
            "latitude": 15.3595,   # Vidyanagar / Unkal Lake corridor in Hubballi
            "longitude": 75.1180,
            "accuracy_m": None,    # allowed to be null for tracker models without accuracy_m
            "speed_mps": 8.4,
            "heading_deg": 95.0,
            "altitude_m": None,
            "location_provider": "gnss",
            "is_offline_buffered": True,
        }
        rec.update(overrides)
        return rec

    # 1. Valid phone_gps batch upload + server received_at + non-persistent marker
    def test_valid_phone_gps_batch_ingestion_via_http(self) -> None:
        resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={
                "received_at": "1999-01-01T00:00:00Z",  # client field must be ignored by server
                "records": [self._make_phone_record(seq=1), self._make_phone_record(seq=2)],
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertFalse(data["is_persistent"])
        self.assertEqual(data["storage_mode"], "in_memory_non_persistent_stage2")
        self.assertEqual(data["summary"]["accepted_count"], 2)
        self.assertEqual(data["summary"]["duplicate_count"], 0)
        self.assertEqual(data["summary"]["rejected_count"], 0)
        # Server must independently generate current UTC received_at
        server_rx = datetime.fromisoformat(data["received_at"].replace("Z", "+00:00"))
        self.assertGreater(server_rx.year, 2024)
        self.assertEqual(data["results"][0]["ward_no"], None)
        self.assertEqual(data["results"][0]["ward_status"], UNVERIFIED_WARD_STATUS)

    # 2. Valid vendor-neutral dedicated_tracker batch upload (omitted optional fields + adapter)
    def test_valid_dedicated_tracker_batch_and_adapter(self) -> None:
        adapter = CommonJsonTrackerAdapter()
        raw_payload = {"records": [self._make_tracker_record(seq=10), self._make_tracker_record(seq=11, client_record_id="trk-11", accuracy_m=4.2)]}
        normalized_list = adapter.normalize_payload(raw_payload, self.tracker_device)
        self.assertEqual(len(normalized_list), 2)

        resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.tracker_token}"},
            json=raw_payload,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["source_type"], "dedicated_tracker")
        self.assertEqual(data["summary"]["accepted_count"], 2)
        self.assertEqual(len(self.repo.get_history("KA-25-G-4401", "dedicated_tracker")), 2)

    # 3. Duplicate detection across retries & distinct identity keys
    def test_duplicate_detection_on_sequence_and_client_record_id(self) -> None:
        r1 = self._make_phone_record(seq=100, client_record_id="uuid-retry-100")
        first_resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [r1]},
        )
        self.assertEqual(first_resp.status_code, 200)
        self.assertEqual(first_resp.get_json()["summary"]["accepted_count"], 1)

        # Replay: same (boot_epoch, sequence_no) + another with same client_record_id but bumped seq
        dup_seq = self._make_phone_record(seq=100, client_record_id="uuid-different-id")
        dup_cid = self._make_phone_record(seq=101, client_record_id="uuid-retry-100")
        fresh = self._make_phone_record(seq=102, client_record_id="uuid-fresh-102")

        retry_resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [dup_seq, dup_cid, fresh]},
        )
        self.assertEqual(retry_resp.status_code, 200)
        body = retry_resp.get_json()
        self.assertEqual(body["summary"]["accepted_count"], 1)
        self.assertEqual(body["summary"]["duplicate_count"], 2)
        self.assertEqual(body["results"][0]["status"], "duplicate")
        self.assertEqual(body["results"][0]["reason"], "DUPLICATE_SEQUENCE_NO")
        self.assertEqual(body["results"][1]["status"], "duplicate")
        self.assertEqual(body["results"][1]["reason"], "DUPLICATE_CLIENT_RECORD_ID")
        self.assertEqual(body["results"][2]["status"], "accepted")
        self.assertEqual(len(self.repo.get_history("KA-25-G-4401", "phone_gps")), 2)

    # 4. Separate latest states for concurrent phone_gps and dedicated_tracker (zero averaging)
    def test_dual_source_latest_states_remain_strictly_separate(self) -> None:
        phone_rec = self._make_phone_record(seq=1, latitude=15.3600, longitude=75.1200)
        tracker_rec = self._make_tracker_record(seq=1, latitude=15.3700, longitude=75.1300)

        self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [phone_rec]},
        )
        self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.tracker_token}"},
            json={"records": [tracker_rec]},
        )

        latest_resp = self.client.get(
            "/api/gps/v1/vehicles/KA-25-G-4401/latest",
            headers={"Authorization": f"Bearer {self.phone_token}"},
        )
        self.assertEqual(latest_resp.status_code, 200)
        body = latest_resp.get_json()
        self.assertFalse(body["averaging_applied"])
        self.assertEqual(body["sources"]["phone_gps"]["latitude"], 15.36)
        self.assertEqual(body["sources"]["phone_gps"]["longitude"], 75.12)
        self.assertEqual(body["sources"]["dedicated_tracker"]["latitude"], 15.37)
        self.assertEqual(body["sources"]["dedicated_tracker"]["longitude"], 75.13)
        self.assertIsNotNone(body["concurrent_source_divergence_m"])
        self.assertGreater(body["concurrent_source_divergence_m"], 1400.0)

    # 5. Out-of-order offline replay must store history without regressing latest state
    def test_out_of_order_offline_replay_preserves_latest_state(self) -> None:
        t_live = datetime.now(timezone.utc) - timedelta(seconds=5)
        t_older = datetime.now(timezone.utc) - timedelta(minutes=15)

        live_rec = self._make_phone_record(
            seq=20,
            client_record_id="uuid-live-20",
            recorded_at=_iso_utc(t_live),
            latitude=15.3650,
            longitude=75.1250,
            is_offline_buffered=False,
        )
        older_rec = self._make_phone_record(
            seq=15,
            client_record_id="uuid-old-15",
            recorded_at=_iso_utc(t_older),
            latitude=15.3400,
            longitude=75.1100,
            is_offline_buffered=True,
        )

        r1 = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [live_rec]},
        )
        self.assertTrue(r1.get_json()["results"][0]["latest_state_updated"])

        r2 = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [older_rec]},
        )
        r2_body = r2.get_json()
        self.assertEqual(r2_body["summary"]["accepted_count"], 1)
        self.assertFalse(r2_body["results"][0]["latest_state_updated"])
        self.assertTrue(r2_body["results"][0]["server_flagged_buffered"])

        latest = self.repo.get_latest_states("KA-25-G-4401")["phone_gps"]
        self.assertEqual(latest.latitude, 15.365)
        self.assertEqual(latest.sequence_no, 20)
        self.assertEqual(len(self.repo.get_history("KA-25-G-4401", "phone_gps")), 2)

    # 6. Unknown / missing device token rejection (401 JSON)
    def test_unknown_and_missing_token_returns_401_json(self) -> None:
        resp_missing = self.client.post("/api/gps/v1/locations/batch", json={"records": [self._make_phone_record()]})
        self.assertEqual(resp_missing.status_code, 401)
        self.assertEqual(resp_missing.get_json()["error"], "MISSING_AUTH_HEADER")

        resp_bad_scheme = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": "Basic abcdef"},
            json={"records": [self._make_phone_record()]},
        )
        self.assertEqual(resp_bad_scheme.status_code, 401)
        self.assertEqual(resp_bad_scheme.get_json()["error"], "INVALID_AUTH_SCHEME")

        unknown_token = f"unknown-{secrets.token_urlsafe(12)}"
        resp_unknown = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {unknown_token}"},
            json={"records": [self._make_phone_record()]},
        )
        self.assertEqual(resp_unknown.status_code, 401)
        self.assertEqual(resp_unknown.get_json()["error"], "UNKNOWN_DEVICE")

    # 7. Revoked device token rejection (403 JSON)
    def test_revoked_device_returns_403_json(self) -> None:
        resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.revoked_token}"},
            json={"records": [self._make_phone_record(device_id=self.revoked_device.device_id, vehicle_id="KA-25-G-4402")]},
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.get_json()["error"], "DEVICE_REVOKED")

        # Live runtime revocation also takes effect immediately
        self.assertTrue(self.auth_provider.revoke_device(self.phone_device.device_id))
        resp_after_revoke = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [self._make_phone_record()]},
        )
        self.assertEqual(resp_after_revoke.status_code, 403)
        self.assertEqual(resp_after_revoke.get_json()["error"], "DEVICE_REVOKED")

    # 8. Device, vehicle & source binding mismatch protection (403 JSON)
    def test_binding_mismatches_return_403_json(self) -> None:
        # Wrong device_id in record body
        r_dev = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [self._make_phone_record(device_id="spoofed-device-99")]},
        )
        self.assertEqual(r_dev.status_code, 403)
        self.assertEqual(r_dev.get_json()["results"][0]["error_code"], "DEVICE_ID_MISMATCH")

        # Wrong vehicle_id for authenticated token
        r_veh = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [self._make_phone_record(vehicle_id="KA-25-G-9999")]},
        )
        self.assertEqual(r_veh.status_code, 403)
        self.assertEqual(r_veh.get_json()["results"][0]["error_code"], "DEVICE_VEHICLE_MISMATCH")

        # Wrong source_type for device binding
        r_src = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [self._make_phone_record(source_type="dedicated_tracker")]},
        )
        self.assertEqual(r_src.status_code, 403)
        self.assertEqual(r_src.get_json()["results"][0]["error_code"], "SOURCE_TYPE_MISMATCH")

        # X-Device-Id header mismatch
        r_hdr = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}", "X-Device-Id": "other-id"},
            json={"records": [self._make_phone_record()]},
        )
        self.assertEqual(r_hdr.status_code, 403)
        self.assertEqual(r_hdr.get_json()["error"], "DEVICE_HEADER_MISMATCH")

        # Read latest for a vehicle not bound to token
        r_latest_other = self.client.get(
            "/api/gps/v1/vehicles/KA-25-G-4402/latest",
            headers={"Authorization": f"Bearer {self.phone_token}"},
        )
        self.assertEqual(r_latest_other.status_code, 403)
        self.assertEqual(r_latest_other.get_json()["error"], "DEVICE_VEHICLE_MISMATCH")

    # 9. Mixed valid + invalid batch returns partial acceptance breakdown
    def test_mixed_batch_partial_acceptance_summary(self) -> None:
        valid_rec = self._make_phone_record(seq=1)
        bad_rec = self._make_phone_record(seq=2, latitude=195.0)
        dharwad_rec = self._make_phone_record(seq=3, latitude=15.4589, longitude=75.0078)

        resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [valid_rec, bad_rec, dharwad_rec]},
        )
        self.assertEqual(resp.status_code, 200)
        summary = resp.get_json()["summary"]
        self.assertEqual(summary["total_received"], 3)
        self.assertEqual(summary["accepted_count"], 1)
        self.assertEqual(summary["rejected_count"], 2)
        self.assertEqual(summary["duplicate_count"], 0)

    # 10. Detailed schema, coordinate, timestamp & metric validation errors
    def test_validation_rejects_bad_coords_timestamps_types_and_metrics(self) -> None:
        now = datetime.now(timezone.utc)
        bad_cases = [
            ("UNSUPPORTED_SCHEMA_VERSION", self._make_phone_record(seq=1, schema_version="2.0")),
            ("INVALID_COORDINATE_TYPE", self._make_phone_record(seq=2, latitude="15.36")),
            ("INVALID_COORDINATE_TYPE", self._make_phone_record(seq=3, latitude=True)),
            ("INVALID_COORDINATE_TYPE", self._make_phone_record(seq=4, latitude=math.nan)),
            ("COORDINATE_OUT_OF_RANGE", self._make_phone_record(seq=5, longitude=181.5)),
            ("UNACQUIRED_GNSS_ZERO_COORDINATE", self._make_phone_record(seq=6, latitude=0.0, longitude=0.0)),
            ("MISSING_CLIENT_RECORD_ID", self._make_phone_record(seq=7, client_record_id=None)),
            ("MISSING_ACCURACY", self._make_phone_record(seq=8, accuracy_m=None)),
            ("INVALID_ACCURACY", self._make_phone_record(seq=9, accuracy_m=-1.0)),
            ("INVALID_SPEED", self._make_phone_record(seq=10, speed_mps=-0.5)),
            ("INVALID_HEADING", self._make_phone_record(seq=11, heading_deg=361.0)),
            ("INVALID_ALTITUDE", self._make_phone_record(seq=12, altitude_m=-900.0)),
            ("INVALID_OFFLINE_FLAG", self._make_phone_record(seq=13, is_offline_buffered="false")),
            ("MISSING_TIMESTAMP_TIMEZONE", self._make_phone_record(seq=14, recorded_at="2026-05-01T10:00:00")),
            ("TIMESTAMP_BEFORE_MIN_YEAR", self._make_phone_record(seq=15, recorded_at="1970-01-01T00:00:05Z")),
            ("TIMESTAMP_IN_FUTURE", self._make_phone_record(seq=16, recorded_at=_iso_utc(now + timedelta(minutes=10)))),
        ]
        # Note: math.nan is not valid JSON when serialized, so test via service.ingest_batch directly
        body, status = self.service.ingest_batch({"records": [item for _, item in bad_cases]}, self.phone_device)
        self.assertEqual(status, 200)
        self.assertEqual(body["summary"]["rejected_count"], len(bad_cases))
        for idx, (expected_code, _) in enumerate(bad_cases):
            self.assertEqual(body["results"][idx]["error_code"], expected_code, f"Mismatch at index {idx}")

    # 11. Dharwad territory & locality exclusion check
    def test_dharwad_exclusion_rejects_dharwad_coords_and_area_hints(self) -> None:
        dharwad_core = self._make_phone_record(seq=1, latitude=15.4589, longitude=75.0078)
        dharwad_hint = self._make_phone_record(seq=2, area_hint="Sattur")

        resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [dharwad_core, dharwad_hint]},
        )
        self.assertEqual(resp.status_code, 200)
        res = resp.get_json()["results"]
        self.assertEqual(res[0]["error_code"], "DHARWAD_EXCLUDED_TERRITORY")
        self.assertEqual(res[1]["error_code"], "DHARWAD_EXCLUDED_LOCALITY")

    # 12. Approximate bounding box NEVER auto-rejects valid outer coordinates; flags for review with ward_no=None
    def test_outside_approx_bounds_and_border_corridor_flagged_not_rejected(self) -> None:
        outer_south = self._make_phone_record(
            seq=1,
            client_record_id="uuid-outer-south",
            latitude=APPROX_HUBBALLI_BOUNDS["min_lat"] - 0.02,
            longitude=75.1400,
        )
        border_corridor = self._make_phone_record(
            seq=2,
            client_record_id="uuid-border-corridor",
            latitude=15.4300,
            longitude=75.0600,
        )
        resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [outer_south, border_corridor]},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertEqual(body["summary"]["accepted_count"], 2)
        self.assertEqual(body["summary"]["rejected_count"], 0)
        self.assertEqual(body["summary"]["review_flagged_count"], 2)
        self.assertEqual(body["results"][0]["geo_status"], "OUTSIDE_APPROX_HUBBALLI_BOUNDS_REVIEW")
        self.assertEqual(body["results"][1]["geo_status"], "BORDER_CORRIDOR_REVIEW")
        self.assertIsNone(body["results"][0]["ward_no"])
        self.assertEqual(body["results"][0]["ward_status"], UNVERIFIED_WARD_STATUS)
        # Double-check pure helper never infers wards
        self.assertEqual(evaluate_hubballi_geography(15.3647, 75.1240)["geo_status"], "WITHIN_APPROX_HUBBALLI_BOUNDS")

    # 13. Batch limits, oversized body & malformed request rejections
    def test_oversized_and_malformed_requests_rejected_safely(self) -> None:
        r_empty = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": []},
        )
        self.assertEqual(r_empty.status_code, 400)
        self.assertEqual(r_empty.get_json()["error"], "EMPTY_BATCH")

        r_not_list = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": "bad"},
        )
        self.assertEqual(r_not_list.status_code, 400)
        self.assertEqual(r_not_list.get_json()["error"], "MALFORMED_RECORDS_FIELD")

        r_invalid_json = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            data="{not-json",
            content_type="application/json",
        )
        self.assertEqual(r_invalid_json.status_code, 400)
        self.assertEqual(r_invalid_json.get_json()["error"], "INVALID_JSON")

        too_many = [self._make_phone_record(seq=i + 1) for i in range(MAX_BATCH_SIZE + 1)]
        r_too_many = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": too_many},
        )
        self.assertEqual(r_too_many.status_code, 400)
        self.assertEqual(r_too_many.get_json()["error"], "BATCH_SIZE_EXCEEDED")

        oversized_raw = b" " * (MAX_BATCH_PAYLOAD_BYTES + 16)
        r_too_big = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            data=oversized_raw,
            content_type="application/json",
        )
        self.assertEqual(r_too_big.status_code, 413)
        self.assertEqual(r_too_big.get_json()["error"], "PAYLOAD_TOO_LARGE")

    # 14. Security hygiene: SHA-256 storage & zero plaintext token leakage in logs
    def test_plaintext_token_never_stored_or_logged(self) -> None:
        self.assertEqual(self.phone_device.token_sha256, hash_device_token(self.phone_token))
        self.assertNotIn(self.phone_token, repr(self.phone_device))

        secret_unknown_token = f"secret-never-log-me-{secrets.token_urlsafe(12)}"
        with self.assertLogs("HubliSmartWaste.GpsTelemetry", level=logging.WARNING) as captured:
            resp = self.client.post(
                "/api/gps/v1/locations/batch",
                headers={"Authorization": f"Bearer {secret_unknown_token}"},
                json={"records": [self._make_phone_record()]},
            )
            self.assertEqual(resp.status_code, 401)

        joined_logs = "\n".join(captured.output)
        self.assertNotIn(secret_unknown_token, joined_logs)
        self.assertIn("sha256:", joined_logs)

    # --------------------------------------------------------------------------
    # STAGE 2.2 REGRESSION TESTS (F-01 through F-10 + Geography + No Ward Checks)
    # --------------------------------------------------------------------------

    def test_f01_revoke_device_revokes_all_active_and_rotated_tokens(self) -> None:
        rotated_tok_1 = f"rot1-{secrets.token_urlsafe(12)}"
        rotated_tok_2 = f"rot2-{secrets.token_urlsafe(12)}"
        self.auth_provider.register_test_device(
            device_id=self.phone_device.device_id,
            bound_vehicle_id="KA-25-G-4401",
            allowed_source_type="phone_gps",
            plaintext_token=rotated_tok_1,
        )
        self.auth_provider.register_test_device(
            device_id=self.phone_device.device_id,
            bound_vehicle_id="KA-25-G-4401",
            allowed_source_type="phone_gps",
            plaintext_token=rotated_tok_2,
        )

        # Before device revocation, all 3 tokens authenticate cleanly
        for tok in (self.phone_token, rotated_tok_1, rotated_tok_2):
            resp = self.client.get(
                "/api/gps/v1/vehicles/KA-25-G-4401/latest",
                headers={"Authorization": f"Bearer {tok}"},
            )
            self.assertEqual(resp.status_code, 200)

        self.assertTrue(self.auth_provider.revoke_device(self.phone_device.device_id))

        # After revocation, EVERY token belonging to that device_id must fail with 403
        for tok in (self.phone_token, rotated_tok_1, rotated_tok_2):
            resp = self.client.post(
                "/api/gps/v1/locations/batch",
                headers={"Authorization": f"Bearer {tok}"},
                json={"records": [self._make_phone_record(seq=1)]},
            )
            self.assertEqual(resp.status_code, 403)
            self.assertEqual(resp.get_json()["error"], "DEVICE_REVOKED")

        # Tokens for other devices on the same vehicle remain valid
        other_resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.tracker_token}"},
            json={"records": [self._make_tracker_record(seq=5)]},
        )
        self.assertEqual(other_resp.status_code, 200)

        # Verify revoke_existing=True rotation leaves new token active and revokes old one
        clean_tok_a = f"cleanA-{secrets.token_urlsafe(10)}"
        clean_tok_b = f"cleanB-{secrets.token_urlsafe(10)}"
        self.auth_provider.register_test_device("rot-dev-9", "KA-25-G-4403", "phone_gps", clean_tok_a)
        self.auth_provider.register_test_device(
            "rot-dev-9", "KA-25-G-4403", "phone_gps", clean_tok_b, revoke_existing=True
        )
        self.assertEqual(self.auth_provider.authenticate_token(clean_tok_a).error_code, "DEVICE_REVOKED")
        self.assertTrue(self.auth_provider.authenticate_token(clean_tok_b).authenticated)

    def test_f03_equal_timestamp_replay_deterministic_ordering(self) -> None:
        ts_equal = datetime.now(timezone.utc) - timedelta(seconds=20)
        iso_equal = _iso_utc(ts_equal)

        rec_seq50 = self._make_phone_record(seq=50, boot_epoch=3, recorded_at=iso_equal, latitude=15.3650)
        rec_seq49_late = self._make_phone_record(seq=49, boot_epoch=3, recorded_at=iso_equal, latitude=15.3400)
        rec_seq50_dup = self._make_phone_record(
            seq=50, boot_epoch=3, client_record_id="uuid-dup-check", recorded_at=iso_equal, latitude=15.3999
        )
        rec_seq51 = self._make_phone_record(seq=51, boot_epoch=3, recorded_at=iso_equal, latitude=15.3700)
        rec_new_epoch = self._make_phone_record(seq=1, boot_epoch=4, recorded_at=iso_equal, latitude=15.3750)

        r1 = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [rec_seq50]},
        ).get_json()
        self.assertTrue(r1["results"][0]["latest_state_updated"])

        # Lower sequence_no arriving later with IDENTICAL timestamp preserves history but never regresses latest state
        r2 = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [rec_seq49_late, rec_seq50_dup]},
        ).get_json()
        self.assertEqual(r2["results"][0]["status"], "accepted")
        self.assertFalse(r2["results"][0]["latest_state_updated"])
        self.assertEqual(r2["results"][1]["status"], "duplicate")
        self.assertEqual(r2["results"][1]["reason"], "DUPLICATE_SEQUENCE_NO")
        latest = self.repo.get_latest_device_states("KA-25-G-4401")[self.phone_device.device_id]
        self.assertEqual(latest.sequence_no, 50)
        self.assertEqual(latest.latitude, 15.365)

        # Higher sequence_no at equal timestamp advances latest state
        r3 = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [rec_seq51]},
        ).get_json()
        self.assertTrue(r3["results"][0]["latest_state_updated"])
        self.assertEqual(self.repo.get_latest_device_states("KA-25-G-4401")[self.phone_device.device_id].sequence_no, 51)

        # Higher boot_epoch at equal timestamp advances deterministically even with seq=1
        r4 = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [rec_new_epoch]},
        ).get_json()
        self.assertTrue(r4["results"][0]["latest_state_updated"])
        self.assertEqual(self.repo.get_latest_device_states("KA-25-G-4401")[self.phone_device.device_id].boot_epoch, 4)
        self.assertEqual(len(self.repo.get_history("KA-25-G-4401", "phone_gps")), 4)

    def test_f04_two_phone_devices_and_tracker_on_same_vehicle(self) -> None:
        relief_token = f"relief-phone-{secrets.token_urlsafe(12)}"
        relief_dev = self.auth_provider.register_test_device(
            device_id="android-relief-ka25g4401",
            bound_vehicle_id="KA-25-G-4401",
            allowed_source_type="phone_gps",
            plaintext_token=relief_token,
            label="Relief Driver Phone",
        )

        now = datetime.now(timezone.utc)
        # Upload newer relief phone first, older primary phone second, and tracker third
        r_relief = self._make_phone_record(
            seq=1,
            device_id=relief_dev.device_id,
            client_record_id="rel-1",
            recorded_at=_iso_utc(now - timedelta(seconds=5)),
            latitude=15.3800,
            longitude=75.1350,
        )
        r_primary_older = self._make_phone_record(
            seq=10,
            recorded_at=_iso_utc(now - timedelta(seconds=45)),
            latitude=15.3600,
            longitude=75.1200,
        )
        r_tracker = self._make_tracker_record(
            seq=20,
            recorded_at=_iso_utc(now - timedelta(seconds=10)),
            latitude=15.3400,
            longitude=75.1100,
        )

        self.client.post("/api/gps/v1/locations/batch", headers={"Authorization": f"Bearer {relief_token}"}, json={"records": [r_relief]})
        self.client.post("/api/gps/v1/locations/batch", headers={"Authorization": f"Bearer {self.phone_token}"}, json={"records": [r_primary_older]})
        self.client.post("/api/gps/v1/locations/batch", headers={"Authorization": f"Bearer {self.tracker_token}"}, json={"records": [r_tracker]})

        resp = self.client.get(
            "/api/gps/v1/vehicles/KA-25-G-4401/latest",
            headers={"Authorization": f"Bearer {self.phone_token}"},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertFalse(body["averaging_applied"])
        self.assertTrue(body["multiple_phone_devices_active"])
        self.assertEqual(body["source_device_counts"], {"phone_gps": 2, "dedicated_tracker": 1})

        # Every device keeps independent identity and non-averaged coordinates
        self.assertEqual(
            set(body["devices"].keys()),
            {"android-driver-ka25g4401", "android-relief-ka25g4401", "tracker-box-ka25g4401"},
        )
        self.assertEqual(body["devices"]["android-driver-ka25g4401"]["latitude"], 15.36)
        self.assertEqual(body["devices"]["android-relief-ka25g4401"]["latitude"], 15.38)
        self.assertEqual(body["devices"]["tracker-box-ka25g4401"]["latitude"], 15.34)

        # Deterministic primary display picks freshest recorded_at (relief phone) even though primary arrived second
        self.assertEqual(body["sources"]["phone_gps"]["device_id"], "android-relief-ka25g4401")
        self.assertEqual(body["sources"]["dedicated_tracker"]["device_id"], "tracker-box-ka25g4401")
        self.assertIsNotNone(body["concurrent_source_divergence_m"])

    def test_f05_concurrent_service_initialization_thread_safe(self) -> None:
        flask_module.app.config.pop("GPS_TELEMETRY_SERVICE", None)
        num_threads = 12
        barrier = threading.Barrier(num_threads)
        results = []
        errors = []
        results_lock = threading.Lock()

        def _worker():
            try:
                barrier.wait(timeout=5.0)
                svc = flask_module._get_gps_service()
                with results_lock:
                    results.append(svc)
            except Exception as exc:  # pragma: no cover
                with results_lock:
                    errors.append(exc)

        threads = [threading.Thread(target=_worker) for _ in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        self.assertEqual(errors, [])
        self.assertEqual(len(results), num_threads)
        self.assertEqual(len({id(s) for s in results}), 1)
        self.assertFalse(results[0].repository.is_persistent)

    def test_f06_bounded_chunked_request_size_and_preauth_protection(self) -> None:
        # 1. Valid request without Content-Length (chunked stream) accepted cleanly
        valid_payload = json.dumps({"records": [self._make_phone_record(seq=71)]}).encode("utf-8")
        r_chunked_ok = self.client.open(
            "/api/gps/v1/locations/batch",
            method="POST",
            headers={"Authorization": f"Bearer {self.phone_token}", "Content-Type": "application/json"},
            environ_overrides={
                "CONTENT_LENGTH": None,
                "wsgi.input_terminated": True,
                "wsgi.input": io.BytesIO(valid_payload),
            },
        )
        self.assertEqual(r_chunked_ok.status_code, 200)
        self.assertEqual(r_chunked_ok.get_json()["summary"]["accepted_count"], 1)

        # 2. Oversized request WITHOUT Content-Length stops cleanly at limit -> 413
        oversized_chunked = b"{" + b" " * (MAX_BATCH_PAYLOAD_BYTES + 4096) + b"}"
        r_chunked_big = self.client.open(
            "/api/gps/v1/locations/batch",
            method="POST",
            headers={"Authorization": f"Bearer {self.phone_token}", "Content-Type": "application/json"},
            environ_overrides={
                "CONTENT_LENGTH": None,
                "wsgi.input_terminated": True,
                "wsgi.input": io.BytesIO(oversized_chunked),
            },
        )
        self.assertEqual(r_chunked_big.status_code, 413)
        self.assertEqual(r_chunked_big.get_json()["error"], "PAYLOAD_TOO_LARGE")

        # 3. Unauthenticated chunked stream must NOT read body stream before rejecting 401
        class _FailIfReadStream:
            def read(self, _n=-1):
                raise AssertionError("Body stream must not be read for unauthenticated requests.")

        r_unauth_stream = self.client.open(
            "/api/gps/v1/locations/batch",
            method="POST",
            headers={"Content-Type": "application/json"},
            environ_overrides={
                "CONTENT_LENGTH": None,
                "wsgi.input_terminated": True,
                "wsgi.input": _FailIfReadStream(),
            },
        )
        self.assertEqual(r_unauth_stream.status_code, 401)
        self.assertEqual(r_unauth_stream.get_json()["error"], "MISSING_AUTH_HEADER")

        # 4. Empty / wrong Content-Type / JSON null -> 400 JSON
        r_empty_body = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            data=b"   ",
            content_type="application/json",
        )
        self.assertEqual(r_empty_body.status_code, 400)
        self.assertEqual(r_empty_body.get_json()["error"], "INVALID_JSON")

        r_plain_text = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            data='{"records": []}',
            content_type="text/plain",
        )
        self.assertEqual(r_plain_text.status_code, 400)
        self.assertEqual(r_plain_text.get_json()["error"], "INVALID_JSON")

    def test_f07_scoped_json_404_405_and_website_errors_unchanged(self) -> None:
        r_405_batch = self.client.get("/api/gps/v1/locations/batch")
        self.assertEqual(r_405_batch.status_code, 405)
        self.assertEqual(r_405_batch.get_json()["error"], "METHOD_NOT_ALLOWED")

        r_405_latest = self.client.post("/api/gps/v1/vehicles/KA-25-G-4401/latest", json={})
        self.assertEqual(r_405_latest.status_code, 405)
        self.assertEqual(r_405_latest.get_json()["error"], "METHOD_NOT_ALLOWED")

        r_404_gps = self.client.get("/api/gps/v1/unknown-endpoint")
        self.assertEqual(r_404_gps.status_code, 404)
        self.assertEqual(r_404_gps.get_json()["error"], "ENDPOINT_NOT_FOUND")

        # Unrelated website routes keep standard HTML Flask error behavior
        r_404_site = self.client.get("/unrelated-nonexistent-page-check")
        self.assertEqual(r_404_site.status_code, 404)
        self.assertIsNone(r_404_site.get_json())

    def test_f08_input_normalization_vehicle_id_and_lowercase_z(self) -> None:
        # Consistent 0 / "0" / negative rejection in _normalize_vehicle_id
        for bad_vid in (0, "0", "000", "+0", -1, "-1", "", "   ", False, True, 12.5, None):
            self.assertIsNone(_normalize_vehicle_id(bad_vid), f"Expected None for {bad_vid!r}")

        self.assertEqual(_normalize_vehicle_id(1), "1")
        self.assertEqual(_normalize_vehicle_id("1"), "1")
        self.assertEqual(_normalize_vehicle_id(" 007 "), "7")
        self.assertEqual(_normalize_vehicle_id(" KA-25-G-4401 "), "KA-25-G-4401")

        # Vehicle ID "0" rejected cleanly on HTTP /latest route too
        r_zero_vid = self.client.get(
            "/api/gps/v1/vehicles/0/latest",
            headers={"Authorization": f"Bearer {self.phone_token}"},
        )
        self.assertEqual(r_zero_vid.status_code, 403)
        self.assertEqual(r_zero_vid.get_json()["error"], "DEVICE_VEHICLE_MISMATCH")

        # Lowercase 'z' UTC suffix accepted reliably in Python 3.10+
        now_dt = datetime.now(timezone.utc)
        lower_z_str = (now_dt - timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%Sz")
        parsed_dt, parse_err = _parse_iso8601_utc(lower_z_str, now_dt)
        self.assertIsNone(parse_err)
        self.assertIsNotNone(parsed_dt)
        self.assertEqual(parsed_dt.tzinfo, timezone.utc)

        resp_lower_z = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [self._make_phone_record(seq=88, recorded_at=lower_z_str)]},
        )
        self.assertEqual(resp_lower_z.status_code, 200)
        self.assertEqual(resp_lower_z.get_json()["summary"]["accepted_count"], 1)

    def test_f09_all_40_catalogue_localities_and_border_overlap_safeguards(self) -> None:
        self.assertEqual(len(HUBBALLI_LOCALITIES), 40)

        # Every one of the 40 catalogued localities must be accepted with ward_no=None
        batch_records = [
            self._make_phone_record(
                seq=200 + idx,
                client_record_id=f"loc-40-{idx}",
                latitude=loc["lat"],
                longitude=loc["lng"],
                area_hint=loc["name"],
            )
            for idx, loc in enumerate(HUBBALLI_LOCALITIES)
        ]
        resp_all_40 = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": batch_records},
        )
        self.assertEqual(resp_all_40.status_code, 200)
        body_40 = resp_all_40.get_json()
        self.assertEqual(body_40["summary"]["accepted_count"], 40)
        self.assertEqual(body_40["summary"]["rejected_count"], 0)
        for item in body_40["results"]:
            self.assertIsNone(item["ward_no"])
            self.assertEqual(item["ward_status"], UNVERIFIED_WARD_STATUS)

        # Former unsafe overlapping rectangle points & uncertain border coordinates must NEVER hard-reject
        uncertain_points = [
            (15.4350, 75.0550),  # former NW overlap corner
            (15.4400, 75.0520),  # inside NW APPROX_HUBBALLI_BOUNDS / former DHARWAD overlap
            (15.4500, 75.0500),  # NW corner of APPROX_HUBBALLI_BOUNDS
            (15.4230, 75.0480),  # border zone south-west fringe
        ]
        overlap_records = [
            self._make_phone_record(
                seq=300 + idx,
                client_record_id=f"overlap-{idx}",
                latitude=lat,
                longitude=lng,
            )
            for idx, (lat, lng) in enumerate(uncertain_points)
        ]
        resp_overlap = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": overlap_records},
        )
        self.assertEqual(resp_overlap.status_code, 200)
        body_ov = resp_overlap.get_json()
        self.assertEqual(body_ov["summary"]["accepted_count"], len(uncertain_points))
        self.assertEqual(body_ov["summary"]["rejected_count"], 0)
        self.assertEqual(body_ov["summary"]["review_flagged_count"], len(uncertain_points))
        for res in body_ov["results"]:
            self.assertTrue(res["requires_review"])
            self.assertEqual(res["geo_status"], "BORDER_CORRIDOR_REVIEW")
            self.assertIsNone(res["ward_no"])
            self.assertEqual(res["ward_status"], UNVERIFIED_WARD_STATUS)

        # Unambiguous disjoint Dharwad core envelope remains excluded
        dharwad_core_eval = evaluate_hubballi_geography(
            DHARWAD_CORE_EXCLUSION_ENVELOPE["min_lat"] + 0.005,
            DHARWAD_CORE_EXCLUSION_ENVELOPE["min_lng"] + 0.02,
        )
        self.assertTrue(dharwad_core_eval["excluded"])
        self.assertEqual(dharwad_core_eval["rejection_code"], "DHARWAD_EXCLUDED_TERRITORY")

        # Confirm NO record in repository history ever received an official ward_no
        for stored in self.repo.get_history("KA-25-G-4401"):
            self.assertIsNone(stored.ward_no)
            self.assertEqual(stored.ward_status, UNVERIFIED_WARD_STATUS)

    def test_f10_tracker_adapter_dispatch_and_unsupported_protocol_rejection(self) -> None:
        adapter = CommonJsonTrackerAdapter()
        self.assertFalse(adapter.is_vendor_specific)
        registry = TrackerAdapterRegistry()
        self.assertIsInstance(registry.resolve("common_json_v1"), CommonJsonTrackerAdapter)
        with self.assertRaises(TrackerAdapterError):
            registry.resolve("unregistered_vendor_protocol")

        # 1. Explicit supported protocol header succeeds
        ok_resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.tracker_token}"},
            json={"protocol": "common_json_v1", "records": [self._make_tracker_record(seq=401)]},
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.get_json()["vendor_adapter"], "common_json_v1")

        # 2. Unsupported payload protocol is explicitly rejected -> 400 UNSUPPORTED_TRACKER_PROTOCOL
        bad_proto_resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.tracker_token}"},
            json={"protocol": "unselected_vendor_binary", "records": [self._make_tracker_record(seq=402)]},
        )
        self.assertEqual(bad_proto_resp.status_code, 400)
        self.assertEqual(bad_proto_resp.get_json()["error"], "UNSUPPORTED_TRACKER_PROTOCOL")

        # 3. Device configured with unimplemented hardware adapter rejects explicitly -> 501
        pending_hw_token = f"hw-pending-{secrets.token_urlsafe(12)}"
        pending_dev = self.auth_provider.register_test_device(
            device_id="tracker-pending-hw-1",
            bound_vehicle_id="KA-25-G-4404",
            allowed_source_type="dedicated_tracker",
            plaintext_token=pending_hw_token,
            vendor_adapter="vendor_pending_binary",
        )
        hw_resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {pending_hw_token}"},
            json={"records": [self._make_tracker_record(seq=403, device_id=pending_dev.device_id, vehicle_id="KA-25-G-4404")]},
        )
        self.assertEqual(hw_resp.status_code, 501)
        self.assertEqual(hw_resp.get_json()["error"], "UNSUPPORTED_TRACKER_PROTOCOL")

    def test_f02_non_persistent_markers_and_restart_behavior(self) -> None:
        resp = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [self._make_phone_record(seq=501)]},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertFalse(body["is_persistent"])
        self.assertEqual(body["storage_mode"], "in_memory_non_persistent_stage2")

        # Simulate restart by clearing cached in-memory service
        flask_module.app.config.pop("GPS_TELEMETRY_SERVICE", None)
        r_after = self.client.post(
            "/api/gps/v1/locations/batch",
            headers={"Authorization": f"Bearer {self.phone_token}"},
            json={"records": [self._make_phone_record(seq=501)]},
        )
        self.assertEqual(r_after.status_code, 401)
        self.assertEqual(r_after.get_json()["error"], "UNKNOWN_DEVICE")


if __name__ == "__main__":
    unittest.main()
