# ==============================================================================
# Hubli Smart Waste AI — 24/7 Live Monitoring Persistence State Layer
# Scope: Hubballi Urban Area (40 Catalogue Localities; Dharwad Strictly Excluded)
# Tier 1 Persistence: Redis 7.x Data Structures with Safe In-Memory Fallback
# ==============================================================================

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("HubliSmartWaste.MonitoringPersistence")

# Canonical Redis Key Namespaces (Scope: Hubballi)
KEY_PREFIX = "hubli:monitoring:"
KEY_VEHICLE_PREFIX = f"{KEY_PREFIX}vehicle:"
KEY_VEHICLES_INDEX = f"{KEY_PREFIX}vehicles:index"
KEY_HEARTBEATS = f"{KEY_PREFIX}heartbeats"
KEY_AREA_PREFIX = f"{KEY_PREFIX}area:"
KEY_AREAS_INDEX = f"{KEY_PREFIX}areas:index"
KEY_ALERT_PREFIX = f"{KEY_PREFIX}alert:"
KEY_ALERTS_KEYS = f"{KEY_PREFIX}alerts:keys"
KEY_ALERTS_ACTIVE = f"{KEY_PREFIX}alerts:active"
KEY_ALERTS_RESOLVED = f"{KEY_PREFIX}alerts:resolved"
KEY_EVENTS = f"{KEY_PREFIX}events"
KEY_EVENTS_SEEN = f"{KEY_PREFIX}events:seen"
KEY_WATCHDOG_LEADER = f"{KEY_PREFIX}watchdog_leader"

# Lua Script for Atomic Distributed Lock Release (Redlock Pattern)
LUA_RELEASE_LOCK = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


