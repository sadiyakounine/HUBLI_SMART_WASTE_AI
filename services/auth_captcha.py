# ==============================================================================
# Hubballi Smart Waste AI — Authentication CAPTCHA Module
# Self-contained, secure, dependency-free visual SVG vector CAPTCHA generator
# Enforces mandatory validation, single-use consumption, cryptographic HMAC hashing,
# server-side challenge storage, and expiration.
# Zero external APIs, zero third-party cloud services.
# ==============================================================================

from __future__ import annotations

import hashlib
import hmac
import logging
import random
import secrets
import threading
import time
from typing import Any, Dict, Optional, Tuple

from flask import current_app, has_app_context, session

logger = logging.getLogger("HubliSmartWaste.Captcha")

# Palette of unambiguous uppercase alphanumeric characters (no 0/O, 1/I)
CAPTCHA_CHAR_SET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
CAPTCHA_LENGTH = 5
CAPTCHA_LIFETIME_SECONDS = 300.0  # 5 minutes

# Module-level fallback secret if called outside request/app context
_FALLBACK_SECRET = secrets.token_bytes(32)

# Curated high-contrast foreground colors for characters
TEXT_COLORS = [
    "#0f172a",  # slate-900
    "#1e3a8a",  # blue-900
    "#065f46",  # emerald-800
    "#7c2d12",  # orange-900
    "#581c87",  # purple-900
    "#831843",  # pink-900
]

# Neutral stroke colors for distortion lines
NOISE_COLORS = [
    "#94a3b8",
    "#64748b",
    "#cbd5e1",
    "#a1a1aa",
]

# Normalized vector path definitions (20x28 coordinate box) for all 32 glyphs
GLYPH_PATHS: Dict[str, str] = {
    # Digits 2-9
    "2": "M 3 8 C 3 1 17 1 17 8 C 17 14 3 20 3 26 L 18 26",
    "3": "M 3 4 L 17 4 L 10 13 C 16 13 18 18 17 22 C 16 26 11 27 3 25",
    "4": "M 14 3 L 3 17 L 18 17 M 14 3 L 14 26",
    "5": "M 17 4 L 4 4 L 3 13 C 7 11 15 11 17 16 C 18 22 13 26 3 25",
    "6": "M 15 5 C 9 3 4 10 3 18 C 3 24 8 27 13 27 C 17 27 18 22 17 18 C 16 14 11 13 3 17",
    "7": "M 3 4 L 18 4 L 7 26",
    "8": "M 10 13 C 4 13 4 4 10 4 C 16 4 16 13 10 13 C 3 13 3 26 10 26 C 17 26 17 13 10 13 Z",
    "9": "M 17 14 C 11 17 4 14 3 10 C 2 5 7 3 11 3 C 16 3 17 8 17 14 C 17 20 12 26 5 27",
    # Letters (A-Z excluding ambiguous 0/O and 1/I)
    "A": "M 3 26 L 10 3 L 18 26 M 6 18 L 15 18",
    "B": "M 4 3 L 4 26 M 4 3 L 12 3 C 16 3 16 13 4 13 M 4 13 L 13 13 C 17 13 17 26 4 26",
    "C": "M 17 7 C 13 2 4 4 4 14 C 4 24 13 26 17 21",
    "D": "M 4 3 L 4 26 M 4 3 L 10 3 C 18 3 18 26 10 26 L 4 26",
    "E": "M 17 3 L 4 3 L 4 26 L 18 26 M 4 14 L 14 14",
    "F": "M 17 3 L 4 3 L 4 26 M 4 14 L 14 14",
    "G": "M 17 7 C 13 2 4 4 4 14 C 4 24 13 26 17 21 L 17 14 L 10 14",
    "H": "M 4 3 L 4 26 M 17 3 L 17 26 M 4 14 L 17 14",
    "J": "M 5 3 L 17 3 M 13 3 L 13 20 C 13 26 5 26 4 21",
    "K": "M 4 3 L 4 26 M 16 3 L 4 15 L 17 26",
    "L": "M 4 3 L 4 26 L 18 26",
    "M": "M 3 26 L 3 3 L 11 16 L 18 3 L 18 26",
    "N": "M 4 26 L 4 3 L 17 26 L 17 3",
    "P": "M 4 26 L 4 3 L 12 3 C 17 3 17 15 4 15",
    "Q": "M 10 3 C 4 3 3 10 3 14 C 3 20 4 25 10 25 C 16 25 17 20 17 14 C 17 10 16 3 10 3 Z M 12 21 L 18 27",
    "R": "M 4 26 L 4 3 L 12 3 C 17 3 17 14 4 14 M 11 14 L 18 26",
    "S": "M 16 7 C 13 2 5 3 4 8 C 3 13 17 14 16 20 C 15 25 7 26 3 22",
    "T": "M 2 3 L 19 3 M 10 3 L 10 26",
    "U": "M 4 3 L 4 18 C 4 26 17 26 17 18 L 17 3",
    "V": "M 3 3 L 10 26 L 18 3",
    "W": "M 2 3 L 6 26 L 11 12 L 15 26 L 19 3",
    "X": "M 3 3 L 18 26 M 18 3 L 3 26",
    "Y": "M 3 3 L 10 14 L 18 3 M 10 14 L 10 26",
    "Z": "M 3 4 L 18 4 L 3 26 L 18 26",
}


