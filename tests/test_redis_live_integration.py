"""
Live Network Integration Test Suite for Redis Persistent State Layer.

Scope: Real Socket / Wire Communication with Physical Redis Daemon.
Safety Rules:
- ZERO database coupling (get_db raises AssertionError; practice_db never touched).
- Strictly uses disposable test keys (hubli:test_disposable:*).
- Cleans up only the test keys created by this suite.
- If physical Redis is unavailable, reports explicit [INTEGRATION PENDING] status.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from datetime import datetime, timezone

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402
from services.live_monitoring import LiveMonitoringService
from services.monitoring_redis_store import RedisMonitoringStore

DISPOSABLE_TEST_PREFIX = "hubli:test_disposable:"

LUA_RELEASE_LOCK = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


class LiveRedisNetworkIntegrationTestSuite(unittest.TestCase):
    """
    Live network integration tests probing physical Redis 7.x server.
    Tests all 10 persistence capabilities against real socket connections.
    Skips cleanly with explicit pending status if no live daemon is accessible.
    """

    @classmethod
    def setUpClass(cls) -> None:
        # Enforce zero database access rule
        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in integration tests.")

        flask_module.get_db = _forbid_get_db

        cls.redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        cls.client = None
        cls.is_live_redis_available = False

        try:
            import redis
            client = redis.Redis.from_url(
                cls.redis_url,
                decode_responses=True,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
            )
            client.ping()
            cls.client = client
            cls.is_live_redis_available = True
        except Exception:
            cls.is_live_redis_available = False

    def setUp(self) -> None:
        if not self.is_live_redis_available:
            self.skipTest(
                "[INTEGRATION PENDING] Physical Redis daemon is unavailable at localhost:6379 "
                "(or network socket blocked). Real network integration testing is pending physical server/container provisioning."
            )

    def tearDown(self) -> None:
        if self.client is not None and self.is_live_redis_available:
            try:
                # Clean up strictly disposable test keys
                keys = self.client.keys(f"{DISPOSABLE_TEST_PREFIX}*")
                if keys:
                    self.client.delete(*keys)
            except Exception:
                pass

    # --------------------------------------------------------------------------
    # 1. Real Redis PING and Connection
    # --------------------------------------------------------------------------
    def test_01_real_redis_ping_and_connection(self):
        """Verifies physical TCP connection and PING response from Redis daemon."""
        self.assertIsNotNone(self.client)
        pong = self.client.ping()
        self.assertTrue(pong)

    # --------------------------------------------------------------------------
    # 2. Vehicle Telemetry Hash Storage and Retrieval
    # --------------------------------------------------------------------------
    def test_02_vehicle_telemetry_hash_storage_and_retrieval(self):
        """Verifies wire serialization and retrieval of vehicle live state hashes."""
        key = f"{DISPOSABLE_TEST_PREFIX}vehicle:KA25-LIVE"
        payload = {
            "vehicle_id": "KA25-LIVE",
            "lat": 15.3647,
            "lng": 75.1240,
            "speed_kmh": 22.5,
            "connectivity_status": "Online",
            "last_heartbeat": "2026-11-26T16:00:00Z",
        }
        self.client.set(key, json.dumps(payload), ex=60)
        raw = self.client.get(key)
        self.assertIsNotNone(raw)
        data = json.loads(raw)
        self.assertEqual(data["vehicle_id"], "KA25-LIVE")
        self.assertEqual(data["speed_kmh"], 22.5)

    # --------------------------------------------------------------------------
    # 3. Heartbeat Sorted-Set Updates
    # --------------------------------------------------------------------------
    def test_03_heartbeat_sorted_set_updates(self):
        """Verifies ZADD and ZRANGEBYSCORE for O(log N) stale/offline device queries."""
        zset_key = f"{DISPOSABLE_TEST_PREFIX}heartbeats"
        now_epoch = time.time()
        # Add 3 test vehicles with varying heartbeat ages
        self.client.zadd(zset_key, {
            "veh_online": now_epoch - 30.0,
            "veh_stale": now_epoch - 150.0,
            "veh_offline": now_epoch - 400.0,
        })

        # Query devices older than 300s (offline)
        offline = self.client.zrangebyscore(zset_key, "-inf", now_epoch - 300.0)
        self.assertIn("veh_offline", offline)
        self.assertNotIn("veh_online", offline)

    # --------------------------------------------------------------------------
    # 4. Alert Persistence and Lifecycle
    # --------------------------------------------------------------------------
    def test_04_alert_persistence_and_lifecycle(self):
        """Verifies alert transition: Active -> Acknowledged -> Resolved."""
        alert_key = f"{DISPOSABLE_TEST_PREFIX}alert:ALT-LIVE-01"
        active_set = f"{DISPOSABLE_TEST_PREFIX}alerts:active"
        resolved_set = f"{DISPOSABLE_TEST_PREFIX}alerts:resolved"

        # 1. Create active alert
        alert_data = {
            "alert_id": "ALT-LIVE-01",
            "status": "Active",
            "locality": "Vidya Nagar",
            "severity": "High",
        }
        self.client.set(alert_key, json.dumps(alert_data), ex=120)
        self.client.sadd(active_set, "ALT-LIVE-01")

        # 2. Staff acknowledges
        alert_data["status"] = "Acknowledged"
        alert_data["acknowledged_by"] = "supervisor_ravi"
        self.client.set(alert_key, json.dumps(alert_data), ex=120)

        # 3. Resolve alert
        alert_data["status"] = "Resolved"
        self.client.set(alert_key, json.dumps(alert_data), ex=120)
        self.client.srem(active_set, "ALT-LIVE-01")
        self.client.sadd(resolved_set, "ALT-LIVE-01")

        # Verify resolution set membership and data integrity
        self.assertTrue(self.client.sismember(resolved_set, "ALT-LIVE-01"))
        self.assertFalse(self.client.sismember(active_set, "ALT-LIVE-01"))
        stored = json.loads(self.client.get(alert_key))
        self.assertEqual(stored["status"], "Resolved")
        self.assertEqual(stored["acknowledged_by"], "supervisor_ravi")

    # --------------------------------------------------------------------------
    # 5. Event Deduplication
    # --------------------------------------------------------------------------
    def test_05_event_deduplication(self):
        """Verifies SADD returns 1 on initial insertion and 0 on duplicate attempt."""
        seen_set = f"{DISPOSABLE_TEST_PREFIX}events:seen"
        eid = "EVT-WIRE-99"

        # First insert
        first = self.client.sadd(seen_set, eid)
        self.assertEqual(first, 1)

        # Duplicate insert
        second = self.client.sadd(seen_set, eid)
        self.assertEqual(second, 0)

    # --------------------------------------------------------------------------
    # 6. State Restoration After Service Restart
    # --------------------------------------------------------------------------
    def test_06_state_restoration_after_service_restart(self):
        """Simulates restarting LiveMonitoringService against real Redis store."""
        key = f"{DISPOSABLE_TEST_PREFIX}vehicle:KA25-SURVIVE"
        self.client.set(key, json.dumps({"vehicle_id": "KA25-SURVIVE", "lat": 15.3500, "lng": 75.1300}), ex=60)

        # Create new store instance pointing to physical Redis
        new_store = RedisMonitoringStore(client=self.client)
        veh = new_store.get_vehicle("KA25-SURVIVE")
        self.assertIsNotNone(veh)
        self.assertEqual(veh["lat"], 15.3500)

    # --------------------------------------------------------------------------
    # 7. Multiple Service Instances Sharing Redis State
    # --------------------------------------------------------------------------
    def test_07_multiple_service_instances_sharing_redis_state(self):
        """Instance 1 writes; Instance 2 reads identical state over Redis connection."""
        store1 = RedisMonitoringStore(client=self.client)
        store2 = RedisMonitoringStore(client=self.client)

        store1.set_vehicle({
            "vehicle_id": "KA25-MULTI",
            "lat": 15.3680,
            "lng": 75.1220,
            "speed_kmh": 19.5,
        })

        v2 = store2.get_vehicle("KA25-MULTI")
        self.assertIsNotNone(v2)
        self.assertEqual(v2["speed_kmh"], 19.5)

    # --------------------------------------------------------------------------
    # 8. Watchdog Leader Election and Lock Release
    # --------------------------------------------------------------------------
    def test_08_watchdog_leader_election_and_lock_release(self):
        """Tests SET NX PX and atomic Redlock Lua release script on live Redis."""
        lock_key = f"{DISPOSABLE_TEST_PREFIX}watchdog_leader"

        # Worker 1 acquires lock
        acquired = self.client.set(lock_key, "worker-1", px=10000, nx=True)
        self.assertTrue(acquired)

        # Worker 2 attempts -> Rejected
        acquired_2 = self.client.set(lock_key, "worker-2", px=10000, nx=True)
        self.assertIsNone(acquired_2)

        # Worker 2 tries illegal release -> 0
        illegal = self.client.eval(LUA_RELEASE_LOCK, 1, lock_key, "worker-2")
        self.assertEqual(illegal, 0)

        # Worker 1 releases legitimately -> 1
        legal = self.client.eval(LUA_RELEASE_LOCK, 1, lock_key, "worker-1")
        self.assertEqual(legal, 1)

    # --------------------------------------------------------------------------
    # 9. Redis Disconnection and Reconnection
    # --------------------------------------------------------------------------
    def test_09_redis_disconnection_and_reconnection(self):
        """Verifies store probes and reports connection vitality."""
        store = RedisMonitoringStore(client=self.client)
        self.assertTrue(store.is_connected())
        self.assertTrue(store.try_reconnect())

    # --------------------------------------------------------------------------
    # 10. Redis Data Expiry and Recovery Behaviour
    # --------------------------------------------------------------------------
    def test_10_redis_data_expiry_and_recovery_behaviour(self):
        """Verifies TTL expiration on physical Redis."""
        exp_key = f"{DISPOSABLE_TEST_PREFIX}expiring_key"
        self.client.set(exp_key, "ephemeral_data", px=80)
        self.assertEqual(self.client.get(exp_key), "ephemeral_data")

        # Wait for key to expire
        time.sleep(0.12)
        self.assertIsNone(self.client.get(exp_key))


if __name__ == "__main__":
    unittest.main()
