# ==============================================================================
# Isolated Unit Tests for P2-04 Task 2: Physical IoT Integration Architecture
# Scope: ESP32 profiles (bin_node, drainage_node), ultrasonic/HX711/MQ-135/water-level
# validation, SHA-256 device auth, outlier quarantine, online/stale/offline states,
# threshold alerts, is_simulated separation, and /api/iot/v1/* Flask routes.
# Zero hardware connections, zero MySQL/Redis access.
# ==============================================================================

import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.iot_telemetry import (
    InMemoryIotDeviceAuthProvider,
    InMemoryIotRepository,
    IotAuthError,
    IotTelemetryService,
    IotValidationError,
    RegisteredIotDevice,
    compute_fill_percent_from_ultrasonic,
    hash_iot_device_token,
)


class IsolatedIotTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc)
        self.bin_token = "iot-bin-secret-token-01"
        self.drain_token = "iot-drain-secret-token-02"
        self.sim_token = "iot-sim-secret-token-03"

        self.auth = InMemoryIotDeviceAuthProvider(
            [
                RegisteredIotDevice(
                    device_id="ESP32-BIN-CBT-01",
                    node_profile="bin_node",
                    target_entity_id="BIN-CBT-01",
                    locality="CBT Area",
                    token_sha256=hash_iot_device_token(self.bin_token),
                    status="active",
                    bin_height_cm=120.0,
                    is_simulated_device=False,
                ),
                RegisteredIotDevice(
                    device_id="ESP32-DRN-UNKL-01",
                    node_profile="drainage_node",
                    target_entity_id="DRN-UNKL-01",
                    locality="Unkal",
                    token_sha256=hash_iot_device_token(self.drain_token),
                    status="active",
                    is_simulated_device=False,
                ),
                RegisteredIotDevice(
                    device_id="SIM-BIN-DEMO-01",
                    node_profile="bin_node",
                    target_entity_id="BIN-DEMO-01",
                    locality="Vidyanagar",
                    token_sha256=hash_iot_device_token(self.sim_token),
                    status="active",
                    is_simulated_device=True,
                ),
            ]
        )
        self.repo = InMemoryIotRepository()
        self.service = IotTelemetryService(self.auth, self.repo)

        self._orig_get_db = flask_module.get_db
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        flask_module.get_db = lambda: (_ for _ in ()).throw(
            AssertionError("Real get_db() MUST NOT be called in isolated IoT tests.")
        )
        flask_module.query_all = lambda sql, params=(): []
        flask_module.execute = lambda sql, params=(): 1

    def tearDown(self):
        flask_module.get_db = self._orig_get_db
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute

    def test_01_ultrasonic_conversion_and_bin_node_alerts(self):
        fill = compute_fill_percent_from_ultrasonic(distance_cm=12.0, bin_height_cm=120.0)
        self.assertEqual(fill, 90.0)

        payload = {
            "schema_version": "1.0",
            "device_id": "ESP32-BIN-CBT-01",
            "readings": [
                {
                    "recorded_at_utc": (self.now - timedelta(seconds=10)).isoformat(),
                    "reading_seq": 101,
                    "telemetry_source": "physical_esp32",
                    "is_simulated": False,
                    "battery_voltage": 3.85,
                    "rssi_dbm": -64,
                    "sensors": {
                        "ultrasonic_distance_cm": 12.0,
                        "weight_kg": 42.5,
                        "gas_ppm": 450.0,
                    },
                }
            ],
        }
        res = self.service.ingest_batch(
            "ESP32-BIN-CBT-01",
            f"Bearer {self.bin_token}",
            payload,
            now_utc=self.now,
        )
        self.assertEqual(res["accepted_count"], 1)
        self.assertEqual(res["quarantined_count"], 0)
        self.assertEqual(res["provenance"], "physical_hardware")
        self.assertIn("HIGH_FILL_ALERT", res["alerts_triggered"])
        self.assertIn("GAS_HAZARD_ALERT", res["alerts_triggered"])

        # Duplicate replay suppression
        dup_res = self.service.ingest_batch(
            "ESP32-BIN-CBT-01",
            f"Bearer {self.bin_token}",
            payload,
            now_utc=self.now,
        )
        self.assertEqual(dup_res["inserted_count"], 0)
        self.assertEqual(dup_res["duplicate_count"], 1)

    def test_02_drainage_node_water_level_and_quarantine_outlier(self):
        payload = {
            "schema_version": "1.0",
            "readings": [
                {
                    "recorded_at_utc": (self.now - timedelta(seconds=20)).isoformat(),
                    "reading_seq": 1,
                    "sensors": {"water_level_cm": 92.5, "gas_ppm": 210.0},
                }
            ],
        }
        res = self.service.ingest_batch(
            "ESP32-DRN-UNKL-01",
            f"Bearer {self.drain_token}",
            payload,
            now_utc=self.now,
        )
        self.assertEqual(res["accepted_count"], 1)
        self.assertEqual(res["alerts_triggered"], ["DRAINAGE_OVERFLOW_ALERT"])

        # Ultrasonic reading exceeding bin_height_cm + 50cm gets quarantined cleanly
        quarantine_payload = {
            "schema_version": "1.0",
            "readings": [
                {
                    "recorded_at_utc": (self.now - timedelta(seconds=5)).isoformat(),
                    "reading_seq": 102,
                    "sensors": {"ultrasonic_distance_cm": 250.0, "weight_kg": 10.0},
                }
            ],
        }
        q_res = self.service.ingest_batch(
            "ESP32-BIN-CBT-01",
            f"Bearer {self.bin_token}",
            quarantine_payload,
            now_utc=self.now,
        )
        self.assertEqual(q_res["quarantined_count"], 1)
        self.assertEqual(q_res["accepted_count"], 0)
        latest = self.service.get_device_latest_status("ESP32-BIN-CBT-01", now_utc=self.now)
        self.assertEqual(latest["validation_status"], "quarantined")
        self.assertEqual(latest["quarantine_reason"], "ultrasonic_exceeds_bin_geometry")

    def test_03_authentication_provenance_conflict_and_health_states(self):
        with self.assertRaises(IotAuthError):
            self.service.ingest_batch("ESP32-BIN-CBT-01", "Bearer wrong-token", {"schema_version": "1.0", "readings": []})

        # Simulated device attempting is_simulated=False must fail closed (422)
        with self.assertRaises(IotValidationError) as ctx:
            self.service.ingest_batch(
                "SIM-BIN-DEMO-01",
                f"Bearer {self.sim_token}",
                {
                    "schema_version": "1.0",
                    "readings": [
                        {
                            "recorded_at_utc": self.now.isoformat(),
                            "is_simulated": False,
                            "sensors": {"fill_level_percent": 55.0},
                        }
                    ],
                },
                now_utc=self.now,
            )
        self.assertEqual(ctx.exception.status_code, 422)

        # Ingest physical reading and verify online -> stale -> offline transitions
        self.service.ingest_batch(
            "ESP32-BIN-CBT-01",
            f"Bearer {self.bin_token}",
            {
                "schema_version": "1.0",
                "readings": [
                    {
                        "recorded_at_utc": self.now.isoformat(),
                        "reading_seq": 500,
                        "sensors": {"ultrasonic_distance_cm": 60.0},
                    }
                ],
            },
            now_utc=self.now,
        )
        self.assertEqual(
            self.service.get_device_latest_status("ESP32-BIN-CBT-01", now_utc=self.now + timedelta(seconds=60))["health_status"],
            "online",
        )
        self.assertEqual(
            self.service.get_device_latest_status("ESP32-BIN-CBT-01", now_utc=self.now + timedelta(seconds=400))["health_status"],
            "stale",
        )
        self.assertEqual(
            self.service.get_device_latest_status("ESP32-BIN-CBT-01", now_utc=self.now + timedelta(seconds=1200))["health_status"],
            "offline",
        )

    def test_04_flask_iot_endpoints_report_disconnected_by_default(self):
        flask_module.app.config["TESTING"] = True
        client = flask_module.app.test_client()
        resp = client.get("/api/iot/v1/status")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertFalse(body["physical_hardware_connected"])
        self.assertEqual(body["hardware_connection_state"], "DISCONNECTED")

        unauth = client.post("/api/iot/v1/telemetry/batch", json={"schema_version": "1.0"})
        self.assertEqual(unauth.status_code, 401)

    def test_05_flask_iot_endpoints_validation_errors_and_smart_bins_ui(self):
        flask_module.app.config["TESTING"] = True
        client = flask_module.app.test_client()

        malformed = client.post(
            "/api/iot/v1/telemetry/batch",
            data="not-json",
            content_type="application/json",
        )
        self.assertEqual(malformed.status_code, 400)
        self.assertEqual(malformed.get_json()["error"], "MALFORMED_JSON")

        missing_dev = client.get("/api/iot/v1/devices/ESP32-DOES-NOT-EXIST/latest")
        self.assertEqual(missing_dev.status_code, 404)
        self.assertEqual(missing_dev.get_json()["error"], "IOT_DEVICE_NOT_FOUND")

        oversized_payload = "x" * (256 * 1024 + 64)
        too_large = client.post(
            "/api/iot/v1/telemetry/batch",
            data=oversized_payload,
            content_type="application/json",
        )
        self.assertEqual(too_large.status_code, 413)

        page = client.get("/smart-bins")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"SIMULATED IoT TELEMETRY", page.data)
        self.assertIn(b"Physical ESP32 Hardware Status: DISCONNECTED", page.data)


if __name__ == "__main__":
    unittest.main()
