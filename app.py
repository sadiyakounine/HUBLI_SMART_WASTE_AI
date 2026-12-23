# ==============================================================================
# Hubli Smart Waste AI — Master Flask Application
# AI-Based Smart Waste Management, Public Cleanliness and Green City Monitoring System
# Designed for Hubballi, Karnataka | Academic MCA Viva & HDMC Municipal Demonstration
# ==============================================================================

import os
import csv
import hmac
import io
import json
import re
import secrets
import threading
import time
import uuid
import logging
import math
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import (
    Flask, render_template, request, redirect, url_for, flash, session, jsonify, Response
)
import mysql.connector
from mysql.connector import Error
from werkzeug.exceptions import BadRequest, HTTPException, RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# Load project-root environment configuration BEFORE importing backup/service modules
from database.db_config import (
    DatabaseConfigurationError,
    FORBIDDEN_DB_NAMES,
    INVALID_DB_PASSWORD_PLACEHOLDERS,
    build_mysql_connect_kwargs,
    get_app_env,
    get_db_config,
    load_project_environment,
)

load_project_environment()

# Import ML and Algorithm Services
from ml.predictor import predict_waste, predict_category, predict_priority
from ml.duplicate_detector import detect_duplicate_complaint
from ml.image_detector import analyze_garbage_image
from services.image_classifier import classify_waste_image
from services.route_optimizer import (
    plan_optimal_collection_route,
    resolve_approved_depot,
    validate_vehicle_capacity_kg,
)
from services.hotspot_scoring import (
    compute_hotspot_scores,
    is_hubballi_complaint_eligible,
    is_resolved_status,
    normalize_complaint_status,
    normalize_priority,
    resolve_canonical_hotspot_area,
    safe_bin_fill_percent,
    serialize_timestamp_utc,
)
from services.hubballi_localities import (
    HUBBALLI_LOCALITIES,
    HUBBALLI_DEPOTS,
    EXCLUDED_DHARWAD_LOCALITIES,
    EVIDENCE_CLASSIFICATIONS,
    search_hubballi_localities,
    is_dharwad_locality,
    get_hubballi_locality,
    get_locality_verification_register,
    get_rural_postal_branch_office,
)
from services.gps_telemetry import (
    GpsTelemetryService,
    InMemoryGpsTelemetryRepository,
    InMemoryTestDeviceAuthProvider,
    MySqlDeviceAuthProvider,
    MySqlGpsTelemetryRepository,
    MAX_BATCH_PAYLOAD_BYTES,
    _normalize_vehicle_id,
    format_provenance_vehicle_rows,
)
from services.webauthn_auth import (
    WebAuthnService,
    WebAuthnServiceError,
    MySqlWebAuthnRepository,
)
from database.backup_restore import backup_database, DatabaseBackupError
from services.live_monitoring import LiveMonitoringService, mask_driver_phone
from services.monitoring_redis_store import create_monitoring_store
from services.fleet_area_manager import FleetAreaManager, fleet_area_manager
from services.municipal_operations import MunicipalOperationsService, get_municipal_operations_service
from services.vehicle_scheduler import (
    APPROVED_SCHEDULE_DEPOTS,
    WEEKDAY_CODES,
    VehicleScheduleService,
    get_vehicle_schedule_service,
)
from services.auth_captcha import (
    generate_login_captcha,
    get_current_captcha,
    verify_login_captcha,
)
from services.login_rate_limiter import (
    login_rate_limiter,
    get_client_ip,
)
from services.demo_credential_guard import (
    DEMO_PROVISIONING_REQUIRED_MESSAGE,
    check_demo_account_login_allowed,
    is_production_credential_guard_active,
    is_seeded_demo_account,
)
from services.rbac_permissions import (
    CANONICAL_ROLES,
    ROLE_CITIZEN,
    ROLE_COMPLAINT_ADMIN,
    ROLE_FIELD_OPS_ADMIN,
    ROLE_LEGACY_ADMIN,
    ROLE_RESIDENT,
    ROLE_SHOPKEEPER,
    ROLE_STAFF,
    ROLE_SUPER_ADMIN,
    can_assign_role,
    can_create_user,
    can_manage_users,
    get_creatable_roles,
    has_permission,
    is_role_allowed,
    is_valid_role,
    normalize_role,
)

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("HubliSmartWaste")
try:
    _startup_app_env = get_app_env()
except DatabaseConfigurationError:
    _startup_app_env = "invalid"
_startup_db_name = (os.getenv("DB_NAME") or ("hubli_smart_waste_ai" if _startup_app_env == "development" else "<unset>")).strip()
logger.info(
    "Database isolation target configured: env=%s, host=%s, database=%s",
    _startup_app_env,
    (os.getenv("DB_HOST") or "127.0.0.1").strip(),
    _startup_db_name,
)

WEAK_SECRET_KEY_PLACEHOLDERS = frozenset({
    "",
    "hubli-smart-waste-ai-super-secret-key-2026",
    "replace-this-with-a-random-local-secret",
    "replace-this-with-a-32-byte-random-hex-secret",
    "changeme",
    "secret",
    "dev",
})


def validate_secret_key_for_startup(candidate_secret: str | None, strict: bool = False) -> tuple[str, bool]:
    """
    Validates SECRET_KEY from environment. Never falls back to a static source-code secret.
    Returns (secret_key, is_ephemeral). Raises RuntimeError in strict mode when weak/missing.
    """
    cleaned = (candidate_secret or "").strip()
    if len(cleaned) >= 32 and cleaned.lower() not in WEAK_SECRET_KEY_PLACEHOLDERS:
        return cleaned, False
    if strict:
        raise RuntimeError(
            "Strong environment SECRET_KEY (>= 32 chars) is required when FLASK_STRICT_SECURITY=true."
        )
    return secrets.token_hex(32), True


_strict_security = os.getenv("FLASK_STRICT_SECURITY", "false").lower() == "true"
_resolved_secret_key, _ephemeral_secret_used = validate_secret_key_for_startup(
    os.getenv("SECRET_KEY"),
    strict=_strict_security,
)
_https_enabled = os.getenv("HTTPS_ENABLED", "false").lower() == "true"

MAX_UPLOAD_BYTES = 16 * 1024 * 1024

app = Flask(__name__)
app.secret_key = _resolved_secret_key
# Trust exactly 1 upstream TLS reverse-proxy hop (X-Forwarded-For, X-Forwarded-Proto, X-Forwarded-Host)
if not isinstance(app.wsgi_app, ProxyFix):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(
    MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
    SESSION_COOKIE_NAME="hdmc_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=_https_enabled,
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=int(os.getenv("SESSION_IDLE_TIMEOUT_MINUTES", "30"))),
    SESSION_IDLE_TIMEOUT_SECONDS=int(os.getenv("SESSION_IDLE_TIMEOUT_MINUTES", "30")) * 60,
    SESSION_MAX_AGE_SECONDS=int(os.getenv("SESSION_MAX_AGE_HOURS", "8")) * 3600,
    WTF_CSRF_ENABLED=True,
    ENABLE_DEMO_QUICK_LOGIN=os.getenv("ENABLE_DEMO_QUICK_LOGIN", "false").lower() == "true",
    ALLOW_ADMIN_DEMO_QUICK_LOGIN=os.getenv("ALLOW_ADMIN_DEMO_QUICK_LOGIN", "false").lower() == "true",
    LOGIN_RATE_LIMIT_ENABLED=os.getenv("LOGIN_RATE_LIMIT_ENABLED", "true").lower() == "true",
    LOGIN_RATE_LIMIT_MAX_FAILURES=int(os.getenv("LOGIN_RATE_LIMIT_MAX_FAILURES", "5")),
    LOGIN_RATE_LIMIT_WINDOW_SECONDS=float(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "300")),
    LOGIN_RATE_LIMIT_COOLDOWN_SECONDS=float(os.getenv("LOGIN_RATE_LIMIT_COOLDOWN_SECONDS", "300")),
    EPHEMERAL_SECRET_KEY_ACTIVE=_ephemeral_secret_used,
)

login_rate_limiter.configure(
    max_failures=app.config.get("LOGIN_RATE_LIMIT_MAX_FAILURES", 5),
    window_seconds=app.config.get("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300.0),
    cooldown_seconds=app.config.get("LOGIN_RATE_LIMIT_COOLDOWN_SECONDS", 300.0),
)

if _ephemeral_secret_used:
    logger.warning(
        "SECRET_KEY missing or weak in environment; generated ephemeral per-process runtime secret "
        "(sessions invalidate across restarts)."
    )

_gps_service_init_lock = threading.Lock()
_webauthn_service_init_lock = threading.Lock()
logger.info(
    "Stage 2 GPS telemetry module loaded in NON-PERSISTENT in-memory demonstration mode "
    "(device registry and telemetry history are not persisted; not ready for production devices)."
)


def _get_gps_service() -> GpsTelemetryService:
    """
    Thread-safe lazy accessor for the Stage 2/3 GPS telemetry service.
    Defaults to non-persistent in-memory storage (`GPS_STORAGE_BACKEND=memory`);
    switches to persistent-ready `MySqlGpsTelemetryRepository` only when
    `GPS_STORAGE_BACKEND=mysql` is explicitly enabled via configuration.
    """
    service = app.config.get("GPS_TELEMETRY_SERVICE")
    if service is not None:
        return service

    with _gps_service_init_lock:
        service = app.config.get("GPS_TELEMETRY_SERVICE")
        if service is None:
            backend = (os.getenv("GPS_STORAGE_BACKEND") or "memory").strip().lower()
            if backend == "mysql":
                service = GpsTelemetryService(
                    repository=MySqlGpsTelemetryRepository(get_db),
                    auth_provider=MySqlDeviceAuthProvider(get_db),
                )
                logger.info("Initialized Stage 3 GPS service in persistent-ready MySQL mode (lazy connection factory).")
            else:
                service = GpsTelemetryService(
                    repository=InMemoryGpsTelemetryRepository(),
                    auth_provider=InMemoryTestDeviceAuthProvider(),
                )
                logger.info(
                    "Initialized Stage 2 GPS service in NON-PERSISTENT in-memory demonstration mode "
                    "(restarts clear registered devices and deduplication keys)."
                )
            app.config["GPS_TELEMETRY_SERVICE"] = service
    return service


def _get_webauthn_service() -> WebAuthnService:
    """Thread-safe lazy accessor for WebAuthn passkey authentication & management."""
    service = app.config.get("WEBAUTHN_SERVICE")
    if service is not None:
        return service

    with _webauthn_service_init_lock:
        service = app.config.get("WEBAUTHN_SERVICE")
        if service is None:
            raw_origins = os.getenv("WEBAUTHN_ALLOWED_ORIGINS", "http://localhost:5000")
            allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
            service = WebAuthnService(
                repository=MySqlWebAuthnRepository(
                    query_one_fn=query_one,
                    query_all_fn=query_all,
                    execute_fn=execute,
                    transaction_fn=execute_in_transaction,
                ),
                rp_id=os.getenv("WEBAUTHN_RP_ID", "localhost"),
                rp_name=os.getenv("WEBAUTHN_RP_NAME", "Hubballi Smart Waste AI"),
                allowed_origins=allowed_origins,
            )
            app.config["WEBAUTHN_SERVICE"] = service
    return service

_monitoring_service_init_lock = threading.Lock()

def _monitoring_data_provider() -> dict:
    """
    Supplies domain snapshot to LiveMonitoringService.
    Safely degrades if database is not available.
    """
    try:
        reports = query_all("SELECT report_id, tracking_code, location, area, priority, status, created_at FROM garbage_reports WHERE status <> 'Resolved'") or []
    except Exception:
        reports = []

    try:
        drainage = query_all("SELECT drainage_id, data_label, location, area, severity, status, created_at FROM drainage_reports WHERE status <> 'Resolved'") or []
    except Exception:
        drainage = []

    try:
        bins = query_all("SELECT bin_code, location_name, area, fill_level_percent, status FROM smart_bins") or []
    except Exception:
        bins = []

    try:
        vehicles = query_all("SELECT vehicle_id, vehicle_number, driver_name, driver_phone, assigned_area, current_lat, current_lng, load_status_percent, vehicle_status, data_label FROM collection_vehicles") or []
    except Exception:
        vehicles = []

    return {
        "reports": reports,
        "drainage": drainage,
        "bins": bins,
        "vehicles": vehicles,
    }

def _get_live_monitoring_service() -> LiveMonitoringService:
    """Thread-safe lazy accessor for 24/7 Area-Wise Live Monitoring & Tracking Service."""
    service = app.config.get("LIVE_MONITORING_SERVICE")
    if service is not None:
        return service

    with _monitoring_service_init_lock:
        service = app.config.get("LIVE_MONITORING_SERVICE")
        if service is None:
            gps_service = _get_gps_service()
            enable_redis = bool(
                app.config.get("ENABLE_REDIS_MONITORING")
                or os.environ.get("ENABLE_REDIS_MONITORING", "").lower() in ("true", "1")
            )
            redis_url = app.config.get("REDIS_URL") or os.environ.get("REDIS_URL")
            store = create_monitoring_store(enable_redis=enable_redis, redis_url=redis_url)

            service = LiveMonitoringService(
                gps_service=gps_service,
                data_provider=_monitoring_data_provider,
                watchdog_interval_sec=30.0,
                store=store,
            )
            try:
                service.tick()
            except Exception as e:
                logger.warning(f"Initial monitoring tick skipped: {e}")

            # Start continuous background watchdog worker outside test environments
            if not app.config.get("TESTING") and os.environ.get("FLASK_ENV") != "test":
                try:
                    service.start_watchdog()
                except Exception as e:
                    logger.warning(f"Could not auto-start monitoring watchdog: {e}")

            app.config["LIVE_MONITORING_SERVICE"] = service
            logger.info("Initialized 24/7 Live Monitoring and Tracking Service.")
    return service

def _get_fleet_area_manager() -> FleetAreaManager:
    """Thread-safe accessor for Collection Fleet Area Manager."""
    mgr = app.config.get("FLEET_AREA_MANAGER")
    if mgr is None:
        mgr = fleet_area_manager
        app.config["FLEET_AREA_MANAGER"] = mgr
    return mgr

def _get_municipal_ops_service() -> MunicipalOperationsService:
    """Thread-safe accessor for Municipal Operations Service (Route Replay, RFID, Waste Quantity)."""
    service = app.config.get("MUNICIPAL_OPERATIONS_SERVICE")
    if service is None:
        service = get_municipal_operations_service()
        app.config["MUNICIPAL_OPERATIONS_SERVICE"] = service
    return service


def _get_vehicle_schedule_service() -> VehicleScheduleService:
    """Thread-safe accessor for Hubballi Garbage Vehicle Scheduling Service."""
    service = app.config.get("VEHICLE_SCHEDULE_SERVICE")
    if service is None:
        service = get_vehicle_schedule_service()
        app.config["VEHICLE_SCHEDULE_SERVICE"] = service
    return service

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

# ------------------------------------------------------------------------------
# DATABASE CONNECTION & PARAMETERIZED QUERY HELPERS
# (Configuration & isolation safeguards imported from database.db_config)
# ------------------------------------------------------------------------------


def get_db():
    cfg = get_db_config()
    return mysql.connector.connect(**build_mysql_connect_kwargs(cfg))


def execute_in_transaction(work_fn):
    """Executes `work_fn(dict_cursor)` atomically within a single database transaction."""
    conn = get_db()
    try:
        if not getattr(conn, "in_transaction", False) and hasattr(conn, "start_transaction"):
            conn.start_transaction()
        cur = conn.cursor(dictionary=True)
        try:
            result = work_fn(cur)
            conn.commit()
            return result
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()

def query_all(sql, params=()):
    conn = get_db()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()

def query_one(sql, params=()):
    conn = get_db()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, params)
        return cur.fetchone()
    finally:
        cur.close()
        conn.close()

def execute(sql, params=()):
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    finally:
        cur.close()
        conn.close()

