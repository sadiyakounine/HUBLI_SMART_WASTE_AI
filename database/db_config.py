# ==============================================================================
# Hubballi Smart Waste AI — Shared Environment & Database Configuration Safeguards
# Standalone module (imports zero app or backup modules to avoid circular imports).
# ==============================================================================

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

ALLOWED_APP_ENVS = frozenset({"development", "staging", "production"})

FORBIDDEN_DB_NAMES = frozenset({
    "practice_db",
    "mysql",
    "information_schema",
    "performance_schema",
    "sys",
})

INVALID_DB_PASSWORD_PLACEHOLDERS = frozenset({
    "",
    "your_mysql_password",
    "replace_me",
    "changeme",
})

_VALID_DB_IDENT_RE = re.compile(r"^[A-Za-z0-9_]+$")


class DatabaseConfigurationError(RuntimeError):
    """Raised when required database credentials or environment isolation rules are invalid."""


def resolve_env_file_path(
    env_file: Optional[str] = None,
    project_root: Optional[Path] = None,
) -> Tuple[Path, bool]:
    """
    Resolves the dotenv file path anchored to `project_root`.
    Returns `(resolved_path, is_explicit)`.
    """
    root = Path(project_root) if project_root is not None else PROJECT_ROOT
    raw_env_file = os.getenv("ENV_FILE") if env_file is None else env_file
    if raw_env_file is not None and raw_env_file.strip():
        candidate = Path(raw_env_file.strip())
        if not candidate.is_absolute():
            candidate = root / candidate
        return candidate, True
    return root / ".env", False


def load_project_environment(
    env_file: Optional[str] = None,
    project_root: Optional[Path] = None,
) -> Optional[Path]:
    """
    Loads the selected dotenv file anchored to the project root.
    - When `ENV_FILE` is explicitly specified and missing, fails closed with `DatabaseConfigurationError`.
    - When `ENV_FILE` is omitted, loads `<project_root>/.env` if present, preserving dev/test defaults.
    Uses `override=False` so explicit shell environment variables take precedence.
    """
    target_path, is_explicit = resolve_env_file_path(env_file=env_file, project_root=project_root)
    if is_explicit and not target_path.is_file():
        raise DatabaseConfigurationError(
            f"Explicit ENV_FILE target does not exist: {target_path.name}."
        )
    if target_path.is_file():
        load_dotenv(dotenv_path=target_path, override=False)
        return target_path
    return None


def get_app_env() -> str:
    """
    Returns validated `APP_ENV` ('development', 'staging', or 'production').
    Defaults to 'development' when `APP_ENV` is unset or blank to preserve local runs
    and isolated unit tests using `os.environ(..., clear=True)`.
    """
    raw = os.getenv("APP_ENV")
    if raw is None or not raw.strip():
        return "development"
    normalized = raw.strip().lower()
    if normalized not in ALLOWED_APP_ENVS:
        raise DatabaseConfigurationError(
            f"Unsupported APP_ENV '{normalized}'. Allowed values: development, staging, production."
        )
    return normalized


def _parse_db_port(raw_port: Optional[str]) -> int:
    """Parse DB_PORT safely with default 3306."""
    if raw_port is None or not raw_port.strip():
        return 3306
    try:
        port = int(raw_port.strip())
    except ValueError as exc:
        raise DatabaseConfigurationError(
            "Invalid DB_PORT value; expected a TCP port integer between 1 and 65535."
        ) from exc
    if not (1 <= port <= 65535):
        raise DatabaseConfigurationError(
            "Invalid DB_PORT value; port must be between 1 and 65535."
        )
    return port


def _parse_optional_bool(raw_val: Optional[str], var_name: str) -> Optional[bool]:
    """Parse an optional boolean environment variable cleanly without guessing."""
    if raw_val is None or not raw_val.strip():
        return None
    cleaned = raw_val.strip().lower()
    if cleaned in ("true", "1", "yes"):
        return True
    if cleaned in ("false", "0", "no"):
        return False
    raise DatabaseConfigurationError(
        f"Invalid {var_name} value; expected true or false."
    )


