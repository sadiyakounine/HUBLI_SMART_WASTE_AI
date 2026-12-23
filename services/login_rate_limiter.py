# ==============================================================================
# Hubballi Smart Waste AI — Login Rate Limiter Module
# Thread-safe in-memory sliding-window rate limiter by IP and account identifier.
# Enforces configurable failure thresholds, temporary cooldowns, and automatic reset.
# Zero external packages, zero database lockouts.
# ==============================================================================

from __future__ import annotations

import collections
import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HubliSmartWaste.RateLimiter")

DEFAULT_MAX_FAILURES = 5
DEFAULT_WINDOW_SECONDS = 300.0  # 5 minutes
DEFAULT_COOLDOWN_SECONDS = 300.0  # 5 minutes cooldown


def get_client_ip(req: Any) -> str:
    """
    Extracts the client IP address safely from the Flask request object.
    Checks X-Forwarded-For header when behind a reverse proxy.
    """
    if hasattr(req, "headers") and req.headers:
        forwarded = req.headers.get("X-Forwarded-For")
        if forwarded:
            # First IP in comma-separated list represents the client
            return forwarded.split(",")[0].strip()
    if hasattr(req, "remote_addr") and req.remote_addr:
        return str(req.remote_addr).strip()
    return "127.0.0.1"


class LoginRateLimiter:
    """
    Thread-safe in-memory sliding-window rate limiter for authentication endpoints.
    Tracks failure events per client IP address and per normalized account identifier.

    MULTI-WORKER DEPLOYMENT LIMITATION & ROADMAP DISCLOSURE:
    In-memory state is local to each Python/WSGI worker process. In multi-worker
    production environments (e.g. Gunicorn/uWSGI with multiple OS processes),
    request distribution across workers means an attacker could theoretically make
    up to (max_failures * num_workers) attempts before all individual workers enter
    cooldown. For high-scale clustered deployments, distributed state coordination
    via Redis (using the existing services/monitoring_redis_store.py pattern) is
    recommended once a physical Redis cluster is provisioned.
    """

    def __init__(
        self,
        max_failures: int = DEFAULT_MAX_FAILURES,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
    ):
        self._lock = threading.Lock()
        self._max_failures = max_failures
        self._window_seconds = window_seconds
        self._cooldown_seconds = cooldown_seconds

        # Key -> list of failure timestamps
        self._ip_failures: Dict[str, List[float]] = collections.defaultdict(list)
        self._account_failures: Dict[str, List[float]] = collections.defaultdict(list)

        # Key -> blocked_until timestamp
        self._ip_blocked_until: Dict[str, float] = {}
        self._account_blocked_until: Dict[str, float] = {}

    def configure(
        self,
        max_failures: Optional[int] = None,
        window_seconds: Optional[float] = None,
        cooldown_seconds: Optional[float] = None,
    ) -> None:
        """Dynamically updates rate limiter configuration parameters."""
        with self._lock:
            if max_failures is not None:
                self._max_failures = int(max_failures)
            if window_seconds is not None:
                self._window_seconds = float(window_seconds)
            if cooldown_seconds is not None:
                self._cooldown_seconds = float(cooldown_seconds)

    def _normalize_key(self, value: Optional[str]) -> str:
        if not value:
            return ""
        return str(value).strip().lower()

    def _prune(self, timestamps: List[float], cutoff: float) -> List[float]:
        return [ts for ts in timestamps if ts > cutoff]

    def is_rate_limited(
        self, ip: str, username: Optional[str] = None, now_ts: Optional[float] = None
    ) -> Tuple[bool, int, str]:
        """
        Checks whether either the client IP or account identifier is currently in cooldown.
        Returns:
            (is_limited: bool, retry_after_seconds: int, user_message: str)
        """
        now = now_ts if now_ts is not None else time.time()
        clean_ip = self._normalize_key(ip)
        clean_user = self._normalize_key(username)

        with self._lock:
            max_retry_after = 0

            # 1. Check IP cooldown
            if clean_ip in self._ip_blocked_until:
                blocked_until = self._ip_blocked_until[clean_ip]
                if now < blocked_until:
                    rem = int(blocked_until - now) + 1
                    if rem > max_retry_after:
                        max_retry_after = rem
                else:
                    self._ip_blocked_until.pop(clean_ip, None)

            # 2. Check Account cooldown
            if clean_user and clean_user in self._account_blocked_until:
                blocked_until = self._account_blocked_until[clean_user]
                if now < blocked_until:
                    rem = int(blocked_until - now) + 1
                    if rem > max_retry_after:
                        max_retry_after = rem
                else:
                    self._account_blocked_until.pop(clean_user, None)

            if max_retry_after > 0:
                msg = (
                    f"Too many failed login attempts. For security, login is temporarily restricted. "
                    f"Please try again in {max_retry_after} seconds."
                )
                return True, max_retry_after, msg

            return False, 0, ""

    def record_failure(
        self, ip: str, username: Optional[str] = None, now_ts: Optional[float] = None
    ) -> Tuple[bool, int]:
        """
        Records a failed authentication attempt for both IP and account identifier.
        If failure count reaches max_failures within the window, triggers cooldown.
        Returns:
            (is_now_blocked: bool, cooldown_seconds: int)
        """
        now = now_ts if now_ts is not None else time.time()
        clean_ip = self._normalize_key(ip)
        clean_user = self._normalize_key(username)
        cutoff = now - self._window_seconds

        with self._lock:
            blocked = False
            cooldown = int(self._cooldown_seconds)

            # Record IP failure
            if clean_ip:
                pruned_ip = self._prune(self._ip_failures[clean_ip], cutoff)
                pruned_ip.append(now)
                self._ip_failures[clean_ip] = pruned_ip

                if len(pruned_ip) >= self._max_failures:
                    self._ip_blocked_until[clean_ip] = now + self._cooldown_seconds
                    blocked = True
                    logger.warning(
                        "Login rate limit reached for IP %s (%d failures). Blocked for %ds.",
                        clean_ip, len(pruned_ip), cooldown,
                    )

            # Record Account failure
            if clean_user:
                pruned_acc = self._prune(self._account_failures[clean_user], cutoff)
                pruned_acc.append(now)
                self._account_failures[clean_user] = pruned_acc

                if len(pruned_acc) >= self._max_failures:
                    self._account_blocked_until[clean_user] = now + self._cooldown_seconds
                    blocked = True
                    logger.warning(
                        "Login rate limit reached for account '%s' (%d failures). Blocked for %ds.",
                        clean_user, len(pruned_acc), cooldown,
                    )

            return blocked, cooldown if blocked else 0

    def record_success(self, ip: str, username: Optional[str] = None) -> None:
        """
        Resets failure counters upon successful authentication.
        Clears account failure history and resets IP failure history.
        """
        clean_ip = self._normalize_key(ip)
        clean_user = self._normalize_key(username)

        with self._lock:
            if clean_user:
                self._account_failures.pop(clean_user, None)
                self._account_blocked_until.pop(clean_user, None)

            if clean_ip:
                self._ip_failures.pop(clean_ip, None)
                self._ip_blocked_until.pop(clean_ip, None)

    def reset_all(self) -> None:
        """Clears all rate limiting state (for testing and maintenance)."""
        with self._lock:
            self._ip_failures.clear()
            self._account_failures.clear()
            self._ip_blocked_until.clear()
            self._account_blocked_until.clear()


# Module-level shared singleton instance
login_rate_limiter = LoginRateLimiter()
