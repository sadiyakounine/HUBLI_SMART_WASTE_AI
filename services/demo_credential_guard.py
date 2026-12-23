# ==============================================================================
# Hubballi Smart Waste AI — Seeded Demo Account Production Security Guard
# Prevents accounts seeded by `database/migration_complete.sql` from signing in
# with the predictable default credential when running in production or strict
# security mode, while preserving local development usability.
# ==============================================================================

from __future__ import annotations

import os
from typing import Any, Mapping, Optional, Tuple

from werkzeug.security import check_password_hash

from database.db_config import DatabaseConfigurationError, get_app_env

# Canonical usernames seeded by `database/migration_complete.sql`
SEEDED_DEMO_USERNAMES = frozenset({
    "admin",
    "staff_ramesh",
    "staff_manjunath",
    "citizen_sneha",
    "shop_ravi",
    "resident_kumar",
})

# Documented local-only academic seed passwords (verified dynamically via
# `check_password_hash` rather than matching a single static hash literal).
_KNOWN_DEFAULT_DEMO_CREDENTIALS: Tuple[str, ...] = ("Password@123",)

DEMO_PROVISIONING_REQUIRED_MESSAGE = (
    "Sign-in blocked: this seeded demonstration account still uses a default credential "
    "and requires administrator credential provisioning before use in production."
)


def is_production_credential_guard_active(app_config: Optional[Mapping[str, Any]] = None) -> bool:
    """
    Return True when `APP_ENV=production` or `FLASK_STRICT_SECURITY=true`
    (evaluated dynamically from environment and optional Flask config).
    """
    try:
        app_env = get_app_env()
    except DatabaseConfigurationError:
        app_env = (os.getenv("APP_ENV") or "").strip().lower()

    strict_env = (os.getenv("FLASK_STRICT_SECURITY") or "false").strip().lower() == "true"
    strict_cfg = bool(app_config.get("FLASK_STRICT_SECURITY", False)) if app_config else False
    return app_env == "production" or strict_env or strict_cfg


def is_seeded_demo_account(username: Any) -> bool:
    """Return True if `username` matches one of the 6 accounts seeded in migration_complete.sql."""
    if not isinstance(username, str):
        return False
    return username.strip().lower() in SEEDED_DEMO_USERNAMES


def uses_known_default_demo_credential(password_hash: Any) -> bool:
    """
    Cryptographically verify whether a stored `password_hash` matches any known
    default demonstration password (independent of salt or hash parameters).
    """
    if not isinstance(password_hash, str) or not password_hash.strip():
        return False
    cleaned_hash = password_hash.strip()
    for default_secret in _KNOWN_DEFAULT_DEMO_CREDENTIALS:
        try:
            if check_password_hash(cleaned_hash, default_secret):
                return True
        except Exception:
            continue
    return False


def _extract_user_auth_fields(user: Any) -> Tuple[str, str, bool]:
    """Safely extract `(username, password_hash, must_rotate)` from dict or UserAccount."""
    if isinstance(user, Mapping):
        uname = str(user.get("username") or "").strip()
        p_hash = str(user.get("password_hash") or "").strip()
        must_rotate = bool(user.get("must_rotate_password", False))
        return uname, p_hash, must_rotate
    uname = str(getattr(user, "username", "") or "").strip()
    p_hash = str(getattr(user, "password_hash", "") or "").strip()
    must_rotate = bool(getattr(user, "must_rotate_password", False))
    return uname, p_hash, must_rotate


def check_demo_account_login_allowed(
    user: Any,
    *,
    submitted_password: Optional[str] = None,
    app_config: Optional[Mapping[str, Any]] = None,
) -> Tuple[bool, Optional[str]]:
    """
    Enforce production credential-provisioning guard on seeded demo accounts:
    - In local development (`APP_ENV != production` and `FLASK_STRICT_SECURITY != true`),
      preserves seeded demo authentication.
    - In production or strict security mode, rejects any seeded demo account whose
      stored password hash still verifies against the predictable default credential
      (or carries an explicit `must_rotate_password` flag).
    - Once an administrator rotates the account's password hash in the database to
      a non-default secret, authentication succeeds normally in production.
    """
    if not is_production_credential_guard_active(app_config=app_config):
        return True, None

    username, password_hash, must_rotate = _extract_user_auth_fields(user)
    if must_rotate:
        return False, DEMO_PROVISIONING_REQUIRED_MESSAGE

    if not is_seeded_demo_account(username):
        return True, None

    if uses_known_default_demo_credential(password_hash):
        return False, DEMO_PROVISIONING_REQUIRED_MESSAGE

    if (
        isinstance(submitted_password, str)
        and submitted_password in _KNOWN_DEFAULT_DEMO_CREDENTIALS
    ):
        return False, DEMO_PROVISIONING_REQUIRED_MESSAGE

    return True, None
