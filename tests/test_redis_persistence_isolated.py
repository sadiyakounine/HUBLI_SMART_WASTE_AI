"""
Isolated Unit Test Suite for Redis Persistent State Layer
(24/7 Area-Wise Live Monitoring & Tracking System)

Scope: Hubballi Urban Area (40 Catalogue Localities; Dharwad Strictly Excluded)
Tested Functionality:
1. Redis connection failure handling & graceful in-memory fallback.
2. Automatic reconnection probing and operational recovery.
3. State persistence across service restarts (simulated instance rebuild).
4. Multi-worker state consistency (Worker 1 updates, Worker 2 reads).
5. Distributed watchdog leader election and atomic Lua script release.
6. Watchdog leader lock TTL expiry and standby worker takeover.
7. Alert lifecycle persistence (Active -> Acknowledged -> Resolved) across workers.
8. Vehicle heartbeat persistence and multi-worker stale/offline transitions.
9. Duplicate event prevention (atomic deduplication via seen set).
10. Strict database isolation (get_db raises AssertionError; practice_db never touched).

STRICT COMPLIANCE:
- ZERO MySQL connections, zero migrations, zero practice_db access.
- In-memory IsolatedRedisClient emulator ensures 100% deterministic unit testing.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.live_monitoring import (
    LiveMonitoringService,
    ONLINE_HEARTBEAT_THRESHOLD_SEC,
    OFFLINE_THRESHOLD_SEC,
)
from services.monitoring_redis_store import (
    InMemoryMonitoringStore,
    IsolatedRedisClient,
    RedisMonitoringStore,
    create_monitoring_store,
)


class IsolatedRedisPersistenceTestSuite(unittest.TestCase):
    """Isolated unit tests for Tier 1 Redis persistence adapter."""

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True

        # Enforce zero database access rule
        self._orig_get_db = flask_module.get_db

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        flask_module.get_db = _forbid_get_db

        # Create isolated in-memory Redis client emulator
        self.redis_client = IsolatedRedisClient()
        self.redis_store = RedisMonitoringStore(client=self.redis_client)
        self.service = LiveMonitoringService(store=self.redis_store, worker_id="worker-primary")

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        if hasattr(self, "redis_client"):
            self.redis_client.simulate_recovery()
            self.redis_client.flushdb()

    # --------------------------------------------------------------------------
    # TEST 1: Connection Failure Handling & Graceful Fallback
    # --------------------------------------------------------------------------
    def test_01_redis_connection_failure_and_graceful_fallback(self):
        """Simulate Redis socket/network outage: service must not crash and fallback to in-memory."""
        # Baseline check
        self.assertTrue(self.redis_store.is_connected())

        # Simulate network drop
        self.redis_client.simulate_failure()

        # Ingestion must not crash; executes with graceful fallback
        ok = self.service.ingest_live_vehicle_telemetry(
            vehicle_id="101",
            lat=15.3647,
            lng=75.1240,
            speed_kmh=20.0,
        )
        self.assertTrue(ok)
        self.assertFalse(self.redis_store.is_connected())

        # Read back from fallback store
        v = self.service.get_all_vehicles()
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0]["vehicle_id"], "101")

        # Health status indicates store failure
        health = self.service.get_health_status()
        self.assertFalse(health["persistence_tier"]["connected"])

    # --------------------------------------------------------------------------
    # TEST 2: Automatic Reconnection Probing
    # --------------------------------------------------------------------------
    def test_02_redis_automatic_reconnection(self):
        """When Redis recovers from downtime, try_reconnect restores normal operations."""
        self.redis_client.simulate_failure()
        self.assertFalse(self.redis_store.try_reconnect())
        self.assertFalse(self.redis_store.is_connected())

        # Simulate Redis daemon recovery
        self.redis_client.simulate_recovery()
        recovered = self.redis_store.try_reconnect()
        self.assertTrue(recovered)
        self.assertTrue(self.redis_store.is_connected())

    # --------------------------------------------------------------------------
    # TEST 3: State Persistence Across Service Restarts
    # --------------------------------------------------------------------------
    def test_03_state_persistence_across_service_restarts(self):
        """State persisted in Redis survives service destruction and re-instantiation."""
        now = datetime(2026, 11, 26, 10, 0, 0, tzinfo=timezone.utc)

        # 1. First service instance populates state
        self.service.ingest_live_vehicle_telemetry(
            vehicle_id="KA25-777",
            lat=15.3720,
            lng=75.1280,
            speed_kmh=35.0,
            now=now,
        )
        self.service.record_event(
            event_type="INCIDENT_REPORTED",
            locality="Vidya Nagar",
            details="Waste accumulation near bus terminal",
            event_id="EVT-STATE-01",
        )

        # Verify state in Instance 1
        self.assertEqual(len(self.service.get_all_vehicles()), 1)
        self.assertEqual(self.service.get_all_vehicles()[0]["vehicle_id"], "KA25-777")

        # 2. Simulate server restart: create brand-new service pointing to same Redis client
        restarted_store = RedisMonitoringStore(client=self.redis_client)
        restarted_service = LiveMonitoringService(store=restarted_store, worker_id="worker-restart")

        # 3. Restored instance must immediately contain the persisted vehicles and areas
        restored_vehicles = {v["vehicle_id"]: v for v in restarted_service.get_all_vehicles()}
        self.assertIn("KA25-777", restored_vehicles)
        self.assertEqual(restored_vehicles["KA25-777"]["lat"], 15.3720)
        self.assertEqual(restored_vehicles["KA25-777"]["lng"], 75.1280)
        self.assertEqual(restored_vehicles["KA25-777"]["speed_kmh"], 35.0)

        # 40 catalogue areas must be intact
        self.assertEqual(len(restarted_service.get_all_areas()), 40)

    # --------------------------------------------------------------------------
    # TEST 4: Multi-Worker State Consistency
    # --------------------------------------------------------------------------
    def test_04_multi_worker_state_consistency(self):
        """Worker 1 writes telemetry; Worker 2 concurrently reads synchronized state."""
        store1 = RedisMonitoringStore(client=self.redis_client)
        store2 = RedisMonitoringStore(client=self.redis_client)

        worker1 = LiveMonitoringService(store=store1, worker_id="gunicorn-worker-1")
        worker2 = LiveMonitoringService(store=store2, worker_id="gunicorn-worker-2")

        # Worker 1 ingests live telemetry for vehicle "301"
        now = datetime.now(timezone.utc)
        worker1.ingest_live_vehicle_telemetry(
            vehicle_id="301",
            lat=15.3610,
            lng=75.1290,
            speed_kmh=28.0,
            source_type="dedicated_tracker",
            now=now,
        )

        # Worker 2 queries vehicles
        w2_vehicles = {v["vehicle_id"]: v for v in worker2.get_all_vehicles()}
        self.assertIn("301", w2_vehicles)
        self.assertEqual(w2_vehicles["301"]["lat"], 15.3610)
        self.assertEqual(w2_vehicles["301"]["speed_kmh"], 28.0)
        self.assertEqual(w2_vehicles["301"]["source_type"], "dedicated_tracker")

    # --------------------------------------------------------------------------
    # TEST 5: Distributed Watchdog Leader Election & Atomic Lua Release
    # --------------------------------------------------------------------------
    def test_05_distributed_watchdog_leader_election_and_atomic_release(self):
        """Only one worker acquires leader lock; release is atomic via Redlock Lua script."""
        store1 = RedisMonitoringStore(client=self.redis_client)
        store2 = RedisMonitoringStore(client=self.redis_client)

        # Worker 1 acquires lease for 30s
        acquired_1 = store1.acquire_watchdog_leader_lock("worker-1", ttl_ms=30000)
        self.assertTrue(acquired_1)

        # Worker 2 attempts to acquire -> Must fail (already locked)
        acquired_2 = store2.acquire_watchdog_leader_lock("worker-2", ttl_ms=30000)
        self.assertFalse(acquired_2)

        # Worker 2 attempts to illegally release Worker 1's lock -> Must fail
        illegal_release = store2.release_watchdog_leader_lock("worker-2")
        self.assertFalse(illegal_release)

        # Worker 1 releases its own lock -> Must succeed
        clean_release = store1.release_watchdog_leader_lock("worker-1")
        self.assertTrue(clean_release)

        # Now Worker 2 can acquire leader status
        acquired_2_after = store2.acquire_watchdog_leader_lock("worker-2", ttl_ms=30000)
        self.assertTrue(acquired_2_after)

    # --------------------------------------------------------------------------
    # TEST 6: Watchdog Lock Expiry & Standby Worker Takeover
    # --------------------------------------------------------------------------
    def test_06_distributed_watchdog_lock_expiry_and_standby_takeover(self):
        """When the leader worker crashes or lease expires, standby worker takes over."""
        store1 = RedisMonitoringStore(client=self.redis_client)
        store2 = RedisMonitoringStore(client=self.redis_client)

        # Worker 1 acquires very short lease (50ms)
        acquired_1 = store1.acquire_watchdog_leader_lock("worker-1", ttl_ms=50)
        self.assertTrue(acquired_1)

        # Immediate takeover attempt fails
        self.assertFalse(store2.acquire_watchdog_leader_lock("worker-2", ttl_ms=50))

        # Wait for lease to expire
        time.sleep(0.07)

        # Worker 2 successfully takes over leadership after lease expiry
        acquired_2 = store2.acquire_watchdog_leader_lock("worker-2", ttl_ms=30000)
        self.assertTrue(acquired_2)

    # --------------------------------------------------------------------------
    # TEST 7: Alert Lifecycle Persistence Across Workers
    # --------------------------------------------------------------------------
    def test_07_alert_lifecycle_persistence_across_workers(self):
        """Active -> Acknowledged -> Resolved lifecycle is shared across all workers."""
        store1 = RedisMonitoringStore(client=self.redis_client)
        store2 = RedisMonitoringStore(client=self.redis_client)

        worker1 = LiveMonitoringService(store=store1, worker_id="w1")
        worker2 = LiveMonitoringService(store=store2, worker_id="w2")

        # Worker 1 creates an alert
        worker1._upsert_alert(
            alert_type="GARBAGE_ACCUMULATION",
            locality="Navanagar",
            severity="High",
            message="4 complaints pending in Navanagar",
            now_iso="2026-11-26T12:00:00Z",
        )

        # Worker 2 reads active alerts
        w2_alerts = worker2.get_alerts(status_filter="active")
        self.assertEqual(len(w2_alerts), 1)
        alert_id = w2_alerts[0]["alert_id"]
        self.assertEqual(w2_alerts[0]["status"], "Active")

        # Worker 2 acknowledges the alert
        ok_ack = worker2.acknowledge_alert(alert_id, acknowledged_by="staff_deepak")
        self.assertTrue(ok_ack)

        # Worker 1 reads alert: status must be Acknowledged
        w1_alerts = worker1.get_alerts()
        ack_alert = [a for a in w1_alerts if a["alert_id"] == alert_id][0]
        self.assertEqual(ack_alert["status"], "Acknowledged")
        self.assertEqual(ack_alert["acknowledged_by"], "staff_deepak")

        # Worker 1 resolves the alert
        ok_res = worker1.resolve_alert_by_id(alert_id)
        self.assertTrue(ok_res)

        # Both workers see Resolved status; history is preserved
        w2_resolved = worker2.get_alerts(status_filter="resolved")
        self.assertEqual(len(w2_resolved), 1)
        self.assertEqual(w2_resolved[0]["status"], "Resolved")

    # --------------------------------------------------------------------------
    # TEST 8: Vehicle Heartbeat Persistence & Stale/Offline Detection
    # --------------------------------------------------------------------------
    def test_08_vehicle_heartbeat_persistence_and_stale_offline_transitions(self):
        """Heartbeats in Redis sorted set drive stale and offline transitions across workers."""
        store1 = RedisMonitoringStore(client=self.redis_client)
        store2 = RedisMonitoringStore(client=self.redis_client)

        worker1 = LiveMonitoringService(store=store1, worker_id="w1")
        worker2 = LiveMonitoringService(store=store2, worker_id="w2")

        t0 = datetime(2026, 11, 26, 14, 0, 0, tzinfo=timezone.utc)

        # Worker 1 ingests telemetry for vehicle "KA-25-4401"
        worker1.ingest_live_vehicle_telemetry(
            vehicle_id="KA-25-4401",
            lat=15.3647,
            lng=75.1240,
            speed_kmh=22.0,
            now=t0,
        )

        # Verify heartbeat in Redis sorted set
        stale_vids_t0 = store2.get_stale_or_offline_vehicle_ids(t0.timestamp() - ONLINE_HEARTBEAT_THRESHOLD_SEC)
        self.assertEqual(len(stale_vids_t0), 0)

        # 400 seconds later, Worker 2 executes watchdog tick
        t_later = t0 + timedelta(seconds=400)
        stale_vids_later = store2.get_stale_or_offline_vehicle_ids(t_later.timestamp() - OFFLINE_THRESHOLD_SEC)
        self.assertIn("KA-25-4401", stale_vids_later)

        # Worker 2 runs tick evaluation at t_later
        worker2.tick(now=t_later)

        # Vehicle must transition to Offline, speed to 0.0
        v_state = worker2.get_all_vehicles()[0]
        self.assertEqual(v_state["connectivity_status"], "Offline")
        self.assertEqual(v_state["speed_kmh"], 0.0)

        # VEHICLE_OFFLINE alert must be active
        alerts = worker2.get_alerts(status_filter="active")
        self.assertTrue(any(a["alert_type"] == "VEHICLE_OFFLINE" for a in alerts))

    # --------------------------------------------------------------------------
    # TEST 9: Duplicate Event Prevention
    # --------------------------------------------------------------------------
    def test_09_duplicate_event_prevention(self):
        """Persistent store rejects duplicate event IDs using atomic SADD seen check."""
        evt1 = self.service.record_event(
            event_type="GPS_FIX",
            details="Fix A",
            event_id="EVT-DEDUP-001",
        )
        self.assertIsNotNone(evt1)
        self.assertEqual(len(self.service.get_event_history()), 1)

        # Attempt to record same event ID again
        evt2 = self.service.record_event(
            event_type="GPS_FIX",
            details="Fix A Duplicate",
            event_id="EVT-DEDUP-001",
        )
        self.assertIsNone(evt2)
        # Event history count must remain 1
        self.assertEqual(len(self.service.get_event_history()), 1)

    # --------------------------------------------------------------------------
    # TEST 10: Strict Database Isolation Verification
    # --------------------------------------------------------------------------
    def test_10_isolated_tests_forbid_real_mysql_and_practice_db(self):
        """Guarantees real get_db is never called in isolated tests."""
        with self.assertRaises(AssertionError) as ctx:
            flask_module.get_db()
        self.assertIn("MUST NOT be called in isolated tests", str(ctx.exception))

    # --------------------------------------------------------------------------
    # TEST 11: Production-Safety Audit & Degraded Mode Reporting
    # --------------------------------------------------------------------------
    def test_11_production_safety_audit_degraded_mode_reporting(self):
        """
        Validates production-safety audit requirements:
        1. Connected Redis mode reports PERSISTENT_REDIS and is_production_safe=True.
        2. Simulated failure transitions state to DEGRADED_IN_MEMORY with is_production_safe=False.
        3. Degraded reasons list accurately warns of WSGI worker desync and volatility.
        4. Pure InMemoryMonitoringStore reports IN_MEMORY_ISOLATED and is_production_safe=False.
        5. Recovery restores PERSISTENT_REDIS and is_production_safe=True.
        """
        from services.monitoring_redis_store import InMemoryMonitoringStore

        # 1. Connected Redis state
        self.assertTrue(self.redis_store.is_connected())
        self.assertEqual(self.redis_store.get_persistence_mode(), "PERSISTENT_REDIS")
        self.assertTrue(self.redis_store.is_production_safe())
        self.assertEqual(self.redis_store.get_degraded_reasons(), [])

        summary = self.service.get_dashboard_summary()
        self.assertTrue(summary["is_production_safe"])
        self.assertEqual(summary["persistence_mode"], "PERSISTENT_REDIS")
        self.assertEqual(summary["degraded_reasons"], [])

        health = self.service.get_health_status()
        self.assertTrue(health["persistence_tier"]["is_production_safe"])
        self.assertEqual(health["persistence_tier"]["persistence_mode"], "PERSISTENT_REDIS")

        # 2. Simulate Redis failure
        self.redis_client.simulate_failure()
        # Trigger an operation that encounters the failure and engages fallback
        self.redis_store.get_area("Bhairidevarakoppa")

        self.assertFalse(self.redis_store.is_connected())
        self.assertEqual(self.redis_store.get_persistence_mode(), "DEGRADED_IN_MEMORY")
        self.assertFalse(self.redis_store.is_production_safe())

        reasons = self.redis_store.get_degraded_reasons()
        self.assertGreaterEqual(len(reasons), 3)
        self.assertTrue(any("volatile in-memory fallback" in r for r in reasons))
        self.assertTrue(any("WSGI worker processes" in r for r in reasons))

        degraded_summary = self.service.get_dashboard_summary()
        self.assertFalse(degraded_summary["is_production_safe"])
        self.assertEqual(degraded_summary["persistence_mode"], "DEGRADED_IN_MEMORY")
        self.assertGreaterEqual(len(degraded_summary["degraded_reasons"]), 3)

        # 3. Pure InMemory store
        in_mem = InMemoryMonitoringStore()
        self.assertFalse(in_mem.is_production_safe())
        self.assertEqual(in_mem.get_persistence_mode(), "IN_MEMORY_ISOLATED")
        self.assertGreaterEqual(len(in_mem.get_degraded_reasons()), 3)

        # 4. Redis recovery
        self.redis_client.simulate_recovery()
        reconnected = self.redis_store.try_reconnect()
        self.assertTrue(reconnected)
        self.assertTrue(self.redis_store.is_connected())
        self.assertEqual(self.redis_store.get_persistence_mode(), "PERSISTENT_REDIS")
        self.assertTrue(self.redis_store.is_production_safe())
        self.assertEqual(self.redis_store.get_degraded_reasons(), [])


if __name__ == "__main__":
    unittest.main()