def get_db_config() -> Dict[str, Any]:
    """
    Loads and validates database connection parameters strictly from environment configuration.
    Supports configurable DB_PORT (default 3306), optional DB_SSL_CA, and optional DB_SSL_DISABLED.
    Blocks `practice_db` and MySQL system schemas, enforces dev/staging isolation,
    never supplies a hardcoded password, and never leaks secrets in errors.
    """
    app_env = get_app_env()
    host = (os.getenv("DB_HOST") or "127.0.0.1").strip()
    port = _parse_db_port(os.getenv("DB_PORT"))
    user = (os.getenv("DB_USER") or "").strip()
    password = os.getenv("DB_PASSWORD")
    raw_db_name = os.getenv("DB_NAME")
    raw_ssl_ca = os.getenv("DB_SSL_CA")
    ssl_ca = raw_ssl_ca.strip() if raw_ssl_ca and raw_ssl_ca.strip() else None
    ssl_disabled = _parse_optional_bool(os.getenv("DB_SSL_DISABLED"), "DB_SSL_DISABLED")

    if raw_db_name is not None:
        database = raw_db_name.strip()
    elif app_env == "development":
        database = "hubli_smart_waste_ai"
    else:
        database = ""

    missing = []
    if not host:
        missing.append("DB_HOST")
    if not user:
        missing.append("DB_USER")
    if (
        password is None
        or password == ""
        or password.strip().lower() in INVALID_DB_PASSWORD_PLACEHOLDERS
    ):
        missing.append("DB_PASSWORD")
    if not database:
        missing.append("DB_NAME")

    if missing:
        raise DatabaseConfigurationError(
            f"Missing or placeholder database configuration for: {', '.join(missing)}. "
            "Configure database credentials in environment variables (.env)."
        )

    if not _VALID_DB_IDENT_RE.match(database):
        raise DatabaseConfigurationError(
            "Invalid DB_NAME format; only alphanumeric characters and underscores are permitted."
        )

    db_lower = database.lower()
    if db_lower in FORBIDDEN_DB_NAMES:
        raise DatabaseConfigurationError(
            f"Refusing connection to forbidden database '{database}'."
        )

    if app_env == "staging":
        if db_lower == "hubli_smart_waste_ai" or not db_lower.endswith("_staging"):
            raise DatabaseConfigurationError(
                "Staging isolation guard blocked non-staging DB_NAME; expected a '*_staging' schema such as 'hubli_smart_waste_ai_staging'."
            )
    elif app_env in ("development", "production"):
        if db_lower.endswith("_staging") or db_lower.startswith("staging_") or "_staging_" in db_lower:
            env_label = "Production" if app_env == "production" else "Development"
            raise DatabaseConfigurationError(
                f"{env_label} isolation guard blocked staging schema '{database}' while APP_ENV={app_env}."
            )

    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": database,
        "app_env": app_env,
        "ssl_ca": ssl_ca,
        "ssl_disabled": ssl_disabled,
    }


def build_mysql_connect_kwargs(cfg: Mapping[str, Any]) -> Dict[str, Any]:
    """
    Build validated keyword arguments for `mysql.connector.connect(...)`, preserving
    existing local defaults when optional port/SSL settings are omitted.
    """
    kwargs: Dict[str, Any] = {
        "host": cfg["host"],
        "user": cfg["user"],
        "password": cfg["password"],
        "database": cfg["database"],
        "port": int(cfg.get("port") or 3306),
    }
    ssl_ca = cfg.get("ssl_ca")
    ssl_disabled = cfg.get("ssl_disabled")
    if ssl_disabled is True:
        kwargs["ssl_disabled"] = True
    elif ssl_ca:
        kwargs["ssl_ca"] = str(ssl_ca)
        kwargs["ssl_verify_cert"] = True
        kwargs["ssl_disabled"] = False
    elif ssl_disabled is False:
        kwargs["ssl_disabled"] = False
    return kwargs