def log_audit(action_name, target_entity, record_id=None, details=""):
    try:
        user_name = session.get("user", {}).get("username", "Guest / System")
        role = session.get("user", {}).get("role", "Public")
        ip = request.remote_addr or "127.0.0.1"
        execute(
            """INSERT INTO audit_logs (user_name, role, action_name, target_entity, record_id, details, ip_address)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (user_name, role, action_name, target_entity, record_id, details, ip)
        )
    except Exception as e:
        logger.warning(f"Could not write audit log: {e}")

# ------------------------------------------------------------------------------
# AUTHENTICATION, SESSION HARDENING, CSRF PROTECTION & ACCESS CONTROL
# ------------------------------------------------------------------------------
def _is_valid_session_user(user_obj) -> bool:
    return (
        isinstance(user_obj, dict)
        and isinstance(user_obj.get("user_id"), int)
        and isinstance(user_obj.get("username"), str)
        and bool(user_obj.get("username"))
        and isinstance(user_obj.get("role"), str)
        and bool(user_obj.get("role"))
    )


def _ensure_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not isinstance(token, str) or len(token) < 20:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


@app.context_processor
def inject_security_context():
    return {
        "csrf_token": _ensure_csrf_token,
        "demo_quick_login_enabled": bool(app.config.get("ENABLE_DEMO_QUICK_LOGIN", False)),
        "allow_admin_quick_login": bool(app.config.get("ALLOW_ADMIN_DEMO_QUICK_LOGIN", False)),
    }


def _establish_authenticated_session(
    user: dict,
    auth_method: str,
    password_verified: bool = False,
    admin_stepup: bool = False,
) -> None:
    """
    Regenerates Flask session state completely upon authentication to eliminate
    pre-login session fixation and rotate CSRF tokens.
    """
    session.clear()
    now_ts = time.time()
    session.permanent = True
    session["user"] = {
        "user_id": int(user["user_id"]),
        "username": str(user["username"]),
        "full_name": str(user["full_name"]),
        "role": str(user["role"]),
        "locality": str(user.get("locality") or "Hubballi"),
    }
    session["auth_method"] = auth_method
    session["auth_issued_at"] = now_ts
    session["last_activity_at"] = now_ts
    if password_verified:
        session["last_password_auth_at"] = now_ts
    if admin_stepup:
        session["admin_stepup_verified_at"] = now_ts
    session["_csrf_token"] = secrets.token_urlsafe(32)


@app.before_request
def enforce_session_expiry_and_csrf():
    if request.path.startswith("/static/"):
        return None

    # Headless device GPS/IoT ingestion, RFID scan simulation, and scale telemetry use direct payloads
    if (
        request.path == "/api/gps/v1"
        or request.path.startswith("/api/gps/v1/")
        or request.path == "/api/iot/v1"
        or request.path.startswith("/api/iot/v1/")
        or request.path == "/api/rfid/scan"
        or request.path == "/api/waste-quantity/record"
    ):
        return None

    # 1. Idle & absolute session expiration checks for logged-in sessions
    if "user" in session:
        if not _is_valid_session_user(session.get("user")):
            session.clear()
            if request.path.startswith("/api/"):
                return jsonify({"error": "INVALID_SESSION", "message": "Session state invalid. Please sign in."}), 401
            flash("Invalid session detected. Please sign in again.", "danger")
            return redirect(url_for("login"))

        now_ts = time.time()
        idle_limit = float(app.config.get("SESSION_IDLE_TIMEOUT_SECONDS", 1800))
        max_age = float(app.config.get("SESSION_MAX_AGE_SECONDS", 28800))
        last_activity = session.get("last_activity_at")
        issued_at = session.get("auth_issued_at")

        if (
            not isinstance(last_activity, (int, float))
            or not isinstance(issued_at, (int, float))
            or (now_ts - float(last_activity)) > idle_limit
            or (now_ts - float(issued_at)) > max_age
        ):
            expired_user = session.get("user", {}).get("username", "unknown")
            session.clear()
            logger.info("Expired Flask session cleared for '%s'.", expired_user)
            if request.path.startswith("/api/"):
                return jsonify({"error": "SESSION_EXPIRED", "message": "Session expired. Please sign in again."}), 401
            flash("Your session expired due to inactivity or lifetime limit. Please sign in again.", "warning")
            return redirect(url_for("login"))

        session["last_activity_at"] = now_ts

    # 2. CSRF protection on state-changing browser/session requests
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and app.config.get("WTF_CSRF_ENABLED", True):
        expected_csrf = session.get("_csrf_token")
        provided_csrf = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        if (
            not isinstance(expected_csrf, str)
            or not expected_csrf
            or not isinstance(provided_csrf, str)
            or not provided_csrf
            or not hmac.compare_digest(expected_csrf, provided_csrf)
        ):
            logger.warning("CSRF verification rejected %s %s", request.method, request.path)
            if request.path.startswith("/api/"):
                return jsonify({"error": "CSRF_INVALID", "message": "Missing or invalid CSRF security token."}), 403
            return "Forbidden: Missing or invalid CSRF security token.", 403

    return None


_PROTECTED_NO_CACHE_ENDPOINTS = frozenset({
    "dashboard",
    "staff_tasks",
    "admin_portal",
    "super_admin_dashboard",
    "waste_admin_dashboard",
    "field_ops_admin_dashboard",
    "fleet_admin_dashboard",
    "complaint_admin_dashboard",
    "admin_users_view",
    "admin_staff_view",
    "account_security",
    "rfid_verification_view",
    "waste_quantity_view",
    "login",
    "logout",
})


@app.after_request
def add_protected_no_cache_headers(response):
    """Prevent browser HTTP cache and BFCache exposure of protected dashboards and auth views."""
    if not request.path.startswith("/static/"):
        if _is_valid_session_user(session.get("user")) or request.endpoint in _PROTECTED_NO_CACHE_ENDPOINTS:
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
    return response


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not _is_valid_session_user(session.get("user")):
            if request.path.startswith("/api/"):
                return jsonify({"error": "AUTH_REQUIRED", "message": "Authentication required."}), 401
            flash("Please log in to access this feature.", "danger")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated_function


def role_required(*allowed_roles):
    """Enforce session authentication and explicit role membership (no admin wildcard)."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not _is_valid_session_user(session.get("user")):
                if request.path.startswith("/api/"):
                    return jsonify({"error": "AUTH_REQUIRED", "message": "Authentication required."}), 401
                flash("Authentication required.", "danger")
                return redirect(url_for("login"))
            user_role = session["user"].get("role")
            if not is_role_allowed(user_role, allowed_roles):
                if request.path.startswith("/api/"):
                    return jsonify({
                        "error": "FORBIDDEN_ROLE",
                        "message": f"Access restricted to {', '.join(allowed_roles)}.",
                    }), 403
                flash(f"Access restricted to {', '.join(allowed_roles)}.", "danger")
                return redirect(url_for("dashboard"))
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def permission_required(*required_permissions):
    """Enforce session authentication and explicit RBAC permission grants."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not _is_valid_session_user(session.get("user")):
                if request.path.startswith("/api/"):
                    return jsonify({"error": "AUTH_REQUIRED", "message": "Authentication required."}), 401
                flash("Authentication required.", "danger")
                return redirect(url_for("login"))
            user_role = session["user"].get("role")
            if not any(has_permission(user_role, perm) for perm in required_permissions):
                if request.path.startswith("/api/"):
                    return jsonify({
                        "error": "FORBIDDEN_PERMISSION",
                        "message": "You do not have permission to perform this action.",
                    }), 403
                flash("Access restricted: insufficient permissions for this department operation.", "danger")
                return redirect(url_for("dashboard"))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# ------------------------------------------------------------------------------
# HUBBALLI COORDINATE MAPPING HELPER (SYNCHRONIZED WITH 40-LOCALITY CATALOGUE)
# ------------------------------------------------------------------------------
HUBBALLI_LOCALITY_COORDS = {loc["name"]: (loc["lat"], loc["lng"]) for loc in HUBBALLI_LOCALITIES}
# Backward-compatible legacy aliases:
HUBBALLI_LOCALITY_COORDS.update({
    "Vidyanagar": (15.3687, 75.1226),
    "Old Hubli": (15.3420, 75.1430),
    "CBT Area": (15.3490, 75.1320),
    "CBT / City Bus Terminal": (15.3490, 75.1320),
})

def validate_hubballi_report_intake(area, location):
    """
    Validates citizen report intake strictly against approved Hubballi catalogue and Dharwad exclusions.
    
    Safety & Integrity Rules:
    1. Rejects blank or empty area and location.
    2. Rejects any locality or landmark that matches the Dharwad exclusion list.
    3. Validates area against the 40 approved Hubballi municipal localities (or recognized aliases).
    4. Rejects arbitrary uncatalogued free-text areas.
    5. Safely assigns catalogued reference coordinates. Never defaults unknown areas to Chennamma Circle.
    
    Returns:
        (is_valid: bool, error_msg: str or None, locality_meta: dict or None, coords: tuple or None)
    """
    area_clean = (area or "").strip()
    location_clean = (location or "").strip()

    # 1. Blank / empty validation
    if not area_clean:
        return (False, "Locality selection is required. Please choose an approved Hubballi locality.", None, None)

    if not location_clean or len(location_clean) < 3:
        return (False, "Specific street address or landmark in Hubballi is required (minimum 3 characters).", None, None)

    # 2. Dharwad exclusion check (Area and exact location, including Dharwad PINs/keywords)
    if _contains_dharwad_reference(area_clean):
        return (False, f"Rejected: '{area_clean}' is located in Dharwad municipal jurisdiction. This system is strictly scoped to Hubballi city only.", None, None)

    if _contains_dharwad_reference(location_clean):
        return (False, f"Rejected: Location '{location_clean}' refers to a Dharwad locality or PIN. This system is strictly scoped to Hubballi city only.", None, None)

    # 3. Match against approved Hubballi locality catalogue
    loc_meta = get_hubballi_locality(area_clean)
    if not loc_meta or loc_meta.get("city") != "Hubballi":
        return (False, f"Validation Error: '{area_clean}' is not an approved Hubballi locality in the municipal catalogue. Unverified free-text areas are rejected.", None, None)

    # 4. Coordinate safety: assign catalogue coordinates; never invent or default unknown to Chennamma Circle
    if "lat" in loc_meta and "lng" in loc_meta:
        coords = (float(loc_meta["lat"]), float(loc_meta["lng"]))
    else:
        coords = (None, None)

    return (True, None, loc_meta, coords)

# ------------------------------------------------------------------------------
# CORE DASHBOARD & HOMEPAGE
# ------------------------------------------------------------------------------
@app.route("/")
def dashboard():
    try:
        # Category breakdown query (normalize None/blank category safely)
        cat_counts = query_all("SELECT waste_category, COUNT(*) as n FROM garbage_reports GROUP BY waste_category") or []
        cat_dict = {}
        for row in cat_counts:
            cat_key = str(row.get("waste_category") or "").strip() or "Unclassified"
            cat_dict[cat_key] = cat_dict.get(cat_key, 0) + int(row.get("n") or 0)

        rep_res = query_all("SELECT COUNT(*) AS n FROM garbage_reports")
        reports_count = int(rep_res[0]["n"] or 0) if rep_res else 0
        open_res = query_all("SELECT COUNT(*) AS n FROM garbage_reports WHERE status <> 'Resolved'")
        open_count = int(open_res[0]["n"] or 0) if open_res else 0
        resolved_count = max(0, reports_count - open_count)
        bin_res = query_all("SELECT COUNT(*) AS n FROM smart_bins")
        bins_count = int(bin_res[0]["n"] or 0) if bin_res else 0
        veh_res = query_all("SELECT COUNT(*) AS n FROM collection_vehicles")
        vehicles_count = int(veh_res[0]["n"] or 0) if veh_res else 0
        tree_res = query_all("SELECT COUNT(*) AS n FROM green_spaces")
        trees_count = int(tree_res[0]["n"] or 0) if tree_res else 0

        stats = {
            "reports": reports_count,
            "open": open_count,
            "resolved": resolved_count,
            "bins": bins_count,
            "vehicles": vehicles_count,
            "trees": trees_count,
            "categories": cat_dict
        }

        recent = query_all("""SELECT report_id, tracking_code, location, area, waste_category, priority, status, created_at
                              FROM garbage_reports ORDER BY created_at DESC LIMIT 6""") or []
        is_staff_or_admin = _is_verified_staff_or_admin()
        recent = [
            _sanitize_public_report_row(r, is_staff_or_admin=is_staff_or_admin, include_absent_name=False)
            for r in recent
            if is_hubballi_complaint_eligible(r)
        ]

        hotspot_rows = query_all(
            """SELECT report_id, tracking_code, location, area, latitude, longitude,
                      waste_category, priority, status, created_at
               FROM garbage_reports"""
        ) or []
        eligible_hotspot_rows = [r for r in hotspot_rows if is_hubballi_complaint_eligible(r)]
        urgent_high_count = sum(
            1
            for r in eligible_hotspot_rows
            if not is_resolved_status(r.get("status"))
            and normalize_priority(r.get("priority")) in ("Urgent", "High")
        )
        all_hotspots = compute_hotspot_scores(eligible_hotspot_rows)
        hotspots = all_hotspots[:5]
        hotspot_tier_counts = {
            "Critical": sum(1 for h in all_hotspots if h["classification"] == "Critical"),
            "High": sum(1 for h in all_hotspots if h["classification"] == "High"),
            "Moderate": sum(1 for h in all_hotspots if h["classification"] == "Moderate"),
            "Low": sum(1 for h in all_hotspots if h["classification"] == "Low"),
        }
        critical_hotspots_count = hotspot_tier_counts["Critical"]

        # Cleanup Tasks metrics
        cleanup_stats = {"total": 0, "completed": 0, "pending": 0, "rate_percent": 0.0}
        try:
            cleanup_rows = query_all("SELECT status, COUNT(*) as n FROM cleanup_tasks GROUP BY status") or []
            cleanup_dict = {r["status"]: r["n"] for r in cleanup_rows}
            c_total = sum(cleanup_dict.values())
            c_comp = cleanup_dict.get("Completed", 0) + cleanup_dict.get("Verified", 0)
            c_pend = c_total - c_comp
            c_rate = round((c_comp / c_total * 100.0), 1) if c_total > 0 else 0.0
            cleanup_stats = {
                "total": c_total,
                "completed": c_comp,
                "pending": c_pend,
                "rate_percent": c_rate
            }
        except Exception:
            pass

        # Municipal Operations Service (Route Replay, RFID, Waste Quantity)
        mops = _get_municipal_ops_service()
        rfid_summary = mops.get_rfid_summary()
        waste_summary = mops.get_waste_quantity_summary("daily")

        # 24/7 Live Monitoring integration
        monitoring_summary = {}
        alerts = []
        try:
            monitoring = _get_live_monitoring_service()
            monitoring.tick()
            monitoring_summary = monitoring.get_dashboard_summary()
            alerts = monitoring.get_alerts(status_filter="Active")[:5]
        except Exception:
            pass

        command_centre = mops.get_command_centre_summary(
            db_stats=stats,
            monitoring_summary=monitoring_summary
        )

        user_locality = str((session.get("user") or {}).get("locality") or "Vidyanagar").strip()
        sched_svc = _get_vehicle_schedule_service()
        resolved_dash_locality = "Vidyanagar"
        if not is_dharwad_locality(user_locality) and "dharwad" not in user_locality.lower():
            if get_hubballi_locality(user_locality):
                resolved_dash_locality = user_locality
            else:
                low_u = user_locality.lower()
                for loc_obj in HUBBALLI_LOCALITIES:
                    if loc_obj["name"].lower() in low_u or any(a.lower() in low_u for a in loc_obj.get("aliases", [])):
                        resolved_dash_locality = loc_obj["name"]
                        break
        try:
            citizen_schedule = sched_svc.get_citizen_locality_schedule(
                locality=resolved_dash_locality,
                gps_service=_get_gps_service(),
            )
        except ValueError:
            citizen_schedule = sched_svc.get_citizen_locality_schedule(
                locality="Vidyanagar",
                gps_service=_get_gps_service(),
            )

        is_authenticated = _is_valid_session_user(session.get("user"))
        login_context = {
            "webauthn_rp_id": _get_webauthn_service().rp_id,
            "captcha_svg": "",
            "captcha_id": "",
            "rate_limited": False,
            "retry_after": 0,
        }
        if not is_authenticated:
            cap = generate_login_captcha()
            client_ip = get_client_ip(request)
            is_limited, retry_after, _ = (False, 0, "")
            if app.config.get("LOGIN_RATE_LIMIT_ENABLED", True):
                is_limited, retry_after, _ = login_rate_limiter.is_rate_limited(ip=client_ip)
            login_context = {
                "webauthn_rp_id": _get_webauthn_service().rp_id,
                "captcha_svg": cap["svg"],
                "captcha_id": cap["id"],
                "rate_limited": is_limited,
                "retry_after": retry_after,
            }

        return render_template(
            "dashboard.html",
            stats=stats,
            recent=recent,
            hotspots=hotspots,
            critical_hotspots_count=critical_hotspots_count,
            hotspot_tier_counts=hotspot_tier_counts,
            urgent_high_count=urgent_high_count,
            cleanup_stats=cleanup_stats,
            rfid_summary=rfid_summary,
            waste_summary=waste_summary,
            command_centre=command_centre,
            alerts=alerts,
            citizen_schedule=citizen_schedule,
            is_authenticated=is_authenticated,
            **login_context,
        )
    except Error as e:
        logger.error("Database error on dashboard: %s", e, exc_info=True)
        return _sanitized_database_error_response()

# ------------------------------------------------------------------------------
MIN_COMPLAINT_DESCRIPTION_CHARS = 5


def validate_complaint_description(raw_description) -> tuple[bool, str | None, str]:
    """
    Validate citizen complaint descriptions after outer whitespace trimming.
    Rejects empty, whitespace-only (spaces/tabs/newlines), and descriptions with
    fewer than 5 meaningful (non-whitespace) characters without silently modifying
    legitimate description content.
    """
    trimmed = "" if raw_description is None else str(raw_description).strip()
    if not trimmed:
        return (
            False,
            f"Description is required and must be at least {MIN_COMPLAINT_DESCRIPTION_CHARS} meaningful characters (cannot be empty or whitespace-only).",
            "",
        )
    meaningful_chars = re.sub(r"\s+", "", trimmed)
    if len(trimmed) < MIN_COMPLAINT_DESCRIPTION_CHARS or len(meaningful_chars) < MIN_COMPLAINT_DESCRIPTION_CHARS:
        return (
            False,
            f"Description is too short: please provide at least {MIN_COMPLAINT_DESCRIPTION_CHARS} meaningful characters (spaces and tabs do not count).",
            trimmed,
        )
    return (True, None, trimmed)


# ------------------------------------------------------------------------------
# CITIZEN COMPLAINT REGISTRATION & AI HELPER
# ------------------------------------------------------------------------------
@app.route("/report", methods=["GET", "POST"])
def submit_report():
    if request.method == "POST":
        reporter_name = request.form.get("reporter_name", "Anonymous Citizen").strip()
        location = request.form.get("location", "").strip()
        area = request.form.get("area", "").strip()
        raw_description = request.form.get("description", "")
        waste_category = request.form.get("waste_category", "Unclassified")
        priority = request.form.get("priority", "Medium")

        # 1. Strict Hubballi Locality Intake & Dharwad Exclusion Validation
        is_valid, err_msg, loc_meta, coords = validate_hubballi_report_intake(area, location)
        if not is_valid:
            flash(err_msg, "danger")
            return render_template("report_form.html", localities=HUBBALLI_LOCALITIES, form_data=request.form), 400

        # 2. Enforce meaningful complaint description before ML inference or DB insert
        desc_valid, desc_err, description = validate_complaint_description(raw_description)
        if not desc_valid:
            flash(desc_err, "danger")
            return render_template("report_form.html", localities=HUBBALLI_LOCALITIES, form_data=request.form), 400

        # Canonicalize locality name from catalogue
        canonical_area = loc_meta["name"]
        lat, lng = coords

        # Model 1 & 2: Real-time ML Inferences (Logistic Regression + Random Forest)
        cat_inference = predict_category(description)
        pri_inference = predict_priority(description, category=waste_category)

        cat_conf = cat_inference["category_confidence"]
        pri_conf = pri_inference["priority_confidence"]

        # Component 4: Duplicate Complaint Detection (TF-IDF + Cosine Similarity + Distance)
        active_reports = query_all("""SELECT report_id, tracking_code, latitude, longitude, description 
                                      FROM garbage_reports 
                                      WHERE status <> 'Resolved' AND description IS NOT NULL""")
        dup_result = detect_duplicate_complaint(description, lat, lng, active_reports)
        duplicate_of_id = dup_result["original_report_id"] if dup_result["is_duplicate"] else None
        duplicate_score = dup_result["similarity_score"] if dup_result["is_duplicate"] else None

        # Handle optional photograph upload (Phase 5: MobileNetV2 Deep Learning Classification)
        image_relative_path = None
        img_classification = None
        if "garbage_image" in request.files:
            file = request.files["garbage_image"]
            if file and allowed_file(file.filename):
                safe_name = f"report_{uuid.uuid4().hex[:8]}_{secure_filename(file.filename)}"
                file_dest = os.path.join(UPLOAD_FOLDER, safe_name)
                file.save(file_dest)
                image_relative_path = f"uploads/{safe_name}"

                # Run MobileNetV2 image classifier
                try:
                    img_classification = classify_waste_image(file_dest)
                    logger.info(f"Image classification for {safe_name}: {img_classification.get('predicted_category')} ({img_classification.get('confidence')}%)")
                except Exception as e:
                    logger.warning(f"Image classification failed on submission: {e}")

        # If user left category as Unclassified, auto-populate:
        # Prioritize MobileNetV2 Image Classification if photo uploaded, else fallback to NLP text classifier
        if waste_category == "Unclassified":
            if img_classification and img_classification.get("success") and img_classification["predicted_category"] != "Unclassified":
                waste_category = img_classification["predicted_category"]
                cat_conf = img_classification["confidence"]
            elif cat_inference["waste_category"] != "Unclassified":
                waste_category = cat_inference["waste_category"]

        # Generate unique non-predictable municipal tracking code & bind to submitter session
        tracking_code = f"HBL-2026-{secrets.token_hex(3).upper()}"

        report_id = execute(
            """INSERT INTO garbage_reports
               (tracking_code, reporter_name, location, area, latitude, longitude,
                waste_category, description, image_path, priority, status, data_label,
                category_confidence, priority_confidence, duplicate_of_report_id, duplicate_similarity_score)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'Reported', 'Citizen Submission (Provisional Locality Coordinates)',
                       %s, %s, %s, %s)""",
            (tracking_code, reporter_name, location, canonical_area, lat, lng,
             waste_category, description, image_relative_path, priority,
             cat_conf, pri_conf, duplicate_of_id, duplicate_score)
        )
        _record_owned_tracking_code(tracking_code)

        log_audit("FILE_COMPLAINT", "garbage_reports", report_id, f"Filed complaint {tracking_code} in {canonical_area}")

        if dup_result["is_duplicate"]:
            log_audit("DUPLICATE_FLAGGED", "garbage_reports", report_id, dup_result["message"])
            flash(f"Complaint registered (#{tracking_code})! Note: {dup_result['message']}", "warning")
        else:
            flash(f"Complaint submitted successfully! Your tracking code is: {tracking_code}", "success")

        return redirect(url_for("public_track", code=tracking_code))

    return render_template("report_form.html", localities=HUBBALLI_LOCALITIES)

# Keep legacy /reports route working without breaking
@app.route("/reports", methods=["GET", "POST"])
def reports():
    return submit_report()

# ------------------------------------------------------------------------------
# TRACKING-ID FORMAT VALIDATION & ENUMERATION PROTECTION (PHASE 1 — ISSUE 3)
# ------------------------------------------------------------------------------
_TRACKING_CODE_PATTERNS = {
    "HBL": re.compile(r"^HBL-\d{4}-[A-Z0-9]{3,16}$"),
    "DRN": re.compile(r"^DRN-\d{4}-[A-Z0-9]{3,16}$"),
}
_GENERIC_TRACKING_UNAVAILABLE_MSG = (
    "No accessible complaint found matching this tracking reference."
)


def _validate_tracking_code(raw_code: str, expected_prefix: str | None = None) -> tuple[bool, str, str | None, str | None]:
    """
    Strictly validates HBL / DRN tracking IDs before any database lookup.
    Rejects numeric-only IDs, malformed strings, and unsupported prefixes.
    Returns (is_valid, normalized_code, prefix, error_message).
    """
    cleaned = (raw_code or "").strip()
    if not cleaned:
        return False, "", None, "Tracking code is required."
    if cleaned.isdigit():
        return (
            False,
            cleaned,
            None,
            "Invalid tracking ID format. Numeric complaint IDs are not permitted; use HBL-YYYY-XXXXXX or DRN-YYYY-XXXXXX.",
        )

    normalized = cleaned.upper()
    matched_prefix = None
    for prefix, pattern in _TRACKING_CODE_PATTERNS.items():
        if pattern.fullmatch(normalized):
            matched_prefix = prefix
            break

    if not matched_prefix:
        return (
            False,
            cleaned,
            None,
            "Invalid tracking ID format. Expected HBL-YYYY-XXXXXX or DRN-YYYY-XXXXXX.",
        )
    if expected_prefix and matched_prefix != expected_prefix:
        return (
            False,
            cleaned,
            None,
            f"Invalid tracking ID prefix. Expected a {expected_prefix}-YYYY-XXXXXX tracking reference.",
        )
    return True, normalized, matched_prefix, None


def _record_owned_tracking_code(tracking_code: str) -> None:
    """Binds a newly submitted complaint tracking code to the current session."""
    normalized = (tracking_code or "").strip().upper()
    if not normalized:
        return
    owned = [c.upper() for c in session.get("owned_tracking_codes", []) if isinstance(c, str)]
    if normalized not in owned:
        owned.append(normalized)
    if len(owned) > 50:
        owned = owned[-50:]
    session["owned_tracking_codes"] = owned
    session.modified = True


def _is_verified_staff_or_admin() -> bool:
    """Return True only when the active session belongs to complaint/field staff or admin."""
    user = session.get("user")
    return bool(
        user
        and _is_valid_session_user(user)
        and (
            user.get("role") == ROLE_STAFF
            or has_permission(user.get("role"), "complaints:view_all")
            or has_permission(user.get("role"), "tasks:view_all")
        )
    )


def _can_view_driver_contact() -> bool:
    """Return True only when the active session may view unmasked fleet driver contact details."""
    user = session.get("user")
    return bool(
        user
        and _is_valid_session_user(user)
        and (
            user.get("role") == ROLE_STAFF
            or has_permission(user.get("role"), "fleet:view_vehicles")
            or has_permission(user.get("role"), "tasks:view_all")
        )
    )


def mask_reporter_name(name) -> str:
    """
    Mask personal reporter names on public and unauthorized surfaces while staying
    idempotent across re-serialization.
    """
    if name is None:
        return "Anonymous Citizen"
    text = str(name).strip()
    if not text:
        return "Anonymous Citizen"

    masked_tokens = []
    for token in text.split():
        if len(token) <= 1:
            masked_tokens.append("*")
        elif "*" in token and all(ch == "*" for ch in token[1:]):
            masked_tokens.append(token)
        else:
            masked_tokens.append(f"{token[0]}{'*' * (len(token) - 1)}")
    return " ".join(masked_tokens)


def _sanitize_public_report_row(row, is_staff_or_admin=None, include_absent_name=True):
    """
    Remove private reporter_contact fields and mask reporter_name unless the
    caller is a verified staff or admin session.
    """
    if row is None:
        return None
    sanitized = dict(row)
    sanitized.pop("reporter_contact", None)
    authorized = _is_verified_staff_or_admin() if is_staff_or_admin is None else bool(is_staff_or_admin)
    if not authorized:
        if "reporter_name" in sanitized or include_absent_name:
            sanitized["reporter_name"] = mask_reporter_name(sanitized.get("reporter_name"))
    return sanitized


def _is_report_owner(tracking_code: str | None) -> bool:
    """Return True only when the active session owns tracking_code via complaint submission."""
    normalized = (tracking_code or "").strip().upper()
    if not normalized:
        return False
    owned = {c.upper() for c in session.get("owned_tracking_codes", []) if isinstance(c, str)}
    return normalized in owned


def _is_authorized_for_tracking_code(normalized_code: str) -> bool:
    """
    Permits complaint status lookup only for verified staff/admin users
    or the originating session that filed the complaint.
    """
    if _is_verified_staff_or_admin():
        return True
    return _is_report_owner(normalized_code)


# ------------------------------------------------------------------------------
# PUBLIC 5-STAGE COMPLAINT TRACKING & FEEDBACK
# ------------------------------------------------------------------------------
@app.route("/track")
def public_track():
    code = request.args.get("code", "").strip()
    report = None
    cleanup_task = None
    assigned_staff_name = None
    duplicate_original = None
    lookup_error = None

    if code:
        is_valid, normalized_code, prefix, err_msg = _validate_tracking_code(code)
        if not is_valid:
            return render_template(
                "track_complaint.html",
                search_code=code,
                report=None,
                cleanup_task=None,
                assigned_staff_name=None,
                duplicate_original=None,
                lookup_error=err_msg,
                invalid_format=True,
            ), 400

        # Route valid drainage reference numbers to dedicated drainage tracker
        if prefix == "DRN":
            return redirect(url_for("drainage_view", track=normalized_code))

        # Prevent cross-user enumeration before querying the database
        if not _is_authorized_for_tracking_code(normalized_code):
            return render_template(
                "track_complaint.html",
                search_code=normalized_code,
                report=None,
                cleanup_task=None,
                assigned_staff_name=None,
                duplicate_original=None,
                lookup_error=_GENERIC_TRACKING_UNAVAILABLE_MSG,
                invalid_format=False,
            ), 404

        try:
            report = query_one("SELECT * FROM garbage_reports WHERE tracking_code = %s", (normalized_code,))
            if report:
                report = _sanitize_public_report_row(report)
                cleanup_task = query_one(
                    "SELECT * FROM cleanup_tasks WHERE report_id = %s ORDER BY task_id DESC LIMIT 1",
                    (report["report_id"],),
                )
                if report.get("assigned_staff_id"):
                    staff = query_one("SELECT full_name FROM users WHERE user_id = %s", (report["assigned_staff_id"],))
                    if staff:
                        assigned_staff_name = staff["full_name"]
                if report.get("duplicate_of_report_id"):
                    duplicate_original = query_one(
                        "SELECT report_id, tracking_code, location FROM garbage_reports WHERE report_id = %s",
                        (report["duplicate_of_report_id"],),
                    )
        except Exception as exc:
            logger.error("Complaint tracking lookup error for %s: %s", normalized_code, exc)
            return render_template(
                "track_complaint.html",
                search_code=normalized_code,
                report=None,
                cleanup_task=None,
                assigned_staff_name=None,
                duplicate_original=None,
                lookup_error="Complaint tracking service is temporarily unavailable.",
                invalid_format=False,
            ), 503

        if not report:
            return render_template(
                "track_complaint.html",
                search_code=normalized_code,
                report=None,
                cleanup_task=None,
                assigned_staff_name=None,
                duplicate_original=None,
                lookup_error=_GENERIC_TRACKING_UNAVAILABLE_MSG,
                invalid_format=False,
            ), 404

    return render_template(
        "track_complaint.html",
        search_code=code,
        report=report,
        cleanup_task=cleanup_task,
        assigned_staff_name=assigned_staff_name,
        duplicate_original=duplicate_original,
        lookup_error=lookup_error,
        invalid_format=False,
        can_submit_feedback=bool(report and _is_report_owner(report.get("tracking_code"))),
    )


def _parse_feedback_rating(raw_rating) -> tuple[bool, int | None, str | None]:
    """
    Parse and validate citizen feedback rating strictly as an integer in 1..5.
    Rejects missing, empty, non-numeric, float, and out-of-range ratings.
    """
    text = "" if raw_rating is None else str(raw_rating).strip()
    if not text:
        return False, None, "Feedback rating is required and must be a whole number between 1 and 5."
    if not re.fullmatch(r"[+-]?\d+", text):
        return False, None, "Invalid feedback rating. Please provide a whole number between 1 and 5."
    value = int(text)
    if value < 1 or value > 5:
        return False, None, "Feedback rating must be between 1 and 5."
    return True, value, None


def _render_feedback_error(message: str, status_code: int, search_code: str = ""):
    """Render sanitized feedback error state using track_complaint.html."""
    flash(message, "danger")
    return (
        render_template(
            "track_complaint.html",
            search_code=search_code,
            report=None,
            cleanup_task=None,
            assigned_staff_name=None,
            duplicate_original=None,
            lookup_error=message,
            invalid_format=(status_code == 400),
            can_submit_feedback=False,
        ),
        status_code,
    )


@app.route("/feedback/<int:report_id>", methods=["POST"])
def submit_feedback(report_id):
    rating_ok, rating, rating_err = _parse_feedback_rating(request.form.get("rating"))
    if not rating_ok:
        return _render_feedback_error(rating_err, 400)

    if report_id <= 0:
        return _render_feedback_error("No accessible complaint found for feedback submission.", 404)

    try:
        report = query_one(
            "SELECT report_id, tracking_code, status FROM garbage_reports WHERE report_id = %s",
            (report_id,),
        )
    except Exception as exc:
        logger.error("Feedback lookup failed for report_id=%s: %s", report_id, exc)
        return _render_feedback_error("Complaint feedback service is temporarily unavailable.", 503)

    if not report:
        return _render_feedback_error("No accessible complaint found for feedback submission.", 404)

    t_code = (report.get("tracking_code") or "").strip().upper()
    if not _is_report_owner(t_code):
        logger.warning("Unauthorized feedback submission blocked for report_id=%s", report_id)
        return _render_feedback_error("You are not authorized to submit feedback for this complaint.", 403)

    if (report.get("status") or "").strip() != "Resolved":
        return _render_feedback_error(
            "Feedback can only be submitted after the complaint has been marked Resolved.",
            400,
            search_code=t_code,
        )

    comments = (request.form.get("comments") or "").strip()[:1000]
    citizen_name = (session.get("user", {}).get("full_name") or "").strip() or "Anonymous Citizen"

    try:
        execute(
            """INSERT INTO complaint_feedback (report_id, citizen_name, rating, comments)
               VALUES (%s, %s, %s, %s)""",
            (report_id, citizen_name, rating, comments),
        )
        log_audit("SUBMIT_FEEDBACK", "complaint_feedback", report_id, f"Rating {rating}/5 submitted")
    except Exception as exc:
        logger.error("Feedback insert failed for report_id=%s: %s", report_id, exc)
        return _render_feedback_error("Could not save complaint feedback right now. Please try again later.", 503)

    flash("Thank you for your feedback! It helps HDMC improve city cleanliness services.", "success")
    return redirect(url_for("public_track", code=t_code))

# ------------------------------------------------------------------------------
# HDMC ADMINISTRATOR PORTAL & DISPATCH CONTROL
# ------------------------------------------------------------------------------
@app.route("/admin/portal")
@permission_required("dashboard:legacy_admin")
def admin_portal():
    pending_reports = query_all("""SELECT * FROM garbage_reports 
                                   WHERE status <> 'Resolved' 
                                   ORDER BY FIELD(priority, 'Urgent', 'High', 'Medium', 'Low'), created_at DESC""")
    staff_list = query_all("SELECT user_id, full_name, locality FROM users WHERE role = 'staff'")
    audit_logs = query_all("SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT 15")

    admin_passkeys = []
    all_passkeys = []
    try:
        wa_svc = _get_webauthn_service()
        admin_uid = int(session["user"]["user_id"])
        actor_role = str(session["user"].get("role") or "")
        admin_passkeys = wa_svc.list_user_credentials(admin_uid)
        if actor_role == ROLE_LEGACY_ADMIN:
            all_passkeys = wa_svc.list_all_credentials_for_admin(actor_role)
    except Exception as exc:
        logger.warning("Could not load WebAuthn passkeys on admin portal: %s", exc)

    now_ts = time.time()
    stepup_ts = session.get("admin_stepup_verified_at")
    admin_stepup_active = isinstance(stepup_ts, (int, float)) and (now_ts - float(stepup_ts)) <= 180

    return render_template(
        "admin_portal.html",
        pending_reports=pending_reports,
        staff_list=staff_list,
        audit_logs=audit_logs,
        admin_passkeys=admin_passkeys,
        all_passkeys=all_passkeys,
        admin_stepup_active=admin_stepup_active,
        webauthn_rp_id=_get_webauthn_service().rp_id,
    )

def _complaint_redirect_target() -> str:
    """Return complaint-admin dashboard when triggered from /admin/complaints, preserving legacy admin_portal default."""
    next_target = (request.form.get("next") or "").strip().lower()
    if next_target == "complaints" or "/admin/complaints" in (request.referrer or ""):
        if session.get("user", {}).get("role") in (ROLE_COMPLAINT_ADMIN, ROLE_SUPER_ADMIN):
            return url_for("complaint_admin_dashboard")
    return url_for("admin_portal")


@app.route("/admin/verify/<int:report_id>", methods=["POST"])
@permission_required("complaints:verify")
def admin_verify_complaint(report_id):
    admin_name = session["user"].get("full_name", "HDMC Officer")
    execute("UPDATE garbage_reports SET status = 'Under Review', verified_by = %s WHERE report_id = %s",
            (admin_name, report_id))
    log_audit("VERIFY_COMPLAINT", "garbage_reports", report_id, f"Verified by {admin_name}")
    flash(f"Complaint #{report_id} verified by HDMC administration.", "success")
    return redirect(_complaint_redirect_target())

@app.route("/admin/assign/<int:report_id>", methods=["POST"])
@permission_required("complaints:assign")
def admin_assign_task(report_id):
    staff_id = request.form.get("staff_id")
    if not staff_id:
        flash("Please select a cleaning staff supervisor.", "danger")
        return redirect(_complaint_redirect_target())

    staff = query_one("SELECT full_name FROM users WHERE user_id = %s", (int(staff_id),))
    staff_name = staff["full_name"] if staff else "Staff"

    execute("UPDATE garbage_reports SET status = 'Cleaning Assigned', assigned_staff_id = %s WHERE report_id = %s",
            (int(staff_id), report_id))

    # Create cleanup task work order
    execute(
        """INSERT INTO cleanup_tasks (report_id, assigned_staff_id, status)
           VALUES (%s, %s, 'Assigned')""",
        (report_id, int(staff_id))
    )

    log_audit("ASSIGN_TASK", "cleanup_tasks", report_id, f"Assigned to {staff_name}")
    flash(f"Complaint #{report_id} successfully assigned to {staff_name}.", "success")
    return redirect(_complaint_redirect_target())

@app.route("/admin/backup", methods=["POST"])
@permission_required("backup:trigger")
def trigger_backup():
    try:
        backup_file = backup_database()
        try:
            log_audit("DATABASE_BACKUP", "system", None, f"Backup created: {os.path.basename(backup_file)}")
        except Exception as audit_err:
            logger.warning("Could not log database backup audit: %s", audit_err)
        flash(f"Database backup created successfully: {os.path.basename(backup_file)}", "success")
    except DatabaseBackupError as e:
        logger.error("Database backup operation failed: %s", e)
        flash(f"Backup failed: {e}", "danger")
    except (mysql.connector.Error, DatabaseConfigurationError) as e:
        logger.error("Database backup failed due to database connectivity issue: %s", e)
        flash("Backup failed: The municipal database service is currently unreachable.", "danger")
    except Exception as e:
        logger.error("Unexpected error during database backup: %s", e, exc_info=True)
        flash("Backup failed: An internal system error occurred while generating the backup file.", "danger")
    return redirect(url_for("admin_portal"))

@app.route("/admin/export-csv")
@permission_required("complaints:export_csv")
def export_reports_csv():
    reports = query_all("SELECT * FROM garbage_reports ORDER BY created_at DESC")
    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(["Report ID", "Tracking Code", "Reporter", "Location", "Area", "Category", "Priority", "Status", "Date"])
    for r in reports:
        cw.writerow([r["report_id"], r["tracking_code"], r["reporter_name"], r["location"], r["area"],
                     r["waste_category"], r["priority"], r["status"], r["created_at"]])
    
    output = si.getvalue()
    log_audit("EXPORT_CSV", "garbage_reports", None, "Exported complaints to CSV")
    return Response(
        output,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=hubli_garbage_reports.csv"}
    )


# ------------------------------------------------------------------------------
# DEPARTMENT-WISE ADMIN DASHBOARDS (PHASE 3)
# ------------------------------------------------------------------------------
_ALLOWED_ANALYTICS_PERIODS = ("daily", "weekly", "monthly")


def _validate_analytics_period(raw_period, default: str = "daily") -> str:
    """Strictly validate analytics/reporting period; raise ValueError instead of silent fallback."""
    if raw_period is None:
        return default
    if not isinstance(raw_period, str) or not raw_period.strip():
        raise ValueError("Unsupported reporting period. Allowed values: daily, weekly, monthly.")
    cleaned = raw_period.strip().lower()
    if cleaned not in _ALLOWED_ANALYTICS_PERIODS:
        raise ValueError(
            f"Unsupported reporting period '{raw_period.strip()}'. Allowed values: daily, weekly, monthly."
        )
    return cleaned


def _sanitize_smart_bins(raw_bins):
    """
    Exclude Dharwad smart-bin records and normalize fill_level_percent via safe_bin_fill_percent
    so non-numeric or NULL values never crash template comparisons or analytics counts.
    """
    if raw_bins is None:
        return None
    cleaned = []
    for b in raw_bins:
        b_dict = dict(b)
        if not is_hubballi_complaint_eligible(b_dict):
            continue
        b_dict["fill_level_percent"] = safe_bin_fill_percent(b_dict.get("fill_level_percent"))
        cleaned.append(b_dict)
    return cleaned


def _sanitize_vehicle_rows_hubballi(raw_vehicles):
    """
    Exclude Dharwad vehicle records (by assigned_area or current_lat/current_lng) and
    normalize load_status_percent so NULL or malformed values never render raw 'None' in UI/JS.
    """
    if raw_vehicles is None:
        return None
    cleaned = []
    for v in raw_vehicles:
        v_dict = dict(v)
        geo_probe = dict(v_dict)
        if geo_probe.get("latitude") is None and v_dict.get("current_lat") is not None:
            geo_probe["latitude"] = v_dict.get("current_lat")
        if geo_probe.get("longitude") is None and v_dict.get("current_lng") is not None:
            geo_probe["longitude"] = v_dict.get("current_lng")
        if not is_hubballi_complaint_eligible(geo_probe):
            continue
        v_dict["load_status_percent"] = safe_bin_fill_percent(v_dict.get("load_status_percent"))
        cleaned.append(v_dict)
    return cleaned


def _aggregate_safe_counts(rows, key_field: str, fallback_key: str):
    """Aggregate SQL GROUP BY count rows safely while normalizing NULL/blank keys."""
    if rows is None:
        return None
    counts = {}
    for row in rows:
        label = str(row.get(key_field) or "").strip() or fallback_key
        counts[label] = counts.get(label, 0) + int(row.get("count") or 0)
    return counts


def _safe_dashboard_query_all(sql: str, params=()):
    """Run a read-only dashboard query, returning None on DB failure so UI shows 'Data unavailable'."""
    try:
        rows = query_all(sql, params)
        return list(rows) if rows is not None else []
    except Exception as exc:
        logger.warning("Dashboard query unavailable (%s): %s", sql.split()[0], exc)
        return None


@app.route("/admin/super")
@permission_required("dashboard:super")
def super_admin_dashboard():
    """Super Admin cross-department governance overview (read-only user/audit summary)."""
    role_rows = _safe_dashboard_query_all(
        "SELECT role, COUNT(*) AS count FROM users GROUP BY role ORDER BY role"
    )
    report_status_rows = _safe_dashboard_query_all(
        "SELECT status, COUNT(*) AS count FROM garbage_reports GROUP BY status"
    )
    drainage_status_rows = _safe_dashboard_query_all(
        "SELECT status, COUNT(*) AS count FROM drainage_reports GROUP BY status"
    )
    task_status_rows = _safe_dashboard_query_all(
        "SELECT status, COUNT(*) AS count FROM cleanup_tasks GROUP BY status"
    )
    audit_logs = _safe_dashboard_query_all(
        "SELECT created_at, user_name, role, action_name, details FROM audit_logs ORDER BY created_at DESC LIMIT 15"
    )

    role_counts = _aggregate_safe_counts(role_rows, "role", "unknown")
    total_users = sum(role_counts.values()) if role_counts is not None else None
    report_counts = _aggregate_safe_counts(report_status_rows, "status", "Unknown")
    drainage_counts = _aggregate_safe_counts(drainage_status_rows, "status", "Unknown")
    task_counts = _aggregate_safe_counts(task_status_rows, "status", "Unknown")

    mops = _get_municipal_ops_service()
    monitoring = _get_live_monitoring_service()
    fleet_mgr = _get_fleet_area_manager()

    return render_template(
        "admin_super.html",
        role_counts=role_counts,
        total_users=total_users,
        report_counts=report_counts,
        drainage_counts=drainage_counts,
        task_counts=task_counts,
        audit_logs=audit_logs,
        rfid_summary=mops.get_rfid_summary(),
        waste_summary=mops.get_waste_quantity_summary("daily"),
        monitoring_summary=monitoring.get_dashboard_summary(),
        pending_fleet_areas_count=len(fleet_mgr.get_pending_areas()),
        cctv_status=_get_cctv_service().get_pipeline_status(),
    )


@app.route("/admin/waste")
@permission_required("dashboard:waste")
def waste_admin_dashboard():
    """Waste Management department dashboard (Smart Bins, RFID, Weighbridge, Segregation)."""
    raw_bins = _safe_dashboard_query_all(
        "SELECT bin_code, location_name, area, capacity_liters, fill_level_percent, status, waste_type, data_label "
        "FROM smart_bins ORDER BY fill_level_percent DESC"
    )
    bins = _sanitize_smart_bins(raw_bins)
    category_rows = _safe_dashboard_query_all(
        "SELECT waste_category, COUNT(*) AS count FROM garbage_reports GROUP BY waste_category"
    )
    raw_green_spaces = _safe_dashboard_query_all(
        "SELECT site_name, area, activity, trees_planned, trees_planted, maintenance_status "
        "FROM green_spaces ORDER BY green_id DESC LIMIT 10"
    )
    green_spaces = (
        [dict(g) for g in raw_green_spaces if is_hubballi_complaint_eligible(g)]
        if raw_green_spaces is not None
        else None
    )

    overflowing_count = (
        sum(1 for b in bins if b.get("fill_level_percent") is not None and b["fill_level_percent"] > 85.0)
        if bins is not None
        else None
    )
    category_counts = _aggregate_safe_counts(category_rows, "waste_category", "Unclassified")

    mops = _get_municipal_ops_service()
    return render_template(
        "admin_waste.html",
        bins=bins,
        overflowing_count=overflowing_count,
        category_counts=category_counts,
        green_spaces=green_spaces,
        iot_overview=_get_iot_service().get_fleet_overview(),
        rfid_summary=mops.get_rfid_summary(),
        rfid_recent=mops.get_rfid_records()[:8],
        waste_daily=mops.get_waste_quantity_summary("daily"),
        waste_weekly=mops.get_waste_quantity_summary("weekly"),
    )


@app.route("/admin/field")
@permission_required("dashboard:field_ops")
def field_ops_admin_dashboard():
    """Field Operations department dashboard (Staff Tasks, Drainage, Monitoring Alerts, CCTV Status)."""
    tasks = _safe_dashboard_query_all(
        "SELECT t.task_id, t.status AS task_status, r.report_id, r.tracking_code, r.location, r.area, "
        "r.waste_category, r.priority, u.full_name AS assigned_staff_name "
        "FROM cleanup_tasks t "
        "JOIN garbage_reports r ON t.report_id = r.report_id "
        "LEFT JOIN users u ON t.assigned_staff_id = u.user_id "
        "ORDER BY t.task_id DESC LIMIT 20"
    )
    raw_drainage_reports = _safe_dashboard_query_all(
        "SELECT drainage_id, location, area, severity, status, data_label, created_at "
        "FROM drainage_reports ORDER BY created_at DESC LIMIT 15"
    )
    drainage_reports = (
        [dict(d) for d in raw_drainage_reports if is_hubballi_complaint_eligible(d)]
        if raw_drainage_reports is not None
        else None
    )

    task_counts = None
    if tasks is not None:
        task_counts = {
            "total": len(tasks),
            "assigned": sum(1 for t in tasks if t.get("task_status") == "Assigned"),
            "in_progress": sum(1 for t in tasks if t.get("task_status") == "In Progress"),
            "completed": sum(1 for t in tasks if t.get("task_status") in ("Completed", "Verified")),
        }

    monitoring = _get_live_monitoring_service()
    monitoring.tick()
    return render_template(
        "admin_field.html",
        tasks=tasks,
        task_counts=task_counts,
        drainage_reports=drainage_reports,
        monitoring_summary=monitoring.get_dashboard_summary(),
        active_alerts=monitoring.get_alerts(status_filter="Active")[:10],
        cctv_status=_get_cctv_service().get_pipeline_status(),
    )


def _compute_fleet_capacity_summary(vehicles):
    """
    Compute actual total rated capacity (Tons) and remaining available capacity (Tons)
    across vehicle rows without falling back to hardcoded capacity figures.
    """
    if vehicles is None:
        return None, None
    if len(vehicles) == 0:
        return 0.0, 0.0

    total_tons = 0.0
    available_tons = 0.0
    has_capacity = False
    has_load_for_all_with_capacity = True

    for v in vehicles:
        cap_raw = v.get("capacity_tons")
        if isinstance(cap_raw, bool) or cap_raw is None:
            continue
        try:
            cap_val = float(cap_raw)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(cap_val) or cap_val < 0.0:
            continue

        has_capacity = True
        total_tons += cap_val

        load_raw = v.get("load_status_percent")
        if isinstance(load_raw, bool) or load_raw is None:
            v["available_capacity_tons"] = None
            has_load_for_all_with_capacity = False
        else:
            try:
                load_val = float(load_raw)
                if math.isfinite(load_val):
                    clamped_load = max(0.0, min(100.0, load_val))
                    avail_v = round(cap_val * (1.0 - clamped_load / 100.0), 2)
                    v["available_capacity_tons"] = avail_v
                    available_tons += avail_v
                else:
                    v["available_capacity_tons"] = None
                    has_load_for_all_with_capacity = False
            except (TypeError, ValueError):
                v["available_capacity_tons"] = None
                has_load_for_all_with_capacity = False

    if not has_capacity:
        return None, None
    return (
        round(total_tons, 2),
        round(available_tons, 2) if has_load_for_all_with_capacity else None,
    )


@app.route("/admin/fleet")
@permission_required("dashboard:fleet")
def fleet_admin_dashboard():
    """Fleet Management department dashboard (Vehicles, Routes, Area Approvals, GPS Provenance)."""
    raw_vehicles = _safe_dashboard_query_all(
        "SELECT vehicle_id, vehicle_number, driver_name, driver_phone, assigned_area, "
        "current_lat, current_lng, capacity_tons, load_status_percent, vehicle_status, data_label "
        "FROM collection_vehicles ORDER BY vehicle_id ASC"
    )

    gps_service = _get_gps_service()
    sanitized_vehicles = _sanitize_vehicle_rows_hubballi(raw_vehicles)
    vehicles = format_provenance_vehicle_rows(sanitized_vehicles, gps_service) if sanitized_vehicles is not None else None
    on_route_count = sum(1 for v in vehicles if v.get("vehicle_status") == "On Route") if vehicles is not None else None
    total_capacity_tons, available_capacity_tons = _compute_fleet_capacity_summary(vehicles)

    mgr = _get_fleet_area_manager()
    approved_areas = mgr.get_active_fleet_and_monitoring_areas()
    pending_areas = mgr.get_pending_areas()

    return render_template(
        "admin_fleet.html",
        vehicles=vehicles,
        on_route_count=on_route_count,
        total_capacity_tons=total_capacity_tons,
        available_capacity_tons=available_capacity_tons,
        approved_areas=approved_areas,
        pending_areas=pending_areas,
        gps_storage_persistent=bool(getattr(gps_service, "is_persistent", False)),
    )


@app.route("/admin/complaints")
@permission_required("dashboard:complaint")
def complaint_admin_dashboard():
    """Complaint Management department dashboard (Verification, Staff Assignment, CSV Export, Feedback)."""
    raw_pending = _safe_dashboard_query_all(
        "SELECT report_id, tracking_code, reporter_name, location, area, waste_category, priority, status, "
        "assigned_staff_id, duplicate_of_report_id, duplicate_similarity_score, created_at "
        "FROM garbage_reports WHERE status <> 'Resolved' "
        "ORDER BY FIELD(priority, 'Urgent', 'High', 'Medium', 'Low'), created_at DESC"
    )
    pending_reports = (
        [dict(r) for r in raw_pending if is_hubballi_complaint_eligible(r)]
        if raw_pending is not None
        else None
    )
    status_rows = _safe_dashboard_query_all(
        "SELECT status, COUNT(*) AS count FROM garbage_reports GROUP BY status"
    )
    priority_rows = _safe_dashboard_query_all(
        "SELECT priority, COUNT(*) AS count FROM garbage_reports GROUP BY priority"
    )
    staff_list = _safe_dashboard_query_all(
        "SELECT user_id, full_name, locality FROM users WHERE role = 'staff' ORDER BY full_name"
    )
    feedback_rows = _safe_dashboard_query_all(
        "SELECT f.feedback_id, f.rating, f.comments, f.created_at, r.tracking_code "
        "FROM complaint_feedback f JOIN garbage_reports r ON f.report_id = r.report_id "
        "ORDER BY f.created_at DESC LIMIT 10"
    )

    status_counts = _aggregate_safe_counts(status_rows, "status", "Unknown")
    priority_counts = _aggregate_safe_counts(priority_rows, "priority", "Medium")
    total_complaints = sum(status_counts.values()) if status_counts is not None else None

    return render_template(
        "admin_complaints.html",
        pending_reports=pending_reports,
        status_counts=status_counts,
        priority_counts=priority_counts,
        total_complaints=total_complaints,
        staff_list=staff_list,
        feedback_rows=feedback_rows,
    )


# ------------------------------------------------------------------------------
# USER & STAFF MANAGEMENT (PHASE 4 — SCHEMA-SAFE RBAC GOVERNANCE)
# ------------------------------------------------------------------------------
# Matches database/migration_complete.sql users.role ENUM(...) exactly.
SCHEMA_PERSISTABLE_USER_ROLES = frozenset({
    ROLE_CITIZEN,
    ROLE_SHOPKEEPER,
    ROLE_RESIDENT,
    ROLE_STAFF,
    ROLE_LEGACY_ADMIN,
})
SCHEMA_BLOCKED_USER_ROLES = frozenset(CANONICAL_ROLES) - SCHEMA_PERSISTABLE_USER_ROLES
_STAFF_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")
_STAFF_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_STAFF_PHONE_RE = re.compile(r"^[0-9+\-\s()]{7,20}$")

SCHEMA_USER_MANAGEMENT_LIMITATIONS = {
    "supported_db_roles": sorted(SCHEMA_PERSISTABLE_USER_ROLES),
    "blocked_db_roles": sorted(SCHEMA_BLOCKED_USER_ROLES),
    "role_enum_blocker": (
        "Existing MySQL users.role ENUM('citizen', 'shopkeeper', 'resident', 'staff', 'admin') "
        "cannot store super_admin or department-admin roles without an approved schema migration."
    ),
    "account_status_column_present": False,
    "status_blocker": (
        "Existing MySQL users table has no status or is_active column; "
        "account activation/deactivation mutations are not supported by the current schema."
    ),
}


def _serialize_safe_user_row(row: dict) -> dict:
    """Project strictly non-sensitive user fields; omit password_hash, email, phone, and tokens."""
    role_val = str(row.get("role") or "")
    created_raw = row.get("created_at")
    return {
        "user_id": int(row["user_id"]),
        "username": str(row.get("username") or ""),
        "full_name": str(row.get("full_name") or ""),
        "role": role_val,
        "locality": str(row.get("locality") or "Hubballi"),
        "created_at": str(created_raw) if created_raw is not None else "",
        "account_status": "Active (Schema Fixed — no status column)",
        "schema_persisted": role_val in SCHEMA_PERSISTABLE_USER_ROLES,
    }


def _get_safe_user_rows():
    rows = _safe_dashboard_query_all(
        "SELECT user_id, username, full_name, role, locality, created_at "
        "FROM users ORDER BY user_id ASC"
    )
    if rows is None:
        return None
    return [_serialize_safe_user_row(r) for r in rows]


def _get_safe_staff_rows():
    rows = _safe_dashboard_query_all(
        "SELECT user_id, username, full_name, role, locality, created_at "
        "FROM users WHERE role = 'staff' ORDER BY full_name ASC"
    )
    if rows is None:
        return None
    return [_serialize_safe_user_row(r) for r in rows]


def _get_staff_active_task_counts():
    rows = _safe_dashboard_query_all(
        "SELECT assigned_staff_id, COUNT(*) AS active_tasks "
        "FROM cleanup_tasks WHERE status IN ('Assigned', 'In Progress') "
        "GROUP BY assigned_staff_id"
    )
    if rows is None:
        return None
    return {int(r["assigned_staff_id"]): int(r["active_tasks"]) for r in rows if r.get("assigned_staff_id") is not None}


def _extract_management_payload() -> dict:
    if request.is_json:
        data = request.get_json(silent=True)
        return dict(data) if isinstance(data, dict) else {}
    return dict(request.form)


def _create_validated_staff_account(payload: dict, actor_username: str, require_confirm_password: bool = False):
    """Validate inputs, enforce uniqueness/Hubballi scope, and insert a `staff` account."""
    username = str(payload.get("username") or "").strip()
    full_name = str(payload.get("full_name") or "").strip()
    password = str(payload.get("password") or "")
    confirm_password = payload.get("confirm_password")
    raw_email = str(payload.get("email") or "").strip()
    raw_phone = str(payload.get("phone") or "").strip()
    locality = str(payload.get("locality") or "Hubballi").strip() or "Hubballi"

    if not _STAFF_USERNAME_RE.match(username):
        return False, 400, "INVALID_USERNAME", (
            "Username must be 3-50 characters using letters, numbers, '.', '_', or '-' only."
        ), None

    if len(full_name) < 2 or len(full_name) > 100:
        return False, 400, "INVALID_FULL_NAME", "Full name must be between 2 and 100 characters.", None

    if len(password.strip()) < 8 or len(password) > 128:
        return False, 400, "WEAK_PASSWORD", "Password must be at least 8 non-space characters.", None

    if require_confirm_password or "confirm_password" in payload:
        if str(confirm_password or "") != password:
            return False, 400, "PASSWORD_MISMATCH", "Password confirmation does not match.", None

    if len(locality) > 100:
        return False, 400, "INVALID_LOCALITY", "Locality must be 100 characters or fewer.", None
    if _contains_dharwad_reference(locality):
        return False, 400, "DHARWAD_OUT_OF_SCOPE", (
            "Rejected: staff locality must remain within Hubballi urban limits (Dharwad excluded)."
        ), None

    email_val = None
    if raw_email:
        if len(raw_email) > 100 or not _STAFF_EMAIL_RE.match(raw_email):
            return False, 400, "INVALID_EMAIL", "Provide a valid email address (max 100 characters).", None
        email_val = raw_email.lower()

    if raw_phone and not _STAFF_PHONE_RE.match(raw_phone):
        return False, 400, "INVALID_PHONE", "Phone number must be 7-20 valid telephone characters.", None

    existing_user = query_one("SELECT user_id FROM users WHERE username = %s", (username,))
    if existing_user:
        return False, 409, "DUPLICATE_USERNAME", f"Username '{username}' already exists.", None

    if email_val is not None:
        existing_email = query_one("SELECT user_id FROM users WHERE email = %s", (email_val,))
        if existing_email:
            return False, 409, "DUPLICATE_EMAIL", "An account with that email address already exists.", None

    pw_hash = generate_password_hash(password)
    new_user_id = execute(
        """INSERT INTO users (username, password_hash, full_name, email, phone, role, locality)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (username, pw_hash, full_name, email_val, raw_phone, ROLE_STAFF, locality),
    )
    log_audit(
        "STAFF_ACCOUNT_CREATED",
        "users",
        new_user_id,
        f"Created staff account '{username}' in locality '{locality}' by {actor_username}",
    )
    created = {
        "user_id": int(new_user_id),
        "username": username,
        "full_name": full_name,
        "role": ROLE_STAFF,
        "locality": locality,
        "account_status": "Active (Schema Fixed — no status column)",
        "schema_persisted": True,
    }
    return True, 201, None, f"Staff account '{username}' created successfully.", created