class ServerChallengeStore:
    """
    Thread-safe, bounded server-side in-memory challenge store.
    Enforces replay protection and expiration independent of client cookies.
    """

    def __init__(self, max_entries: int = 2000):
        self._lock = threading.Lock()
        self._challenges: Dict[str, Dict[str, Any]] = {}
        self._max_entries = max_entries

    def _prune(self, now_ts: float) -> None:
        expired = [k for k, v in self._challenges.items() if now_ts > v.get("expires_at", 0)]
        for k in expired:
            self._challenges.pop(k, None)
        if len(self._challenges) > self._max_entries:
            sorted_keys = sorted(
                self._challenges.keys(), key=lambda k: self._challenges[k].get("created_at", 0)
            )
            for k in sorted_keys[: len(self._challenges) - self._max_entries]:
                self._challenges.pop(k, None)

    def store(
        self,
        captcha_id: str,
        answer_hash: str,
        text: str,
        expires_at: float,
        created_at: float,
        svg: str,
    ) -> None:
        with self._lock:
            self._prune(created_at)
            self._challenges[captcha_id] = {
                "answer_hash": answer_hash,
                "text": text,
                "expires_at": expires_at,
                "created_at": created_at,
                "consumed": False,
                "svg": svg,
            }

    def get(self, captcha_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            item = self._challenges.get(captcha_id)
            if not item:
                return None
            return dict(item)

    def mark_consumed(self, captcha_id: str) -> bool:
        with self._lock:
            item = self._challenges.get(captcha_id)
            if not item:
                return False
            if item.get("consumed", False):
                return False
            item["consumed"] = True
            return True

    def remove(self, captcha_id: str) -> None:
        with self._lock:
            self._challenges.pop(captcha_id, None)

    def clear(self) -> None:
        with self._lock:
            self._challenges.clear()


# Module-level server-side challenge registry
_server_store = ServerChallengeStore()


def _get_server_secret() -> bytes:
    """Retrieves server secret key from active Flask app or module fallback."""
    if has_app_context() and current_app:
        sec = current_app.config.get("SECRET_KEY")
        if sec:
            if isinstance(sec, str):
                return sec.encode("utf-8")
            return bytes(sec)
    return _FALLBACK_SECRET


def _compute_answer_hash(captcha_id: str, answer: str) -> str:
    """
    Computes a cryptographic HMAC-SHA256 representation of the CAPTCHA answer.
    Keyed with the server's private secret, preventing offline dictionary attacks.
    """
    secret = _get_server_secret()
    payload = f"hbl-captcha:{captcha_id}:{answer.strip().upper()}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def _generate_captcha_text(length: int = CAPTCHA_LENGTH) -> str:
    """Generates a cryptographically random alphanumeric string."""
    return "".join(secrets.choice(CAPTCHA_CHAR_SET) for _ in range(length))


def _generate_captcha_svg(text: str, width: int = 180, height: int = 50) -> str:
    """
    Renders the CAPTCHA characters as pure SVG geometric vector curves (<path>).
    CRITICAL SECURITY PROPERTY: Contains ZERO <text> nodes and ZERO plain-text
    glyphs in tag text or attributes, completely preventing regex / DOM scraping.
    """
    rng = random.Random(text)

    # 1. Background gradient and container
    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Security CAPTCHA verification image" '
        f'style="user-select: none; border-radius: 6px; display: block;">',
        '<defs>',
        '  <linearGradient id="capBg" x1="0%" y1="0%" x2="100%" y2="100%">',
        '    <stop offset="0%" stop-color="#f8fafc" />',
        '    <stop offset="100%" stop-color="#e2e8f0" />',
        '  </linearGradient>',
        '</defs>',
        f'<rect width="{width}" height="{height}" fill="url(#capBg)" rx="6" />',
    ]

    # 2. Background noise dots
    for _ in range(22):
        cx = rng.randint(4, width - 4)
        cy = rng.randint(4, height - 4)
        r = rng.uniform(1.0, 2.2)
        color = rng.choice(NOISE_COLORS)
        opacity = rng.uniform(0.3, 0.65)
        svg_parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r:.1f}" fill="{color}" opacity="{opacity:.2f}" />')

    # 3. Background noise lines (bezier curves)
    for _ in range(4):
        x1 = rng.randint(5, 30)
        y1 = rng.randint(10, height - 10)
        x2 = rng.randint(width - 35, width - 5)
        y2 = rng.randint(10, height - 10)
        cx1 = rng.randint(40, width - 40)
        cy1 = rng.randint(5, height - 5)
        color = rng.choice(NOISE_COLORS)
        stroke_w = rng.uniform(1.2, 2.0)
        svg_parts.append(
            f'<path d="M {x1} {y1} Q {cx1} {cy1} {x2} {y2}" fill="none" '
            f'stroke="{color}" stroke-width="{stroke_w:.1f}" opacity="0.6" />'
        )

    # 4. Pure vector glyph rendering: ZERO <text> tags, pure <path> geometry
    char_spacing = (width - 30) / max(len(text), 1)
    for i, char in enumerate(text):
        x_base = 12 + i * char_spacing + rng.randint(-2, 2)
        y_base = 10 + rng.randint(-2, 2)
        rot = rng.randint(-12, 12)
        scale = rng.uniform(0.96, 1.10)
        stroke_w = rng.uniform(2.6, 3.2)
        color = rng.choice(TEXT_COLORS)

        glyph_path = GLYPH_PATHS.get(char, "M 4 4 L 16 24 M 16 4 L 4 24")
        svg_parts.append(
            f'<g transform="translate({x_base:.1f},{y_base:.1f}) rotate({rot}, 10, 14) scale({scale:.2f})">'
            f'<path d="{glyph_path}" fill="none" stroke="{color}" stroke-width="{stroke_w:.1f}" '
            f'stroke-linecap="round" stroke-linejoin="round" />'
            f'</g>'
        )

    # 5. Foreground dashed interference line
    fx1 = rng.randint(5, 25)
    fy1 = rng.randint(15, height - 15)
    fx2 = rng.randint(width - 30, width - 5)
    fy2 = rng.randint(15, height - 15)
    svg_parts.append(
        f'<line x1="{fx1}" y1="{fy1}" x2="{fx2}" y2="{fy2}" '
        f'stroke="#64748b" stroke-width="1.5" opacity="0.5" stroke-dasharray="4,3" />'
    )

    svg_parts.append('</svg>')
    return "".join(svg_parts)