# ------------------------------------------------------------------------------
# ABSTRACT MONITORING STORE INTERFACE
# ------------------------------------------------------------------------------
class MonitoringStore(ABC):
    """
    Abstract interface for 24/7 Area-Wise Live Monitoring persistence state.
    Allows transparent switching between In-Memory store and Redis cluster.
    """

    @abstractmethod
    def set_area(self, area_data: Dict[str, Any]) -> None:
        """Stores or updates area monitoring state."""
        pass

    @abstractmethod
    def get_area(self, locality_name: str) -> Optional[Dict[str, Any]]:
        """Retrieves monitoring state for a single locality."""
        pass

    @abstractmethod
    def get_all_areas(self) -> List[Dict[str, Any]]:
        """Retrieves monitoring states for all monitored areas."""
        pass

    @abstractmethod
    def set_vehicle(self, vehicle_data: Dict[str, Any]) -> None:
        """Stores or updates vehicle live telemetry state."""
        pass

    @abstractmethod
    def get_vehicle(self, vehicle_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves live telemetry state for a single vehicle."""
        pass

    @abstractmethod
    def get_all_vehicles(self) -> List[Dict[str, Any]]:
        """Retrieves live states for all registered/tracked vehicles."""
        pass

    @abstractmethod
    def update_vehicle_heartbeat(self, vehicle_id: str, timestamp_epoch: float) -> None:
        """Updates vehicle heartbeat timestamp in sorted set."""
        pass

    @abstractmethod
    def get_stale_or_offline_vehicle_ids(self, max_timestamp_epoch: float) -> List[str]:
        """Queries vehicles with heartbeat timestamp <= max_timestamp_epoch."""
        pass

    @abstractmethod
    def set_alert(self, key: str, alert_data: Dict[str, Any]) -> None:
        """Stores or updates municipal alert and maintains index."""
        pass

    @abstractmethod
    def get_alert(self, key: str) -> Optional[Dict[str, Any]]:
        """Retrieves an alert by its compound key (e.g. TYPE::AREA::VID)."""
        pass

    @abstractmethod
    def get_alert_by_id(self, alert_id: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        """Retrieves (compound_key, alert_dict) by alert_id."""
        pass

    @abstractmethod
    def get_all_alerts(self, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieves all alerts, optionally filtered by status."""
        pass

    @abstractmethod
    def record_event(self, event_data: Dict[str, Any]) -> bool:
        """Records an event if not already seen. Returns False if duplicate."""
        pass

    @abstractmethod
    def get_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieves recent monitoring events (newest first)."""
        pass

    @abstractmethod
    def acquire_watchdog_leader_lock(self, worker_id: str, ttl_ms: int = 35000) -> bool:
        """Acquires or extends distributed watchdog leader lease."""
        pass

    @abstractmethod
    def release_watchdog_leader_lock(self, worker_id: str) -> bool:
        """Releases distributed watchdog leader lease if held by worker_id."""
        pass

    @abstractmethod
    def is_connected(self) -> bool:
        """Returns True if persistence store is connected and operational."""
        pass

    @abstractmethod
    def try_reconnect(self) -> bool:
        """Attempts to reconnect to the persistence store if disconnected."""
        pass

    @abstractmethod
    def get_persistence_mode(self) -> str:
        """Returns string identifying active persistence mode (PERSISTENT_REDIS, DEGRADED_IN_MEMORY, etc.)."""
        pass

    @abstractmethod
    def is_production_safe(self) -> bool:
        """Returns True if persistence tier satisfies multi-worker and durability guarantees."""
        pass

    @abstractmethod
    def get_degraded_reasons(self) -> List[str]:
        """Returns list of specific risks/reasons if operating in degraded mode."""
        pass

    @abstractmethod
    def clear(self) -> None:
        """Clears all monitoring state (for testing and reset)."""
        pass


# ------------------------------------------------------------------------------
# IN-MEMORY MONITORING STORE (DEFAULT / FALLBACK)
# ------------------------------------------------------------------------------
class InMemoryMonitoringStore(MonitoringStore):
    """
    Thread-safe in-memory monitoring store.
    Used by default, for isolated unit tests, and as graceful fallback on Redis failure.
    """

    def __init__(self, max_event_history: int = 500) -> None:
        self.max_event_history = max_event_history
        self._lock = threading.RLock()
        self._areas: Dict[str, Dict[str, Any]] = {}
        self._vehicles: Dict[str, Dict[str, Any]] = {}
        self._heartbeats: Dict[str, float] = {}  # vehicle_id -> epoch
        self._alerts: Dict[str, Dict[str, Any]] = {}  # compound_key -> alert_dict
        self._events: List[Dict[str, Any]] = []  # newest at end
        self._seen_event_ids: Set[str] = set()
        self._leader_id: Optional[str] = None
        self._leader_expires_at: float = 0.0

    def set_area(self, area_data: Dict[str, Any]) -> None:
        with self._lock:
            name = str(area_data.get("locality_name", "")).strip()
            if name:
                self._areas[name] = dict(area_data)

    def get_area(self, locality_name: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            # Case-insensitive match
            clean = locality_name.strip().lower()
            for k, v in self._areas.items():
                if k.lower() == clean:
                    return dict(v)
            return None

    def get_all_areas(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(v) for v in self._areas.values()]

    def set_vehicle(self, vehicle_data: Dict[str, Any]) -> None:
        with self._lock:
            vid = str(vehicle_data.get("vehicle_id", "")).strip()
            if vid:
                self._vehicles[vid] = dict(vehicle_data)

    def get_vehicle(self, vehicle_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            v = self._vehicles.get(str(vehicle_id).strip())
            return dict(v) if v else None

    def get_all_vehicles(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(v) for v in self._vehicles.values()]

    def update_vehicle_heartbeat(self, vehicle_id: str, timestamp_epoch: float) -> None:
        with self._lock:
            self._heartbeats[str(vehicle_id).strip()] = float(timestamp_epoch)

    def get_stale_or_offline_vehicle_ids(self, max_timestamp_epoch: float) -> List[str]:
        with self._lock:
            return [
                vid for vid, hb in self._heartbeats.items()
                if hb <= max_timestamp_epoch
            ]

    def set_alert(self, key: str, alert_data: Dict[str, Any]) -> None:
        with self._lock:
            self._alerts[key] = dict(alert_data)

    def get_alert(self, key: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            a = self._alerts.get(key)
            return dict(a) if a else None

    def get_alert_by_id(self, alert_id: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        with self._lock:
            clean = alert_id.strip()
            for k, a in self._alerts.items():
                if a.get("alert_id") == clean:
                    return k, dict(a)
            return None

    def get_all_alerts(self, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            res = []
            for a in self._alerts.values():
                if status_filter and a.get("status", "").lower() != status_filter.strip().lower():
                    continue
                res.append(dict(a))
            return res

    def record_event(self, event_data: Dict[str, Any]) -> bool:
        with self._lock:
            eid = event_data.get("event_id")
            if not eid or eid in self._seen_event_ids:
                return False  # Duplicate prevented
            self._seen_event_ids.add(eid)
            self._events.append(dict(event_data))
            if len(self._events) > self.max_event_history:
                self._events.pop(0)
            return True

    def get_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            # Return newest first
            return [dict(e) for e in reversed(self._events[-limit:])]

    def acquire_watchdog_leader_lock(self, worker_id: str, ttl_ms: int = 35000) -> bool:
        now = time.time()
        with self._lock:
            if (
                self._leader_id is None
                or now >= self._leader_expires_at
                or self._leader_id == worker_id
            ):
                self._leader_id = worker_id
                self._leader_expires_at = now + (ttl_ms / 1000.0)
                return True
            return False

    def release_watchdog_leader_lock(self, worker_id: str) -> bool:
        with self._lock:
            if self._leader_id == worker_id:
                self._leader_id = None
                self._leader_expires_at = 0.0
                return True
            return False

    def is_connected(self) -> bool:
        return True

    def try_reconnect(self) -> bool:
        return True

    def get_persistence_mode(self) -> str:
        return "IN_MEMORY_ISOLATED"

    def is_production_safe(self) -> bool:
        return False

    def get_degraded_reasons(self) -> List[str]:
        return [
            "Operating in volatile in-memory mode. Telemetry and alerts will be lost upon restart.",
            "State is NOT synchronized across multiple WSGI worker processes (Gunicorn/uWSGI).",
            "Suitable ONLY for isolated testing and single-process development.",
        ]

    def clear(self) -> None:
        with self._lock:
            self._areas.clear()
            self._vehicles.clear()
            self._heartbeats.clear()
            self._alerts.clear()
            self._events.clear()
            self._seen_event_ids.clear()
            self._leader_id = None
            self._leader_expires_at = 0.0


# ------------------------------------------------------------------------------
# ISOLATED IN-MEMORY REDIS TEST DOUBLE (EMULATOR)
# ------------------------------------------------------------------------------
class IsolatedRedisClient:
    """
    High-fidelity in-memory emulator of redis.Redis interface.
    Implements Redis key expiration, strings, sets, sorted sets, lists, hashes,
    and Lua script evaluation (atomic lock release).
    Supports simulate_failure() and simulate_recovery() for deterministic testing.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._strings: Dict[str, Tuple[str, Optional[float]]] = {}  # key -> (value, expire_at)
        self._sets: Dict[str, Set[str]] = {}
        self._zsets: Dict[str, Dict[str, float]] = {}  # key -> {member: score}
        self._lists: Dict[str, List[str]] = {}
        self._hashes: Dict[str, Dict[str, str]] = {}
        self._connected: bool = True

    def simulate_failure(self) -> None:
        """Forces subsequent Redis operations to raise ConnectionError."""
        with self._lock:
            self._connected = False

    def simulate_recovery(self) -> None:
        """Restores normal Redis operations."""
        with self._lock:
            self._connected = True

    def _check_connection(self) -> None:
        if not self._connected:
            raise ConnectionError("Redis connection refused (simulated offline).")

    def _is_expired(self, expire_at: Optional[float]) -> bool:
        if expire_at is None:
            return False
        return time.time() >= expire_at

    def ping(self) -> bool:
        with self._lock:
            self._check_connection()
            return True

    # --- Strings / Keys ---
    def get(self, name: str) -> Optional[str]:
        with self._lock:
            self._check_connection()
            item = self._strings.get(name)
            if not item:
                return None
            val, exp = item
            if self._is_expired(exp):
                del self._strings[name]
                return None
            return val

    def set(
        self,
        name: str,
        value: Any,
        ex: Optional[int] = None,
        px: Optional[int] = None,
        nx: bool = False,
        xx: bool = False,
    ) -> Optional[bool]:
        with self._lock:
            self._check_connection()
            exists = name in self._strings and not self._is_expired(self._strings[name][1])

            if nx and exists:
                return None
            if xx and not exists:
                return None

            exp_at: Optional[float] = None
            if px is not None:
                exp_at = time.time() + (px / 1000.0)
            elif ex is not None:
                exp_at = time.time() + ex

            self._strings[name] = (str(value), exp_at)
            return True

    def delete(self, *names: str) -> int:
        with self._lock:
            self._check_connection()
            count = 0
            for name in names:
                if name in self._strings:
                    del self._strings[name]
                    count += 1
                if name in self._sets:
                    del self._sets[name]
                    count += 1
                if name in self._zsets:
                    del self._zsets[name]
                    count += 1
                if name in self._lists:
                    del self._lists[name]
                    count += 1
                if name in self._hashes:
                    del self._hashes[name]
                    count += 1
            return count

    def exists(self, *names: str) -> int:
        with self._lock:
            self._check_connection()
            count = 0
            for name in names:
                if name in self._strings and not self._is_expired(self._strings[name][1]):
                    count += 1
                elif name in self._sets or name in self._zsets or name in self._lists or name in self._hashes:
                    count += 1
            return count

    # --- Sets ---
    def sadd(self, name: str, *values: Any) -> int:
        with self._lock:
            self._check_connection()
            s = self._sets.setdefault(name, set())
            added = 0
            for v in values:
                str_v = str(v)
                if str_v not in s:
                    s.add(str_v)
                    added += 1
            return added

    def srem(self, name: str, *values: Any) -> int:
        with self._lock:
            self._check_connection()
            s = self._sets.get(name)
            if not s:
                return 0
            removed = 0
            for v in values:
                str_v = str(v)
                if str_v in s:
                    s.remove(str_v)
                    removed += 1
            return removed

    def sismember(self, name: str, value: Any) -> bool:
        with self._lock:
            self._check_connection()
            s = self._sets.get(name)
            if not s:
                return False
            return str(value) in s

    def smembers(self, name: str) -> Set[str]:
        with self._lock:
            self._check_connection()
            return set(self._sets.get(name, set()))

    # --- Sorted Sets (ZSet) ---
    def zadd(self, name: str, mapping: Dict[str, float]) -> int:
        with self._lock:
            self._check_connection()
            z = self._zsets.setdefault(name, {})
            added = 0
            for member, score in mapping.items():
                str_m = str(member)
                if str_m not in z:
                    added += 1
                z[str_m] = float(score)
            return added

    def zrangebyscore(
        self,
        name: str,
        min: Any,
        max: Any,
        withscores: bool = False,
    ) -> List[Any]:
        with self._lock:
            self._check_connection()
            z = self._zsets.get(name, {})
            min_val = float("-inf") if min in ("-inf", "-Infinity") else float(min)
            max_val = float("+inf") if max in ("+inf", "+Infinity") else float(max)

            filtered = [
                (member, score)
                for member, score in z.items()
                if min_val <= score <= max_val
            ]
            filtered.sort(key=lambda item: item[1])

            if withscores:
                return filtered
            return [item[0] for item in filtered]

    def zscore(self, name: str, member: str) -> Optional[float]:
        with self._lock:
            self._check_connection()
            z = self._zsets.get(name, {})
            return z.get(str(member))

    def zrem(self, name: str, *members: str) -> int:
        with self._lock:
            self._check_connection()
            z = self._zsets.get(name)
            if not z:
                return 0
            removed = 0
            for m in members:
                str_m = str(m)
                if str_m in z:
                    del z[str_m]
                    removed += 1
            return removed

    # --- Lists ---
    def lpush(self, name: str, *values: Any) -> int:
        with self._lock:
            self._check_connection()
            lst = self._lists.setdefault(name, [])
            for v in values:
                lst.insert(0, str(v))
            return len(lst)

    def lrange(self, name: str, start: int, end: int) -> List[str]:
        with self._lock:
            self._check_connection()
            lst = self._lists.get(name, [])
            if end == -1:
                return list(lst[start:])
            return list(lst[start: end + 1])

    def ltrim(self, name: str, start: int, end: int) -> bool:
        with self._lock:
            self._check_connection()
            lst = self._lists.get(name)
            if lst is not None:
                if end == -1:
                    self._lists[name] = lst[start:]
                else:
                    self._lists[name] = lst[start: end + 1]
            return True

    # --- Hashes ---
    def hset(
        self,
        name: str,
        key: Optional[str] = None,
        value: Optional[Any] = None,
        mapping: Optional[Dict[str, Any]] = None,
    ) -> int:
        with self._lock:
            self._check_connection()
            h = self._hashes.setdefault(name, {})
            count = 0
            if mapping:
                for k, v in mapping.items():
                    if k not in h:
                        count += 1
                    h[str(k)] = str(v)
            if key is not None and value is not None:
                if str(key) not in h:
                    count += 1
                h[str(key)] = str(value)
            return count

    def hget(self, name: str, key: str) -> Optional[str]:
        with self._lock:
            self._check_connection()
            return self._hashes.get(name, {}).get(str(key))

    def hgetall(self, name: str) -> Dict[str, str]:
        with self._lock:
            self._check_connection()
            return dict(self._hashes.get(name, {}))

    def hdel(self, name: str, *keys: str) -> int:
        with self._lock:
            self._check_connection()
            h = self._hashes.get(name)
            if not h:
                return 0
            removed = 0
            for k in keys:
                if str(k) in h:
                    del h[str(k)]
                    removed += 1
            return removed

    # --- Lua Evaluation (Atomic Scripts) ---
    def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> Any:
        with self._lock:
            self._check_connection()
            keys = [str(k) for k in keys_and_args[:numkeys]]
            args = [str(a) for a in keys_and_args[numkeys:]]

            # Redlock safe lock release script pattern
            if "KEYS[1]" in script and "ARGV[1]" in script:
                lock_key = keys[0]
                expected_val = args[0]
                current_val = self.get(lock_key)
                if current_val == expected_val:
                    self.delete(lock_key)
                    return 1
                return 0
            raise NotImplementedError("Arbitrary Lua script not supported in test double.")

    def flushdb(self) -> bool:
        with self._lock:
            self._connected = True
            self._strings.clear()
            self._sets.clear()
            self._zsets.clear()
            self._lists.clear()
            self._hashes.clear()
            return True


# ------------------------------------------------------------------------------
# REDIS PERSISTENT MONITORING STORE
# ------------------------------------------------------------------------------
class RedisMonitoringStore(MonitoringStore):
    """
    Tier 1 Redis Persistent Monitoring Store.
    Manages live vehicle hashes, heartbeat sorted sets, area monitoring hashes,
    active/acknowledged alert sets, bounded event logs, and atomic leader election.
    Automatically falls back to InMemoryMonitoringStore on connection errors.
    """

    def __init__(
        self,
        client: Optional[Any] = None,
        redis_url: Optional[str] = None,
        max_event_history: int = 500,
    ) -> None:
        self.max_event_history = max_event_history
        self._fallback_store = InMemoryMonitoringStore(max_event_history=max_event_history)
        self._connected: bool = True
        self._redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")

        if client is not None:
            self._client = client
        else:
            try:
                import redis
                self._client = redis.Redis.from_url(
                    self._redis_url,
                    decode_responses=True,
                    socket_connect_timeout=2.0,
                    socket_timeout=2.0,
                )
                self._client.ping()
                logger.info(f"Connected to Redis live state store at {self._redis_url}")
            except Exception as e:
                logger.warning(
                    f"Physical Redis connection to {self._redis_url} failed ({e}). "
                    "Operating in graceful fallback mode using InMemoryMonitoringStore."
                )
                self._client = None
                self._connected = False

    def is_connected(self) -> bool:
        return self._connected and (self._client is not None)

    def get_persistence_mode(self) -> str:
        return "PERSISTENT_REDIS" if self.is_connected() else "DEGRADED_IN_MEMORY"

    def is_production_safe(self) -> bool:
        return self.is_connected()

    def get_degraded_reasons(self) -> List[str]:
        if self.is_connected():
            return []
        return [
            "Physical Redis connection is offline; operating in volatile in-memory fallback.",
            "State is NOT synchronized across multiple WSGI worker processes (Gunicorn/uWSGI).",
            "Live telemetry fixes and staff alert acknowledgments will not survive process restarts.",
            "Distributed watchdog leader election disabled; risk of duplicate ticks across workers.",
        ]

    def try_reconnect(self) -> bool:
        """Probes Redis connection. Returns True if operational, False otherwise."""
        if self._client is None:
            try:
                import redis
                self._client = redis.Redis.from_url(
                    self._redis_url,
                    decode_responses=True,
                    socket_connect_timeout=2.0,
                    socket_timeout=2.0,
                )
            except Exception:
                self._connected = False
                return False

        try:
            self._client.ping()
            self._connected = True
            logger.info("Successfully reconnected to Redis monitoring store.")
            return True
        except Exception as e:
            logger.debug(f"Redis reconnection attempt failed: {e}")
            self._connected = False
            return False

    def _execute(self, op_name: str, fn: Any, fallback_fn: Any) -> Any:
        """Executes a Redis operation with graceful fallback on connection failure."""
        if self.is_connected():
            try:
                return fn()
            except Exception as e:
                logger.warning(
                    f"Redis operation '{op_name}' failed ({e}). Falling back to in-memory store."
                )
                self._connected = False

        # Fallback execution
        return fallback_fn()

    # --- Areas ---
    def set_area(self, area_data: Dict[str, Any]) -> None:
        name = str(area_data.get("locality_name", "")).strip()
        if not name:
            return

        def _redis_op():
            key = f"{KEY_AREA_PREFIX}{name}"
            raw_json = json.dumps(area_data)
            self._client.set(key, raw_json, ex=86400)  # 24h TTL
            self._client.sadd(KEY_AREAS_INDEX, name)
            # Sync to fallback cache as well
            self._fallback_store.set_area(area_data)

        self._execute("set_area", _redis_op, lambda: self._fallback_store.set_area(area_data))

    def get_area(self, locality_name: str) -> Optional[Dict[str, Any]]:
        clean = locality_name.strip()

        def _redis_op():
            # Exact lookup
            key = f"{KEY_AREA_PREFIX}{clean}"
            val = self._client.get(key)
            if val:
                return json.loads(val)

            # Case-insensitive lookup via index
            all_names = self._client.smembers(KEY_AREAS_INDEX)
            for n in all_names:
                if n.lower() == clean.lower():
                    raw = self._client.get(f"{KEY_AREA_PREFIX}{n}")
                    if raw:
                        return json.loads(raw)
            return None

        return self._execute("get_area", _redis_op, lambda: self._fallback_store.get_area(clean))

    def get_all_areas(self) -> List[Dict[str, Any]]:
        def _redis_op():
            names = self._client.smembers(KEY_AREAS_INDEX)
            areas = []
            for n in names:
                raw = self._client.get(f"{KEY_AREA_PREFIX}{n}")
                if raw:
                    areas.append(json.loads(raw))
            return areas

        return self._execute("get_all_areas", _redis_op, lambda: self._fallback_store.get_all_areas())

    # --- Vehicles ---
    def set_vehicle(self, vehicle_data: Dict[str, Any]) -> None:
        vid = str(vehicle_data.get("vehicle_id", "")).strip()
        if not vid:
            return

        def _redis_op():
            key = f"{KEY_VEHICLE_PREFIX}{vid}"
            raw_json = json.dumps(vehicle_data)
            self._client.set(key, raw_json, ex=86400)  # 24h TTL
            self._client.sadd(KEY_VEHICLES_INDEX, vid)
            self._fallback_store.set_vehicle(vehicle_data)

        self._execute("set_vehicle", _redis_op, lambda: self._fallback_store.set_vehicle(vehicle_data))

    def get_vehicle(self, vehicle_id: str) -> Optional[Dict[str, Any]]:
        vid = str(vehicle_id).strip()

        def _redis_op():
            key = f"{KEY_VEHICLE_PREFIX}{vid}"
            raw = self._client.get(key)
            return json.loads(raw) if raw else None

        return self._execute("get_vehicle", _redis_op, lambda: self._fallback_store.get_vehicle(vid))

    def get_all_vehicles(self) -> List[Dict[str, Any]]:
        def _redis_op():
            vids = self._client.smembers(KEY_VEHICLES_INDEX)
            vehicles = []
            for vid in vids:
                raw = self._client.get(f"{KEY_VEHICLE_PREFIX}{vid}")
                if raw:
                    vehicles.append(json.loads(raw))
            return vehicles

        return self._execute("get_all_vehicles", _redis_op, lambda: self._fallback_store.get_all_vehicles())

    def update_vehicle_heartbeat(self, vehicle_id: str, timestamp_epoch: float) -> None:
        vid = str(vehicle_id).strip()

        def _redis_op():
            self._client.zadd(KEY_HEARTBEATS, {vid: float(timestamp_epoch)})
            self._fallback_store.update_vehicle_heartbeat(vid, timestamp_epoch)

        self._execute(
            "update_vehicle_heartbeat",
            _redis_op,
            lambda: self._fallback_store.update_vehicle_heartbeat(vid, timestamp_epoch),
        )

    def get_stale_or_offline_vehicle_ids(self, max_timestamp_epoch: float) -> List[str]:
        def _redis_op():
            # Query vehicles with heartbeat <= max_timestamp_epoch in O(log N)
            return self._client.zrangebyscore(KEY_HEARTBEATS, "-inf", max_timestamp_epoch)

        return self._execute(
            "get_stale_or_offline_vehicle_ids",
            _redis_op,
            lambda: self._fallback_store.get_stale_or_offline_vehicle_ids(max_timestamp_epoch),
        )

    # --- Alerts ---
    def set_alert(self, key: str, alert_data: Dict[str, Any]) -> None:
        def _redis_op():
            alert_key = f"{KEY_ALERT_PREFIX}{key}"
            raw_json = json.dumps(alert_data)
            self._client.set(alert_key, raw_json, ex=604800)  # 7-day TTL
            self._client.sadd(KEY_ALERTS_KEYS, key)

            status = str(alert_data.get("status", "Active")).lower()
            if status in ("active", "acknowledged"):
                self._client.sadd(KEY_ALERTS_ACTIVE, key)
                self._client.srem(KEY_ALERTS_RESOLVED, key)
            else:
                self._client.srem(KEY_ALERTS_ACTIVE, key)
                self._client.sadd(KEY_ALERTS_RESOLVED, key)

            self._fallback_store.set_alert(key, alert_data)

        self._execute("set_alert", _redis_op, lambda: self._fallback_store.set_alert(key, alert_data))

    def get_alert(self, key: str) -> Optional[Dict[str, Any]]:
        def _redis_op():
            alert_key = f"{KEY_ALERT_PREFIX}{key}"
            raw = self._client.get(alert_key)
            return json.loads(raw) if raw else None

        return self._execute("get_alert", _redis_op, lambda: self._fallback_store.get_alert(key))

    def get_alert_by_id(self, alert_id: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        clean_id = alert_id.strip()

        def _redis_op():
            all_keys = self._client.smembers(KEY_ALERTS_KEYS)
            for k in all_keys:
                raw = self._client.get(f"{KEY_ALERT_PREFIX}{k}")
                if raw:
                    data = json.loads(raw)
                    if data.get("alert_id") == clean_id:
                        return k, data
            return None

        return self._execute(
            "get_alert_by_id",
            _redis_op,
            lambda: self._fallback_store.get_alert_by_id(clean_id),
        )

    def get_all_alerts(self, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        def _redis_op():
            if status_filter:
                norm_status = status_filter.strip().lower()
                if norm_status in ("active", "acknowledged"):
                    keys = self._client.smembers(KEY_ALERTS_ACTIVE)
                elif norm_status == "resolved":
                    keys = self._client.smembers(KEY_ALERTS_RESOLVED)
                else:
                    keys = self._client.smembers(KEY_ALERTS_KEYS)
            else:
                keys = self._client.smembers(KEY_ALERTS_KEYS)

            alerts = []
            for k in keys:
                raw = self._client.get(f"{KEY_ALERT_PREFIX}{k}")
                if raw:
                    data = json.loads(raw)
                    if status_filter and data.get("status", "").lower() != status_filter.strip().lower():
                        continue
                    alerts.append(data)
            return alerts

        return self._execute(
            "get_all_alerts",
            _redis_op,
            lambda: self._fallback_store.get_all_alerts(status_filter),
        )

    # --- Events ---
    def record_event(self, event_data: Dict[str, Any]) -> bool:
        eid = event_data.get("event_id")
        if not eid:
            return False

        def _redis_op():
            # Atomic deduplication check using SADD
            is_new = self._client.sadd(KEY_EVENTS_SEEN, eid)
            if not is_new:
                return False  # Duplicate event rejected

            raw_json = json.dumps(event_data)
            self._client.lpush(KEY_EVENTS, raw_json)
            self._client.ltrim(KEY_EVENTS, 0, self.max_event_history - 1)
            self._fallback_store.record_event(event_data)
            return True

        return self._execute(
            "record_event",
            _redis_op,
            lambda: self._fallback_store.record_event(event_data),
        )

    def get_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        def _redis_op():
            raw_list = self._client.lrange(KEY_EVENTS, 0, limit - 1)
            return [json.loads(item) for item in raw_list]

        return self._execute(
            "get_events",
            _redis_op,
            lambda: self._fallback_store.get_events(limit),
        )

    # --- Distributed Watchdog Leader Election ---
    def acquire_watchdog_leader_lock(self, worker_id: str, ttl_ms: int = 35000) -> bool:
        """
        Acquires or renews distributed leader lock using atomic SET NX PX.
        Ensures only ONE worker in a multi-worker cluster executes evaluation ticks.
        """
        def _redis_op():
            # Try to acquire lock if not currently held
            acquired = self._client.set(KEY_WATCHDOG_LEADER, worker_id, px=ttl_ms, nx=True)
            if acquired:
                return True

            # If already held by this same worker, renew the lease (re-entrant / extension)
            current_leader = self._client.get(KEY_WATCHDOG_LEADER)
            if current_leader == worker_id:
                self._client.set(KEY_WATCHDOG_LEADER, worker_id, px=ttl_ms)
                return True

            return False

        return self._execute(
            "acquire_watchdog_leader_lock",
            _redis_op,
            lambda: self._fallback_store.acquire_watchdog_leader_lock(worker_id, ttl_ms),
        )

    def release_watchdog_leader_lock(self, worker_id: str) -> bool:
        """
        Safely releases leader lock using atomic Lua script (Redlock pattern).
        Ensures a worker only releases the lock if it currently holds it.
        """
        def _redis_op():
            res = self._client.eval(LUA_RELEASE_LOCK, 1, KEY_WATCHDOG_LEADER, worker_id)
            return bool(res == 1)

        return self._execute(
            "release_watchdog_leader_lock",
            _redis_op,
            lambda: self._fallback_store.release_watchdog_leader_lock(worker_id),
        )

    # --- Maintenance ---
    def clear(self) -> None:
        def _redis_op():
            keys_to_del = [
                KEY_VEHICLES_INDEX,
                KEY_HEARTBEATS,
                KEY_AREAS_INDEX,
                KEY_ALERTS_KEYS,
                KEY_ALERTS_ACTIVE,
                KEY_ALERTS_RESOLVED,
                KEY_EVENTS,
                KEY_EVENTS_SEEN,
                KEY_WATCHDOG_LEADER,
            ]
            # Delete area keys
            areas = self._client.smembers(KEY_AREAS_INDEX)
            for a in areas:
                keys_to_del.append(f"{KEY_AREA_PREFIX}{a}")

            # Delete vehicle keys
            vehicles = self._client.smembers(KEY_VEHICLES_INDEX)
            for v in vehicles:
                keys_to_del.append(f"{KEY_VEHICLE_PREFIX}{v}")

            # Delete alert keys
            alerts = self._client.smembers(KEY_ALERTS_KEYS)
            for alt in alerts:
                keys_to_del.append(f"{KEY_ALERT_PREFIX}{alt}")

            if keys_to_del:
                self._client.delete(*keys_to_del)
            self._fallback_store.clear()

        self._execute("clear", _redis_op, lambda: self._fallback_store.clear())


def create_monitoring_store(
    enable_redis: bool = False,
    redis_url: Optional[str] = None,
    client: Optional[Any] = None,
) -> MonitoringStore:
    """
    Factory function to initialize the appropriate MonitoringStore.
    Defaults to InMemoryMonitoringStore unless enable_redis or REDIS_URL is specified.
    """
    if enable_redis or os.getenv("ENABLE_REDIS_MONITORING", "").lower() in ("true", "1") or client is not None:
        return RedisMonitoringStore(client=client, redis_url=redis_url)
    return InMemoryMonitoringStore()