def _handle_account_creation(
    actor_role: str,
    actor_username: str,
    payload: dict,
    endpoint_scope: str,
    require_confirm_password: bool = False,
):
    raw_role = payload.get("role")
    if endpoint_scope == "staff":
        if raw_role is not None and str(raw_role).strip():
            norm_req = normalize_role(str(raw_role))
            if norm_req != ROLE_STAFF:
                return False, 403, "FORBIDDEN_ROLE_CREATION", (
                    "Staff creation endpoint can create 'staff' accounts only."
                ), None
        target_role = ROLE_STAFF
    else:
        if raw_role is None or not str(raw_role).strip():
            return False, 400, "MISSING_ROLE", "Target role is required.", None
        if not is_valid_role(str(raw_role)):
            return False, 400, "INVALID_ROLE", f"Unrecognized role '{raw_role}'.", None
        target_role = normalize_role(str(raw_role))

    if not can_create_user(actor_role, target_role):
        return False, 403, "FORBIDDEN_ROLE_CREATION", (
            f"Role '{actor_role}' is not authorized to create '{target_role}' accounts."
        ), None

    if target_role not in SCHEMA_PERSISTABLE_USER_ROLES:
        log_audit(
            "USER_CREATE_BLOCKED_SCHEMA",
            "users",
            None,
            f"Blocked creation of schema-unsupported role '{target_role}' by {actor_username}",
        )
        return False, 409, "SCHEMA_ENUM_UNSUPPORTED", (
            f"Blocked by existing MySQL schema: users.role ENUM cannot store '{target_role}' "
            "until database schema migration is applied."
        ), None

    return _create_validated_staff_account(
        payload=payload,
        actor_username=actor_username,
        require_confirm_password=require_confirm_password,
    )


def _handle_role_assignment(
    actor_user_id: int,
    actor_role: str,
    actor_username: str,
    target_user_id: int,
    raw_role: object,
):
    if int(target_user_id) == int(actor_user_id):
        log_audit(
            "SELF_ROLE_CHANGE_BLOCKED",
            "users",
            target_user_id,
            f"Blocked self role-modification attempt by {actor_username}",
        )
        return False, 403, "SELF_ROLE_CHANGE_FORBIDDEN", (
            "Administrators cannot modify their own role."
        ), None

    target_user = query_one(
        "SELECT user_id, username, role FROM users WHERE user_id = %s",
        (int(target_user_id),),
    )
    if not target_user:
        return False, 404, "USER_NOT_FOUND", f"User #{target_user_id} was not found.", None

    target_role = normalize_role(raw_role)
    if target_role is None:
        return False, 400, "INVALID_ROLE", f"Unsupported or invalid role '{raw_role}'.", None

    current_role = normalize_role(target_user.get("role")) or str(target_user.get("role") or "")
    if not can_assign_role(actor_role, target_role, current_target_role=current_role):
        return False, 403, "FORBIDDEN_ROLE_ASSIGNMENT", (
            f"Policy denies assigning '{target_role}' to user '{target_user['username']}'."
        ), None

    if target_role not in SCHEMA_PERSISTABLE_USER_ROLES:
        log_audit(
            "ROLE_ASSIGN_BLOCKED_SCHEMA",
            "users",
            target_user_id,
            f"Blocked role assignment '{target_role}' for '{target_user['username']}' due to MySQL ENUM limit",
        )
        return False, 409, "SCHEMA_ENUM_UNSUPPORTED", (
            f"Blocked by existing MySQL schema: users.role ENUM cannot store '{target_role}'."
        ), None

    if current_role == target_role:
        return False, 400, "ROLE_UNCHANGED", f"User '{target_user['username']}' already holds role '{target_role}'.", None

    execute("UPDATE users SET role = %s WHERE user_id = %s", (target_role, int(target_user_id)))
    log_audit(
        "USER_ROLE_UPDATED",
        "users",
        int(target_user_id),
        f"Role changed for '{target_user['username']}' ({current_role} -> {target_role}) by {actor_username}",
    )
    return True, 200, None, f"Updated '{target_user['username']}' role to '{target_role}'.", {
        "user_id": int(target_user_id),
        "username": str(target_user["username"]),
        "role": target_role,
    }


def _render_admin_users_page(status_code: int = 200):
    actor_role = str(session["user"].get("role") or "")
    return render_template(
        "admin_users.html",
        users=_get_safe_user_rows(),
        schema_limitations=SCHEMA_USER_MANAGEMENT_LIMITATIONS,
        creatable_roles=sorted(get_creatable_roles(actor_role)),
        persistable_creatable_roles=sorted(get_creatable_roles(actor_role) & SCHEMA_PERSISTABLE_USER_ROLES),
        blocked_creatable_roles=sorted(get_creatable_roles(actor_role) - SCHEMA_PERSISTABLE_USER_ROLES),
    ), status_code


def _render_admin_staff_page(status_code: int = 200):
    actor_role = str(session["user"].get("role") or "")
    return render_template(
        "admin_staff.html",
        staff_rows=_get_safe_staff_rows(),
        staff_task_counts=_get_staff_active_task_counts(),
        can_assign_complaints=has_permission(actor_role, "complaints:assign"),
        can_create_staff=has_permission(actor_role, "users:create_staff"),
    ), status_code


@app.route("/admin/users", methods=["GET"])
@permission_required("users:view", "users:manage")
def admin_users_view():
    """Super Admin user governance view (schema-safe read + staff creation + blocker visibility)."""
    return _render_admin_users_page(200)


@app.route("/admin/users/create", methods=["POST"])
@permission_required("users:manage")
def admin_users_create():
    actor_user = session["user"]
    ok, status_code, _, message, _ = _handle_account_creation(
        actor_role=str(actor_user.get("role") or ""),
        actor_username=str(actor_user.get("username") or ""),
        payload=_extract_management_payload(),
        endpoint_scope="users",
        require_confirm_password=True,
    )
    flash(message, "success" if ok else "danger")
    if ok:
        return redirect(url_for("admin_users_view"))
    return _render_admin_users_page(status_code)


@app.route("/admin/users/<int:target_user_id>/role", methods=["POST"])
@permission_required("users:assign_role", "users:manage")
def admin_users_update_role(target_user_id):
    actor_user = session["user"]
    payload = _extract_management_payload()
    ok, status_code, _, message, _ = _handle_role_assignment(
        actor_user_id=int(actor_user["user_id"]),
        actor_role=str(actor_user.get("role") or ""),
        actor_username=str(actor_user.get("username") or ""),
        target_user_id=target_user_id,
        raw_role=payload.get("role"),
    )
    flash(message, "success" if ok else "danger")
    if ok:
        return redirect(url_for("admin_users_view"))
    return _render_admin_users_page(status_code)


@app.route("/api/admin/users", methods=["GET", "POST"])
@permission_required("users:view", "users:manage")
def api_admin_users():
    actor_user = session["user"]
    actor_role = str(actor_user.get("role") or "")
    if request.method == "GET":
        users = _get_safe_user_rows()
        if users is None:
            return jsonify({"success": False, "error": "DATA_UNAVAILABLE", "message": "User directory unavailable."}), 503
        return jsonify({
            "success": True,
            "users": users,
            "schema_limitations": SCHEMA_USER_MANAGEMENT_LIMITATIONS,
        }), 200

    if not can_manage_users(actor_role):
        return jsonify({"success": False, "error": "FORBIDDEN_PERMISSION", "message": "User governance restricted to super_admin."}), 403

    ok, status_code, err_code, message, created = _handle_account_creation(
        actor_role=actor_role,
        actor_username=str(actor_user.get("username") or ""),
        payload=_extract_management_payload(),
        endpoint_scope="users",
        require_confirm_password=False,
    )
    if not ok:
        return jsonify({"success": False, "error": err_code, "message": message}), status_code
    return jsonify({"success": True, "message": message, "user": created}), 201


@app.route("/api/admin/users/<int:target_user_id>/role", methods=["POST", "PATCH"])
@permission_required("users:assign_role", "users:manage")
def api_admin_user_role(target_user_id):
    actor_user = session["user"]
    payload = _extract_management_payload()
    ok, status_code, err_code, message, updated = _handle_role_assignment(
        actor_user_id=int(actor_user["user_id"]),
        actor_role=str(actor_user.get("role") or ""),
        actor_username=str(actor_user.get("username") or ""),
        target_user_id=target_user_id,
        raw_role=payload.get("role"),
    )
    if not ok:
        return jsonify({"success": False, "error": err_code, "message": message}), status_code
    return jsonify({"success": True, "message": message, "user": updated}), 200