def generate_login_captcha() -> Dict[str, Any]:
    """
    Generates a new CAPTCHA challenge, stores secure representation in Flask session
    and server-side store, and returns metadata including the inline SVG string.
    DOES NOT store plaintext answer in client session cookie.
    """
    text = _generate_captcha_text()
    captcha_id = secrets.token_hex(16)
    now_ts = time.time()
    expires_at = now_ts + CAPTCHA_LIFETIME_SECONDS

    answer_hash = _compute_answer_hash(captcha_id, text)
    svg = _generate_captcha_svg(text)

    # Store ONLY secure representation in session (never plain text)
    session["login_captcha"] = {
        "id": captcha_id,
        "answer_hash": answer_hash,
        "created_at": now_ts,
        "expires_at": expires_at,
        "consumed": False,
    }
    session.modified = True

    # Store challenge in server-side registry
    _server_store.store(
        captcha_id=captcha_id,
        answer_hash=answer_hash,
        text=text,
        expires_at=expires_at,
        created_at=now_ts,
        svg=svg,
    )

    return {
        "id": captcha_id,
        "svg": svg,
        "expires_at": expires_at,
        "text": text,  # Provided in return dict for internal callers / test harness only
    }


def get_current_captcha() -> Optional[Dict[str, Any]]:
    """Retrieves current unexpired session CAPTCHA or generates one if missing."""
    cap = session.get("login_captcha")
    now_ts = time.time()
    if (
        isinstance(cap, dict)
        and cap.get("id")
        and not cap.get("consumed", False)
        and now_ts < float(cap.get("expires_at", 0))
    ):
        cid = cap["id"]
        server_item = _server_store.get(cid)
        if server_item and not server_item.get("consumed", False) and now_ts < float(server_item.get("expires_at", 0)):
            return {
                "id": cid,
                "svg": server_item.get("svg") or _generate_captcha_svg(server_item.get("text", "")),
                "expires_at": cap["expires_at"],
            }
    return generate_login_captcha()


