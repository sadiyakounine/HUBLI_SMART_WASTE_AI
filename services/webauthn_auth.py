# ==============================================================================
# Hubli Smart Waste AI — Secure WebAuthn / Passkey Authentication Service
# Stage 2: Public-Key Biometric Login & Management for Users and Administrators
# Security: Zero Biometric Template Storage | Single-Use Challenges | Strict Role Binding
# ==============================================================================

"""
WebAuthn / Passkey authentication and credential lifecycle management for both
ordinary users (citizen, shopkeeper, resident, staff) and HDMC administrators.

Security Invariants:
1. Biometric verification (fingerprint, face recognition, Windows Hello PIN) occurs
   exclusively inside the client's platform/hardware authenticator enclave.
2. This service NEVER accepts, processes, transmits, or stores biometric images,
   raw scans, or biometric templates — only FIDO2 public keys and metadata.
3. Registration requires an active authenticated session PLUS recent password
   verification (and explicit recent admin step-up verification for administrators).
4. Single-use cryptographic challenges enforce short TTL, exact RP ID, strict
   Origin allowlist, UP+UV flags, monotonic sign counters, and ownership/role binding.
5. An ordinary user credential can NEVER authenticate as an administrator.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

logger = logging.getLogger("HubliSmartWaste.WebAuthn")

VALID_ROLES = ("citizen", "shopkeeper", "resident", "staff", "admin")
DEFAULT_CHALLENGE_TTL_SECONDS = 120
RECENT_PASSWORD_MAX_AGE_SECONDS = 300        # 5 minutes for ordinary user passkey enrollment
ADMIN_STEPUP_PASSWORD_MAX_AGE_SECONDS = 180  # 3 minutes for administrator enrollment step-up
VALID_LOGIN_SCOPES = ("standard", "admin")
DEVICE_LABEL_PATTERN = re.compile(r"^[A-Za-z0-9 ._()-]{1,80}$")

# Guardrail against accidental or malicious transmission of biometric payloads
FORBIDDEN_BIOMETRIC_FIELD_NAMES = frozenset({
    "fingerprint",
    "fingerprint_data",
    "fingerprint_image",
    "face_image",
    "face_data",
    "iris_scan",
    "palm_print",
    "biometric_template",
    "biometric_data",
    "raw_biometric",
    "template_bytes",
})

_VALID_TRANSPORTS = {t.value for t in AuthenticatorTransport}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _format_utc(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return _as_utc(dt).isoformat().replace("+00:00", "Z")


def _assert_no_biometric_payload(obj: Any, _depth: int = 0) -> None:
    """Recursively rejects any unexpected raw biometric data or template keys."""
    if _depth > 8:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k.strip().lower() in FORBIDDEN_BIOMETRIC_FIELD_NAMES:
                raise WebAuthnServiceError(
                    "FORBIDDEN_BIOMETRIC_DATA",
                    400,
                    f"Biometric data field '{k}' is forbidden. Server accepts public-key WebAuthn assertions only.",
                )
            _assert_no_biometric_payload(v, _depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_biometric_payload(item, _depth + 1)


def sanitize_device_label(raw_label: Any, fallback: str = "Registered Passkey") -> str:
    if not isinstance(raw_label, str) or not raw_label.strip():
        return fallback
    cleaned = " ".join(raw_label.strip().split())[:80]
    if not DEVICE_LABEL_PATTERN.match(cleaned):
        raise WebAuthnServiceError(
            "INVALID_DEVICE_LABEL",
            400,
            "Device label may contain letters, numbers, spaces, '.', '_', '-', and parentheses (max 80 chars).",
        )
    return cleaned


class WebAuthnServiceError(Exception):
    """Structured domain exception for WebAuthn authorization & validation failures."""

    def __init__(self, error_code: str, http_status: int, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.http_status = http_status
        self.message = message


# ------------------------------------------------------------------------------
# DOMAIN DATA MODELS (PUBLIC KEYS & ACCOUNT BINDINGS ONLY)
# ------------------------------------------------------------------------------
@dataclass(frozen=True)
class UserAccount:
    user_id: int
    username: str
    full_name: str
    role: str
    locality: str
    password_hash: str
    is_active: bool = True

    def __post_init__(self) -> None:
        if self.role not in VALID_ROLES:
            raise ValueError(f"Unsupported user role: {self.role!r}")

    @classmethod
    def from_row(cls, row: Dict[str, Any]) -> "UserAccount":
        return cls(
            user_id=int(row["user_id"]),
            username=str(row["username"]),
            full_name=str(row["full_name"]),
            role=str(row["role"]),
            locality=str(row.get("locality") or "Hubballi"),
            password_hash=str(row.get("password_hash") or ""),
            is_active=bool(row.get("is_active", True)),
        )


@dataclass
class StoredWebAuthnCredential:
    cred_pk_id: Optional[int]
    user_id: int
    credential_id: str          # Base64URL encoded credential ID
    public_key_b64: str         # Base64URL encoded COSE public key
    sign_count: int
    transports: Tuple[str, ...]
    aaguid: str
    device_label: str
    credential_device_type: str
    registered_role: str
    is_active: bool = True
    created_at: datetime = field(default_factory=_utc_now)
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    revoked_reason: Optional[str] = None
    owner_username: Optional[str] = None
    owner_role: Optional[str] = None

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "credential_id": self.credential_id,
            "user_id": self.user_id,
            "owner_username": self.owner_username,
            "owner_role": self.owner_role or self.registered_role,
            "registered_role": self.registered_role,
            "device_label": self.device_label,
            "credential_device_type": self.credential_device_type,
            "transports": list(self.transports),
            "aaguid": self.aaguid,
            "sign_count": self.sign_count,
            "is_active": bool(self.is_active),
            "created_at": _format_utc(self.created_at),
            "last_used_at": _format_utc(self.last_used_at),
            "revoked_at": _format_utc(self.revoked_at),
            "revoked_reason": self.revoked_reason,
        }


@dataclass
class PendingChallenge:
    challenge_id: str
    ceremony_type: str          # 'registration' or 'authentication'
    challenge_b64: str
    user_id: Optional[int]
    expected_role: Optional[str]
    login_scope: str
    rp_id: str
    expires_at: datetime
    consumed: bool = False


@dataclass(frozen=True)
class AuthenticationSuccess:
    user: UserAccount
    credential_id: str
    new_sign_count: int
    authenticated_at: datetime


# ------------------------------------------------------------------------------
# REPOSITORY ABSTRACTION (MYSQL + IN-MEMORY FOR ISOLATED TESTS)
# ------------------------------------------------------------------------------
class WebAuthnRepository(ABC):
    """Separates WebAuthn credential/challenge persistence from verification logic."""

    storage_mode: str = "abstract"

    @abstractmethod
    def find_user_by_username(self, username: str) -> Optional[UserAccount]:
        pass

    @abstractmethod
    def find_user_by_id(self, user_id: int) -> Optional[UserAccount]:
        pass

    @abstractmethod
    def save_challenge(self, challenge: PendingChallenge) -> None:
        pass

    @abstractmethod
    def consume_challenge(
        self,
        challenge_id: str,
        ceremony_type: str,
        expected_user_id: Optional[int],
        now: datetime,
    ) -> Optional[PendingChallenge]:
        """Atomically verifies single-use & TTL, marks consumed, and returns challenge or None."""

    @abstractmethod
    def create_credential(self, credential: StoredWebAuthnCredential) -> StoredWebAuthnCredential:
        pass

    @abstractmethod
    def get_credential_by_id(self, credential_id: str) -> Optional[StoredWebAuthnCredential]:
        pass

    @abstractmethod
    def list_credentials_for_user(self, user_id: int) -> List[StoredWebAuthnCredential]:
        pass

    @abstractmethod
    def list_all_credentials(self) -> List[StoredWebAuthnCredential]:
        pass

    @abstractmethod
    def update_sign_count_and_last_used(self, credential_id: str, new_sign_count: int, used_at: datetime) -> None:
        pass

    @abstractmethod
    def revoke_credential(self, credential_id: str, reason: str, revoked_at: datetime) -> bool:
        pass

    @abstractmethod
    def remove_credential(self, credential_id: str) -> bool:
        pass


class InMemoryWebAuthnRepository(WebAuthnRepository):
    """Thread-safe zero-DB repository for isolated unit & Flask integration tests."""

    storage_mode: str = "in_memory_isolated"

    def __init__(self, users: Optional[Iterable[UserAccount]] = None) -> None:
        self._lock = threading.Lock()
        self._users_by_id: Dict[int, UserAccount] = {}
        self._users_by_name: Dict[str, int] = {}
        self._challenges: Dict[str, PendingChallenge] = {}
        self._credentials: Dict[str, StoredWebAuthnCredential] = {}
        self._next_pk = 1
        if users:
            for u in users:
                self.add_user(u)

    def add_user(self, user: UserAccount) -> None:
        with self._lock:
            self._users_by_id[user.user_id] = user
            self._users_by_name[user.username.lower()] = user.user_id

    def find_user_by_username(self, username: str) -> Optional[UserAccount]:
        with self._lock:
            uid = self._users_by_name.get(username.strip().lower())
            return self._users_by_id.get(uid) if uid is not None else None

    def find_user_by_id(self, user_id: int) -> Optional[UserAccount]:
        with self._lock:
            return self._users_by_id.get(user_id)

    def save_challenge(self, challenge: PendingChallenge) -> None:
        with self._lock:
            self._challenges[challenge.challenge_id] = challenge

    def consume_challenge(
        self,
        challenge_id: str,
        ceremony_type: str,
        expected_user_id: Optional[int],
        now: datetime,
    ) -> Optional[PendingChallenge]:
        with self._lock:
            ch = self._challenges.get(challenge_id)
            if ch is None or ch.consumed:
                return None
            # Consume atomically on first attempt regardless of validity below to stop replays
            ch.consumed = True
            if ch.ceremony_type != ceremony_type:
                return None
            if expected_user_id is not None and ch.user_id != expected_user_id:
                return None
            if _as_utc(now) > _as_utc(ch.expires_at):
                return None
            return ch

    def create_credential(self, credential: StoredWebAuthnCredential) -> StoredWebAuthnCredential:
        with self._lock:
            if credential.credential_id in self._credentials:
                raise WebAuthnServiceError(
                    "CREDENTIAL_ALREADY_REGISTERED",
                    409,
                    "This biometric credential is already registered.",
                )
            owner = self._users_by_id.get(credential.user_id)
            credential.cred_pk_id = self._next_pk
            self._next_pk += 1
            if owner is not None:
                credential.owner_username = owner.username
                credential.owner_role = owner.role
            self._credentials[credential.credential_id] = credential
            return credential

    def get_credential_by_id(self, credential_id: str) -> Optional[StoredWebAuthnCredential]:
        with self._lock:
            cred = self._credentials.get(credential_id)
            if cred is None:
                return None
            owner = self._users_by_id.get(cred.user_id)
            if owner is not None:
                cred.owner_username = owner.username
                cred.owner_role = owner.role
            return cred

    def list_credentials_for_user(self, user_id: int) -> List[StoredWebAuthnCredential]:
        with self._lock:
            items = [c for c in self._credentials.values() if c.user_id == user_id]
        items.sort(key=lambda c: c.created_at, reverse=True)
        return items

    def list_all_credentials(self) -> List[StoredWebAuthnCredential]:
        with self._lock:
            items = []
            for c in self._credentials.values():
                owner = self._users_by_id.get(c.user_id)
                if owner is not None:
                    c.owner_username = owner.username
                    c.owner_role = owner.role
                items.append(c)
        items.sort(key=lambda c: c.created_at, reverse=True)
        return items

    def update_sign_count_and_last_used(self, credential_id: str, new_sign_count: int, used_at: datetime) -> None:
        with self._lock:
            cred = self._credentials.get(credential_id)
            if cred is not None:
                cred.sign_count = int(new_sign_count)
                cred.last_used_at = used_at

    def revoke_credential(self, credential_id: str, reason: str, revoked_at: datetime) -> bool:
        with self._lock:
            cred = self._credentials.get(credential_id)
            if cred is None:
                return False
            cred.is_active = False
            cred.revoked_at = revoked_at
            cred.revoked_reason = reason
            return True

    def remove_credential(self, credential_id: str) -> bool:
        with self._lock:
            if credential_id not in self._credentials:
                return False
            del self._credentials[credential_id]
            return True


class MySqlWebAuthnRepository(WebAuthnRepository):
    """
    Parameterized MySQL persistence for `hubli_smart_waste_ai` WebAuthn tables.
    Never accesses `practice_db`. Uses app DB query helpers lazily when requests execute.
    """

    storage_mode: str = "mysql_hubli_smart_waste_ai"

    def __init__(
        self,
        query_one_fn: Callable[[str, Tuple[Any, ...]], Optional[Dict[str, Any]]],
        query_all_fn: Callable[[str, Tuple[Any, ...]], List[Dict[str, Any]]],
        execute_fn: Callable[[str, Tuple[Any, ...]], Any],
        transaction_fn: Optional[Callable[[Callable[[Any], Any]], Any]] = None,
        execute_rowcount_fn: Optional[Callable[[str, Tuple[Any, ...]], int]] = None,
    ) -> None:
        self._query_one = query_one_fn
        self._query_all = query_all_fn
        self._execute = execute_fn
        self._transaction_fn = transaction_fn
        self._execute_rowcount = execute_rowcount_fn

    @staticmethod
    def _row_to_cred(row: Dict[str, Any]) -> StoredWebAuthnCredential:
        raw_t = row.get("transports") or ""
        transports = tuple(t.strip() for t in str(raw_t).split(",") if t.strip())
        return StoredWebAuthnCredential(
            cred_pk_id=row.get("cred_pk_id"),
            user_id=int(row["user_id"]),
            credential_id=str(row["credential_id"]),
            public_key_b64=str(row["public_key_b64"]),
            sign_count=int(row.get("sign_count") or 0),
            transports=transports,
            aaguid=str(row.get("aaguid") or ""),
            device_label=str(row.get("device_label") or "Registered Passkey"),
            credential_device_type=str(row.get("credential_device_type") or "unknown"),
            registered_role=str(row["registered_role"]),
            is_active=bool(row.get("is_active", True)),
            created_at=row.get("created_at") or _utc_now(),
            last_used_at=row.get("last_used_at"),
            revoked_at=row.get("revoked_at"),
            revoked_reason=row.get("revoked_reason"),
            owner_username=row.get("username"),
            owner_role=row.get("owner_role") or row.get("registered_role"),
        )

    def find_user_by_username(self, username: str) -> Optional[UserAccount]:
        row = self._query_one(
            "SELECT user_id, username, full_name, role, locality, password_hash FROM users WHERE username = %s",
            (username.strip(),),
        )
        return UserAccount.from_row(row) if row else None

    def find_user_by_id(self, user_id: int) -> Optional[UserAccount]:
        row = self._query_one(
            "SELECT user_id, username, full_name, role, locality, password_hash FROM users WHERE user_id = %s",
            (int(user_id),),
        )
        return UserAccount.from_row(row) if row else None

    def save_challenge(self, challenge: PendingChallenge) -> None:
        self._execute(
            """INSERT INTO webauthn_challenges
               (challenge_id, ceremony_type, challenge_b64, user_id, expected_role, login_scope, rp_id, expires_at, consumed)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                challenge.challenge_id,
                challenge.ceremony_type,
                challenge.challenge_b64,
                challenge.user_id,
                challenge.expected_role,
                challenge.login_scope,
                challenge.rp_id,
                challenge.expires_at.astimezone(timezone.utc).replace(tzinfo=None),
                bool(challenge.consumed),
            ),
        )

    def consume_challenge(
        self,
        challenge_id: str,
        ceremony_type: str,
        expected_user_id: Optional[int],
        now: datetime,
    ) -> Optional[PendingChallenge]:
        """
        Atomically claims and consumes a challenge via a single conditional UPDATE
        (checking affected rowcount == 1) inside a locked DB transaction.
        Never falls back to non-atomic SELECT-then-UPDATE across separate connections.
        """
        update_sql = (
            "UPDATE webauthn_challenges SET consumed = TRUE "
            "WHERE challenge_id = %s AND consumed = FALSE"
        )
        select_sql = "SELECT * FROM webauthn_challenges WHERE challenge_id = %s"

        row: Optional[Dict[str, Any]]
        if self._transaction_fn is not None:
            def _atomic_consume_tx(cur: Any) -> Optional[Dict[str, Any]]:
                cur.execute(update_sql, (challenge_id,))
                if int(getattr(cur, "rowcount", 0)) != 1:
                    return None
                cur.execute(select_sql, (challenge_id,))
                return cur.fetchone()

            row = self._transaction_fn(_atomic_consume_tx)
        elif self._execute_rowcount is not None:
            affected = int(self._execute_rowcount(update_sql, (challenge_id,)))
            if affected != 1:
                return None
            row = self._query_one(select_sql, (challenge_id,))
        else:
            raise WebAuthnServiceError(
                "ATOMIC_CONSUME_UNSUPPORTED",
                500,
                "Atomic challenge consumption requires a transactional or rowcount-aware executor.",
            )

        if not row:
            return None

        expires_at = _as_utc(row["expires_at"])
        if row["ceremony_type"] != ceremony_type:
            return None
        if expected_user_id is not None and row["user_id"] != expected_user_id:
            return None
        if _as_utc(now) > expires_at:
            return None
        return PendingChallenge(
            challenge_id=row["challenge_id"],
            ceremony_type=row["ceremony_type"],
            challenge_b64=row["challenge_b64"],
            user_id=row["user_id"],
            expected_role=row["expected_role"],
            login_scope=row.get("login_scope") or "standard",
            rp_id=row["rp_id"],
            expires_at=expires_at,
            consumed=True,
        )

    def create_credential(self, credential: StoredWebAuthnCredential) -> StoredWebAuthnCredential:
        if self.get_credential_by_id(credential.credential_id) is not None:
            raise WebAuthnServiceError("CREDENTIAL_ALREADY_REGISTERED", 409, "Credential ID already registered.")
        pk = self._execute(
            """INSERT INTO user_webauthn_credentials
               (user_id, credential_id, public_key_b64, sign_count, transports, aaguid,
                device_label, credential_device_type, registered_role, is_active)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                credential.user_id,
                credential.credential_id,
                credential.public_key_b64,
                credential.sign_count,
                ",".join(credential.transports),
                credential.aaguid,
                credential.device_label,
                credential.credential_device_type,
                credential.registered_role,
                bool(credential.is_active),
            ),
        )
        credential.cred_pk_id = pk
        return credential

    def get_credential_by_id(self, credential_id: str) -> Optional[StoredWebAuthnCredential]:
        row = self._query_one(
            """SELECT c.*, u.username, u.role AS owner_role
               FROM user_webauthn_credentials c
               JOIN users u ON c.user_id = u.user_id
               WHERE c.credential_id = %s""",
            (credential_id,),
        )
        return self._row_to_cred(row) if row else None

    def list_credentials_for_user(self, user_id: int) -> List[StoredWebAuthnCredential]:
        rows = self._query_all(
            """SELECT c.*, u.username, u.role AS owner_role
               FROM user_webauthn_credentials c
               JOIN users u ON c.user_id = u.user_id
               WHERE c.user_id = %s
               ORDER BY c.created_at DESC""",
            (int(user_id),),
        )
        return [self._row_to_cred(r) for r in rows]

    def list_all_credentials(self) -> List[StoredWebAuthnCredential]:
        rows = self._query_all(
            """SELECT c.*, u.username, u.role AS owner_role
               FROM user_webauthn_credentials c
               JOIN users u ON c.user_id = u.user_id
               ORDER BY c.created_at DESC""",
            (),
        )
        return [self._row_to_cred(r) for r in rows]

    def update_sign_count_and_last_used(self, credential_id: str, new_sign_count: int, used_at: datetime) -> None:
        self._execute(
            "UPDATE user_webauthn_credentials SET sign_count = %s, last_used_at = %s WHERE credential_id = %s",
            (int(new_sign_count), used_at.astimezone(timezone.utc).replace(tzinfo=None), credential_id),
        )

    def revoke_credential(self, credential_id: str, reason: str, revoked_at: datetime) -> bool:
        self._execute(
            """UPDATE user_webauthn_credentials
               SET is_active = FALSE, revoked_at = %s, revoked_reason = %s
               WHERE credential_id = %s""",
            (revoked_at.astimezone(timezone.utc).replace(tzinfo=None), reason, credential_id),
        )
        return True

    def remove_credential(self, credential_id: str) -> bool:
        self._execute("DELETE FROM user_webauthn_credentials WHERE credential_id = %s", (credential_id,))
        return True


# ------------------------------------------------------------------------------
# WEBAUTHN ORCHESTRATION SERVICE
# ------------------------------------------------------------------------------
class WebAuthnService:
    """
    Executes FIDO2/WebAuthn registration and authentication ceremonies cleanly with:
    - Single-use random challenges
    - Origin + RP ID enforcement
    - Strict user-verification (UV) enforcement
    - Recent password + admin step-up enforcement before enrollment
    - Strict user/admin role boundary & privilege escalation prevention
    """

    def __init__(
        self,
        repository: WebAuthnRepository,
        rp_id: str = "localhost",
        rp_name: str = "Hubballi Smart Waste AI",
        allowed_origins: Optional[Iterable[str]] = None,
        challenge_ttl_seconds: int = DEFAULT_CHALLENGE_TTL_SECONDS,
    ) -> None:
        self.repository = repository
        self.rp_id = (rp_id or "localhost").strip().lower()
        self.rp_name = (rp_name or "Hubballi Smart Waste AI").strip()
        default_origins = ("http://localhost:5000",)
        self.allowed_origins: Tuple[str, ...] = tuple(
            o.strip().rstrip("/") for o in (allowed_origins or default_origins) if isinstance(o, str) and o.strip()
        )
        self.challenge_ttl_seconds = max(30, int(challenge_ttl_seconds))

    def validate_request_origin(self, origin_header: Optional[str]) -> None:
        """
        Rejects mismatched Origin headers before WebAuthn verification.
        Allows missing Origin only in non-CORS same-origin test clients where HTTP Origin isn't sent;
        cryptographic clientDataJSON origin is ALWAYS verified unconditionally against allowed_origins.
        """
        if origin_header is None:
            return
        normalized = origin_header.strip().rstrip("/")
        if normalized not in self.allowed_origins:
            raise WebAuthnServiceError(
                "ORIGIN_NOT_ALLOWED",
                403,
                f"Origin '{normalized}' is not in the configured WebAuthn allowed origins.",
            )

    def _check_enrollment_prerequisites(
        self,
        user: UserAccount,
        last_password_auth_at: Optional[float],
        admin_stepup_verified_at: Optional[float],
        now_ts: float,
    ) -> None:
        if not user.is_active:
            raise WebAuthnServiceError("ACCOUNT_INACTIVE", 403, "Inactive accounts cannot enroll credentials.")

        if last_password_auth_at is None or (now_ts - float(last_password_auth_at)) > RECENT_PASSWORD_MAX_AGE_SECONDS:
            raise WebAuthnServiceError(
                "RECENT_PASSWORD_REQUIRED",
                403,
                "Please re-confirm your password before registering a biometric device.",
            )

        if user.role == "admin":
            if (
                admin_stepup_verified_at is None
                or (now_ts - float(admin_stepup_verified_at)) > ADMIN_STEPUP_PASSWORD_MAX_AGE_SECONDS
            ):
                raise WebAuthnServiceError(
                    "ADMIN_STEPUP_REQUIRED",
                    403,
                    "Administrator biometric registration requires explicit administrator password step-up confirmation.",
                )

    def begin_registration(
        self,
        user_id: int,
        last_password_auth_at: Optional[float],
        admin_stepup_verified_at: Optional[float] = None,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        now = (now_utc or _utc_now()).astimezone(timezone.utc)
        now_ts = now.timestamp()

        user = self.repository.find_user_by_id(user_id)
        if user is None:
            raise WebAuthnServiceError("USER_NOT_FOUND", 404, "Authenticated user record could not be found.")

        self._check_enrollment_prerequisites(user, last_password_auth_at, admin_stepup_verified_at, now_ts)

        existing = [c for c in self.repository.list_credentials_for_user(user.user_id) if c.is_active]
        exclude_descs = []
        for cred in existing:
            transports = [AuthenticatorTransport(t) for t in cred.transports if t in _VALID_TRANSPORTS]
            exclude_descs.append(
                PublicKeyCredentialDescriptor(
                    id=base64url_to_bytes(cred.credential_id),
                    transports=transports or None,
                )
            )

        challenge_bytes = secrets.token_bytes(32)
        challenge_b64 = bytes_to_base64url(challenge_bytes)
        challenge_id = secrets.token_hex(24)

        options = generate_registration_options(
            rp_id=self.rp_id,
            rp_name=self.rp_name,
            user_name=user.username,
            user_id=str(user.user_id).encode("utf-8"),
            user_display_name=f"{user.full_name} ({user.role})",
            challenge=challenge_bytes,
            timeout=self.challenge_ttl_seconds * 1000,
            attestation=AttestationConveyancePreference.NONE,
            authenticator_selection=AuthenticatorSelectionCriteria(
                user_verification=UserVerificationRequirement.REQUIRED,
                resident_key=ResidentKeyRequirement.PREFERRED,
            ),
            exclude_credentials=exclude_descs or None,
        )

        self.repository.save_challenge(
            PendingChallenge(
                challenge_id=challenge_id,
                ceremony_type="registration",
                challenge_b64=challenge_b64,
                user_id=user.user_id,
                expected_role=user.role,
                login_scope="admin" if user.role == "admin" else "standard",
                rp_id=self.rp_id,
                expires_at=now + timedelta(seconds=self.challenge_ttl_seconds),
            )
        )

        return {
            "challenge_id": challenge_id,
            "publicKey": options_to_json(options),
            "rp_id": self.rp_id,
            "expires_in_sec": self.challenge_ttl_seconds,
        }

    def complete_registration(
        self,
        user_id: int,
        challenge_id: str,
        credential_payload: Any,
        device_label: Optional[str] = None,
        last_password_auth_at: Optional[float] = None,
        admin_stepup_verified_at: Optional[float] = None,
        now_utc: Optional[datetime] = None,
    ) -> StoredWebAuthnCredential:
        _assert_no_biometric_payload(credential_payload)

        now = (now_utc or _utc_now()).astimezone(timezone.utc)
        now_ts = now.timestamp()

        user = self.repository.find_user_by_id(user_id)
        if user is None:
            raise WebAuthnServiceError("USER_NOT_FOUND", 404, "Authenticated user record could not be found.")

        self._check_enrollment_prerequisites(user, last_password_auth_at, admin_stepup_verified_at, now_ts)

        if not isinstance(challenge_id, str) or not challenge_id.strip():
            raise WebAuthnServiceError("INVALID_CHALLENGE_ID", 400, "Missing registration challenge_id.")

        pending = self.repository.consume_challenge(
            challenge_id.strip(),
            ceremony_type="registration",
            expected_user_id=user.user_id,
            now=now,
        )
        if pending is None:
            raise WebAuthnServiceError(
                "INVALID_OR_EXPIRED_CHALLENGE",
                400,
                "Registration challenge is missing, expired, or already used.",
            )

        clean_label = sanitize_device_label(
            device_label,
            fallback="Admin Passkey Device" if user.role == "admin" else "Registered Passkey",
        )

        try:
            verified = verify_registration_response(
                credential=credential_payload,
                expected_challenge=base64url_to_bytes(pending.challenge_b64),
                expected_rp_id=self.rp_id,
                expected_origin=list(self.allowed_origins),
                require_user_presence=True,
                require_user_verification=True,
            )
        except WebAuthnException as exc:
            logger.warning("WebAuthn registration verification failed for user '%s': %s", user.username, exc)
            raise WebAuthnServiceError("WEBAUTHN_REGISTRATION_FAILED", 400, f"WebAuthn verification failed: {exc}")

        if not getattr(verified, "user_verified", False):
            raise WebAuthnServiceError(
                "USER_VERIFICATION_REQUIRED",
                403,
                "Biometric / PIN user verification (UV) is required for passkey registration.",
            )

        cred_id_b64 = bytes_to_base64url(verified.credential_id)
        pub_key_b64 = bytes_to_base64url(verified.credential_public_key)

        raw_transports: Tuple[str, ...] = ()
        if isinstance(credential_payload, dict):
            resp_obj = credential_payload.get("response")
            if isinstance(resp_obj, dict) and isinstance(resp_obj.get("transports"), list):
                raw_transports = tuple(
                    str(t).strip() for t in resp_obj["transports"] if str(t).strip() in _VALID_TRANSPORTS
                )

        existing_global = self.repository.get_credential_by_id(cred_id_b64)
        if existing_global is not None:
            raise WebAuthnServiceError(
                "CREDENTIAL_ALREADY_REGISTERED",
                409,
                "This credential ID is already bound to an account.",
            )

        dev_type_obj = getattr(verified, "credential_device_type", None)
        dev_type = dev_type_obj.value if hasattr(dev_type_obj, "value") else str(dev_type_obj or "unknown")

        stored = StoredWebAuthnCredential(
            cred_pk_id=None,
            user_id=user.user_id,
            credential_id=cred_id_b64,
            public_key_b64=pub_key_b64,
            sign_count=int(verified.sign_count),
            transports=raw_transports,
            aaguid=str(verified.aaguid or ""),
            device_label=clean_label,
            credential_device_type=dev_type,
            registered_role=user.role,
            is_active=True,
            created_at=now,
        )
        return self.repository.create_credential(stored)

    def begin_authentication(
        self,
        username: str,
        login_scope: str = "standard",
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        if login_scope not in VALID_LOGIN_SCOPES:
            raise WebAuthnServiceError("INVALID_LOGIN_SCOPE", 400, "login_scope must be 'standard' or 'admin'.")

        clean_username = username.strip() if isinstance(username, str) else ""
        if not clean_username:
            raise WebAuthnServiceError("USERNAME_REQUIRED", 400, "Enter your username to authenticate with your passkey.")

        user = self.repository.find_user_by_username(clean_username)
        if user is None or not user.is_active:
            raise WebAuthnServiceError(
                "BIOMETRIC_UNAVAILABLE_FOR_ACCOUNT",
                404,
                "No active passkeys are available for that username. Please sign in with your username and password.",
            )

        if login_scope == "admin" and user.role != "admin":
            raise WebAuthnServiceError(
                "ADMIN_ROLE_REQUIRED",
                403,
                "Account is not an authorized administrator. Ordinary user credentials cannot log in as admin.",
            )

        active_creds = [c for c in self.repository.list_credentials_for_user(user.user_id) if c.is_active]
        if user.role == "admin":
            active_creds = [c for c in active_creds if c.registered_role == "admin"]

        if not active_creds:
            raise WebAuthnServiceError(
                "NO_ACTIVE_PASSKEYS",
                404,
                "No active biometric passkeys are enrolled for this account. Use password login or enroll a device first.",
            )

        allow_descs = []
        for cred in active_creds:
            transports = [AuthenticatorTransport(t) for t in cred.transports if t in _VALID_TRANSPORTS]
            allow_descs.append(
                PublicKeyCredentialDescriptor(
                    id=base64url_to_bytes(cred.credential_id),
                    transports=transports or None,
                )
            )

        now = (now_utc or _utc_now()).astimezone(timezone.utc)
        challenge_bytes = secrets.token_bytes(32)
        challenge_b64 = bytes_to_base64url(challenge_bytes)
        challenge_id = secrets.token_hex(24)

        options = generate_authentication_options(
            rp_id=self.rp_id,
            challenge=challenge_bytes,
            timeout=self.challenge_ttl_seconds * 1000,
            allow_credentials=allow_descs,
            user_verification=UserVerificationRequirement.REQUIRED,
        )

        self.repository.save_challenge(
            PendingChallenge(
                challenge_id=challenge_id,
                ceremony_type="authentication",
                challenge_b64=challenge_b64,
                user_id=user.user_id,
                expected_role=user.role,
                login_scope=login_scope,
                rp_id=self.rp_id,
                expires_at=now + timedelta(seconds=self.challenge_ttl_seconds),
            )
        )

        return {
            "challenge_id": challenge_id,
            "publicKey": options_to_json(options),
            "username": user.username,
            "login_scope": login_scope,
            "expires_in_sec": self.challenge_ttl_seconds,
        }

    def complete_authentication(
        self,
        challenge_id: str,
        credential_payload: Any,
        requested_login_scope: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> AuthenticationSuccess:
        _assert_no_biometric_payload(credential_payload)

        now = (now_utc or _utc_now()).astimezone(timezone.utc)
        if not isinstance(challenge_id, str) or not challenge_id.strip():
            raise WebAuthnServiceError("INVALID_CHALLENGE_ID", 400, "Missing authentication challenge_id.")

        pending = self.repository.consume_challenge(
            challenge_id.strip(),
            ceremony_type="authentication",
            expected_user_id=None,
            now=now,
        )
        if pending is None:
            raise WebAuthnServiceError(
                "INVALID_OR_EXPIRED_CHALLENGE",
                400,
                "Authentication challenge is missing, expired, or already used.",
            )

        if not isinstance(credential_payload, dict) or not isinstance(credential_payload.get("id"), str):
            raise WebAuthnServiceError("MALFORMED_CREDENTIAL", 400, "Credential assertion object must include 'id'.")

        presented_cred_id = credential_payload["id"].strip()
        stored = self.repository.get_credential_by_id(presented_cred_id)
        if stored is None:
            raise WebAuthnServiceError("UNKNOWN_CREDENTIAL", 401, "Unrecognized biometric passkey credential.")

        if not stored.is_active:
            raise WebAuthnServiceError(
                "CREDENTIAL_REVOKED",
                403,
                "This biometric credential has been revoked. Please sign in using your password.",
            )

        if pending.user_id is not None and stored.user_id != pending.user_id:
            raise WebAuthnServiceError(
                "CROSS_ACCOUNT_CREDENTIAL_REJECTED",
                403,
                "Credential belongs to a different account than the initiated authentication challenge.",
            )

        user = self.repository.find_user_by_id(stored.user_id)
        if user is None or not user.is_active:
            raise WebAuthnServiceError("ACCOUNT_INACTIVE", 403, "Associated user account is unavailable or inactive.")

        if pending.expected_role is not None and user.role != pending.expected_role:
            raise WebAuthnServiceError(
                "ROLE_MISMATCH_REJECTED",
                403,
                "Account role no longer matches the initiated authentication challenge.",
            )

        effective_scope = requested_login_scope or pending.login_scope
        if effective_scope not in VALID_LOGIN_SCOPES:
            raise WebAuthnServiceError("INVALID_LOGIN_SCOPE", 400, "Invalid login_scope.")

        if effective_scope == "admin" and user.role != "admin":
            raise WebAuthnServiceError(
                "ADMIN_ROLE_REQUIRED",
                403,
                "User credentials cannot be used to authenticate into the administrator portal.",
            )

        if user.role == "admin" and stored.registered_role != "admin":
            raise WebAuthnServiceError(
                "ROLE_ESCALATION_BLOCKED",
                403,
                "Credential was not enrolled under an authorized administrator role.",
            )

        try:
            verified = verify_authentication_response(
                credential=credential_payload,
                expected_challenge=base64url_to_bytes(pending.challenge_b64),
                expected_rp_id=self.rp_id,
                expected_origin=list(self.allowed_origins),
                credential_public_key=base64url_to_bytes(stored.public_key_b64),
                credential_current_sign_count=stored.sign_count,
                require_user_verification=True,
            )
        except WebAuthnException as exc:
            logger.warning("WebAuthn assertion failed for user '%s': %s", user.username, exc)
            raise WebAuthnServiceError(
                "WEBAUTHN_AUTHENTICATION_FAILED",
                401,
                f"Biometric assertion verification failed: {exc}",
            )

        if not getattr(verified, "user_verified", False):
            raise WebAuthnServiceError(
                "USER_VERIFICATION_REQUIRED",
                403,
                "Biometric / PIN user verification (UV) is mandatory.",
            )

        self.repository.update_sign_count_and_last_used(
            stored.credential_id,
            int(verified.new_sign_count),
            now,
        )
        return AuthenticationSuccess(
            user=user,
            credential_id=stored.credential_id,
            new_sign_count=int(verified.new_sign_count),
            authenticated_at=now,
        )

    def list_user_credentials(self, user_id: int) -> List[Dict[str, Any]]:
        return [c.to_public_dict() for c in self.repository.list_credentials_for_user(user_id)]

    def list_all_credentials_for_admin(self, actor_role: str) -> List[Dict[str, Any]]:
        if actor_role != "admin":
            raise WebAuthnServiceError("ADMIN_ROLE_REQUIRED", 403, "Only administrators can view system passkeys.")
        return [c.to_public_dict() for c in self.repository.list_all_credentials()]

    def revoke_credential(
        self,
        actor_user_id: int,
        actor_role: str,
        credential_id: str,
        reason: str = "Revoked by user",
        allow_admin_override: bool = False,
        now_utc: Optional[datetime] = None,
    ) -> StoredWebAuthnCredential:
        cred = self.repository.get_credential_by_id(credential_id)
        if cred is None:
            raise WebAuthnServiceError("UNKNOWN_CREDENTIAL", 404, "Biometric credential not found.")
        if cred.user_id != actor_user_id and not (allow_admin_override and actor_role == "admin"):
            raise WebAuthnServiceError(
                "CREDENTIAL_OWNERSHIP_REQUIRED",
                403,
                "You are not authorized to revoke another account's biometric credential.",
            )
        clean_reason = (reason or "Revoked").strip()[:200]
        now = (now_utc or _utc_now()).astimezone(timezone.utc)
        self.repository.revoke_credential(credential_id, clean_reason, now)
        updated = self.repository.get_credential_by_id(credential_id)
        assert updated is not None
        return updated

    def remove_credential(
        self,
        actor_user_id: int,
        actor_role: str,
        credential_id: str,
        allow_admin_override: bool = False,
    ) -> StoredWebAuthnCredential:
        cred = self.repository.get_credential_by_id(credential_id)
        if cred is None:
            raise WebAuthnServiceError("UNKNOWN_CREDENTIAL", 404, "Biometric credential not found.")
        if cred.user_id != actor_user_id and not (allow_admin_override and actor_role == "admin"):
            raise WebAuthnServiceError(
                "CREDENTIAL_OWNERSHIP_REQUIRED",
                403,
                "You are not authorized to remove another account's biometric credential.",
            )
        self.repository.remove_credential(credential_id)
        return cred