@app.route("/admin/staff", methods=["GET"])
@permission_required("users:view", "users:create_staff")
def admin_staff_view():
    """Field Ops & Super Admin staff directory and schema-safe staff provisioning view."""
    return _render_admin_staff_page(200)


@app.route("/admin/staff/create", methods=["POST"])
@permission_required("users:create_staff")
def admin_staff_create():
    actor_user = session["user"]
    ok, status_code, _, message, _ = _handle_account_creation(
        actor_role=str(actor_user.get("role") or ""),
        actor_username=str(actor_user.get("username") or ""),
        payload=_extract_management_payload(),
        endpoint_scope="staff",
        require_confirm_password=True,
    )
    flash(message, "success" if ok else "danger")
    if ok:
        return redirect(url_for("admin_staff_view"))
    return _render_admin_staff_page(status_code)


@app.route("/api/admin/staff", methods=["GET", "POST"])
@permission_required("users:view", "users:create_staff")
def api_admin_staff():
    actor_user = session["user"]
    actor_role = str(actor_user.get("role") or "")
    if request.method == "GET":
        staff_rows = _get_safe_staff_rows()
        if staff_rows is None:
            return jsonify({"success": False, "error": "DATA_UNAVAILABLE", "message": "Staff directory unavailable."}), 503
        return jsonify({"success": True, "staff": staff_rows}), 200

    if not has_permission(actor_role, "users:create_staff"):
        return jsonify({"success": False, "error": "FORBIDDEN_PERMISSION", "message": "Insufficient permissions to create staff."}), 403

    ok, status_code, err_code, message, created = _handle_account_creation(
        actor_role=actor_role,
        actor_username=str(actor_user.get("username") or ""),
        payload=_extract_management_payload(),
        endpoint_scope="staff",
        require_confirm_password=False,
    )
    if not ok:
        return jsonify({"success": False, "error": err_code, "message": message}), status_code
    return jsonify({"success": True, "message": message, "staff": created}), 201

# ------------------------------------------------------------------------------
# CLEANING SUPERVISOR WORKSTATION
# ------------------------------------------------------------------------------
ALLOWED_STAFF_PROGRESS_STATUSES = frozenset({"Assigned", "In Progress"})


def _authorize_staff_task_mutation(task_id: int):
    """
    Verifies cleanup task exists and belongs to the signed-in staff supervisor
    unless the authenticated actor holds the 'admin' role.
    Returns (task_row, error_response).
    """
    task = query_one(
        "SELECT task_id, report_id, assigned_staff_id, status FROM cleanup_tasks WHERE task_id = %s",
        (task_id,),
    )
    if not task:
        log_audit(
            "STAFF_TASK_NOT_FOUND",
            "cleanup_tasks",
            task_id,
            f"Blocked mutation for missing cleanup task #{task_id}",
        )
        flash(f"Cleanup task #{task_id} was not found.", "danger")
        return None, ("Cleanup task not found.", 404)

    actor_role = session["user"].get("role")
    actor_uid = int(session["user"]["user_id"])
    if not has_permission(actor_role, "tasks:view_all"):
        assigned_staff_id = task.get("assigned_staff_id")
        if assigned_staff_id is None or int(assigned_staff_id) != actor_uid:
            log_audit(
                "STAFF_TASK_FORBIDDEN",
                "cleanup_tasks",
                task_id,
                f"Blocked staff user_id={actor_uid} from modifying task assigned to {assigned_staff_id}",
            )
            flash("Access denied: you are not assigned to this cleanup work order.", "danger")
            return None, ("Forbidden: You are not assigned to this cleanup task.", 403)

    return task, None


@app.route("/staff/tasks")
@permission_required("tasks:assigned_only", "tasks:view_all")
def staff_tasks():
    staff_id = int(session["user"]["user_id"])
    # Supervisors/admins with tasks:view_all see all tasks; staff see only their assigned tasks
    if has_permission(session["user"].get("role"), "tasks:view_all"):
        my_tasks = query_all("""SELECT t.task_id, t.status AS task_status, t.before_image, t.after_image,
                                       r.report_id, r.tracking_code, r.location, r.area, r.description,
                                       r.waste_category, r.priority
                                FROM cleanup_tasks t
                                JOIN garbage_reports r ON t.report_id = r.report_id
                                ORDER BY t.task_id DESC""")
    else:
        my_tasks = query_all("""SELECT t.task_id, t.status AS task_status, t.before_image, t.after_image,
                                       r.report_id, r.tracking_code, r.location, r.area, r.description,
                                       r.waste_category, r.priority
                                FROM cleanup_tasks t
                                JOIN garbage_reports r ON t.report_id = r.report_id
                                WHERE t.assigned_staff_id = %s
                                ORDER BY t.task_id DESC""", (staff_id,))

    return render_template("staff_tasks.html", my_tasks=my_tasks)


@app.route("/staff/update/<int:task_id>", methods=["POST"])
@permission_required("tasks:assigned_only", "tasks:manage_assigned")
def staff_update_task(task_id):
    task, err_resp = _authorize_staff_task_mutation(task_id)
    if err_resp is not None:
        return err_resp

    new_status = (request.form.get("status", "In Progress") or "").strip()
    if new_status not in ALLOWED_STAFF_PROGRESS_STATUSES:
        flash("Invalid cleanup task status transition requested.", "danger")
        return "Bad Request: Invalid cleanup task status.", 400

    actor_role = session["user"].get("role")
    actor_uid = int(session["user"]["user_id"])
    if has_permission(actor_role, "tasks:view_all"):
        execute("UPDATE cleanup_tasks SET status = %s WHERE task_id = %s", (new_status, task_id))
    else:
        execute(
            "UPDATE cleanup_tasks SET status = %s WHERE task_id = %s AND assigned_staff_id = %s",
            (new_status, task_id, actor_uid),
        )

    # Update linked report status
    execute("UPDATE garbage_reports SET status = 'In Progress' WHERE report_id = %s", (task["report_id"],))
    log_audit("STAFF_PROGRESS", "cleanup_tasks", task_id, f"Work order set to {new_status}")

    flash(f"Work order #{task_id} updated to '{new_status}'.", "success")
    return redirect(url_for("staff_tasks"))


@app.route("/staff/complete/<int:task_id>", methods=["POST"])
@permission_required("tasks:assigned_only", "tasks:manage_assigned")
def staff_complete_task(task_id):
    task, err_resp = _authorize_staff_task_mutation(task_id)
    if err_resp is not None:
        return err_resp

    notes = request.form.get("notes", "Cleanup completed by ward field team.")
    after_image_path = None

    if "after_image" in request.files:
        file = request.files["after_image"]
        if file and allowed_file(file.filename):
            safe_name = f"after_{uuid.uuid4().hex[:8]}_{secure_filename(file.filename)}"
            file_dest = os.path.join(UPLOAD_FOLDER, safe_name)
            file.save(file_dest)
            after_image_path = f"uploads/{safe_name}"

    actor_role = session["user"].get("role")
    actor_uid = int(session["user"]["user_id"])
    if has_permission(actor_role, "tasks:view_all"):
        execute(
            """UPDATE cleanup_tasks
               SET status = 'Completed', after_image = %s, notes = %s, completed_at = CURRENT_TIMESTAMP
               WHERE task_id = %s""",
            (after_image_path, notes, task_id),
        )
    else:
        execute(
            """UPDATE cleanup_tasks
               SET status = 'Completed', after_image = %s, notes = %s, completed_at = CURRENT_TIMESTAMP
               WHERE task_id = %s AND assigned_staff_id = %s""",
            (after_image_path, notes, task_id, actor_uid),
        )

    # Mark linked report as resolved
    execute("UPDATE garbage_reports SET status = 'Resolved' WHERE report_id = %s", (task["report_id"],))
    log_audit("CLEANUP_COMPLETED", "cleanup_tasks", task_id, f"Completed with photo {after_image_path}")

    flash(f"Task #{task_id} completed and submitted with photo evidence!", "success")
    return redirect(url_for("staff_tasks"))

# ------------------------------------------------------------------------------
# PHYSICAL IoT TELEMETRY & CCTV PIPELINE SCAFFOLDING (NO LIVE HARDWARE / RTSP)
# ------------------------------------------------------------------------------
_IOT_SERVICE_LOCK = threading.Lock()
_IOT_SERVICE_INSTANCE = None
_CCTV_SERVICE_LOCK = threading.Lock()
_CCTV_SERVICE_INSTANCE = None


def _get_iot_service():
    global _IOT_SERVICE_INSTANCE
    with _IOT_SERVICE_LOCK:
        if _IOT_SERVICE_INSTANCE is None:
            from services.iot_telemetry import (
                InMemoryIotDeviceAuthProvider,
                InMemoryIotRepository,
                IotTelemetryService,
            )
            _IOT_SERVICE_INSTANCE = IotTelemetryService(
                InMemoryIotDeviceAuthProvider(),
                InMemoryIotRepository(),
            )
        return _IOT_SERVICE_INSTANCE


def _get_cctv_service():
    global _CCTV_SERVICE_INSTANCE
    with _CCTV_SERVICE_LOCK:
        if _CCTV_SERVICE_INSTANCE is None:
            from services.cctv_pipeline import CctvIllegalDumpingPipeline
            _CCTV_SERVICE_INSTANCE = CctvIllegalDumpingPipeline()
        return _CCTV_SERVICE_INSTANCE


@app.route("/api/iot/v1/telemetry/batch", methods=["POST"])
def api_iot_telemetry_batch():
    from services.iot_telemetry import (
        IotAuthError,
        IotValidationError,
        MAX_IOT_PAYLOAD_BYTES,
    )
    if request.content_length and request.content_length > MAX_IOT_PAYLOAD_BYTES:
        return jsonify({
            "success": False,
            "error": "PAYLOAD_TOO_LARGE",
            "message": f"IoT payload exceeds {MAX_IOT_PAYLOAD_BYTES} bytes limit.",
        }), 413

    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({
            "success": False,
            "error": "MALFORMED_JSON",
            "message": "Request body must be valid application/json.",
        }), 400

    svc = _get_iot_service()
    try:
        result = svc.ingest_batch(
            request.headers.get("X-Device-Id"),
            request.headers.get("Authorization"),
            payload,
        )
        return jsonify(result), 200
    except IotAuthError as exc:
        return jsonify({"success": False, "error": exc.code, "message": exc.message}), exc.status_code
    except IotValidationError as exc:
        return jsonify({"success": False, "error": exc.code, "message": exc.message}), exc.status_code


@app.route("/api/iot/v1/devices/<device_id>/latest", methods=["GET"])
def api_iot_device_latest(device_id):
    latest = _get_iot_service().get_device_latest_status(device_id)
    if latest is None:
        return jsonify({
            "success": False,
            "error": "IOT_DEVICE_NOT_FOUND",
            "message": f"No telemetry recorded for IoT device '{device_id}'.",
        }), 404
    return jsonify(latest), 200


@app.route("/api/iot/v1/status", methods=["GET"])
def api_iot_fleet_status():
    return jsonify(_get_iot_service().get_fleet_overview()), 200


@app.route("/api/cctv/v1/status", methods=["GET"])
@permission_required("cctv:review_events")
def api_cctv_status():
    return jsonify(_get_cctv_service().get_pipeline_status()), 200


@app.route("/api/cctv/v1/events", methods=["GET"])
@permission_required("cctv:review_events")
def api_cctv_events():
    svc = _get_cctv_service()
    return jsonify({
        "status": svc.get_pipeline_status(),
        "events": svc.list_events(),
    }), 200


@app.route("/api/cctv/v1/evaluate", methods=["POST"])
@permission_required("cctv:review_events")
def api_cctv_evaluate():
    svc = _get_cctv_service()
    if not svc.is_enabled():
        return jsonify({
            "success": False,
            "error": "CCTV_PIPELINE_DISABLED",
            "message": "CCTV + AI pipeline is disabled by default (ENABLE_CCTV_PIPELINE=false).",
        }), 503
    return jsonify({
        "success": False,
        "error": "RTSP_STREAM_NOT_CONNECTED",
        "message": "Live camera evaluation remains blocked until Phase 6B pilot stream authorization.",
    }), 503


@app.route("/api/cctv/v1/events/<event_id>/review", methods=["POST"])
@permission_required("cctv:review_events")
def api_cctv_review_event(event_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({
            "success": False,
            "error": "MALFORMED_JSON",
            "message": "Request body must be valid JSON.",
        }), 400
    decision = str(payload.get("decision") or "").strip()
    notes = str(payload.get("notes") or "")
    actor_user = session.get("user") or {}
    actor_role = str(actor_user.get("role") or "")
    actor_username = str(actor_user.get("username") or "staff")
    svc = _get_cctv_service()
    try:
        updated = svc.review_event(
            event_id=event_id,
            actor_role=actor_role,
            actor_username=actor_username,
            decision=decision,
            notes=notes,
        )
        return jsonify({
            "success": True,
            "event_id": updated.event_id,
            "status": updated.status,
            "reviewed_by_username": updated.reviewed_by_username,
        }), 200
    except PermissionError as exc:
        return jsonify({"success": False, "error": "FORBIDDEN", "message": str(exc)}), 403
    except KeyError:
        return jsonify({
            "success": False,
            "error": "CCTV_EVENT_NOT_FOUND",
            "message": f"Unknown CCTV event '{event_id}'.",
        }), 404
    except ValueError as exc:
        return jsonify({"success": False, "error": "INVALID_DECISION", "message": str(exc)}), 400


# ------------------------------------------------------------------------------
# SMART BINS & VEHICLE TELEMETRY
# ------------------------------------------------------------------------------
@app.route("/smart-bins")
def smart_bins_view():
    raw_bins = _safe_dashboard_query_all("SELECT * FROM smart_bins ORDER BY fill_level_percent DESC")
    bins = _sanitize_smart_bins(raw_bins)
    overflowing_count = (
        sum(1 for b in bins if b.get("fill_level_percent") is not None and b["fill_level_percent"] > 85.0)
        if bins is not None
        else None
    )
    iot_overview = _get_iot_service().get_fleet_overview()
    return render_template(
        "smart_bins.html",
        bins=bins,
        overflowing_count=overflowing_count,
        iot_overview=iot_overview,
        bin_data_label="Simulated Smart Bin Telemetry (Demonstration Data)",
    )

@app.route("/vehicles")
def fleet_vehicles_view():
    raw_vehicles = query_all("SELECT * FROM collection_vehicles ORDER BY vehicle_id ASC") or []
    user = session.get("user")
    is_admin = bool(_is_valid_session_user(user) and has_permission(user.get("role"), "fleet:approve_area"))
    is_staff_or_admin = _can_view_driver_contact()

    vehicles = []
    for v in _sanitize_vehicle_rows_hubballi(raw_vehicles) or []:
        v_dict = dict(v)
        raw_phone = v_dict.get("driver_phone")
        if is_staff_or_admin:
            # Full phone number accessible only to authorized fleet/field staff or admin
            v_dict["driver_phone"] = raw_phone or ""
            v_dict["is_masked"] = False
        else:
            # Masked for public visitors and unrelated roles
            v_dict["driver_phone"] = mask_driver_phone(raw_phone)
            v_dict["is_masked"] = True
        vehicles.append(v_dict)

    vehicles = format_provenance_vehicle_rows(vehicles, _get_gps_service())
    total_capacity_tons, available_capacity_tons = _compute_fleet_capacity_summary(vehicles)
    on_route_count = sum(1 for v in vehicles if v.get("vehicle_status") == "On Route")
    mgr = _get_fleet_area_manager()
    approved_areas = mgr.get_active_fleet_and_monitoring_areas()
    pending_areas = mgr.get_pending_areas() if is_admin else []
    return render_template(
        "fleet_vehicles.html",
        vehicles=vehicles,
        on_route_count=on_route_count,
        total_capacity_tons=total_capacity_tons,
        available_capacity_tons=available_capacity_tons,
        approved_areas=approved_areas,
        pending_areas=pending_areas,
        is_admin=is_admin,
        is_staff_or_admin=is_staff_or_admin,
    )

@app.route("/fleet/areas/add", methods=["POST"])
def fleet_add_area():
    """
    Submits or directly adds a new collection area for the fleet.
    - Citizens / non-fleet callers: submitted as 'Pending Approval' for fleet/admin review.
    - Fleet/Super/Legacy Admins: directly added and activated as 'Approved'.
    """
    area_name = request.form.get("area_name", "").strip()
    area_desc = request.form.get("area_description", "").strip()
    location_details = request.form.get("location_details", "").strip()

    user = session.get("user")
    valid_user = _is_valid_session_user(user)
    is_admin = bool(valid_user and has_permission(user.get("role"), "fleet:approve_area"))
    username = user.get("username", "citizen") if valid_user else "citizen"

    mgr = _get_fleet_area_manager()
    success, msg, record = mgr.add_area(
        name=area_name,
        description=area_desc,
        location_details=location_details,
        submitted_by=username,
        is_admin=is_admin,
    )

    if not success:
        flash(msg, "danger")
        if request.headers.get("Accept") == "application/json" or request.is_json:
            return jsonify({"success": False, "error": "VALIDATION_FAILED", "message": msg}), 400
        return redirect(url_for("fleet_vehicles_view")), 400

    # If directly approved by admin, also activate in live monitoring service
    if is_admin and record and record.get("is_approved"):
        try:
            monitoring = _get_live_monitoring_service()
            monitoring.add_monitored_area(record["name"])
        except Exception as e:
            logger.warning(f"Could not synchronize area '{record['name']}' to live monitoring: {e}")

    log_audit(
        "ADD_FLEET_AREA" if is_admin else "SUBMIT_FLEET_AREA",
        "collection_vehicles",
        None,
        f"Area '{area_name}' ({record['area_id']}) registered with status '{record['status']}' by '{username}'",
    )
    flash(msg, "success")
    if request.headers.get("Accept") == "application/json" or request.is_json:
        return jsonify({"success": True, "message": msg, "area": record}), 201
    return redirect(url_for("fleet_vehicles_view"))

@app.route("/admin/fleet/areas/<area_id>/approve", methods=["POST"])
@permission_required("fleet:approve_area")
def fleet_approve_area(area_id):
    """Admin endpoint to approve a pending user-submitted collection area."""
    mgr = _get_fleet_area_manager()
    admin_user = session.get("user", {}).get("username", "admin")
    success, msg, record = mgr.approve_area(area_id, admin_username=admin_user)

    if not success:
        flash(msg, "danger")
        if request.headers.get("Accept") == "application/json" or request.is_json:
            return jsonify({"success": False, "error": "NOT_FOUND", "message": msg}), 404
        return redirect(url_for("fleet_vehicles_view")), 404

    # Activate in live monitoring service
    try:
        monitoring = _get_live_monitoring_service()
        monitoring.add_monitored_area(record["name"])
    except Exception as e:
        logger.warning(f"Could not synchronize area '{record['name']}' to live monitoring: {e}")

    log_audit("APPROVE_FLEET_AREA", "collection_vehicles", None, f"Area '{record['name']}' ({area_id}) approved by admin '{admin_user}'")
    flash(msg, "success")
    if request.headers.get("Accept") == "application/json" or request.is_json:
        return jsonify({"success": True, "message": msg, "area": record})
    return redirect(url_for("fleet_vehicles_view"))

@app.route("/admin/fleet/areas/<area_id>/reject", methods=["POST"])
@permission_required("fleet:reject_area")
def fleet_reject_area(area_id):
    """Admin endpoint to reject a pending user-submitted collection area."""
    mgr = _get_fleet_area_manager()
    admin_user = session.get("user", {}).get("username", "admin")
    reason = request.form.get("reason", "").strip() or "Rejected by municipal administrator."
    success, msg, record = mgr.reject_area(area_id, admin_username=admin_user, reason=reason)

    if not success:
        flash(msg, "danger")
        if request.headers.get("Accept") == "application/json" or request.is_json:
            return jsonify({"success": False, "error": "NOT_FOUND", "message": msg}), 404
        return redirect(url_for("fleet_vehicles_view")), 404

    log_audit("REJECT_FLEET_AREA", "collection_vehicles", None, f"Area '{record['name']}' ({area_id}) rejected by admin '{admin_user}': {reason}")
    flash(msg, "warning")
    if request.headers.get("Accept") == "application/json" or request.is_json:
        return jsonify({"success": True, "message": msg, "area": record})
    return redirect(url_for("fleet_vehicles_view"))

@app.route("/api/fleet/areas", methods=["GET"])
def api_fleet_areas():
    """Returns active approved collection fleet areas, and pending areas if authorized."""
    mgr = _get_fleet_area_manager()
    status_filter = request.args.get("status", "approved").lower()
    user = session.get("user")

    if status_filter in ("pending", "all"):
        if not _is_valid_session_user(user):
            return jsonify({"error": "AUTH_REQUIRED", "message": "Authentication required."}), 401
        if not has_permission(user.get("role"), "fleet:view_pending_areas"):
            return jsonify({"error": "FORBIDDEN", "message": "Pending area review is restricted to Fleet Management administrators."}), 403
        if status_filter == "pending":
            return jsonify({"areas": mgr.get_pending_areas()})
        return jsonify({
            "approved_areas": mgr.get_active_fleet_and_monitoring_areas(),
            "pending_areas": mgr.get_pending_areas(),
            "custom_areas": mgr.get_all_custom_areas(),
        })
    return jsonify({"areas": mgr.get_active_fleet_and_monitoring_areas()})

# ------------------------------------------------------------------------------
# FLEET GPS ROUTE REPLAY, RFID VERIFICATION & WASTE QUANTITY MONITORING
# ------------------------------------------------------------------------------
@app.route("/api/fleet/vehicles/<vehicle_id>/replay", methods=["GET"])
def api_fleet_vehicle_replay(vehicle_id):
    """
    Returns historical GPS route replay waypoints and telemetry history for a specific collection vehicle.
    Demonstration data strictly constrained to Hubballi urban limits.
    """
    mops = _get_municipal_ops_service()
    replay = mops.get_vehicle_route_replay(vehicle_id)
    if not replay:
        return jsonify({
            "error": "NOT_FOUND",
            "message": f"Route replay not found for vehicle '{vehicle_id}'. Available: KA-25-G-4401, KA-25-G-4402, KA-25-G-4403, KA-25-G-4404."
        }), 404
    return jsonify(replay), 200


@app.route("/rfid-verification", methods=["GET"])
@app.route("/rfid/verification", methods=["GET"])
@permission_required("waste:view_rfid")
def rfid_verification_view():
    """
    Renders prototype RFID-based collection verification ledger and scan simulator.
    Clearly indicates simulated prototype hardware for academic and municipal evaluation.
    """
    mops = _get_municipal_ops_service()
    status_filter = request.args.get("status")
    locality_filter = request.args.get("locality")
    records = mops.get_rfid_records(status_filter=status_filter, locality_filter=locality_filter)
    summary = mops.get_rfid_summary()
    return render_template("rfid_verification.html", records=records, summary=summary)


@app.route("/api/rfid/scan", methods=["POST"])
@permission_required("waste:record_rfid")
def api_rfid_scan():
    """
    API endpoint to record or simulate RFID collection scans from handheld or truck-mounted readers.
    """
    payload = request.get_json(silent=True) or {}
    mops = _get_municipal_ops_service()

    if payload.get("action") == "sweep":
        sweep_res = mops.simulate_rfid_bulk_sweep()
        return jsonify({
            "success": True,
            "message": f"Demonstration bulk sweep verified {sweep_res['updated_count']} pending collections.",
            "updated_count": sweep_res["updated_count"],
            "summary": sweep_res["summary"],
        }), 200

    tag_id = payload.get("tag_id", "")
    status = payload.get("status", "Collected")
    scanner_device = payload.get("scanner_device", "UHF-SCANNER-V01")
    vehicle_number = payload.get("vehicle_number")
    notes = payload.get("notes", "")

    success, msg, rec = mops.record_rfid_scan(
        tag_id=tag_id,
        status=status,
        scanner_device=scanner_device,
        vehicle_number=vehicle_number,
        notes=notes,
    )
    if not success:
        return jsonify({"success": False, "error": msg}), 400

    return jsonify({
        "success": True,
        "message": msg,
        "record": rec,
        "summary": mops.get_rfid_summary(),
    }), 200


@app.route("/api/rfid/records", methods=["GET"])
@permission_required("waste:view_rfid")
def api_rfid_records():
    """Returns list of RFID tags and verification status."""
    mops = _get_municipal_ops_service()
    status_filter = request.args.get("status")
    locality_filter = request.args.get("locality")
    return jsonify({
        "records": mops.get_rfid_records(status_filter=status_filter, locality_filter=locality_filter),
        "summary": mops.get_rfid_summary(),
    }), 200


@app.route("/waste-quantity", methods=["GET"])
@permission_required("waste:view_quantity")
def waste_quantity_view():
    """
    Renders waste quantity monitoring and weighbridge telemetry view.
    Provides daily, weekly, and monthly summaries with category and locality distributions.
    """
    mops = _get_municipal_ops_service()
    measurements = mops.get_waste_measurements()
    raw_period = request.args.get("period", "daily")
    try:
        period = _validate_analytics_period(raw_period)
        summary = mops.get_waste_quantity_summary(period=period)
        status_code = 200
        period_error = None
    except ValueError as exc:
        period_error = str(exc)
        flash(period_error, "danger")
        period = None
        summary = None
        status_code = 400
    return render_template(
        "waste_quantity.html",
        period=period,
        period_error=period_error,
        summary=summary,
        measurements=measurements,
        localities=HUBBALLI_LOCALITIES,
    ), status_code


@app.route("/api/waste-quantity/record", methods=["POST"])
@permission_required("waste:record_weighbridge")
def api_waste_quantity_record():
    """
    API endpoint to record a sample waste weighbridge measurement.
    Enforces Hubballi urban whitelist and strictly rejects Dharwad.
    """
    payload = request.get_json(silent=True) or {}
    mops = _get_municipal_ops_service()

    vehicle_number = payload.get("vehicle_number", "")
    locality = payload.get("locality", "")
    waste_category = payload.get("waste_category", "")
    try:
        net_weight_tons = float(payload.get("net_weight_tons", 0.0))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Invalid numeric weight."}), 400

    weighbridge_name = payload.get("weighbridge_name", "Gokul Road Transfer Weighbridge")
    inspector_name = payload.get("inspector_name", "Municipal Weighmaster")

    success, msg, entry = mops.record_waste_measurement(
        vehicle_number=vehicle_number,
        locality=locality,
        waste_category=waste_category,
        net_weight_tons=net_weight_tons,
        weighbridge_name=weighbridge_name,
        inspector_name=inspector_name,
    )
    if not success:
        return jsonify({"success": False, "error": msg}), 400

    return jsonify({"success": True, "message": msg, "ticket": entry}), 200


@app.route("/api/waste-quantity/summary", methods=["GET"])
@permission_required("waste:view_quantity")
def api_waste_quantity_summary():
    """Returns daily, weekly, or monthly waste quantity summary."""
    mops = _get_municipal_ops_service()
    try:
        period = _validate_analytics_period(request.args.get("period", "daily"))
        return jsonify(mops.get_waste_quantity_summary(period=period)), 200
    except ValueError as exc:
        return jsonify({
            "error": "INVALID_PERIOD",
            "message": str(exc),
            "allowed_periods": list(_ALLOWED_ANALYTICS_PERIODS),
        }), 400

# ------------------------------------------------------------------------------
# HUBBALLI CITYWIDE ROUTE OPTIMIZATION (TSP, 2-OPT, VRP & DIJKSTRA)
# ------------------------------------------------------------------------------
def _parse_route_optimization_params(
    raw_stops,
    raw_depot,
    raw_num_vehicles,
    raw_capacity,
    raw_algorithm,
    raw_priorities=None,
    default_stops=None,
):
    """
    Strictly validate and parse route optimization parameters across form & JSON
    endpoints. Raises ValueError with a safe message on malformed payloads,
    zero/negative capacity, invalid vehicle counts, or unapproved/Dharwad depots.
    """
    if raw_stops is None:
        stops_list = list(default_stops) if default_stops is not None else []
    elif not isinstance(raw_stops, list):
        raise ValueError("Route stops payload must be a JSON array of locality names.")
    else:
        stops_list = []
        for item in raw_stops:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("Each stop in the route payload must be a non-empty string locality name.")
            stops_list.append(item)

    start_depot = resolve_approved_depot(raw_depot)

    if isinstance(raw_num_vehicles, bool):
        raise ValueError("Vehicle count must be an integer >= 1.")
    if isinstance(raw_num_vehicles, int):
        num_vehicles = raw_num_vehicles
    elif isinstance(raw_num_vehicles, str):
        cleaned_nv = raw_num_vehicles.strip()
        if not re.fullmatch(r"[+-]?[0-9]+", cleaned_nv):
            raise ValueError("Vehicle count must be a valid integer >= 1.")
        num_vehicles = int(cleaned_nv)
    else:
        raise ValueError("Vehicle count must be an integer >= 1.")
    if num_vehicles < 1:
        raise ValueError("Vehicle count must be at least 1.")

    if isinstance(raw_capacity, bool) or raw_capacity is None:
        raise ValueError("Vehicle capacity must be a positive number greater than 0 kg.")
    try:
        parsed_cap = float(raw_capacity)
    except (TypeError, ValueError) as exc:
        raise ValueError("Vehicle capacity must be a valid numeric value in kg.") from exc
    vehicle_capacity = validate_vehicle_capacity_kg(parsed_cap)

    if not isinstance(raw_algorithm, str) or raw_algorithm.strip() not in ("2opt_tsp", "nearest_neighbour", "dijkstra"):
        raise ValueError("Unsupported routing algorithm. Choose '2opt_tsp', 'nearest_neighbour', or 'dijkstra'.")
    algorithm = raw_algorithm.strip()

    if raw_priorities is None:
        priorities = {}
    elif not isinstance(raw_priorities, dict):
        raise ValueError("Priorities override must be a JSON object mapping stop names to High/Medium/Low.")
    else:
        priorities = {}
        for k, v in raw_priorities.items():
            if not isinstance(k, str) or not isinstance(v, str) or v not in ("High", "Medium", "Low"):
                raise ValueError("Each priority override entry must map a locality name to 'High', 'Medium', or 'Low'.")
            priorities[k] = v

    return stops_list, start_depot, num_vehicles, vehicle_capacity, algorithm, priorities


def _build_empty_route_error_result(error_message: str, start_depot: str = "CBT Area", num_vehicles: int = 1, vehicle_capacity: float = 3500.0):
    """Build a safe, crash-free fallback structure for routes.html when a 400 validation error occurs."""
    return {
        "error_message": error_message,
        "start_point": start_depot,
        "stops": [],
        "unresolvable_stops": [],
        "unresolvable_localities": [],
        "has_unresolvable_stops": False,
        "waypoint_sequence": [],
        "route_coordinates": [],
        "total_distance_km": 0.0,
        "unoptimized_distance_km": 0.0,
        "distance_saved_km": 0.0,
        "fuel_saved_liters": 0.0,
        "co2_saved_kg": 0.0,
        "algorithm": "Validation Rejected (No Route Computed)",
        "num_vehicles": max(1, num_vehicles) if isinstance(num_vehicles, int) else 1,
        "vehicle_capacity_kg": vehicle_capacity if isinstance(vehicle_capacity, (int, float)) and vehicle_capacity > 0 else 0.0,
        "total_payload_kg": 0.0,
        "time_saved_minutes": 0.0,
        "estimated_duration_min": 0.0,
        "vehicle_routes": [],
        "unassigned_stops": [],
        "infeasible_stops": [],
        "is_capacity_feasible": False,
        "capacity_status": "Validation Error",
        "road_graph_legs_count": 0,
        "road_network_legs_count": 0,
        "simulated_legs_count": 0,
        "road_network_coverage_pct": 0.0,
        "missing_road_graph_nodes": [],
        "unsnapped_localities": [],
        "leg_provenance_details": [],
        "routing_mode": f"Request rejected: {error_message}",
        "is_simulated_route": True,
        "route_nature": "Simulated Heuristic Collection Route (Academic Prototype — Not Live GPS or Official HDMC Road Telemetry)",
        "dharwad_excluded": True,
        "geographic_scope": "Hubballi Urban Area Only",
    }


@app.route("/routes", methods=["GET", "POST"])
def routes():
    """Public heuristic route planner demonstration view (Hubballi urban localities only)."""
    default_stops = [
        "Old Hubli (Durgad Bail)",
        "Chennamma Circle",
        "Vidyanagar KLE Cross",
        "Unkal Lake Promenade",
    ]
    if request.method == "POST":
        raw_stops = request.form.getlist("stops")
        raw_depot = request.form.get("start_depot") if "start_depot" in request.form else "CBT Area"
        raw_num_vehicles = request.form.get("num_vehicles", "1")
        raw_capacity = request.form.get("vehicle_capacity", "3500")
        raw_algo = request.form.get("algorithm", "2opt_tsp")

        try:
            selected_stops, start_depot, num_vehicles, vehicle_capacity, algorithm, _ = _parse_route_optimization_params(
                raw_stops=raw_stops,
                raw_depot=raw_depot,
                raw_num_vehicles=raw_num_vehicles,
                raw_capacity=raw_capacity,
                raw_algorithm=raw_algo,
            )
            route_result = plan_optimal_collection_route(
                stops_list=selected_stops,
                start_depot=start_depot,
                num_vehicles=num_vehicles,
                vehicle_capacity_kg=vehicle_capacity,
                algorithm=algorithm,
            )
            status_code = 200
        except ValueError as exc:
            err_msg = str(exc)
            flash(err_msg, "danger")
            route_result = _build_empty_route_error_result(err_msg)
            selected_stops = []
            start_depot = raw_depot if isinstance(raw_depot, str) else "CBT Area"
            num_vehicles = 1
            vehicle_capacity = 3500.0
            algorithm = "2opt_tsp"
            status_code = 400
    else:
        selected_stops = default_stops
        start_depot = "CBT / City Bus Terminal"
        num_vehicles = 1
        vehicle_capacity = 3500.0
        algorithm = "2opt_tsp"
        route_result = plan_optimal_collection_route(
            stops_list=selected_stops,
            start_depot=start_depot,
            num_vehicles=num_vehicles,
            vehicle_capacity_kg=vehicle_capacity,
            algorithm=algorithm,
        )
        status_code = 200

    return render_template(
        "routes.html",
        route_result=route_result,
        localities=HUBBALLI_LOCALITIES,
        depots=HUBBALLI_DEPOTS,
        selected_stops=route_result.get("stops", selected_stops),
        selected_depot=start_depot,
        num_vehicles=num_vehicles,
        vehicle_capacity=vehicle_capacity,
        selected_algo=algorithm,
    ), status_code


@app.route("/api/optimize-route", methods=["POST"])
def api_optimize_route():
    """Stateless JSON endpoint for Hubballi heuristic route optimization."""
    try:
        data = request.get_json(force=False, silent=False)
    except BadRequest:
        return jsonify({
            "success": False,
            "error": "INVALID_JSON",
            "message": "Malformed JSON payload in route optimization request.",
        }), 400

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "error": "INVALID_PAYLOAD",
            "message": "Request body must be a JSON object.",
        }), 400

    raw_stops = data["stops"] if "stops" in data else []
    raw_depot = data["start_depot"] if "start_depot" in data else "CBT Area"
    raw_num_vehicles = data["num_vehicles"] if "num_vehicles" in data else 1
    raw_capacity = data["vehicle_capacity"] if "vehicle_capacity" in data else 3500.0
    raw_algorithm = data["algorithm"] if "algorithm" in data else "2opt_tsp"
    raw_priorities = data["priorities"] if "priorities" in data else {}

    try:
        stops_list, start_depot, num_vehicles, vehicle_capacity, algorithm, priority_override = _parse_route_optimization_params(
            raw_stops=raw_stops,
            raw_depot=raw_depot,
            raw_num_vehicles=raw_num_vehicles,
            raw_capacity=raw_capacity,
            raw_algorithm=raw_algorithm,
            raw_priorities=raw_priorities,
        )
        result = plan_optimal_collection_route(
            stops_list=stops_list,
            start_depot=start_depot,
            num_vehicles=num_vehicles,
            vehicle_capacity_kg=vehicle_capacity,
            algorithm=algorithm,
            priority_override=priority_override,
        )
    except ValueError as exc:
        err_msg = str(exc)
        err_code = (
            "DHARWAD_EXCLUDED" if "dharwad" in err_msg.lower()
            else ("INVALID_DEPOT" if "depot" in err_msg.lower()
            else ("INVALID_CAPACITY" if "capacity" in err_msg.lower()
            else "INVALID_ROUTE_PAYLOAD"))
        )
        return jsonify({
            "success": False,
            "error": err_code,
            "message": err_msg,
        }), 400

    return jsonify(result), 200