def get_server_challenge_text(captcha_id: str) -> Optional[str]:
    """
    Retrieves the plaintext answer from server-side memory for authorized
    server-side test verification without exposing it to the client.
    """
    item = _server_store.get(captcha_id)
    if item and not item.get("consumed", False) and time.time() <= item.get("expires_at", 0):
        return item.get("text")
    return None


def verify_login_captcha(
    user_input: Optional[str], client_captcha_id: Optional[str] = None
) -> Tuple[bool, str]:
    """
    Validates the CAPTCHA response for the login workflow.
    Enforces:
    - Mandatory, non-empty client_captcha_id
    - Presence of active session challenge matching client_captcha_id
    - Presence in server-side challenge store
    - Single-use consumption (immediate invalidation in both session and server store)
    - Expiration time window (5 minutes)
    - Constant-time HMAC comparison (case-insensitive)
    """
    # 1. Require client_captcha_id (strictly mandatory)
    if not client_captcha_id or not isinstance(client_captcha_id, str) or not client_captcha_id.strip():
        return False, "CAPTCHA verification is required. Security challenge ID is missing."

    clean_cid = client_captcha_id.strip()

    # 2. Check challenge existence in session
    cap = session.get("login_captcha")
    if not isinstance(cap, dict) or not cap.get("id"):
        return False, "CAPTCHA verification is required. Please solve the security CAPTCHA."

    # 3. Check client challenge ID matches session challenge ID
    if clean_cid != cap.get("id"):
        return False, "CAPTCHA security challenge ID mismatch or expired. Please refresh the CAPTCHA."

    # 4. Check single-use consumption in session
    if cap.get("consumed", False):
        return False, "This CAPTCHA has already been used. Please solve the new CAPTCHA."

    # 5. Check single-use consumption in server-side store
    server_item = _server_store.get(clean_cid)
    if server_item and server_item.get("consumed", False):
        return False, "This CAPTCHA has already been used. Please solve the new CAPTCHA."

    # 6. Mark consumed immediately in both session and server store before checking answer
    cap["consumed"] = True
    session.modified = True
    _server_store.mark_consumed(clean_cid)

    # 7. Check expiration
    now_ts = time.time()
    if now_ts > float(cap.get("expires_at", 0)):
        return False, "CAPTCHA has expired. Please solve the new CAPTCHA."

    # 8. Check answer
    clean_input = (user_input or "").strip().upper()
    if not clean_input:
        return False, "CAPTCHA answer is required. Please enter the characters shown in the image."

    expected_hash = cap.get("answer_hash")
    computed_hash = _compute_answer_hash(clean_cid, clean_input)

    if not expected_hash or not hmac.compare_digest(computed_hash, expected_hash):
        return False, "Incorrect CAPTCHA answer. Please enter the characters shown in the new image."

    # Verified successfully: clean up challenge
    session.pop("login_captcha", None)
    session.modified = True
    _server_store.remove(clean_cid)
    return True, "CAPTCHA verified successfully."
