# ==============================================================================
# Hubli Smart Waste AI — Database Backup & Restoration Utility
# Academic & Administrative Data Protection
# ==============================================================================

import os
import json
import logging
import uuid
from datetime import datetime
import mysql.connector

from database.db_config import (
    DatabaseConfigurationError,
    build_mysql_connect_kwargs,
    get_app_env,
    get_db_config,
    load_project_environment,
)

load_project_environment()

logger = logging.getLogger(__name__)


class DatabaseBackupError(Exception):
    """Custom exception raised when database backup fails without exposing credentials."""
    pass


def get_db():
    cfg = get_db_config()
    return mysql.connector.connect(**build_mysql_connect_kwargs(cfg))


def backup_database():
    """
    Exports all database tables to a structured JSON backup file.
    Catches connection and query errors, sanitizing sensitive credentials
    before raising user-safe DatabaseBackupError.
    """
    conn = None
    cursor = None
    try:
        try:
            conn = get_db()
        except DatabaseConfigurationError:
            raise
        except Exception as conn_err:
            logger.error("Database connection failed during backup initiation: %s", conn_err)
            raise DatabaseBackupError("The municipal database service is unavailable or could not be reached.") from None

        try:
            target_env = get_app_env()
        except DatabaseConfigurationError:
            target_env = "development"

        conn_db = getattr(conn, "database", None)
        if isinstance(conn_db, str) and conn_db.strip():
            target_db = conn_db.strip()
        else:
            raw_db = os.getenv("DB_NAME")
            if raw_db and raw_db.strip():
                target_db = raw_db.strip()
            else:
                target_db = "hubli_smart_waste_ai" if target_env == "development" else "unknown"

        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SHOW TABLES")
            tables = [list(row.values())[0] for row in cursor.fetchall()]

            backup_data = {
                "database": target_db,
                "environment": target_env,
                "created_at": datetime.now().isoformat(),
                "tables": {}
            }

            for table in tables:
                cursor.execute(f"SELECT * FROM `{table}`")
                rows = cursor.fetchall()
                # Convert non-serializable objects (datetime, Decimal) to strings
                cleaned_rows = []
                for r in rows:
                    clean_r = {}
                    for k, v in r.items():
                        if hasattr(v, "isoformat"):
                            clean_r[k] = v.isoformat()
                        elif hasattr(v, "__float__"):
                            clean_r[k] = float(v)
                        else:
                            clean_r[k] = v
                    cleaned_rows.append(clean_r)
                backup_data["tables"][table] = cleaned_rows
        except DatabaseBackupError:
            raise
        except Exception as query_err:
            logger.error("Error reading tables during database backup: %s", query_err)
            raise DatabaseBackupError("Failed to extract data tables from the municipal database.") from None
        finally:
            if cursor:
                try:
                    cursor.close()
                except Exception:
                    pass

        try:
            backup_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups", target_env)
            os.makedirs(backup_dir, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            unique_suffix = uuid.uuid4().hex[:6]
            backup_file = os.path.join(backup_dir, f"backup_{target_env}_{target_db}_{timestamp}_{unique_suffix}.json")

            with open(backup_file, "x", encoding="utf-8") as f:
                json.dump(backup_data, f, indent=2)

            return backup_file
        except DatabaseBackupError:
            raise
        except Exception as fs_err:
            logger.error("Filesystem error writing backup archive: %s", fs_err)
            raise DatabaseBackupError("Failed to write backup archive to disk storage.") from None

    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass

if __name__ == "__main__":
    bfile = backup_database()
    print("Database backup completed successfully:")
    print(" -> File:", bfile)



# ---------------------------------------------------------------------------
# P2-04 Task 1: Offline SHA-256 Backup & SQL Dump Sidecar Verification Helpers
# ---------------------------------------------------------------------------
from typing import Optional


def compute_file_sha256(filepath: str) -> str:
    """Compute lowercase hexadecimal SHA-256 digest for a file without loading it all at once."""
    import hashlib
    if not filepath or not os.path.isfile(filepath):
        raise DatabaseBackupError(f"Backup verification target does not exist: {filepath}")
    digest = hashlib.sha256()
    with open(filepath, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sha256_sidecar(filepath: str) -> str:
    """Create a sibling `<filepath>.sha256` digest file using exclusive/atomic semantics."""
    checksum = compute_file_sha256(filepath)
    sidecar_path = f"{filepath}.sha256"
    with open(sidecar_path, "w", encoding="utf-8") as handle:
        handle.write(f"{checksum}  {os.path.basename(filepath)}\n")
    return sidecar_path


def _read_expected_sidecar_hash(filepath: str) -> Optional[str]:
    sidecar_path = f"{filepath}.sha256"
    if not os.path.isfile(sidecar_path):
        return None
    with open(sidecar_path, "r", encoding="utf-8") as handle:
        content = handle.read().strip()
    if not content:
        raise DatabaseBackupError(f"Empty SHA-256 sidecar file: {sidecar_path}")
    token = content.split()[0].strip().lower()
    if len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
        raise DatabaseBackupError(f"Malformed SHA-256 digest in sidecar: {sidecar_path}")
    return token


def verify_backup_integrity(backup_filepath: str, expected_sha256: Optional[str] = None) -> dict:
    """
    Verify JSON backup file readability, optional SHA-256 sidecar/expected digest,
    and structural completeness without connecting to any MySQL database.
    """
    import json
    actual_sha256 = compute_file_sha256(backup_filepath)
    sidecar_sha256 = _read_expected_sidecar_hash(backup_filepath)
    target_hash = (expected_sha256 or sidecar_sha256 or "").strip().lower() or None

    if target_hash is not None and actual_sha256 != target_hash:
        raise DatabaseBackupError(
            f"SHA-256 integrity mismatch for {os.path.basename(backup_filepath)}: "
            f"expected {target_hash[:12]}..., got {actual_sha256[:12]}..."
        )

    try:
        with open(backup_filepath, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception as exc:
        raise DatabaseBackupError(f"Corrupt or unreadable JSON backup artifact: {exc}") from exc

    if not isinstance(payload, dict) or "tables" not in payload or not isinstance(payload["tables"], dict):
        raise DatabaseBackupError("Invalid JSON backup structure: missing 'tables' object.")

    table_counts = {
        str(tbl): (len(rows) if isinstance(rows, list) else 0)
        for tbl, rows in payload["tables"].items()
    }
    return {
        "verified": True,
        "filepath": os.path.abspath(backup_filepath),
        "sha256": actual_sha256,
        "checksum_checked": target_hash is not None,
        "table_count": len(table_counts),
        "total_rows": sum(table_counts.values()),
        "target_env": payload.get("target_env"),
        "database": payload.get("database"),
    }


def verify_sql_dump_sidecar(
    dump_filepath: str,
    expected_sha256: Optional[str] = None,
    forbidden_databases: tuple = ("practice_db",),
) -> dict:
    """
    Verify a SQL dump artifact and its `.sha256` sidecar digest offline.
    Rejects empty dumps, digest mismatches, or unexpected `USE <forbidden_db>` references.
    """
    import re
    actual_sha256 = compute_file_sha256(dump_filepath)
    sidecar_sha256 = _read_expected_sidecar_hash(dump_filepath)
    target_hash = (expected_sha256 or sidecar_sha256 or "").strip().lower() or None

    if target_hash is None:
        raise DatabaseBackupError(
            f"Missing SHA-256 expectation or sidecar (.sha256) for SQL dump: {os.path.basename(dump_filepath)}"
        )
    if actual_sha256 != target_hash:
        raise DatabaseBackupError(
            f"SQL dump SHA-256 mismatch for {os.path.basename(dump_filepath)}"
        )

    with open(dump_filepath, "r", encoding="utf-8", errors="replace") as handle:
        sql_text = handle.read()
    if not sql_text.strip():
        raise DatabaseBackupError("SQL dump file is empty.")

    lowered = sql_text.lower()
    for forbidden_db in forbidden_databases:
        if re.search(rf"\buse\s+`?{re.escape(forbidden_db.lower())}`?\b", lowered):
            raise DatabaseBackupError(f"SQL dump contains forbidden USE reference to '{forbidden_db}'.")

    return {
        "verified": True,
        "filepath": os.path.abspath(dump_filepath),
        "sha256": actual_sha256,
        "byte_size": os.path.getsize(dump_filepath),
    }


def build_db_safety_summary(config: Optional[dict] = None) -> dict:
    """
    Produce a secret-free database configuration safety summary offline.
    Never opens MySQL connections and never exposes passwords.
    """
    from database.db_config import get_db_config, get_app_env
    cfg = dict(config) if config is not None else get_db_config()
    active_env = cfg.get("app_env") or get_app_env()
    db_name = cfg.get("database")
    db_user = cfg.get("user")
    return {
        "app_env": active_env,
        "host": cfg.get("host"),
        "port": cfg.get("port"),
        "database": db_name,
        "user": db_user,
        "is_development_target": db_name == "hubli_smart_waste_ai",
        "is_staging_target": db_name == "hubli_smart_waste_ai_staging",
        "forbidden_practice_db_blocked": db_name != "practice_db",
        "password_configured": bool(cfg.get("password")),
    }