@app.route("/api/hubballi-localities", methods=["GET"])
def api_hubballi_localities():
    query = request.args.get("q", "")
    category = request.args.get("category", None)
    priority = request.args.get("priority", None)
    if is_dharwad_locality(query) or "dharwad" in query.strip().lower():
        return jsonify({
            "city": "Hubballi",
            "total_count": 0,
            "localities": [],
            "dharwad_excluded": True,
            "message": "Dharwad localities are excluded from the Hubballi service catalogue.",
        })
    results = search_hubballi_localities(query=query, category=category, priority=priority)
    return jsonify({
        "city": "Hubballi",
        "total_count": len(results),
        "localities": results,
        "dharwad_excluded": True,
    })


# ------------------------------------------------------------------------------
# OFFLINE DUAL-SOURCE GPS TELEMETRY API (STAGE 2: NON-PERSISTENT IN-MEMORY)
# ------------------------------------------------------------------------------
def _is_gps_api_request() -> bool:
    return request.path == "/api/gps/v1" or request.path.startswith("/api/gps/v1/")


def _read_bounded_json_body(max_bytes: int):
    """
    Safely reads request body up to `max_bytes + 1` bytes in 16 KB chunks so
    chunked/unbounded streams without Content-Length cannot exhaust server RAM,
    then parses JSON strictly.
    """
    if request.content_length is not None and request.content_length > max_bytes:
        return None, (
            {
                "error": "PAYLOAD_TOO_LARGE",
                "message": f"Request payload exceeds {max_bytes} byte limit.",
            },
            413,
        )

    buf = bytearray()
    chunk_size = 16384
    while len(buf) <= max_bytes:
        remaining = (max_bytes + 1) - len(buf)
        chunk = request.stream.read(min(chunk_size, remaining))
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > max_bytes:
            return None, (
                {
                    "error": "PAYLOAD_TOO_LARGE",
                    "message": f"Request payload exceeds {max_bytes} byte limit.",
                },
                413,
            )

    if not request.is_json:
        return None, (
            {
                "error": "INVALID_JSON",
                "message": "Request Content-Type must be application/json and body must contain valid JSON.",
            },
            400,
        )

    if not buf or not buf.strip():
        return None, (
            {
                "error": "INVALID_JSON",
                "message": "Request body must contain non-empty valid application/json.",
            },
            400,
        )

    try:
        payload = json.loads(bytes(buf).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None, (
            {
                "error": "INVALID_JSON",
                "message": "Request body must be valid application/json.",
            },
            400,
        )

    if payload is None:
        return None, (
            {
                "error": "INVALID_JSON",
                "message": "Request JSON body cannot be null.",
            },
            400,
        )

    return payload, None


@app.errorhandler(400)
def handle_gps_bad_request(err):
    if _is_gps_api_request():
        return jsonify({
            "error": "BAD_REQUEST",
            "message": getattr(err, "description", "Malformed GPS API request."),
        }), 400
    return err


@app.errorhandler(404)
def handle_gps_not_found(err):
    if _is_gps_api_request():
        return jsonify({
            "error": "ENDPOINT_NOT_FOUND",
            "message": f"GPS API endpoint '{request.path}' does not exist.",
        }), 404
    return err


@app.errorhandler(405)
def handle_gps_method_not_allowed(err):
    if _is_gps_api_request():
        return jsonify({
            "error": "METHOD_NOT_ALLOWED",
            "message": f"HTTP method '{request.method}' is not allowed on '{request.path}'.",
        }), 405
    return err


def _wants_json_error_response() -> bool:
    """Return True when a request targets an API endpoint or prefers a JSON error response."""
    if request.path.startswith("/api/"):
        return True
    if request.is_json:
        return True
    best = request.accept_mimetypes.best_match(["application/json", "text/html"])
    return bool(
        best == "application/json"
        and request.accept_mimetypes[best] > request.accept_mimetypes["text/html"]
    )


@app.errorhandler(413)
@app.errorhandler(RequestEntityTooLarge)
def handle_payload_too_large(err):
    """Handle oversized uploads and HTTP 413 RequestEntityTooLarge safely for HTML and JSON callers."""
    if _is_gps_api_request():
        return jsonify({
            "error": "PAYLOAD_TOO_LARGE",
            "message": f"Request payload exceeds {MAX_BATCH_PAYLOAD_BYTES} byte limit.",
        }), 413

    if _wants_json_error_response():
        return jsonify({
            "success": False,
            "error": "PAYLOAD_TOO_LARGE",
            "message": "Uploaded file or request payload exceeds the maximum allowed size of 16 MB.",
            "max_upload_bytes": MAX_UPLOAD_BYTES,
            "max_upload_mb": 16,
        }), 413

    return render_template("error_413.html", max_upload_mb=16), 413


def _sanitized_internal_error_response():
    """Return a clean, user-friendly HTTP 500 JSON or HTML response without exposing internal details."""
    if _wants_json_error_response():
        return jsonify({
            "success": False,
            "error": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected internal server error occurred. Please try again later.",
        }), 500
    return render_template("error_500.html"), 500


def _sanitized_database_error_response(
    error_code: str = "DATABASE_UNAVAILABLE",
    api_message: str = "The municipal database service is temporarily unavailable.",
    html_message: str = "The municipal database service is temporarily unavailable. Check server configuration and logs.",
):
    """Return a sanitized HTTP 500 response for database/configuration errors without raw driver strings."""
    if _wants_json_error_response():
        return jsonify({
            "success": False,
            "error": error_code,
            "message": api_message,
        }), 500
    return render_template("setup_error.html", error=html_message), 500


@app.errorhandler(500)
@app.errorhandler(Exception)
def handle_unexpected_error(err):
    """
    Catch unexpected application exceptions globally, log technical details server-side,
    and return sanitized HTTP 500 responses while preserving HTTP 4xx handlers cleanly.
    """
    if isinstance(err, HTTPException):
        code = getattr(err, "code", None)
        if code is not None and code != 500:
            return err

    logger.error("Unhandled application error on %s %s: %s", request.method, request.path, err, exc_info=True)
    return _sanitized_internal_error_response()


@app.route("/api/gps/v1/locations/batch", methods=["POST"])
def api_gps_ingest_batch():
    """
    Device-authenticated batch ingestion endpoint for dual-source offline GPS
    (`phone_gps` and vendor-neutral `dedicated_tracker`).
    Enforces header size limit -> authentication -> bounded stream read -> JSON parsing.
    Stage 2 uses volatile in-memory storage and never accesses MySQL.
    """
    if request.content_length is not None and request.content_length > MAX_BATCH_PAYLOAD_BYTES:
        return jsonify({
            "error": "PAYLOAD_TOO_LARGE",
            "message": f"Request payload exceeds {MAX_BATCH_PAYLOAD_BYTES} byte limit.",
        }), 413

    gps_service = _get_gps_service()
    auth_outcome = gps_service.authenticate_http_request(
        authorization_header=request.headers.get("Authorization"),
        header_device_id=request.headers.get("X-Device-Id"),
    )
    if not auth_outcome.authenticated or auth_outcome.device is None:
        return jsonify({
            "error": auth_outcome.error_code,
            "message": auth_outcome.message,
        }), auth_outcome.http_status

    payload, read_error = _read_bounded_json_body(MAX_BATCH_PAYLOAD_BYTES)
    if read_error is not None:
        err_body, err_status = read_error
        return jsonify(err_body), err_status

    body, status_code = gps_service.ingest_batch(payload, auth_outcome.device)
    return jsonify(body), status_code


@app.route("/api/gps/v1/vehicles/<vehicle_id>/latest", methods=["GET"])
def api_gps_vehicle_latest(vehicle_id):
    """
    Returns independent per-device GPS states alongside deterministic primary display state
    per source_type (`phone_gps` vs `dedicated_tracker`) without silent averaging.
    """
    gps_service = _get_gps_service()
    auth_outcome = gps_service.authenticate_http_request(
        authorization_header=request.headers.get("Authorization"),
        header_device_id=request.headers.get("X-Device-Id"),
    )
    if not auth_outcome.authenticated or auth_outcome.device is None:
        return jsonify({
            "error": auth_outcome.error_code,
            "message": auth_outcome.message,
        }), auth_outcome.http_status

    requested_vid = _normalize_vehicle_id(vehicle_id)
    if not requested_vid or requested_vid != auth_outcome.device.bound_vehicle_id:
        return jsonify({
            "error": "DEVICE_VEHICLE_MISMATCH",
            "message": (
                f"Device '{auth_outcome.device.device_id}' is bound to vehicle "
                f"'{auth_outcome.device.bound_vehicle_id}', not '{vehicle_id}'."
            ),
        }), 403

    return jsonify(gps_service.get_vehicle_latest_states(requested_vid)), 200


# ------------------------------------------------------------------------------
# WASTE SEGREGATION & DRAINAGE
# ------------------------------------------------------------------------------
@app.route("/segregation")
def waste_segregation_view():
    return render_template("waste_segregation.html")

APPROVED_HUBBALLI_PIN_CODES: dict[str, str] = {
    "580020": "Hubballi HPO / Head Post Office / Hubballi Tabib Land S.O.",
    "580021": "Hubballi Vidyanagar S.O. (mirrors: Hubli KMC S.O. / Court Complex Hubballi S.O.)",
    "580023": "Hubballi Keshwapur S.O. (PIN also serves peripheral/rural B.O.s)",
    "580024": "Old Hubballi S.O. (PIN also serves peripheral/rural B.O.s)",
    "580025": "Hubballi Navanagar S.O. (mirrors: Amragol B.O. / Bhairidevarkoppa S.O.)",
    "580026": "Hubli Tarihal Indl. Estate S.O. (official India Post/data.gov.in record UNVERIFIED)",
    "580027": "Gokul S.O. (official India Post/data.gov.in record UNVERIFIED; conflicts with legacy 580030 Gokul B.O.)",
    "580028": "Hubballi Mahaveer Galli S.O. (PIN also serves peripheral/rural B.O.s)",
    "580029": "Hubballi Traffic Island S.O. (mirrors: Bharat Mill S.O. / New Cotton Market S.O.)",
    "580030": "Hubballi Udyamanagar S.O. (mirrors: Gandhi Nagar S.O. / Akshaya Colony S.O. / legacy Gokul B.O.)",
    "580031": "Hubballi Engineering College S.O. (mirror: Hubli Unkal S.O.)",
    "580032": "Hubballi Vijayanagar S.O.",
}

DHARWAD_PIN_CODES: dict[str, str] = {
    "580001": "Dharwad H.O. / Dharwad City S.O.",
    "580002": "Dharwad Saraswatpur S.O.",
    "580003": "Dharwad K.V.V. S.O. (Karnatak University)",
    "580004": "Dharwad Vidyagiri S.O.",
    "580005": "Dharwad U.A.S. S.O.",
    "580006": "Dharwad M.J. Nagar S.O. / Kavalgeri B.O. (UNVERIFIED mirror)",
    "580007": "Dharwad R.S. S.O.",
    "580008": "Dharwad K.C. Park S.O. / M.B. Nagar / Narayanpur (UNVERIFIED mirror)",
    "580009": "Dharwad Sattur S.O. / Navalur B.O. / Rayapur B.O. (UNVERIFIED mirror)",
    "580010": "Dharwad Sattur / NGEF Factory Zone (no active India Post office mapped; informal commercial usage)",
    "580011": "Karnataka High Court Bench Dharwad S.O.",
}

_MUNICIPAL_BOUNDARY_CAVEAT = (
    "Postal PIN delivery coverage does not define HDMC Hubballi urban municipal boundaries."
)
_DELIVERY_STATUS_UNVERIFIED = (
    "UNVERIFIED officially (live data.gov.in CSV / 12 Nov 2020 PDF / CAPTCHA locator inaccessible)"
)

PIN_CODE_EVIDENCE_REGISTER: dict[str, dict] = {
    "580020": {
        "pin_code": "580020",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi HPO / Head Post Office", "Hubballi Tabib Land S.O."),
        "mirror_or_unverified_offices": ("Hubli City S.O.", "Mangalwar Peth S.O.", "Sarafkatta S.O.", "Vinobanagar S.O."),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in, dharwad.nic.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580021": {
        "pin_code": "580021",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi Vidyanagar S.O.",),
        "mirror_or_unverified_offices": ("Hubli KMC S.O.", "Court Complex Hubballi S.O."),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580023": {
        "pin_code": "580023",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi Keshwapur S.O.",),
        "mirror_or_unverified_offices": ("Hubli Bengeri S.O.",),
        "rural_branch_offices": (
            "Byahatti", "Sulla", "Kusugal", "Gopankoppa", "Hallihal",
            "Shiraguppi", "Yeraguppi", "Mantur", "Nalawadi",
        ),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580024": {
        "pin_code": "580024",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Old Hubballi S.O.",),
        "mirror_or_unverified_offices": ("Hubli Siddharoodnagar S.O.", "Hubli Nekarnagar S.O."),
        "rural_branch_offices": (
            "Anchatageri", "Belagali", "Katnur", "Guddadhulikatti",
            "Karadikoppa", "Malali", "Rayanal", "Ramankoppa",
        ),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580025": {
        "pin_code": "580025",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi Navanagar S.O.",),
        "mirror_or_unverified_offices": ("Amragol B.O.", "Bhairidevarkoppa S.O."),
        "rural_branch_offices": ("Amragol B.O.",),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580026": {
        "pin_code": "580026",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "UNVERIFIED",
        "confirmed_official_offices": (),
        "mirror_or_unverified_offices": ("Hubli Tarihal Indl. Estate S.O.",),
        "rural_branch_offices": (),
        "official_source": "None (non-postal .gov.in/.nic.in mentions + third-party mirrors only)",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580027": {
        "pin_code": "580027",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "UNVERIFIED",
        "confirmed_official_offices": (),
        "mirror_or_unverified_offices": ("Gokul S.O.",),
        "rural_branch_offices": (),
        "official_source": "None (non-postal .gov.in mentions + third-party mirrors; conflicts with 580030 Gokul B.O. mirrors)",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580028": {
        "pin_code": "580028",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi Mahaveer Galli S.O.",),
        "mirror_or_unverified_offices": ("Hubli Moorsavirmath S.O.", "Hubli Bankapur Chowki S.O."),
        "rural_branch_offices": (
            "Adaragunchi", "Ingalgi", "Sherewad", "Nulvi", "Kubihal", "Mattigatti", "Ramapur",
        ),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580029": {
        "pin_code": "580029",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi Traffic Island S.O.",),
        "mirror_or_unverified_offices": ("Hubli Bharat Mill S.O.", "Hubli New Cotton Market S.O."),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580030": {
        "pin_code": "580030",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi Udyamanagar S.O.",),
        "mirror_or_unverified_offices": ("Hubli Gandhi Nagar S.O.", "Hubli Akshaya Colony S.O.", "Gokul B.O. (legacy/mirror conflict with 580027)"),
        "rural_branch_offices": ("Gokul B.O. (mirror-listed; unresolved vs 580027 Gokul S.O.)",),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580031": {
        "pin_code": "580031",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi Engineering College S.O.",),
        "mirror_or_unverified_offices": ("Hubli Unkal S.O.",),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580032": {
        "pin_code": "580032",
        "jurisdiction_scope": "Hubballi Scope",
        "evidence_classification": "PARTIAL",
        "confirmed_official_offices": ("Hubballi Vijayanagar S.O.",),
        "mirror_or_unverified_offices": (),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580001": {
        "pin_code": "580001",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "PARTIAL",
        "confirmed_official_offices": ("Dharwad H.O. / HPO", "Dharwad City S.O."),
        "mirror_or_unverified_offices": (),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in, dharwad.nic.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580002": {
        "pin_code": "580002",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "PARTIAL",
        "confirmed_official_offices": ("Dharwad Saraswatpur S.O.",),
        "mirror_or_unverified_offices": ("Dharwad S.D.M.E. College S.O.", "Dharwad Tejaswi Nagar S.O."),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580003": {
        "pin_code": "580003",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "PARTIAL",
        "confirmed_official_offices": ("Dharwad K.V.V. S.O.",),
        "mirror_or_unverified_offices": (),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580004": {
        "pin_code": "580004",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "PARTIAL",
        "confirmed_official_offices": ("Dharwad Vidyagiri S.O.",),
        "mirror_or_unverified_offices": (),
        "rural_branch_offices": (),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580005": {
        "pin_code": "580005",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "PARTIAL",
        "confirmed_official_offices": ("Dharwad U.A.S. S.O.",),
        "mirror_or_unverified_offices": ("Narendra B.O.",),
        "rural_branch_offices": ("Narendra B.O.",),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580006": {
        "pin_code": "580006",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "UNVERIFIED",
        "confirmed_official_offices": (),
        "mirror_or_unverified_offices": ("Dharwad M.J. Nagar S.O.", "Kavalgeri B.O."),
        "rural_branch_offices": ("Kavalgeri B.O.",),
        "official_source": "None (third-party mirrors only)",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580007": {
        "pin_code": "580007",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "PARTIAL",
        "confirmed_official_offices": ("Dharwad R.S. S.O.",),
        "mirror_or_unverified_offices": ("Dharwad Kalyan Nagar S.O.",),
        "rural_branch_offices": (
            "Aravatagi", "Chikkamalligawad", "Dharwad Farm", "Dharwad G.T.C.",
            "Honnapur", "Kalkeri", "Kambarganavi", "Kelageri", "Kyarakoppa",
            "Managundi", "Mugad", "Ramapur", "Sadhankeri",
        ),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580008": {
        "pin_code": "580008",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "UNVERIFIED",
        "confirmed_official_offices": (),
        "mirror_or_unverified_offices": ("Dharwad K.C. Park S.O.", "Dharwad M.B. Nagar S.O.", "Dharwad Narayanpur S.O."),
        "rural_branch_offices": (),
        "official_source": "None (third-party mirrors only)",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580009": {
        "pin_code": "580009",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "UNVERIFIED",
        "confirmed_official_offices": (),
        "mirror_or_unverified_offices": ("Dharwad Sattur S.O.", "Navalur B.O.", "Rayapur B.O."),
        "rural_branch_offices": ("Navalur B.O.", "Rayapur B.O."),
        "official_source": "None (third-party mirrors only)",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580010": {
        "pin_code": "580010",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "UNVERIFIED",
        "no_active_india_post_office": True,
        "confirmed_official_offices": (),
        "mirror_or_unverified_offices": (),
        "rural_branch_offices": (),
        "official_source": "None (no India Post H.O./S.O./B.O. mapped; informal commercial/banking Sattur/NGEF usage only)",
        "delivery_status_verification": "UNVERIFIED / NO ACTIVE POST OFFICE FOUND",
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
    "580011": {
        "pin_code": "580011",
        "jurisdiction_scope": "Dharwad Excluded",
        "evidence_classification": "EXCLUDED",
        "postal_record_status": "PARTIAL",
        "confirmed_official_offices": ("Karnataka High Court Bench Dharwad S.O.",),
        "mirror_or_unverified_offices": (),
        "rural_branch_offices": ("Kotur B.O.", "Mummigatti B.O.", "Shinganalli B.O.", "Tegur B.O."),
        "official_source": "indiapost.gov.in",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    },
}


def get_pin_code_evidence(pin_code: str) -> dict:
    """Returns audit evidence metadata for a PIN code with explicit classification."""
    cleaned = (pin_code or "").strip()
    if cleaned in PIN_CODE_EVIDENCE_REGISTER:
        return dict(PIN_CODE_EVIDENCE_REGISTER[cleaned])
    return {
        "pin_code": cleaned,
        "jurisdiction_scope": "Unsupported / Outside Scope",
        "evidence_classification": "UNVERIFIED",
        "confirmed_official_offices": (),
        "mirror_or_unverified_offices": (),
        "rural_branch_offices": (),
        "official_source": "None",
        "delivery_status_verification": _DELIVERY_STATUS_UNVERIFIED,
        "municipal_boundary_caveat": _MUNICIPAL_BOUNDARY_CAVEAT,
    }


def get_geographical_verification_summary() -> dict:
    """Summarizes Issue 1 verification classifications across PIN codes and localities."""
    pin_counts = {label: 0 for label in EVIDENCE_CLASSIFICATIONS}
    for entry in PIN_CODE_EVIDENCE_REGISTER.values():
        cls_name = entry["evidence_classification"]
        pin_counts[cls_name] = pin_counts.get(cls_name, 0) + 1

    locality_register = get_locality_verification_register()
    locality_counts = {label: 0 for label in EVIDENCE_CLASSIFICATIONS}
    for item in locality_register:
        cls_name = item["evidence_classification"]
        locality_counts[cls_name] = locality_counts.get(cls_name, 0) + 1

    return {
        "classifications": EVIDENCE_CLASSIFICATIONS,
        "pin_counts": pin_counts,
        "total_pins": len(PIN_CODE_EVIDENCE_REGISTER),
        "locality_counts": locality_counts,
        "total_localities": len(locality_register),
    }


def _contains_dharwad_reference(value: str) -> bool:
    """Returns True if non-empty input matches an excluded Dharwad locality, mentions Dharwad, or embeds a Dharwad PIN."""
    cleaned = (value or "").strip()
    if not cleaned:
        return False
    if is_dharwad_locality(cleaned) or "dharwad" in cleaned.lower():
        return True
    return any(re.search(rf"\b{pin}\b", cleaned) for pin in DHARWAD_PIN_CODES)


_VALID_DRAINAGE_SEVERITIES = ("Low", "Medium", "High", "Critical")
_DRAINAGE_SEVERITY_MAP = {s.lower(): s for s in _VALID_DRAINAGE_SEVERITIES}
_DRAINAGE_STATUS_ORDER = (
    "Reported",
    "Inspection Scheduled",
    "Clearing In Progress",
    "Resolved",
)
_DRAINAGE_STATUS_INDEX = {s: idx for idx, s in enumerate(_DRAINAGE_STATUS_ORDER)}
_DRAINAGE_CODE_IN_LABEL_RE = re.compile(r"\bDRN-\d{4}-[A-Z0-9]{3,16}\b")


def _parse_drainage_severity(raw_severity) -> tuple[bool, str | None, str | None]:
    """Validate drainage severity against allowed schema ENUM values (Low, Medium, High, Critical)."""
    if raw_severity is None:
        return True, "Medium", None
    cleaned = str(raw_severity).strip()
    canonical = _DRAINAGE_SEVERITY_MAP.get(cleaned.lower())
    if not canonical:
        return (
            False,
            None,
            "Validation Error: Invalid severity level. Choose Low, Medium, High, or Critical.",
        )
    return True, canonical, None


def _validate_drainage_locality_pin_consistency(
    area: str,
    pin_code: str,
    *,
    raw_area: str = "",
    custom_area: str = "",
    location: str = "",
    user_areas: list[dict] | None = None,
) -> tuple[bool, str | None]:
    """
    Validate Hubballi locality-to-PIN consistency using only verified repo evidence:
    1. Documented Rural Postal B.O. -> shared Hubballi PIN (RURAL_POSTAL_BRANCH_OFFICES_BY_PIN).
    2. User-registered custom area PIN consistency stored in session.
    3. Any explicit 580xxx PIN written inside locality or landmark text must match submitted pin_code.
    Urban ward street-delivery boundaries remain unverified in PIN_CODE_EVIDENCE_REGISTER.
    """
    rural_bo = get_rural_postal_branch_office(area)
    if rural_bo and rural_bo.get("postal_pin") and pin_code != rural_bo["postal_pin"]:
        return (
            False,
            f"Validation Error: Rural Branch Office '{rural_bo['branch_office']}' maps to Hubballi shared postal PIN "
            f"'{rural_bo['postal_pin']}', not '{pin_code}'.",
        )

    area_lower = (area or "").strip().lower()
    if user_areas and area_lower:
        for ua in user_areas:
            if (ua.get("name") or "").strip().lower() == area_lower:
                reg_pin = (ua.get("pin_code") or "").strip()
                if reg_pin and reg_pin != pin_code:
                    return (
                        False,
                        f"Validation Error: Registered area '{ua.get('name')}' uses PIN code '{reg_pin}', "
                        f"which conflicts with submitted PIN '{pin_code}'.",
                    )

    for label, text in (("Locality", raw_area), ("Custom locality", custom_area), ("Landmark", location)):
        embedded_pins = re.findall(r"\b580\d{3}\b", text or "")
        for embedded in embedded_pins:
            if embedded != pin_code:
                return (
                    False,
                    f"Validation Error: {label} references PIN code '{embedded}', which conflicts with submitted PIN '{pin_code}'.",
                )
    return True, None


def _strip_drainage_desc_prefix(raw_description: str) -> tuple[str, str]:
    """Extract (issue_type, clean_description) from formatted drainage_reports.description."""
    issue_type = "Drainage blockage"
    clean_desc = (raw_description or "").strip()
    if clean_desc.startswith("[") and "]" in clean_desc:
        issue_type = clean_desc[1:clean_desc.index("]")].strip() or issue_type
        clean_desc = clean_desc[clean_desc.index("]") + 1:].strip()
        if clean_desc.startswith("[Observed:") and "]" in clean_desc:
            clean_desc = clean_desc[clean_desc.index("]") + 1:].strip()
    return issue_type, clean_desc


def _extract_drainage_tracking_code(data_label: str, drainage_id: int, created_at=None) -> str:
    """Resolve DRN-YYYY-XXXXXX tracking code without hardcoding 2026."""
    m = _DRAINAGE_CODE_IN_LABEL_RE.search((data_label or "").upper())
    if m:
        return m.group(0)
    year = datetime.now(timezone.utc).year
    if hasattr(created_at, "year"):
        year = created_at.year
    elif isinstance(created_at, str) and len(created_at) >= 4 and created_at[:4].isdigit():
        year = int(created_at[:4])
    return f"DRN-{year}-{int(drainage_id or 0):04d}"


def _format_drainage_data_label(tracking_code: str, area_label: str) -> str:
    """
    Build data_label for drainage_reports VARCHAR(60) while preventing silent suffix truncation.
    """
    full = f"{tracking_code} | {area_label}"
    if len(full) <= 60:
        return full
    short_labels = {
        "User-Submitted / Pending Verification": "User-Submitted / Pending",
        "Catalogue (Boundary Uncertain)": "Boundary Uncertain",
    }
    compact = f"{tracking_code} | {short_labels.get(area_label, area_label)}"
    if len(compact) > 60:
        logger.warning("Drainage data_label exceeds VARCHAR(60) (%d chars): %s", len(full), full)
        return compact[:60]
    return compact


def detect_duplicate_drainage_complaint(
    area: str,
    location: str,
    issue_type: str,
    description: str,
    active_reports: list[dict],
) -> dict:
    """Detect identical active unresolved drainage complaints for non-destructive flagging."""
    norm = lambda s: re.sub(r"\s+", " ", (s or "").strip().lower())
    target_area = norm(area)
    target_loc = norm(location)
    target_issue = norm(issue_type)
    target_desc = norm(description)

    for row in active_reports or []:
        if (row.get("status") or "").strip() == "Resolved":
            continue
        row_issue, row_clean_desc = _strip_drainage_desc_prefix(row.get("description") or "")
        if (
            norm(row.get("area")) == target_area
            and norm(row.get("location")) == target_loc
            and norm(row_issue) == target_issue
            and norm(row_clean_desc) == target_desc
        ):
            existing_code = row.get("tracking_code") or _extract_drainage_tracking_code(
                row.get("data_label") or "", row.get("drainage_id") or 0
            )
            return {
                "is_duplicate": True,
                "original_drainage_id": row.get("drainage_id"),
                "original_tracking_code": existing_code,
                "message": (
                    f"Potential duplicate of active drainage complaint {existing_code} "
                    f"at {row.get('location')} ({row.get('area')}). Logged for municipal triage."
                ),
            }
    return {"is_duplicate": False, "original_drainage_id": None, "original_tracking_code": None, "message": None}


def _validate_hubballi_drainage_pin(pin_code: str, required: bool = False) -> tuple[bool, str | None]:
    """
    Validates drainage PIN code against verified India Post / data.gov.in Hubballi Urban Area PIN codes.
    Explicitly rejects blank (when required), malformed, Dharwad (580001-580011), and unsupported PINs.
    """
    cleaned = (pin_code or "").strip()
    if not cleaned:
        if required:
            return (
                False,
                "Validation Error: Hubballi PIN code is required. This service accepts complaints only from Hubballi.",
            )
        return True, None
    if not re.fullmatch(r"\d{6}", cleaned):
        return (
            False,
            "Validation Error: Invalid PIN code format. Please enter a 6-digit approved Hubballi PIN code. "
            "This service accepts complaints only from Hubballi.",
        )
    if cleaned in DHARWAD_PIN_CODES:
        return (
            False,
            f"Rejected: PIN code '{cleaned}' identifies a Dharwad location ({DHARWAD_PIN_CODES[cleaned]}) "
            "outside our approved Hubballi scope. This service accepts complaints only from Hubballi.",
        )
    if cleaned not in APPROVED_HUBBALLI_PIN_CODES:
        return (
            False,
            f"Validation Error: PIN code '{cleaned}' is not in the verified Hubballi Urban Area PIN code list. "
            "This service accepts complaints only from Hubballi.",
        )
    return True, None


def _render_drainage_view(track_code: str = "", selected_area: str = "", status_code: int = 200, track_error: str | None = None):
    """Builds context and renders the Hubballi drainage incident page with an explicit HTTP status."""
    track_clean = (track_code or "").strip()
    normalized_track = ""
    track_authorized = False
    if track_clean and not track_error:
        is_valid, normalized_track, _, err_msg = _validate_tracking_code(track_clean, expected_prefix="DRN")
        if not is_valid:
            track_error = err_msg
            if status_code == 200:
                status_code = 400
        else:
            track_authorized = _is_authorized_for_tracking_code(normalized_track)

    raw_list = query_all("SELECT * FROM drainage_reports ORDER BY created_at DESC") or []
    drainage_list = []
    tracked_report = None

    for r in raw_list:
        res = dict(r)
        # Tracking code normalization (supports any 4-digit year, not hardcoded 2026)
        code = res.get("tracking_code")
        data_label = res.get("data_label") or ""
        if not code:
            code = _extract_drainage_tracking_code(
                data_label,
                res.get("drainage_id", 0),
                res.get("created_at"),
            )
        res["tracking_code"] = code
        res["display_code"] = code

        # Parse issue type, observation time, clean description
        raw_desc = res.get("description") or ""
        issue_type, clean_desc = _strip_drainage_desc_prefix(raw_desc)
        obs_time = None
        after_issue = raw_desc[raw_desc.index("]") + 1:].strip() if raw_desc.startswith("[") and "]" in raw_desc else ""
        if after_issue.startswith("[Observed:") and "]" in after_issue:
            obs_time = after_issue[len("[Observed:"):after_issue.index("]")].strip()

        res["issue_type"] = res.get("issue_type") or issue_type
        res["observation_datetime"] = res.get("observation_datetime") or obs_time
        res["clean_description"] = clean_desc

        # Verification, boundary-uncertainty, and rural B.O. safeguard metadata
        area_meta = get_hubballi_locality(res.get("area"))
        rural_bo_meta = get_rural_postal_branch_office(res.get("area"))
        is_user_submitted = (
            "User-Submitted" in data_label
            or res.get("area_source") == "User-Submitted"
            or (area_meta is None and res.get("area") not in HUBBALLI_LOCALITY_COORDS)
        )
        is_boundary_uncertain = bool(
            (area_meta and area_meta.get("boundary_warning"))
            or ("Boundary Uncertain" in data_label)
        )
        res["is_user_submitted"] = is_user_submitted
        res["is_boundary_uncertain"] = is_boundary_uncertain
        res["is_rural_postal_bo"] = bool(rural_bo_meta)
        res["boundary_verification"] = (
            area_meta.get("boundary_verification")
            if area_meta
            else ("Rural Postal B.O. — Outside Confirmed HDMC Urban Wards" if rural_bo_meta else "Pending Verification")
        )
        if is_user_submitted:
            res["area_status"] = "User-Submitted / Pending Verification"
        elif is_boundary_uncertain:
            res["area_status"] = "HDMC Catalogue Locality (Boundary Uncertain)"
        else:
            res["area_status"] = "HDMC Catalogue Locality"

        # Privacy protection: Never expose private reporter contact details, and mask reporter_name unless staff/admin
        res = _sanitize_public_report_row(res, include_absent_name=True)

        drainage_list.append(res)

        if normalized_track and track_authorized and code.upper() == normalized_track:
            tracked_report = res

    if track_clean and not track_error and tracked_report is None:
        track_error = _GENERIC_TRACKING_UNAVAILABLE_MSG
        if status_code == 200:
            status_code = 404

    user_areas = session.get("user_registered_drainage_areas", [])
    catalogue_areas = [loc["name"] for loc in HUBBALLI_LOCALITIES]
    boundary_uncertain_areas = {loc["name"] for loc in HUBBALLI_LOCALITIES if loc.get("boundary_warning")}
    active_user = session.get("user")
    can_update_drainage_status = bool(
        _is_valid_session_user(active_user)
        and has_permission(active_user.get("role"), "drainage:update_status")
    )

    rendered = render_template(
        "drainage_reports.html",
        drainage_list=drainage_list,
        tracked_report=tracked_report,
        track_error=track_error,
        search_code=track_clean,
        user_areas=user_areas,
        catalogue_areas=catalogue_areas,
        boundary_uncertain_areas=boundary_uncertain_areas,
        selected_area=selected_area,
        can_update_drainage_status=can_update_drainage_status,
    )
    if status_code != 200:
        return rendered, status_code
    return rendered


@app.route("/drainage", methods=["GET", "POST"])
def drainage_view():
    if request.method == "POST":
        form_action = (request.form.get("form_action") or "").strip()

        # -------------------------------------------------------------
        # Action 1: Add Affected Area
        # -------------------------------------------------------------
        if form_action == "register_area":
            area_name = (request.form.get("area_name") or "").strip()
            street_landmark = (request.form.get("street_landmark") or "").strip()
            pin_code = (request.form.get("pin_code") or "").strip()
            additional_details = (request.form.get("additional_details") or "").strip()

            if not area_name:
                flash("Area / locality name is required.", "danger")
                return _render_drainage_view(status_code=400)

            # Dharwad jurisdiction checks across all submitted text & PIN fields
            for field_label, field_val in (
                ("Locality", area_name),
                ("Street landmark", street_landmark),
                ("Additional details", additional_details),
            ):
                if _contains_dharwad_reference(field_val):
                    flash(
                        f"Rejected: {field_label} '{field_val}' refers to Dharwad jurisdiction. "
                        "HDMC services only cover Hubballi. Please submit a location within Hubballi.",
                        "danger",
                    )
                    return _render_drainage_view(status_code=400)

            pin_valid, pin_err = _validate_hubballi_drainage_pin(pin_code)
            if not pin_valid:
                flash(pin_err, "danger")
                return _render_drainage_view(status_code=400)

            # Store unlisted/custom area in session as Pending Verification (never modifies HUBBALLI_LOCALITIES)
            rural_bo_meta = get_rural_postal_branch_office(area_name, pin_code)
            user_areas = session.get("user_registered_drainage_areas", [])
            existing = next((a for a in user_areas if a.get("name", "").lower() == area_name.lower()), None)
            if not existing:
                user_areas.append({
                    "name": area_name,
                    "street_landmark": street_landmark,
                    "pin_code": pin_code,
                    "additional_details": additional_details,
                    "status": "User-Submitted / Pending Verification",
                    "is_rural_postal_bo": bool(rural_bo_meta),
                    "boundary_note": (
                        "Rural Postal Branch Office — Postal PIN coverage does not confer HDMC urban approval."
                        if rural_bo_meta
                        else "Pending HDMC municipal boundary verification."
                    ),
                    "created_at": datetime.now(timezone.utc if "timezone" in globals() else None).strftime("%Y-%m-%d %H:%M:%S")
                })
                session["user_registered_drainage_areas"] = user_areas

            log_audit(
                "REGISTER_DRAINAGE_AREA",
                "drainage_reports",
                None,
                f"Registered user area '{area_name}' (PIN: {pin_code or 'N/A'}, rural_bo={bool(rural_bo_meta)}) as Pending Verification",
            )
            flash_msg = (
                f"Affected area '{area_name}' registered successfully as 'User-Submitted / Pending Verification'. "
                "You can now select it to submit your drainage complaint."
            )
            if rural_bo_meta:
                flash_msg += " Note: Rural postal Branch Office settlements remain pending HDMC urban boundary review."
            flash(flash_msg, "success")
            return redirect(url_for("drainage_view", selected_area=area_name))

        # -------------------------------------------------------------
        # Action 2: Report Drainage / Flood Issue Complaint
        # -------------------------------------------------------------
        reporter_name = (request.form.get("reporter_name") or "").strip()
        reporter_contact = (request.form.get("reporter_contact") or "").strip()
        raw_area = (request.form.get("area") or "").strip()
        custom_area = (request.form.get("custom_area") or "").strip()
        area = custom_area if custom_area else raw_area

        location = (request.form.get("location") or "").strip()
        pin_code = (request.form.get("pin_code") or "").strip()
        issue_type = (request.form.get("issue_type") or "Drainage blockage").strip()
        raw_severity = request.form.get("severity")
        raw_description = request.form.get("description")
        obs_datetime = (request.form.get("observation_datetime") or "").strip()

        # Required field validations
        if not reporter_name:
            flash("Reporter Name is required.", "danger")
            return _render_drainage_view(status_code=400)
        if not area:
            flash("Hubballi area / locality is required.", "danger")
            return _render_drainage_view(status_code=400)
        if not location:
            flash("Exact location landmark is required.", "danger")
            return _render_drainage_view(status_code=400)

        sev_valid, severity, sev_err = _parse_drainage_severity(raw_severity)
        if not sev_valid:
            flash(sev_err, "danger")
            return _render_drainage_view(status_code=400)

        desc_valid, desc_err, description = validate_complaint_description(raw_description)
        if not desc_valid:
            flash(desc_err, "danger")
            return _render_drainage_view(status_code=400)

        # Mandatory complaint PIN validation before any further processing or DB insert
        pin_valid, pin_err = _validate_hubballi_drainage_pin(pin_code, required=True)
        if not pin_valid:
            flash(pin_err, "danger")
            return _render_drainage_view(status_code=400)

        # Dharwad exclusion checks across all location-related fields and complaint description
        for field_label, field_val in (
            ("Locality", raw_area),
            ("Custom locality", custom_area),
            ("Exact location landmark", location),
            ("Complaint description", description),
        ):
            if _contains_dharwad_reference(field_val):
                flash(
                    f"Rejected: {field_label} '{field_val}' refers to a Dharwad location outside approved Hubballi scope. "
                    "This service accepts complaints only from Hubballi.",
                    "danger",
                )
                return _render_drainage_view(status_code=400)

        pin_cons_ok, pin_cons_err = _validate_drainage_locality_pin_consistency(
            area,
            pin_code,
            raw_area=raw_area,
            custom_area=custom_area,
            location=location,
            user_areas=session.get("user_registered_drainage_areas", []),
        )
        if not pin_cons_ok:
            flash(pin_cons_err, "danger")
            return _render_drainage_view(status_code=400)

        # Determine canonical catalogue vs boundary-uncertain vs uncatalogued user-submitted area
        loc_meta = get_hubballi_locality(area)
        rural_bo_meta = get_rural_postal_branch_office(area, pin_code)
        is_catalogue_locality = bool(
            (loc_meta and loc_meta.get("city") == "Hubballi")
            or area in HUBBALLI_LOCALITY_COORDS
        )
        is_user_submitted = not is_catalogue_locality
        is_boundary_uncertain = bool(loc_meta and loc_meta.get("boundary_warning"))
        if is_user_submitted:
            area_label = "User-Submitted / Pending Verification"
        elif is_boundary_uncertain:
            area_label = "Catalogue (Boundary Uncertain)"
        else:
            area_label = "HDMC Catalogue Locality"

        # If user typed an uncatalogued Hubballi/rural-PIN area not yet in session, record as Pending Verification
        if is_user_submitted:
            user_areas = session.get("user_registered_drainage_areas", [])
            if not any(a.get("name", "").lower() == area.lower() for a in user_areas):
                user_areas.append({
                    "name": area,
                    "street_landmark": location,
                    "pin_code": pin_code,
                    "additional_details": "",
                    "status": "User-Submitted / Pending Verification",
                    "is_rural_postal_bo": bool(rural_bo_meta),
                    "boundary_note": (
                        "Rural Postal Branch Office — Postal PIN coverage does not confer HDMC urban approval."
                        if rural_bo_meta
                        else "Pending HDMC municipal boundary verification."
                    ),
                    "created_at": datetime.now(timezone.utc if "timezone" in globals() else None).strftime("%Y-%m-%d %H:%M:%S")
                })
                session["user_registered_drainage_areas"] = user_areas

        # Handle optional photo upload
        image_path = None
        photo_file = request.files.get("photo") or request.files.get("drainage_photo")
        if photo_file and photo_file.filename:
            if not allowed_file(photo_file.filename):
                flash("Invalid file format. Only PNG, JPG, JPEG, and WEBP image files are allowed.", "danger")
                return _render_drainage_view(status_code=400)
            ext = photo_file.filename.rsplit(".", 1)[1].lower()
            safe_filename_val = f"drainage_{uuid.uuid4().hex[:8]}.{ext}"
            photo_file.save(os.path.join(UPLOAD_FOLDER, safe_filename_val))
            image_path = f"uploads/{safe_filename_val}"

        # Generate unique non-predictable drainage tracking code (dynamic UTC year) & bind to session
        current_year = datetime.now(timezone.utc).year
        tracking_code = f"DRN-{current_year}-{secrets.token_hex(3).upper()}"

        # Non-destructive duplicate complaint detection against active unresolved drainage reports
        dup_drainage = {"is_duplicate": False, "message": None}
        try:
            active_drainage = query_all(
                "SELECT drainage_id, area, location, description, status, data_label "
                "FROM drainage_reports WHERE status <> 'Resolved'"
            ) or []
            dup_drainage = detect_duplicate_drainage_complaint(
                area, location, issue_type, description, active_drainage
            )
        except Exception as exc:
            logger.warning("Drainage duplicate check skipped due to query error: %s", exc)

        # Format description with issue_type and observation_datetime
        desc_parts = [f"[{issue_type}]"]
        if obs_datetime:
            desc_parts.append(f"[Observed: {obs_datetime}]")
        desc_parts.append(description)
        formatted_description = " ".join(desc_parts)

        # Coordinates: only assign verified catalogue coordinates; uncatalogued areas remain None, None
        if loc_meta and "lat" in loc_meta and "lng" in loc_meta:
            lat, lng = float(loc_meta["lat"]), float(loc_meta["lng"])
        elif area in HUBBALLI_LOCALITY_COORDS:
            lat, lng = HUBBALLI_LOCALITY_COORDS[area]
        else:
            lat, lng = None, None

        # Data label stores tracking code & area verification status within VARCHAR(60)
        data_label_str = _format_drainage_data_label(tracking_code, area_label)

        # Insert into drainage_reports using existing baseline columns
        drainage_id = execute(
            """INSERT INTO drainage_reports 
               (reporter_name, location, area, latitude, longitude, severity, description, image_path, status, data_label)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Reported', %s)""",
            (reporter_name, location, area, lat, lng, severity, formatted_description, image_path, data_label_str)
        )
        _record_owned_tracking_code(tracking_code)

        log_audit("REPORT_DRAINAGE", "drainage_reports", drainage_id, f"Drainage complaint {tracking_code} ({issue_type}) filed at {location} in {area}")
        if dup_drainage.get("is_duplicate"):
            log_audit("DUPLICATE_DRAINAGE_FLAGGED", "drainage_reports", drainage_id, dup_drainage["message"])
            flash(
                f"Drainage incident reported successfully! Your reference number is: {tracking_code}. "
                f"Duplicate Notice: {dup_drainage['message']}",
                "warning",
            )
        else:
            flash(
                f"Drainage incident reported successfully! Your reference number is: {tracking_code}. "
                "HDMC stormwater division has been alerted.",
                "success",
            )
        return redirect(url_for("drainage_view", track=tracking_code))

    # -------------------------------------------------------------
    # GET Request: Display reports, tracking info, and forms
    # -------------------------------------------------------------
    track_code = (request.args.get("track") or "").strip()
    selected_area = (request.args.get("selected_area") or "").strip()
    return _render_drainage_view(track_code=track_code, selected_area=selected_area, status_code=200)

@app.route("/drainage/track")
def drainage_track():
    code = request.args.get("code", "").strip()
    if not code:
        return redirect(url_for("drainage_view"))
    is_valid, normalized_code, prefix, err_msg = _validate_tracking_code(code)
    if not is_valid:
        return _render_drainage_view(track_code=code, status_code=400, track_error=err_msg)
    if prefix == "HBL":
        return redirect(url_for("public_track", code=normalized_code))
    return redirect(url_for("drainage_view", track=normalized_code))

@app.route("/drainage/status/<int:drainage_id>", methods=["POST"])
def drainage_status_update(drainage_id):
    user = session.get("user")
    if not _is_valid_session_user(user) or not has_permission(user.get("role"), "drainage:update_status"):
        return ("Forbidden: Only municipal field operations staff and authorized administrators can update drainage incident statuses.", 403)

    new_status = request.form.get("status", "").strip()
    if new_status not in _DRAINAGE_STATUS_INDEX:
        flash(f"Invalid status '{new_status}'.", "danger")
        return _render_drainage_view(status_code=400)

    if drainage_id <= 0:
        flash("Drainage incident not found.", "danger")
        return _render_drainage_view(status_code=404)

    existing = query_one(
        "SELECT drainage_id, status FROM drainage_reports WHERE drainage_id = %s",
        (drainage_id,),
    )
    if not existing:
        flash(f"Drainage incident #{drainage_id} not found.", "danger")
        return _render_drainage_view(status_code=404)

    current_status = (existing.get("status") or "Reported").strip()
    if current_status == "Resolved":
        flash("Resolved drainage complaints are closed and cannot move backwards or be reopened.", "danger")
        return _render_drainage_view(status_code=400)

    cur_idx = _DRAINAGE_STATUS_INDEX.get(current_status, 0)
    new_idx = _DRAINAGE_STATUS_INDEX[new_status]
    if new_idx < cur_idx:
        flash(
            f"Invalid workflow transition: '{current_status}' cannot move backwards to '{new_status}'.",
            "danger",
        )
        return _render_drainage_view(status_code=400)

    execute("UPDATE drainage_reports SET status = %s WHERE drainage_id = %s", (new_status, drainage_id))
    log_audit("UPDATE_DRAINAGE_STATUS", "drainage_reports", drainage_id, f"Drainage incident #{drainage_id} updated to {new_status} by {user.get('username')}")
    flash(f"Drainage incident #{drainage_id} status updated to '{new_status}'.", "success")
    return redirect(url_for("drainage_view"))

# ------------------------------------------------------------------------------
# AI & MACHINE LEARNING INTERACTIVE ENGINE
# ------------------------------------------------------------------------------
@app.route("/ai")
def ai_modules():
    return render_template("ai.html", cv_result=None)

@app.route("/api/predict-waste", methods=["POST"])
def api_predict_waste():
    data = request.get_json() or {}
    description = data.get("description", "")
    result = predict_waste(description)
    return jsonify(result)

@app.route("/api/classify-image", methods=["POST"])
def api_classify_image():
    """
    Phase 5 API Endpoint: Real-time MobileNetV2 Deep Learning Image Classifier.
    Accepts multipart/form-data with image file ('garbage_image', 'image', or 'file').
    Returns JSON prediction with category, confidence, and class probabilities.
    """
    uploaded_file = None
    for field_name in ["garbage_image", "image", "file", "test_image"]:
        if field_name in request.files:
            candidate = request.files[field_name]
            if candidate and candidate.filename != "":
                uploaded_file = candidate
                break

    if not uploaded_file:
        return jsonify({
            "success": False,
            "error": "No valid image file uploaded. Expected 'garbage_image', 'image', or 'file' in multipart/form-data.",
            "predicted_category": "Unclassified",
            "confidence": 0.0,
            "probabilities": {}
        }), 400

    if not allowed_file(uploaded_file.filename):
        return jsonify({
            "success": False,
            "error": f"Invalid image format. Allowed formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
            "predicted_category": "Unclassified",
            "confidence": 0.0,
            "probabilities": {}
        }), 400

    try:
        result = classify_waste_image(uploaded_file)
        status_code = 200 if result.get("success") else 422
        return jsonify(result), status_code
    except Exception as e:
        logger.error("Error in api_classify_image: %s", e, exc_info=True)
        return jsonify({
            "success": False,
            "error": "INTERNAL_ERROR",
            "message": "An unexpected error occurred while processing the image.",
            "predicted_category": "Unclassified",
            "confidence": 0.0,
            "probabilities": {}
        }), 500

@app.route("/ai/test-cv", methods=["POST"])
def test_cv_image():
    if "test_image" not in request.files:
        flash("Please upload an image to test.", "danger")
        return redirect(url_for("ai_modules"))
    file = request.files["test_image"]
    if file and file.filename != "" and allowed_file(file.filename):
        safe_name = f"test_{uuid.uuid4().hex[:6]}_{secure_filename(file.filename)}"
        file_path = os.path.join(UPLOAD_FOLDER, safe_name)
        file.save(file_path)
        cv_result = analyze_garbage_image(file_path)
        cv_result["image_url"] = url_for("static", filename=f"uploads/{safe_name}")
        return render_template("ai.html", cv_result=cv_result)
    flash(f"Invalid image format. Allowed formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}", "danger")
    return redirect(url_for("ai_modules"))

# ------------------------------------------------------------------------------
# LEAFLET GEOJSON / MAP API
# ------------------------------------------------------------------------------
@app.route("/api/map-data")
def api_map_data():
    raw_reports = query_all(
        "SELECT report_id, tracking_code, location, area, latitude, longitude, waste_category, priority, status, created_at FROM garbage_reports"
    ) or []
    raw_bins = query_all("SELECT bin_code, location_name, area, latitude, longitude, fill_level_percent, status, waste_type, data_label FROM smart_bins") or []
    raw_vehicles = query_all("SELECT vehicle_id, vehicle_number, driver_name, driver_phone, assigned_area, current_lat, current_lng, load_status_percent, vehicle_status, data_label FROM collection_vehicles") or []

    is_staff_or_admin = _is_verified_staff_or_admin()
    can_view_driver = _can_view_driver_contact()
    reports = []
    for r in raw_reports:
        if not is_hubballi_complaint_eligible(r):
            continue
        sanitized = _sanitize_public_report_row(r, is_staff_or_admin=is_staff_or_admin, include_absent_name=False)
        sanitized["area"] = resolve_canonical_hotspot_area(sanitized)
        sanitized["priority"] = normalize_priority(sanitized.get("priority"))
        sanitized["status"] = normalize_complaint_status(sanitized.get("status"))
        sanitized["created_at"] = serialize_timestamp_utc(sanitized.get("created_at"))
        reports.append(sanitized)

    bins = []
    for b in raw_bins:
        if not is_hubballi_complaint_eligible(b):
            continue
        b_dict = dict(b)
        b_dict["fill_level_percent"] = safe_bin_fill_percent(b_dict.get("fill_level_percent"))
        bins.append(b_dict)

    vehicles = []
    for v in _sanitize_vehicle_rows_hubballi(raw_vehicles) or []:
        v_dict = dict(v)
        if not can_view_driver:
            v_dict["driver_phone"] = mask_driver_phone(v_dict.get("driver_phone"))
        vehicles.append(v_dict)
    vehicles = format_provenance_vehicle_rows(vehicles, _get_gps_service())

    drainage = []
    try:
        raw_drainage = query_all("SELECT drainage_id, data_label, location, area, latitude, longitude, severity, status, description FROM drainage_reports") or []
        formatter = globals().get("_format_drainage_report")
        for d in raw_drainage:
            if not is_hubballi_complaint_eligible(d):
                continue
            formatted = formatter(d) if callable(formatter) else dict(d)
            drainage.append(
                _sanitize_public_report_row(formatted, is_staff_or_admin=is_staff_or_admin, include_absent_name=False)
            )
    except Exception:
        drainage = []

    hotspots = compute_hotspot_scores(reports)

    localities = [
        {
            "name": loc["name"],
            "lat": loc["lat"],
            "lng": loc["lng"],
            "ward_no": loc.get("ward_no"),
            "ward_status": loc.get("ward_status", "Unverified / Provisional"),
            "boundary_verification": loc.get("boundary_verification", "UNVERIFIED_PROVISIONAL"),
            "boundary_warning": loc.get("boundary_warning"),
            "category": loc.get("category", "Residential"),
            "default_priority": loc.get("default_priority", "Medium"),
        }
        for loc in HUBBALLI_LOCALITIES
        if not is_dharwad_locality(loc["name"])
    ]

    return jsonify({
        "reports": reports,
        "bins": bins,
        "vehicles": vehicles,
        "drainage": drainage,
        "hotspots": hotspots,
        "localities": localities,
    })

# ------------------------------------------------------------------------------
# 24/7 AREA-WISE LIVE MONITORING & TRACKING SYSTEM
# ------------------------------------------------------------------------------
@app.route("/monitoring")
def live_monitoring_view():
    """
    Renders 24/7 Area-Wise Live Monitoring and Tracking Dashboard
    with interactive Leaflet map, area cleanliness index, real-time vehicle GPS,
    automated alerts feed, and multi-period reports.
    """
    monitoring = _get_live_monitoring_service()
    monitoring.tick()
    summary = monitoring.get_dashboard_summary()
    areas = monitoring.get_all_areas()
    return render_template(
        "live_monitoring.html",
        summary=summary,
        areas=areas,
        localities=HUBBALLI_LOCALITIES,
    )

@app.route("/api/monitoring/summary", methods=["GET"])
def api_monitoring_summary():
    """Returns top-level KPIs for the 24/7 monitoring dashboard."""
    try:
        monitoring = _get_live_monitoring_service()
        monitoring.tick()
        return jsonify(monitoring.get_dashboard_summary())
    except Exception as e:
        logger.error(f"Error in api_monitoring_summary: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Failed to compute monitoring summary."}), 500

@app.route("/api/monitoring/areas", methods=["GET"])
def api_monitoring_areas():
    """Returns monitoring status and cleanliness scores for all 40 Hubballi areas."""
    try:
        monitoring = _get_live_monitoring_service()
        monitoring.tick()
        status_filter = request.args.get("status")
        areas = monitoring.get_all_areas()
        if status_filter:
            norm = status_filter.strip().lower()
            areas = [a for a in areas if a["cleanliness_status"].lower() == norm]
        return jsonify({
            "city": "Hubballi",
            "total_areas": len(areas),
            "areas": areas,
        })
    except Exception as e:
        logger.error(f"Error in api_monitoring_areas: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Failed to retrieve monitoring areas."}), 500

