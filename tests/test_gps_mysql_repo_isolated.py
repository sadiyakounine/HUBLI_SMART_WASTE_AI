# ==============================================================================
# Isolated Unit Tests for P2-04 Task 3: Persistent MySQL GPS Repository & Auth
# Scope: Verifies MySqlDeviceAuthProvider, MySqlGpsTelemetryRepository (ABC
# parity, 1062 duplicate handling, independent phone_gps vs dedicated_tracker
# preservation), and format_provenance_vehicle_rows separation.
# Zero real MySQL/Redis connections.
# ==============================================================================

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.gps_telemetry import (
    InMemoryGpsTelemetryRepository,
    InMemoryTestDeviceAuthProvider,
    GpsTelemetryService,
    MySqlDeviceAuthProvider,
    MySqlGpsTelemetryRepository,
    NormalizedGpsRecord,
    format_provenance_vehicle_rows,
    hash_device_token,
)


class _DuplicateErrnoError(Exception):
    def __init__(self, msg="Duplicate entry"):
        super().__init__(msg)
        self.errno = 1062


class IsolatedGpsMysqlRepoTests(unittest.TestCase):
    def setUp(self):
        self._orig_get_db = flask_module.get_db
        flask_module.get_db = lambda: (_ for _ in ()).throw(
            AssertionError("Real get_db() MUST NOT be called in isolated GPS MySQL repo tests.")
        )
        self.t0 = datetime(2026, 12, 7, 14, 0, 0, tzinfo=timezone.utc)

    def tearDown(self):
        flask_module.get_db = self._orig_get_db

    def test_01_mysql_device_auth_provider_sha256_and_revoked_handling(self):
        plaintext = "gps-unit-test-token-77"
        digest = hash_device_token(plaintext)

        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "device_id": "TRK-KA25-01",
            "bound_vehicle_id": "veh-01",
            "allowed_source_type": "dedicated_tracker",
            "token_sha256": digest,
            "is_active": 1,
            "vendor_adapter": "generic_json_v1",
            "label": "Tipper KA-25-G-101",
        }
        conn = MagicMock()
        conn.cursor.return_value = cursor

        auth = MySqlDeviceAuthProvider(lambda: conn)
        outcome = auth.authenticate_token(plaintext)
        self.assertTrue(outcome.authenticated)
        self.assertEqual(outcome.device.device_id, "TRK-KA25-01")
        self.assertEqual(outcome.device.allowed_source_type, "dedicated_tracker")

        # Revoked device rejected cleanly (403)
        cursor.fetchone.return_value["is_active"] = 0
        revoked = auth.authenticate_token(plaintext)
        self.assertFalse(revoked.authenticated)
        self.assertEqual(revoked.http_status, 403)
        self.assertEqual(revoked.error_code, "DEVICE_REVOKED")

    def test_02_mysql_repo_duplicate_1062_handled_gracefully(self):
        cursor = MagicMock()
        cursor.execute.side_effect = _DuplicateErrnoError()
        conn = MagicMock()
        conn.cursor.return_value = cursor

        repo = MySqlGpsTelemetryRepository(lambda: conn)
        self.assertTrue(repo.is_persistent)

        rec = NormalizedGpsRecord(
            schema_version="1.0",
            device_id="TRK-01",
            source_type="dedicated_tracker",
            vehicle_id="VEH-01",
            boot_epoch=1,
            sequence_no=1,
            client_record_id="rec-1",
            recorded_at=self.t0,
            received_at=self.t0,
            latitude=15.3647,
            longitude=75.1240,
            accuracy_m=6.0,
            speed_mps=4.5,
            heading_deg=90.0,
            altitude_m=620.0,
            location_provider="gps",
            reported_is_offline_buffered=False,
            server_detected_delay_sec=0.0,
            server_flagged_buffered=False,
            geo_status="inside_hubballi_core",
            requires_review=False,
        )
        updated = repo.save_record_and_update_state(rec)
        self.assertFalse(updated)
        conn.rollback.assert_called_once()

    def test_03_provenance_vehicle_rows_never_conflate_simulated_and_live(self):
        auth = InMemoryTestDeviceAuthProvider()
        dev_p = auth.register_test_device("PHN-01", "KA-25-TR-101", "phone_gps", "phone-tok")
        dev_t = auth.register_test_device("TRK-01", "KA-25-TR-101", "dedicated_tracker", "trk-tok")
        repo = InMemoryGpsTelemetryRepository()
        svc = GpsTelemetryService(repo, auth)

        self.assertTrue(svc.authenticate_http_request("Bearer phone-tok").authenticated)
        body_p, status_p = svc.ingest_batch(
            {
                "records": [
                    {
                        "schema_version": "1.0",
                        "device_id": "PHN-01",
                        "source_type": "phone_gps",
                        "vehicle_id": "KA-25-TR-101",
                        "client_record_id": "phn-rec-001",
                        "sequence_no": 1,
                        "boot_epoch": 1,
                        "latitude": 15.365,
                        "longitude": 75.125,
                        "accuracy_m": 8.0,
                        "location_provider": "fused",
                        "is_offline_buffered": False,
                        "recorded_at": self.t0.isoformat(),
                    }
                ],
            },
            dev_p,
            now_utc=self.t0 + timedelta(seconds=5),
        )
        self.assertEqual(status_p, 200, msg=str(body_p))
        self.assertEqual(body_p["summary"]["accepted_count"], 1, msg=str(body_p))
        body_t, status_t = svc.ingest_batch(
            {
                "records": [
                    {
                        "schema_version": "1.0",
                        "device_id": "TRK-01",
                        "source_type": "dedicated_tracker",
                        "vehicle_id": "KA-25-TR-101",
                        "client_record_id": "trk-rec-001",
                        "sequence_no": 1,
                        "boot_epoch": 1,
                        "latitude": 15.370,
                        "longitude": 75.130,
                        "accuracy_m": 5.0,
                        "location_provider": "gps",
                        "is_offline_buffered": False,
                        "recorded_at": self.t0.isoformat(),
                    }
                ],
            },
            dev_t,
            now_utc=self.t0 + timedelta(seconds=5),
        )
        self.assertEqual(status_t, 200, msg=str(body_t))
        self.assertEqual(body_t["summary"]["accepted_count"], 1, msg=str(body_t))
        # Confirm both sources persisted independently before provenance formatting
        self.assertEqual(set(repo.get_latest_states("KA-25-TR-101").keys()), {"phone_gps", "dedicated_tracker"})

        sim_rows = [{"vehicle_id": "KA-25-TR-101", "vehicle_no": "KA-25-TR-101", "current_lat": 15.35, "current_lng": 75.12}]
        merged = format_provenance_vehicle_rows(sim_rows, svc)
        self.assertEqual(len(merged), 3)
        self.assertTrue(merged[0]["is_simulated"])
        live_rows = [r for r in merged if not r["is_simulated"]]
        self.assertEqual(len(live_rows), 2)
        self.assertEqual({r["telemetry_source"] for r in live_rows}, {"phone_gps", "dedicated_tracker"})

    def test_04_mysql_repo_insert_update_out_of_order_and_get_latest_states(self):
        cursor = MagicMock()
        conn = MagicMock()
        conn.cursor.return_value = cursor
        repo = MySqlGpsTelemetryRepository(lambda: conn)

        rec_new = NormalizedGpsRecord(
            schema_version="1.0",
            device_id="TRK-01",
            source_type="dedicated_tracker",
            vehicle_id="VEH-01",
            boot_epoch=1,
            sequence_no=5,
            client_record_id="rec-5",
            recorded_at=self.t0,
            received_at=self.t0,
            latitude=15.3647,
            longitude=75.1240,
            accuracy_m=6.0,
            speed_mps=4.5,
            heading_deg=90.0,
            altitude_m=620.0,
            location_provider="gps",
            reported_is_offline_buffered=False,
            server_detected_delay_sec=0.0,
            server_flagged_buffered=False,
            geo_status="inside_hubballi_core",
            requires_review=False,
        )
        # Case A: first insert (existing latest row is None) -> True + commit
        cursor.fetchone.return_value = None
        self.assertTrue(repo.save_record_and_update_state(rec_new))
        conn.commit.assert_called_once()

        # Case B: older sequence_no -> False (must not regress latest pin)
        cursor.fetchone.return_value = {
            "vehicle_id": "VEH-01",
            "source_type": "dedicated_tracker",
            "device_id": "TRK-01",
            "sequence_no": 10,
            "boot_epoch": 1,
            "latitude": 15.3650,
            "longitude": 75.1245,
            "accuracy_m": 5.0,
            "speed_mps": 3.0,
            "heading_deg": 45.0,
            "recorded_at": self.t0 + timedelta(seconds=30),
            "received_at": self.t0 + timedelta(seconds=30),
            "reported_is_offline_buffered": 0,
            "server_flagged_buffered": 0,
            "geo_status": "inside_hubballi_core",
            "requires_review": 0,
            "ward_no": None,
            "ward_status": "Unverified / Provisional",
        }
        self.assertFalse(repo.save_record_and_update_state(rec_new))

        # Case C: get_latest_states keeps independent phone_gps & dedicated_tracker rows
        cursor.fetchall.return_value = [
            cursor.fetchone.return_value,
            {
                "vehicle_id": "VEH-01",
                "source_type": "phone_gps",
                "device_id": "PHN-01",
                "sequence_no": 2,
                "boot_epoch": 1,
                "latitude": 15.3600,
                "longitude": 75.1200,
                "accuracy_m": 10.0,
                "speed_mps": 2.0,
                "heading_deg": 10.0,
                "recorded_at": self.t0 + timedelta(seconds=20),
                "received_at": self.t0 + timedelta(seconds=20),
                "reported_is_offline_buffered": 0,
                "server_flagged_buffered": 0,
                "geo_status": "inside_hubballi_core",
                "requires_review": 0,
                "ward_no": None,
                "ward_status": "Unverified / Provisional",
            },
        ]
        states = repo.get_latest_states("VEH-01")
        self.assertEqual(set(states.keys()), {"dedicated_tracker", "phone_gps"})

    def test_05_api_map_data_tags_simulated_vehicles_with_provenance(self):
        orig_query_all = flask_module.query_all
        try:
            def _mock_query_all(sql, params=()):
                if "collection_vehicles" in sql:
                    return [
                        {
                            "vehicle_id": 7,
                            "vehicle_number": "KA-25-G-777",
                            "driver_name": "Ramesh",
                            "driver_phone": "9876543210",
                            "assigned_area": "CBT Area",
                            "current_lat": 15.349,
                            "current_lng": 75.132,
                            "load_status_percent": 40,
                            "vehicle_status": "On Route",
                            "data_label": None,
                        }
                    ]
                return []

            flask_module.query_all = _mock_query_all
            flask_module.app.config["TESTING"] = True
            client = flask_module.app.test_client()
            resp = client.get("/api/map-data")
            self.assertEqual(resp.status_code, 200)
            payload = resp.get_json()
            self.assertEqual(len(payload["vehicles"]), 1)
            veh = payload["vehicles"][0]
            self.assertTrue(veh["is_simulated"])
            self.assertEqual(veh["telemetry_source"], "simulated_fleet_demo")
            self.assertNotIn("9876543210", str(veh["driver_phone"]))
        finally:
            flask_module.query_all = orig_query_all

    def test_06_mysql_repo_check_duplicate_history_and_auth_503(self):
        cursor = MagicMock()
        conn = MagicMock()
        conn.cursor.return_value = cursor
        repo = MySqlGpsTelemetryRepository(lambda: conn)

        # check_duplicate: sequence hit -> client_record_id hit -> clean miss
        cursor.fetchone.side_effect = [(1,), None, (1,), None, None]
        self.assertEqual(repo.check_duplicate("TRK-01", 1, 5, "cid-1"), "DUPLICATE_SEQUENCE_NO")
        self.assertEqual(repo.check_duplicate("TRK-01", 1, 6, "cid-1"), "DUPLICATE_CLIENT_RECORD_ID")
        self.assertIsNone(repo.check_duplicate("TRK-01", 1, 7, "cid-2"))

        # get_history returns normalized records filtered cleanly
        cursor.fetchall.return_value = [
            {
                "schema_version": "1.0",
                "device_id": "TRK-01",
                "source_type": "dedicated_tracker",
                "vehicle_id": "VEH-01",
                "boot_epoch": 1,
                "sequence_no": 5,
                "client_record_id": "cid-1",
                "recorded_at": self.t0,
                "received_at": self.t0,
                "latitude": 15.3647,
                "longitude": 75.1240,
                "accuracy_m": 6.0,
                "speed_mps": 4.0,
                "heading_deg": 90.0,
                "altitude_m": None,
                "location_provider": "gps",
                "reported_is_offline_buffered": 0,
                "server_detected_delay_sec": 0.0,
                "server_flagged_buffered": 0,
                "geo_status": "inside_hubballi_core",
                "requires_review": 0,
                "ward_no": None,
                "ward_status": "Unverified / Provisional",
            }
        ]
        hist = repo.get_history("VEH-01", source_type="dedicated_tracker")
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0].sequence_no, 5)

        # Auth provider: DB connection error returns clean 503 without leaking secrets
        def _boom_conn():
            raise RuntimeError("secret-db-password-never-shown")

        auth_err = MySqlDeviceAuthProvider(_boom_conn).authenticate_token("any-token")
        self.assertFalse(auth_err.authenticated)
        self.assertEqual(auth_err.http_status, 503)
        self.assertEqual(auth_err.error_code, "AUTH_STORAGE_UNAVAILABLE")
        self.assertNotIn("secret-db-password-never-shown", auth_err.message)

    def test_07_get_gps_service_opt_in_mysql_backend_and_default_memory(self):
        orig_svc = flask_module.app.config.get("GPS_TELEMETRY_SERVICE")
        try:
            flask_module.app.config.pop("GPS_TELEMETRY_SERVICE", None)
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("GPS_STORAGE_BACKEND", None)
                mem_svc = flask_module._get_gps_service()
                self.assertFalse(mem_svc.repository.is_persistent)

            flask_module.app.config.pop("GPS_TELEMETRY_SERVICE", None)
            with patch.dict(os.environ, {"GPS_STORAGE_BACKEND": "mysql"}, clear=False):
                mysql_svc = flask_module._get_gps_service()
                self.assertTrue(mysql_svc.repository.is_persistent)
                self.assertIsInstance(mysql_svc.repository, MySqlGpsTelemetryRepository)
                self.assertIsInstance(mysql_svc.auth_provider, MySqlDeviceAuthProvider)
        finally:
            if orig_svc is not None:
                flask_module.app.config["GPS_TELEMETRY_SERVICE"] = orig_svc
            else:
                flask_module.app.config.pop("GPS_TELEMETRY_SERVICE", None)

    def test_08_vehicles_view_separates_simulated_and_live_gps_with_phone_masking(self):
        orig_query_all = flask_module.query_all
        orig_svc = flask_module.app.config.get("GPS_TELEMETRY_SERVICE")
        try:
            auth = InMemoryTestDeviceAuthProvider()
            dev = auth.register_test_device("TRK-VEH-9", "9", "dedicated_tracker", "tok-veh-9")
            repo = InMemoryGpsTelemetryRepository()
            gps_svc = GpsTelemetryService(repo, auth)
            gps_svc.ingest_batch(
                {
                    "records": [
                        {
                            "schema_version": "1.0",
                            "device_id": "TRK-VEH-9",
                            "source_type": "dedicated_tracker",
                            "vehicle_id": "9",
                            "client_record_id": "veh9-fix-1",
                            "sequence_no": 1,
                            "boot_epoch": 1,
                            "latitude": 15.367,
                            "longitude": 75.125,
                            "accuracy_m": 4.5,
                            "location_provider": "gps",
                            "is_offline_buffered": False,
                            "recorded_at": self.t0.isoformat(),
                        }
                    ]
                },
                dev,
                now_utc=self.t0 + timedelta(seconds=3),
            )
            flask_module.app.config["GPS_TELEMETRY_SERVICE"] = gps_svc

            def _mock_query_all(sql, params=()):
                if "collection_vehicles" in sql:
                    return [
                        {
                            "vehicle_id": 9,
                            "vehicle_number": "KA-25-G-0009",
                            "driver_name": "Suresh",
                            "driver_phone": "9845112233",
                            "assigned_area": "Vidya Nagar",
                            "load_status_percent": 55,
                            "vehicle_status": "On Route",
                            "current_lat": 15.368,
                            "current_lng": 75.122,
                            "last_ping": "2026-12-07 10:00:00",
                        }
                    ]
                return []

            flask_module.query_all = _mock_query_all
            flask_module.app.config["TESTING"] = True
            client = flask_module.app.test_client()
            resp = client.get("/vehicles")
            self.assertEqual(resp.status_code, 200)
            html = resp.data.decode("utf-8")
            self.assertIn("KA-25-G-0009", html)
            self.assertIn("Simulated Fleet Telemetry", html)
            self.assertIn("Verified Device Telemetry (dedicated_tracker)", html)
            self.assertNotIn("9845112233", html)
            self.assertIn("98451*****", html)
        finally:
            flask_module.query_all = orig_query_all
            if orig_svc is not None:
                flask_module.app.config["GPS_TELEMETRY_SERVICE"] = orig_svc
            else:
                flask_module.app.config.pop("GPS_TELEMETRY_SERVICE", None)


if __name__ == "__main__":
    unittest.main()