@app.route("/api/monitoring/areas/<locality_name>", methods=["GET"])
def api_monitoring_area_detail(locality_name):
    """Returns comprehensive drilldown profile, active alerts, and event history for an area."""
    try:
        if is_dharwad_locality(locality_name):
            return jsonify({
                "error": "DHARWAD_LOCALITY_EXCLUDED",
                "message": f"Locality '{locality_name}' is in Dharwad and strictly excluded from Hubballi monitoring.",
            }), 400

        monitoring = _get_live_monitoring_service()
        monitoring.tick()
        detail = monitoring.get_area_detail(locality_name)
        if not detail:
            return jsonify({"error": "NOT_FOUND", "message": f"Locality '{locality_name}' not found."}), 404
        return jsonify(detail)
    except Exception as e:
        logger.error(f"Error in api_monitoring_area_detail for {locality_name}: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Failed to retrieve locality details."}), 500

@app.route("/api/monitoring/vehicles", methods=["GET"])
def api_monitoring_vehicles():
    """Returns real-time tracking states for collection vehicles with optional ?since=<iso_utc> delta filtering."""
    try:
        since_raw = request.args.get("since")
        since_dt = None
        if since_raw is not None and since_raw.strip():
            norm_since = since_raw.strip()
            if norm_since.endswith(("Z", "z")):
                norm_since = norm_since[:-1] + "+00:00"
            try:
                parsed_since = datetime.fromisoformat(norm_since)
            except ValueError:
                return jsonify({
                    "error": "INVALID_SINCE_TIMESTAMP",
                    "message": "Query parameter 'since' must be a valid ISO-8601 UTC timestamp.",
                }), 400
            if parsed_since.tzinfo is None:
                return jsonify({
                    "error": "INVALID_SINCE_TIMESTAMP",
                    "message": "Query parameter 'since' must include timezone information (UTC preferred).",
                }), 400
            since_dt = parsed_since.astimezone(timezone.utc)

        is_staff_or_admin = _can_view_driver_contact()

        monitoring = _get_live_monitoring_service()
        monitoring.tick()
        vehicles = monitoring.get_all_vehicles(mask_phone=not is_staff_or_admin, since_utc=since_dt)
        for v in vehicles:
            v.setdefault(
                "telemetry_source",
                "simulated_fleet_demo" if v.get("is_simulated") else v.get("source_type", "phone_gps"),
            )
        return jsonify({
            "vehicles": vehicles,
            "delta_since": since_dt.isoformat() if since_dt is not None else None,
            "server_time_utc": datetime.now(timezone.utc).isoformat(),
        })
    except Exception as e:
        logger.error(f"Error in api_monitoring_vehicles: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Failed to retrieve vehicle telemetry."}), 500

@app.route("/api/monitoring/alerts", methods=["GET"])
def api_monitoring_alerts():
    """Returns multi-category municipal alerts with optional status filtering."""
    try:
        monitoring = _get_live_monitoring_service()
        monitoring.tick()
        status_filter = request.args.get("status")
        alerts = monitoring.get_alerts(status_filter=status_filter)
        return jsonify({
            "count": len(alerts),
            "alerts": alerts,
        })
    except Exception as e:
        logger.error(f"Error in api_monitoring_alerts: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Failed to retrieve alerts."}), 500

@app.route("/api/monitoring/alerts/<alert_id>/ack", methods=["POST"])
@permission_required("monitoring:ack_alert")
def api_monitoring_alert_ack(alert_id):
    """Acknowledges an active municipal alert. Requires Field Operations staff/admin or Super Admin."""
    user = session["user"]
    try:
        monitoring = _get_live_monitoring_service()
        username = user.get("username", "staff")
        success = monitoring.acknowledge_alert(alert_id, acknowledged_by=username)
        if not success:
            return jsonify({"error": "NOT_FOUND", "message": f"Alert '{alert_id}' not found."}), 404

        try:
            log_audit("ACK_MONITORING_ALERT", "monitoring_alerts", None, f"Alert {alert_id} acknowledged by {username}")
        except Exception as audit_err:
            logger.warning(f"Could not record audit log: {audit_err}")

        return jsonify({"success": True, "message": f"Alert {alert_id} acknowledged."})
    except Exception as e:
        logger.error(f"Error acknowledging alert {alert_id}: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Failed to acknowledge alert."}), 500

@app.route("/api/monitoring/alerts/<alert_id>/resolve", methods=["POST"])
@permission_required("monitoring:resolve_alert")
def api_monitoring_alert_resolve(alert_id):
    """Resolves an alert. Requires Field Operations staff/admin or Super Admin."""
    user = session["user"]
    try:
        monitoring = _get_live_monitoring_service()
        username = user.get("username", "staff")
        success = monitoring.resolve_alert_by_id(alert_id)
        if not success:
            return jsonify({"error": "NOT_FOUND", "message": f"Alert '{alert_id}' not found."}), 404

        try:
            log_audit("RESOLVE_MONITORING_ALERT", "monitoring_alerts", None, f"Alert {alert_id} resolved by {username}")
        except Exception as audit_err:
            logger.warning(f"Could not record audit log: {audit_err}")

        return jsonify({"success": True, "message": f"Alert {alert_id} marked as resolved."})
    except Exception as e:
        logger.error(f"Error resolving alert {alert_id}: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Failed to resolve alert."}), 500

@app.route("/api/monitoring/health", methods=["GET"])
def api_monitoring_health():
    """Health check endpoint for 24/7 service architecture and watchdog worker."""
    try:
        monitoring = _get_live_monitoring_service()
        return jsonify(monitoring.get_health_status())
    except Exception as e:
        logger.error(f"Error in api_monitoring_health: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Health check failed."}), 500

@app.route("/api/monitoring/reports", methods=["GET"])
def api_monitoring_reports():
    """Provides time-series aggregate reports (daily, weekly, monthly)."""
    try:
        period = _validate_analytics_period(request.args.get("period", "daily"))
        monitoring = _get_live_monitoring_service()
        monitoring.tick()
        report = monitoring.get_time_series_reports(period=period)
        return jsonify(report)
    except ValueError as exc:
        return jsonify({
            "error": "INVALID_PERIOD",
            "message": str(exc),
            "allowed_periods": list(_ALLOWED_ANALYTICS_PERIODS),
        }), 400
    except Exception as e:
        logger.error(f"Error in api_monitoring_reports: {e}", exc_info=True)
        return jsonify({"error": "INTERNAL_ERROR", "message": "Failed to generate monitoring reports."}), 500

# ------------------------------------------------------------------------------
# HUBBALLI SMART WASTE AI – PROJECT DOCUMENTATION & HDMC BRIEF
# ------------------------------------------------------------------------------
@app.route("/project-docs")
def project_docs():
    return render_template("project_docs.html")


@app.route("/academic-docs")
def academic_docs():
    return render_template("project_docs.html")

@app.route("/hdmc-presentation")
def hdmc_presentation():
    return render_template("hdmc_presentation.html")

# ------------------------------------------------------------------------------
# AUTHENTICATION ROUTES (LOGIN, REGISTER, LOGOUT, QUICK LOGIN)
# ------------------------------------------------------------------------------
def _redirect_url_for_role(role: str) -> str:
    if role == "admin":
        return url_for("admin_portal")
    if role == "staff":
        return url_for("staff_tasks")
    return url_for("dashboard")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET" and _is_valid_session_user(session.get("user")):
        return redirect(_redirect_url_for_role(session["user"].get("role", "")))

    client_ip = get_client_ip(request)

    if request.method == "POST":
        username = request.form.get("username", "").strip()

        # 1. Check rate limit cooldown for this IP and account identifier
        if app.config.get("LOGIN_RATE_LIMIT_ENABLED", True):
            is_limited, retry_after, limit_msg = login_rate_limiter.is_rate_limited(
                ip=client_ip, username=username
            )
            if is_limited:
                new_cap = generate_login_captcha()
                log_audit(
                    "LOGIN_RATE_LIMITED",
                    "users",
                    None,
                    f"Login throttled for IP {client_ip} / account '{username}' (Retry-After: {retry_after}s)",
                )
                flash(limit_msg, "warning")
                headers = {"Retry-After": str(retry_after)}
                if request.headers.get("Accept") == "application/json" or request.is_json:
                    return (
                        jsonify({
                            "success": False,
                            "error": "RATE_LIMITED",
                            "message": limit_msg,
                            "retry_after": retry_after,
                            "new_captcha_id": new_cap["id"],
                            "new_captcha_svg": new_cap["svg"],
                        }),
                        429,
                        headers,
                    )
                return (
                    render_template(
                        "login.html",
                        webauthn_rp_id=_get_webauthn_service().rp_id,
                        captcha_svg=new_cap["svg"],
                        captcha_id=new_cap["id"],
                        rate_limited=True,
                        retry_after=retry_after,
                    ),
                    429,
                    headers,
                )

        captcha_input = request.form.get("captcha", "").strip()
        captcha_id = request.form.get("captcha_id", "").strip()

        # 2. Enforce mandatory server-side CAPTCHA verification before credential validation
        is_valid_cap, cap_err = verify_login_captcha(captcha_input, client_captcha_id=captcha_id)
        if not is_valid_cap:
            if app.config.get("LOGIN_RATE_LIMIT_ENABLED", True):
                login_rate_limiter.record_failure(ip=client_ip, username=username)
            new_cap = generate_login_captcha()
            log_audit("LOGIN_CAPTCHA_FAILED", "users", None, f"CAPTCHA rejected: {cap_err}")
            flash(cap_err, "danger")
            if request.headers.get("Accept") == "application/json" or request.is_json:
                return jsonify({
                    "success": False,
                    "error": "CAPTCHA_FAILED",
                    "message": cap_err,
                    "new_captcha_id": new_cap["id"],
                    "new_captcha_svg": new_cap["svg"],
                }), 400
            return render_template(
                "login.html",
                webauthn_rp_id=_get_webauthn_service().rp_id,
                captcha_svg=new_cap["svg"],
                captcha_id=new_cap["id"],
            ), 400

        # 3. Credential validation
        password = request.form.get("password", "").strip()
        user = query_one("SELECT * FROM users WHERE username = %s", (username,))
        if user and check_password_hash(user["password_hash"], password):
            allowed_demo, block_reason = check_demo_account_login_allowed(
                user,
                submitted_password=password,
                app_config=app.config,
            )
            if not allowed_demo:
                if app.config.get("LOGIN_RATE_LIMIT_ENABLED", True):
                    login_rate_limiter.record_failure(ip=client_ip, username=username)
                new_cap = generate_login_captcha()
                log_audit(
                    "DEMO_CREDENTIAL_BLOCKED",
                    "users",
                    user.get("user_id"),
                    f"Blocked unprovisioned seeded demo password login for '{username}' in strict/production mode",
                )
                msg = block_reason or DEMO_PROVISIONING_REQUIRED_MESSAGE
                flash(msg, "danger")
                if request.headers.get("Accept") == "application/json" or request.is_json:
                    return jsonify({
                        "success": False,
                        "error": "DEMO_CREDENTIAL_PROVISIONING_REQUIRED",
                        "message": msg,
                        "new_captcha_id": new_cap["id"],
                        "new_captcha_svg": new_cap["svg"],
                    }), 403
                return render_template(
                    "login.html",
                    webauthn_rp_id=_get_webauthn_service().rp_id,
                    captcha_svg=new_cap["svg"],
                    captcha_id=new_cap["id"],
                ), 403

            if app.config.get("LOGIN_RATE_LIMIT_ENABLED", True):
                login_rate_limiter.record_success(ip=client_ip, username=username)
            _establish_authenticated_session(user, auth_method="password", password_verified=True)
            log_audit("USER_LOGIN", "users", user["user_id"], f"Password login by {username}")
            flash(f"Welcome back, {user['full_name']}!", "success")
            return redirect(_redirect_url_for_role(user["role"]))
        else:
            if app.config.get("LOGIN_RATE_LIMIT_ENABLED", True):
                is_blocked, cooldown = login_rate_limiter.record_failure(ip=client_ip, username=username)
            else:
                is_blocked, cooldown = False, 0

            new_cap = generate_login_captcha()
            log_audit("LOGIN_FAILED", "users", None, f"Failed password login for {username}")

            if is_blocked:
                block_msg = (
                    f"Too many failed login attempts. For security, login is temporarily restricted. "
                    f"Please try again in {cooldown} seconds."
                )
                flash(block_msg, "warning")
                headers = {"Retry-After": str(cooldown)}
                if request.headers.get("Accept") == "application/json" or request.is_json:
                    return (
                        jsonify({
                            "success": False,
                            "error": "RATE_LIMITED",
                            "message": block_msg,
                            "retry_after": cooldown,
                            "new_captcha_id": new_cap["id"],
                            "new_captcha_svg": new_cap["svg"],
                        }),
                        429,
                        headers,
                    )
                return (
                    render_template(
                        "login.html",
                        webauthn_rp_id=_get_webauthn_service().rp_id,
                        captcha_svg=new_cap["svg"],
                        captcha_id=new_cap["id"],
                        rate_limited=True,
                        retry_after=cooldown,
                    ),
                    429,
                    headers,
                )

            flash("Invalid username or password. Please try again.", "danger")
            if request.headers.get("Accept") == "application/json" or request.is_json:
                return jsonify({
                    "success": False,
                    "error": "INVALID_CREDENTIALS",
                    "message": "Invalid username or password.",
                    "new_captcha_id": new_cap["id"],
                    "new_captcha_svg": new_cap["svg"],
                }), 401
            return render_template(
                "login.html",
                webauthn_rp_id=_get_webauthn_service().rp_id,
                captcha_svg=new_cap["svg"],
                captcha_id=new_cap["id"],
            ), 401

    cap = generate_login_captcha()
    is_limited, retry_after, limit_msg = False, 0, ""
    if app.config.get("LOGIN_RATE_LIMIT_ENABLED", True):
        is_limited, retry_after, limit_msg = login_rate_limiter.is_rate_limited(ip=client_ip)
        if is_limited:
            flash(limit_msg, "warning")

    return render_template(
        "login.html",
        webauthn_rp_id=_get_webauthn_service().rp_id,
        captcha_svg=cap["svg"],
        captcha_id=cap["id"],
        rate_limited=is_limited,
        retry_after=retry_after,
    )


@app.route("/api/captcha/refresh", methods=["GET", "POST"])
def api_refresh_captcha():
    """Generates and returns a fresh CAPTCHA challenge for the current session."""
    cap = generate_login_captcha()
    return jsonify({
        "success": True,
        "captcha_id": cap["id"],
        "captcha_svg": cap["svg"],
    })


@app.route("/quick-login/<username>")
def quick_login(username):
    if is_production_credential_guard_active(app_config=app.config) and is_seeded_demo_account(username):
        cap = generate_login_captcha()
        log_audit("DEMO_QUICK_LOGIN_BLOCKED", "auth", None, f"Blocked demo quick-login for '{username}' in strict/production mode")
        flash(DEMO_PROVISIONING_REQUIRED_MESSAGE, "danger")
        return render_template(
            "login.html",
            webauthn_rp_id=_get_webauthn_service().rp_id,
            captcha_svg=cap["svg"],
            captcha_id=cap["id"],
        ), 403

    if not app.config.get("ENABLE_DEMO_QUICK_LOGIN", False):
        log_audit("QUICK_LOGIN_BLOCKED", "auth", None, f"Blocked disabled quick-login attempt for '{username}'")
        flash("Passwordless quick login is disabled. Sign in with password or biometric passkey.", "danger")
        return render_template("login.html", webauthn_rp_id=_get_webauthn_service().rp_id), 403

    user = query_one("SELECT * FROM users WHERE username = %s", (username,))
    if not user:
        flash("Demo user not found.", "danger")
        return redirect(url_for("login"))

    if (
        (user.get("role") == "admin" or username.strip().lower() == "admin")
        and not app.config.get("ALLOW_ADMIN_DEMO_QUICK_LOGIN", False)
    ):
        log_audit("ADMIN_QUICK_LOGIN_BLOCKED", "users", user.get("user_id"), f"Blocked admin shortcut '{username}'")
        flash("Passwordless admin shortcut is prohibited. Authenticate as administrator with password or passkey.", "danger")
        return render_template("login.html", webauthn_rp_id=_get_webauthn_service().rp_id), 403

    _establish_authenticated_session(user, auth_method="demo_quick_login", password_verified=False)
    log_audit("QUICK_DEMO_LOGIN", "users", user["user_id"], f"Demo login as {username}")
    flash(f"Logged in as {user['full_name']} ({user['role'].upper()}).", "success")
    return redirect(_redirect_url_for_role(user["role"]))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        locality = request.form.get("locality", "Hubballi")
        password = request.form.get("password", "").strip()
        confirm_password = request.form.get("confirm_password", "").strip()

        if not username or not password:
            flash("Username and password are required.", "danger")
            if request.headers.get("Accept") == "application/json" or request.is_json:
                return jsonify({"success": False, "error": "MISSING_FIELDS", "message": "Username and password are required."}), 400
            return render_template("register.html"), 400

        if not confirm_password:
            flash("Please confirm your password.", "danger")
            if request.headers.get("Accept") == "application/json" or request.is_json:
                return jsonify({"success": False, "error": "MISSING_CONFIRMATION", "message": "Please confirm your password."}), 400
            return render_template("register.html"), 400

        if password != confirm_password:
            flash("Password confirmation failed: Passwords do not match. Please re-enter matching passwords.", "danger")
            if request.headers.get("Accept") == "application/json" or request.is_json:
                return jsonify({"success": False, "error": "PASSWORD_MISMATCH", "message": "Passwords do not match."}), 400
            return render_template("register.html"), 400

        existing = query_one("SELECT user_id FROM users WHERE username = %s", (username,))
        if existing:
            flash("Username already exists. Please choose another.", "danger")
            if request.headers.get("Accept") == "application/json" or request.is_json:
                return jsonify({"success": False, "error": "USERNAME_EXISTS", "message": "Username already exists."}), 400
            return redirect(url_for("register"))

        pw_hash = generate_password_hash(password)
        user_id = execute(
            """INSERT INTO users (username, password_hash, full_name, email, phone, role, locality)
               VALUES (%s, %s, %s, %s, %s, 'citizen', %s)""",
            (username, pw_hash, full_name, email, phone, locality)
        )
        log_audit("USER_REGISTER", "users", user_id, f"New citizen account created: {username}")
        flash("Registration successful! You can now sign in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/logout", methods=["POST"])
def logout():
    username = session.get("user", {}).get("username") if isinstance(session.get("user"), dict) else None
    if username:
        log_audit("USER_LOGOUT", "users", session["user"].get("user_id"), f"Signed out {username}")
    session.clear()
    flash("You have been signed out successfully.", "success")
    return redirect(url_for("login"))


# ------------------------------------------------------------------------------
# ACCOUNT SECURITY & WEBAUTHN PASSKEY BIOMETRIC AUTHENTICATION
# ------------------------------------------------------------------------------
@app.route("/account/security")
@login_required
def account_security():
    wa_svc = _get_webauthn_service()
    uid = int(session["user"]["user_id"])
    creds = []
    try:
        creds = wa_svc.list_user_credentials(uid)
    except Exception as exc:
        logger.warning("Could not load user WebAuthn credentials: %s", exc)

    now_ts = time.time()
    pw_ts = session.get("last_password_auth_at")
    stepup_ts = session.get("admin_stepup_verified_at")
    recent_pw_ok = isinstance(pw_ts, (int, float)) and (now_ts - float(pw_ts)) <= 300
    admin_stepup_ok = (
        session["user"]["role"] != "admin"
        or (isinstance(stepup_ts, (int, float)) and (now_ts - float(stepup_ts)) <= 180)
    )
    return render_template(
        "account_security.html",
        credentials=creds,
        recent_password_verified=recent_pw_ok,
        admin_stepup_verified=admin_stepup_ok,
        webauthn_rp_id=wa_svc.rp_id,
    )


@app.route("/api/auth/step-up-password", methods=["POST"])
@login_required
def api_step_up_password():
    """
    Confirms the authenticated user's current password prior to biometric passkey
    enrollment (enforcing fresh password re-verification & admin step-up protection).
    """
    payload = request.get_json(silent=True) or {}
    password = payload.get("password")
    if not isinstance(password, str) or not password.strip():
        return jsonify({"error": "PASSWORD_REQUIRED", "message": "Current account password is required."}), 400

    wa_svc = _get_webauthn_service()
    uid = int(session["user"]["user_id"])
    user = wa_svc.repository.find_user_by_id(uid)
    if user is None or not user.is_active or not check_password_hash(user.password_hash, password.strip()):
        log_audit("STEPUP_AUTH_FAILED", "users", uid, "Failed password confirmation for biometric registration")
        return jsonify({"error": "INVALID_PASSWORD", "message": "Password verification failed."}), 401

    allowed_demo, block_reason = check_demo_account_login_allowed(
        user,
        submitted_password=password.strip(),
        app_config=app.config,
    )
    if not allowed_demo:
        log_audit("DEMO_CREDENTIAL_BLOCKED", "users", uid, f"Blocked step-up using unprovisioned demo password for '{user.username}'")
        return jsonify({
            "error": "DEMO_CREDENTIAL_PROVISIONING_REQUIRED",
            "message": block_reason or DEMO_PROVISIONING_REQUIRED_MESSAGE,
        }), 403

    now_ts = time.time()
    session["last_password_auth_at"] = now_ts
    if user.role == "admin":
        session["admin_stepup_verified_at"] = now_ts
    log_audit("STEPUP_AUTH_SUCCESS", "users", uid, f"Password step-up confirmed for {user.username}")
    return jsonify({
        "status": "verified",
        "role": user.role,
        "admin_stepup_verified": user.role == "admin",
        "valid_for_seconds": 180 if user.role == "admin" else 300,
    }), 200


@app.route("/api/webauthn/register/options", methods=["POST"])
@login_required
def api_webauthn_register_options():
    wa_svc = _get_webauthn_service()
    try:
        wa_svc.validate_request_origin(request.headers.get("Origin"))
        uid = int(session["user"]["user_id"])
        opts = wa_svc.begin_registration(
            user_id=uid,
            last_password_auth_at=session.get("last_password_auth_at"),
            admin_stepup_verified_at=session.get("admin_stepup_verified_at"),
        )
        return jsonify(opts), 200
    except WebAuthnServiceError as exc:
        return jsonify({"error": exc.error_code, "message": exc.message}), exc.http_status


@app.route("/api/webauthn/register/verify", methods=["POST"])
@login_required
def api_webauthn_register_verify():
    wa_svc = _get_webauthn_service()
    payload = request.get_json(silent=True) or {}
    try:
        wa_svc.validate_request_origin(request.headers.get("Origin"))
        uid = int(session["user"]["user_id"])
        cred = wa_svc.complete_registration(
            user_id=uid,
            challenge_id=payload.get("challenge_id", ""),
            credential_payload=payload.get("credential"),
            device_label=payload.get("device_label"),
            last_password_auth_at=session.get("last_password_auth_at"),
            admin_stepup_verified_at=session.get("admin_stepup_verified_at"),
        )
        log_audit(
            "WEBAUTHN_CREDENTIAL_REGISTERED",
            "user_webauthn_credentials",
            cred.cred_pk_id,
            f"Passkey '{cred.device_label}' enrolled by {session['user']['username']} ({cred.registered_role})",
        )
        return jsonify({"status": "registered", "credential": cred.to_public_dict()}), 201
    except WebAuthnServiceError as exc:
        log_audit("WEBAUTHN_REGISTER_FAILED", "user_webauthn_credentials", None, f"{exc.error_code}: {exc.message}")
        return jsonify({"error": exc.error_code, "message": exc.message}), exc.http_status


@app.route("/api/webauthn/login/options", methods=["POST"])
def api_webauthn_login_options():
    wa_svc = _get_webauthn_service()
    payload = request.get_json(silent=True) or {}
    try:
        wa_svc.validate_request_origin(request.headers.get("Origin"))
        opts = wa_svc.begin_authentication(
            username=payload.get("username", ""),
            login_scope=payload.get("login_scope", "standard"),
        )
        return jsonify(opts), 200
    except WebAuthnServiceError as exc:
        return jsonify({"error": exc.error_code, "message": exc.message}), exc.http_status


@app.route("/api/webauthn/login/verify", methods=["POST"])
def api_webauthn_login_verify():
    wa_svc = _get_webauthn_service()
    payload = request.get_json(silent=True) or {}
    try:
        wa_svc.validate_request_origin(request.headers.get("Origin"))
        auth_res = wa_svc.complete_authentication(
            challenge_id=payload.get("challenge_id", ""),
            credential_payload=payload.get("credential"),
            requested_login_scope=payload.get("login_scope"),
        )
        allowed_demo, block_reason = check_demo_account_login_allowed(
            auth_res.user,
            app_config=app.config,
        )
        if not allowed_demo:
            log_audit(
                "DEMO_CREDENTIAL_BLOCKED",
                "users",
                auth_res.user.user_id,
                f"Blocked WebAuthn passkey login for unprovisioned seeded demo account '{auth_res.user.username}'",
            )
            return jsonify({
                "error": "DEMO_CREDENTIAL_PROVISIONING_REQUIRED",
                "message": block_reason or DEMO_PROVISIONING_REQUIRED_MESSAGE,
            }), 403

        _establish_authenticated_session(
            {
                "user_id": auth_res.user.user_id,
                "username": auth_res.user.username,
                "full_name": auth_res.user.full_name,
                "role": auth_res.user.role,
                "locality": auth_res.user.locality,
            },
            auth_method="webauthn",
            password_verified=False,
            admin_stepup=False,
        )
        log_audit(
            "WEBAUTHN_LOGIN_SUCCESS",
            "users",
            auth_res.user.user_id,
            f"Passkey sign-in by {auth_res.user.username} ({auth_res.user.role})",
        )
        return jsonify({
            "status": "authenticated",
            "user": session["user"],
            "auth_method": "webauthn",
            "redirect_url": _redirect_url_for_role(auth_res.user.role),
        }), 200
    except WebAuthnServiceError as exc:
        log_audit("WEBAUTHN_LOGIN_FAILED", "users", None, f"{exc.error_code}: {exc.message}")
        return jsonify({"error": exc.error_code, "message": exc.message}), exc.http_status


@app.route("/api/webauthn/credentials", methods=["GET"])
@login_required
def api_webauthn_list_credentials():
    wa_svc = _get_webauthn_service()
    uid = int(session["user"]["user_id"])
    return jsonify({"credentials": wa_svc.list_user_credentials(uid)}), 200


@app.route("/api/webauthn/credentials/<credential_id>/revoke", methods=["POST"])
@login_required
def api_webauthn_revoke_credential(credential_id):
    wa_svc = _get_webauthn_service()
    payload = request.get_json(silent=True) or {}
    uid = int(session["user"]["user_id"])
    role = session["user"]["role"]
    try:
        cred = wa_svc.revoke_credential(
            actor_user_id=uid,
            actor_role=role,
            credential_id=credential_id,
            reason=payload.get("reason") or "Revoked by account holder",
            allow_admin_override=False,
        )
        log_audit("WEBAUTHN_CREDENTIAL_REVOKED", "user_webauthn_credentials", cred.cred_pk_id, f"Revoked {cred.device_label}")
        return jsonify({"status": "revoked", "credential": cred.to_public_dict()}), 200
    except WebAuthnServiceError as exc:
        return jsonify({"error": exc.error_code, "message": exc.message}), exc.http_status


@app.route("/api/webauthn/credentials/<credential_id>/remove", methods=["POST"])
@login_required
def api_webauthn_remove_credential(credential_id):
    wa_svc = _get_webauthn_service()
    uid = int(session["user"]["user_id"])
    role = session["user"]["role"]
    try:
        cred = wa_svc.remove_credential(
            actor_user_id=uid,
            actor_role=role,
            credential_id=credential_id,
            allow_admin_override=False,
        )
        log_audit("WEBAUTHN_CREDENTIAL_REMOVED", "user_webauthn_credentials", cred.cred_pk_id, f"Removed {cred.device_label}")
        return jsonify({"status": "removed", "credential_id": cred.credential_id}), 200
    except WebAuthnServiceError as exc:
        return jsonify({"error": exc.error_code, "message": exc.message}), exc.http_status


@app.route("/api/admin/webauthn/credentials", methods=["GET"])
@role_required(ROLE_LEGACY_ADMIN)
def api_admin_webauthn_list_credentials():
    wa_svc = _get_webauthn_service()
    actor_role = str(session["user"].get("role") or "")
    return jsonify({"credentials": wa_svc.list_all_credentials_for_admin(actor_role)}), 200


@app.route("/api/admin/webauthn/credentials/<credential_id>/revoke", methods=["POST"])
@role_required(ROLE_LEGACY_ADMIN)
def api_admin_webauthn_revoke_credential(credential_id):
    wa_svc = _get_webauthn_service()
    payload = request.get_json(silent=True) or {}
    uid = int(session["user"]["user_id"])
    actor_role = str(session["user"].get("role") or "")
    try:
        cred = wa_svc.revoke_credential(
            actor_user_id=uid,
            actor_role=actor_role,
            credential_id=credential_id,
            reason=payload.get("reason") or "Compromised credential revoked by administrator",
            allow_admin_override=True,
        )
        log_audit(
            "ADMIN_WEBAUTHN_CREDENTIAL_REVOKED",
            "user_webauthn_credentials",
            cred.cred_pk_id,
            f"Admin revoked credential for user_id={cred.user_id} ({cred.device_label})",
        )
        return jsonify({"status": "revoked", "credential": cred.to_public_dict()}), 200
    except WebAuthnServiceError as exc:
        return jsonify({"error": exc.error_code, "message": exc.message}), exc.http_status


@app.route("/api/admin/webauthn/credentials/<credential_id>/remove", methods=["POST"])
@role_required(ROLE_LEGACY_ADMIN)
def api_admin_webauthn_remove_credential(credential_id):
    wa_svc = _get_webauthn_service()
    uid = int(session["user"]["user_id"])
    actor_role = str(session["user"].get("role") or "")
    try:
        cred = wa_svc.remove_credential(
            actor_user_id=uid,
            actor_role=actor_role,
            credential_id=credential_id,
            allow_admin_override=True,
        )
        log_audit(
            "ADMIN_WEBAUTHN_CREDENTIAL_REMOVED",
            "user_webauthn_credentials",
            cred.cred_pk_id,
            f"Admin removed credential for user_id={cred.user_id} ({cred.device_label})",
        )
        return jsonify({"status": "removed", "credential_id": cred.credential_id}), 200
    except WebAuthnServiceError as exc:
        return jsonify({"error": exc.error_code, "message": exc.message}), exc.http_status

# ------------------------------------------------------------------------------
# GARBAGE VEHICLE SCHEDULING & COLLECTION MANAGEMENT ROUTES
# ------------------------------------------------------------------------------

def _schedule_payload_from_request() -> dict:
    """Extract JSON or HTML form payload safely without throwing on empty bodies."""
    if request.is_json:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return {}
        return data
    data = request.form.to_dict(flat=True)
    days_list = request.form.getlist("collection_days")
    if days_list:
        data["collection_days"] = days_list if len(days_list) > 1 or "," not in days_list[0] else days_list[0]
    return data


def _is_json_schedule_request() -> bool:
    return (
        request.path.startswith("/api/")
        or request.is_json
        or "application/json" in (request.headers.get("Accept") or "")
    )


def _resolve_profile_hubballi_locality(raw_locality: str) -> str:
    cleaned = str(raw_locality or "").strip()
    if cleaned and not is_dharwad_locality(cleaned) and "dharwad" not in cleaned.lower():
        if get_hubballi_locality(cleaned):
            return cleaned
        low = cleaned.lower()
        for loc_obj in HUBBALLI_LOCALITIES:
            if loc_obj["name"].lower() in low or any(a.lower() in low for a in loc_obj.get("aliases", [])):
                return loc_obj["name"]
    return "Vidyanagar"


@app.route("/schedules")
@login_required
def citizen_schedules_view():
    """Public/Citizen-readable Hubballi garbage collection schedules & notifications."""
    svc = _get_vehicle_schedule_service()
    requested_loc = (request.args.get("locality") or "").strip()
    target_date = (request.args.get("date") or "").strip() or None
    if not requested_loc:
        requested_loc = _resolve_profile_hubballi_locality(str((session.get("user") or {}).get("locality") or ""))

    lookup_error = None
    schedule_view = None
    try:
        schedule_view = svc.get_citizen_locality_schedule(
            locality=requested_loc,
            target_date=target_date,
            gps_service=_get_gps_service(),
        )
    except ValueError as exc:
        lookup_error = str(exc)
        schedule_view = svc.get_citizen_locality_schedule(
            locality="Vidyanagar",
            target_date=None,
            gps_service=_get_gps_service(),
        )

    all_active_schedules = svc.list_schedules(status="Active", include_driver_contact=False)
    reports = svc.get_reports(target_date=schedule_view["service_date"])
    user_role = (session.get("user") or {}).get("role")
    can_admin_schedule = bool(
        has_permission(user_role, "fleet:approve_area") or has_permission(user_role, "dashboard:fleet")
    )
    return render_template(
        "citizen_schedules.html",
        schedule_view=schedule_view,
        lookup_error=lookup_error,
        requested_locality=requested_loc,
        all_active_schedules=all_active_schedules,
        coverage=reports["locality_coverage"],
        canonical_localities=[loc["name"] for loc in HUBBALLI_LOCALITIES],
        can_admin_schedule=can_admin_schedule,
    )


@app.route("/api/citizen/schedules")
@login_required
def api_citizen_schedules():
    """Citizen JSON endpoint for Hubballi locality collection schedule & in-app notifications."""
    svc = _get_vehicle_schedule_service()
    requested_loc = (request.args.get("locality") or "").strip()
    if not requested_loc:
        requested_loc = _resolve_profile_hubballi_locality(str((session.get("user") or {}).get("locality") or ""))
    target_date = (request.args.get("date") or "").strip() or None

    try:
        payload = svc.get_citizen_locality_schedule(
            locality=requested_loc,
            target_date=target_date,
            gps_service=_get_gps_service(),
        )
        return jsonify({"success": True, **payload}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": "VALIDATION_ERROR", "message": str(exc)}), 400


@app.route("/driver/schedules")
@permission_required("tasks:assigned_only", "dashboard:fleet", "fleet:approve_area")
def driver_schedules_view():
    """Driver schedule dashboard showing only authorized driver stops & timings."""
    svc = _get_vehicle_schedule_service()
    user = session["user"]
    role = user.get("role")
    can_view_all = bool(has_permission(role, "dashboard:fleet") or has_permission(role, "fleet:approve_area"))
    show_all = can_view_all and request.args.get("view", "all" if can_view_all else "mine").lower() == "all"
    target_date = (request.args.get("date") or "").strip() or None

    try:
        driver_data = svc.get_driver_dashboard_data(
            user=user,
            target_date=target_date,
            view_all_drivers=show_all,
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        driver_data = svc.get_driver_dashboard_data(user=user, view_all_drivers=show_all)

    return render_template(
        "driver_schedules.html",
        driver_data=driver_data,
        can_view_all=can_view_all,
        show_all=show_all,
    )


@app.route("/driver/schedules/<int:schedule_id>/status", methods=["POST"])
@app.route("/api/driver/schedules/<int:schedule_id>/status", methods=["POST"])
@permission_required("tasks:assigned_only", "dashboard:fleet", "fleet:approve_area")
def driver_update_schedule_status(schedule_id: int):
    """Allow assigned drivers (or fleet admin override) to update Completed/Missed status."""
    svc = _get_vehicle_schedule_service()
    user = session["user"]
    role = user.get("role")
    is_admin_override = bool(has_permission(role, "dashboard:fleet") or has_permission(role, "fleet:approve_area"))
    payload = _schedule_payload_from_request()
    collection_status = payload.get("collection_status") or payload.get("status") or ""
    missed_reason = payload.get("missed_reason") or payload.get("reason") or ""
    service_date = payload.get("service_date") or None

    try:
        record = svc.record_collection_status(
            schedule_id=schedule_id,
            collection_status=collection_status,
            service_date=service_date,
            missed_reason=missed_reason,
            actor_user=user,
            is_admin_override=is_admin_override,
        )
        log_audit(
            "DRIVER_COLLECTION_STATUS",
            "vehicle_collection_logs",
            record["log_id"],
            f"Schedule #{schedule_id} ({record['locality']}) marked {record['collection_status']}",
        )
        if record["collection_status"] == "Missed":
            try:
                mon = _get_live_monitoring_service()
                if hasattr(mon, "record_external_alert"):
                    mon.record_external_alert(
                        alert_type="MISSED_COLLECTION",
                        area=record["locality"],
                        message=f"Missed collection reported for {record['locality']} ({record['vehicle_number']}): {record['missed_reason']}",
                    )
            except Exception as alert_err:
                logger.warning("Could not sync missed collection alert: %s", alert_err)

        if _is_json_schedule_request():
            return jsonify({"success": True, "record": record}), 200
        flash(f"Updated {record['locality']} collection status to {record['collection_status']}.", "success")
        return redirect(url_for("driver_schedules_view"))
    except PermissionError as exc:
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "FORBIDDEN_DRIVER_ASSIGNMENT", "message": str(exc)}), 403
        flash(str(exc), "danger")
        return "Forbidden", 403
    except KeyError as exc:
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "SCHEDULE_NOT_FOUND", "message": str(exc)}), 404
        flash(str(exc), "danger")
        return "Not Found", 404
    except ValueError as exc:
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "VALIDATION_ERROR", "message": str(exc)}), 400
        flash(str(exc), "danger")
        return redirect(url_for("driver_schedules_view")), 400


@app.route("/admin/fleet/schedules")
@permission_required("fleet:approve_area", "dashboard:fleet")
def admin_fleet_schedules_view():
    """Authorized administrator workspace for Hubballi vehicle scheduling, missed logs & analytics."""
    svc = _get_vehicle_schedule_service()
    filter_loc = (request.args.get("locality") or "").strip() or None
    filter_veh = (request.args.get("vehicle_number") or "").strip() or None
    filter_status = (request.args.get("status") or "").strip() or None
    target_date = (request.args.get("date") or "").strip() or None

    schedules = svc.list_schedules(
        locality=filter_loc,
        vehicle_number=filter_veh,
        status=filter_status,
        include_driver_contact=True,
    )
    fleet_roster = svc.get_fleet_roster(include_contact=True)
    missed_logs = svc.list_collection_logs(status="Missed")
    rescheduled_logs = svc.list_collection_logs(status="Rescheduled")
    completed_logs = svc.list_collection_logs(status="Completed")

    try:
        reports = svc.get_reports(target_date=target_date)
    except ValueError:
        reports = svc.get_reports()

    staff_candidates = _safe_dashboard_query_all(
        "SELECT user_id, username, full_name FROM users WHERE role = 'staff' ORDER BY full_name ASC"
    ) or []

    return render_template(
        "admin_schedules.html",
        schedules=schedules,
        fleet_roster=fleet_roster,
        staff_candidates=staff_candidates,
        approved_depots=APPROVED_SCHEDULE_DEPOTS,
        weekday_codes=WEEKDAY_CODES,
        canonical_localities=[loc["name"] for loc in HUBBALLI_LOCALITIES],
        missed_logs=missed_logs,
        rescheduled_logs=rescheduled_logs,
        completed_logs=completed_logs,
        reports=reports,
        filter_loc=filter_loc or "",
        filter_veh=filter_veh or "",
        filter_status=filter_status or "",
    )


@app.route("/api/schedules", methods=["GET", "POST"])
@app.route("/admin/fleet/schedules/create", methods=["POST"])
@permission_required("fleet:approve_area", "dashboard:fleet")
def api_schedules_collection():
    """List or create garbage vehicle collection schedules (Admin/Fleet only)."""
    svc = _get_vehicle_schedule_service()
    if request.method == "GET":
        items = svc.list_schedules(
            locality=request.args.get("locality"),
            vehicle_number=request.args.get("vehicle_number"),
            status=request.args.get("status"),
            shift=request.args.get("shift"),
            day=request.args.get("day"),
            include_driver_contact=_can_view_driver_contact(),
        )
        return jsonify({"success": True, "count": len(items), "schedules": items}), 200

    payload = _schedule_payload_from_request()
    actor = session["user"]
    try:
        created = svc.create_schedule(
            vehicle_number=payload.get("vehicle_number"),
            driver_name=payload.get("driver_name"),
            driver_username=payload.get("driver_username"),
            assigned_staff_id=payload.get("assigned_staff_id"),
            depot_name=payload.get("depot_name", "CBT Central"),
            locality=payload.get("locality"),
            collection_days=payload.get("collection_days"),
            shift=payload.get("shift", "Morning"),
            expected_time=payload.get("expected_time"),
            window_end_time=payload.get("window_end_time"),
            start_date=payload.get("start_date"),
            end_date=payload.get("end_date"),
            is_simulated=False,
            data_label="Admin Configured Schedule",
            created_by=actor.get("username", "admin"),
        )
        log_audit(
            "SCHEDULE_CREATED",
            "vehicle_schedules",
            created["schedule_id"],
            f"Created schedule {created['schedule_code']} for {created['locality']} ({created['vehicle_number']})",
        )
        if _is_json_schedule_request():
            return jsonify({"success": True, "schedule": created}), 201
        flash(
            f"Schedule {created['schedule_code']} created for {created['locality']} ({created['locality_verification_status']}).",
            "success",
        )
        return redirect(url_for("admin_fleet_schedules_view"))
    except ValueError as exc:
        msg = str(exc)
        status_code = 409 if msg.startswith("Schedule conflict:") else 400
        if _is_json_schedule_request():
            err_code = "CONFLICTING_VEHICLE_ASSIGNMENT" if status_code == 409 else "VALIDATION_ERROR"
            return jsonify({"success": False, "error": err_code, "message": msg}), status_code
        flash(msg, "danger")
        return redirect(url_for("admin_fleet_schedules_view")), status_code


@app.route("/admin/fleet/schedules/<int:schedule_id>/edit", methods=["POST"])
@app.route("/api/schedules/<int:schedule_id>", methods=["PUT", "POST"])
@permission_required("fleet:approve_area", "dashboard:fleet")
def api_schedule_edit(schedule_id: int):
    """Edit an existing collection schedule safely (with vehicle conflict re-check)."""
    svc = _get_vehicle_schedule_service()
    payload = _schedule_payload_from_request()
    actor = session["user"]
    try:
        updated = svc.update_schedule(
            schedule_id,
            vehicle_number=payload.get("vehicle_number"),
            driver_name=payload.get("driver_name"),
            driver_username=payload.get("driver_username"),
            assigned_staff_id=payload.get("assigned_staff_id"),
            depot_name=payload.get("depot_name"),
            locality=payload.get("locality"),
            collection_days=payload.get("collection_days"),
            shift=payload.get("shift"),
            expected_time=payload.get("expected_time"),
            window_end_time=payload.get("window_end_time"),
            start_date=payload.get("start_date"),
            end_date=payload.get("end_date"),
            updated_by=actor.get("username", "admin"),
            actor_role=actor.get("role"),
        )
        log_audit(
            "SCHEDULE_UPDATED",
            "vehicle_schedules",
            schedule_id,
            f"Updated schedule {updated['schedule_code']} ({updated['locality']})",
        )
        if _is_json_schedule_request():
            return jsonify({"success": True, "schedule": updated}), 200
        flash(f"Schedule {updated['schedule_code']} updated successfully.", "success")
        return redirect(url_for("admin_fleet_schedules_view"))
    except KeyError as exc:
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "SCHEDULE_NOT_FOUND", "message": str(exc)}), 404
        flash(str(exc), "danger")
        return "Not Found", 404
    except ValueError as exc:
        msg = str(exc)
        status_code = 409 if msg.startswith("Schedule conflict:") else 400
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "SCHEDULE_UPDATE_REJECTED", "message": msg}), status_code
        flash(msg, "danger")
        return redirect(url_for("admin_fleet_schedules_view")), status_code


@app.route("/admin/fleet/schedules/<int:schedule_id>/status", methods=["POST"])
@app.route("/api/schedules/<int:schedule_id>/status", methods=["POST"])
@permission_required("fleet:approve_area", "dashboard:fleet")
def api_schedule_status_toggle(schedule_id: int):
    """Pause, resume, or cancel a schedule (Admin/Fleet only)."""
    svc = _get_vehicle_schedule_service()
    payload = _schedule_payload_from_request()
    new_status = payload.get("schedule_status") or payload.get("status") or ""
    actor = session["user"]
    try:
        updated = svc.set_schedule_status(
            schedule_id,
            new_status,
            actor_username=actor.get("username", "admin"),
            actor_role=actor.get("role"),
        )
        log_audit(
            "SCHEDULE_STATUS_CHANGE",
            "vehicle_schedules",
            schedule_id,
            f"Schedule {updated['schedule_code']} changed to {updated['schedule_status']}",
        )
        if _is_json_schedule_request():
            return jsonify({"success": True, "schedule": updated}), 200
        flash(f"Schedule {updated['schedule_code']} marked {updated['schedule_status']}.", "success")
        return redirect(url_for("admin_fleet_schedules_view"))
    except KeyError as exc:
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "SCHEDULE_NOT_FOUND", "message": str(exc)}), 404
        flash(str(exc), "danger")
        return "Not Found", 404
    except ValueError as exc:
        msg = str(exc)
        status_code = 409 if "conflict" in msg.lower() else 400
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "SCHEDULE_STATUS_REJECTED", "message": msg}), status_code
        flash(msg, "danger")
        return redirect(url_for("admin_fleet_schedules_view")), status_code


@app.route("/admin/fleet/schedules/<int:schedule_id>/reschedule", methods=["POST"])
@app.route("/api/schedules/<int:schedule_id>/reschedule", methods=["POST"])
@permission_required("fleet:approve_area", "dashboard:fleet")
def api_schedule_reschedule_missed(schedule_id: int):
    """Reschedule a missed collection stop and emit confirmed in-app citizen notice."""
    svc = _get_vehicle_schedule_service()
    payload = _schedule_payload_from_request()
    actor = session["user"]
    try:
        record = svc.reschedule_missed_collection(
            schedule_id=schedule_id,
            service_date=payload.get("service_date"),
            new_date=payload.get("new_date"),
            new_time=payload.get("new_time"),
            new_vehicle_number=payload.get("new_vehicle_number") or None,
            notes=payload.get("notes") or "",
            actor_username=actor.get("username", "admin"),
            actor_role=actor.get("role"),
        )
        log_audit(
            "MISSED_COLLECTION_RESCHEDULED",
            "vehicle_collection_logs",
            record["log_id"],
            f"Rescheduled {record['locality']} to {record['rescheduled_date']} {record['rescheduled_time']}",
        )
        if _is_json_schedule_request():
            return jsonify({"success": True, "record": record}), 200
        flash(
            f"Rescheduled collection for {record['locality']} to {record['rescheduled_date']} at {record['rescheduled_time']}.",
            "success",
        )
        return redirect(url_for("admin_fleet_schedules_view"))
    except KeyError as exc:
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "SCHEDULE_NOT_FOUND", "message": str(exc)}), 404
        flash(str(exc), "danger")
        return "Not Found", 404
    except ValueError as exc:
        msg = str(exc)
        status_code = 409 if "occupied" in msg.lower() else 400
        if _is_json_schedule_request():
            return jsonify({"success": False, "error": "RESCHEDULE_REJECTED", "message": msg}), status_code
        flash(msg, "danger")
        return redirect(url_for("admin_fleet_schedules_view")), status_code


@app.route("/api/schedules/reports")
@permission_required("fleet:approve_area", "dashboard:fleet")
def api_schedules_reports():
    """Return daily, weekly, 40-locality coverage, missed, utilization & driver assignment reports."""
    svc = _get_vehicle_schedule_service()
    period = request.args.get("period")
    target_date = (request.args.get("date") or "").strip() or None
    try:
        report = svc.get_reports(target_date=target_date, period=period)
        return jsonify({"success": True, **report}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": "INVALID_REPORT_PARAMETER", "message": str(exc)}), 400


# ------------------------------------------------------------------------------
# LEGACY ROUTES (PRESERVED UNCHANGED)
# ------------------------------------------------------------------------------
@app.route("/shops")
def shops():
    rows = query_all("SELECT * FROM shops ORDER BY shop_name")
    return render_template("shops.html", rows=rows)

@app.route("/residential")
def residential():
    rows = query_all("SELECT * FROM residential_streets ORDER BY street_name")
    return render_template("residential.html", rows=rows)

@app.route("/violations")
def violations():
    rows = query_all("SELECT * FROM violation_records ORDER BY created_at DESC")
    return render_template("violations.html", rows=rows)

@app.route("/green")
def green():
    rows = query_all("SELECT * FROM green_spaces ORDER BY created_at DESC")
    return render_template("green.html", rows=rows)

@app.route("/about")
def about():
    return render_template("about.html")

@app.errorhandler(DatabaseConfigurationError)
def database_config_error(error):
    logger.error("Database configuration error encountered during request: %s", error, exc_info=True)
    return _sanitized_database_error_response(
        error_code="DATABASE_CONFIGURATION_ERROR",
        api_message="Server database credentials are missing or invalid in environment.",
        html_message="Server database configuration is missing or invalid. Please check .env setup and server logs.",
    )


@app.errorhandler(Error)
def database_error(error):
    logger.error("Database error encountered on %s %s: %s", request.method, request.path, error, exc_info=True)
    return _sanitized_database_error_response()

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true", port=5000)
