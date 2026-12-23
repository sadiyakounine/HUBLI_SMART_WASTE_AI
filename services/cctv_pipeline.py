"""
CCTV + AI Illegal Dumping Detection Architecture for Hubballi Smart Waste AI.

Safety, Privacy & Governance Controls:
1. Feature-flagged OFF by default (`ENABLE_CCTV_PIPELINE=false`).
2. Live RTSP camera streams remain PROPOSED_NOT_CONNECTED unless explicitly
   authorized and enabled in deployment environment; zero network/RTSP I/O here.
3. Mandatory Pillow Gaussian blur privacy redaction (`redact_frame_privacy`) before
   saving or staging any cropped dumping evidence frame.
4. Human-in-the-loop governance: every flagged event enters `Held_For_Review` and
   requires explicit municipal staff/admin review (`Confirmed_Violation` or
   `Dismissed_False_Positive`) — zero automated enforcement or fining.
5. Reuses `services.image_classifier.classify_waste_image` cleanly for waste type
   classification on cropped regions of interest (ROIs).
"""

from __future__ import annotations

import io
import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageFilter

from services.hubballi_localities import is_dharwad_locality


CCTV_ALLOWED_ENV_TRUE = frozenset({"1", "true", "yes", "on"})
ALLOWED_EVENT_STATUSES = frozenset(
    {"Held_For_Review", "Confirmed_Violation", "Dismissed_False_Positive"}
)
ALLOWED_REVIEW_DECISIONS = frozenset({"Confirmed_Violation", "Dismissed_False_Positive"})


def is_cctv_pipeline_enabled(env_value: Optional[str] = None) -> bool:
    """Return True only when ENABLE_CCTV_PIPELINE is explicitly enabled (default: False)."""
    raw = os.environ.get("ENABLE_CCTV_PIPELINE", "false") if env_value is None else env_value
    return str(raw or "").strip().lower() in CCTV_ALLOWED_ENV_TRUE


def point_in_polygon(
    point: Tuple[float, float],
    polygon: Sequence[Tuple[float, float]],
) -> bool:
    """Standard ray-casting point-in-polygon check for camera ROI zones."""
    if len(polygon) < 3:
        return False
    px, py = float(point[0]), float(point[1])
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = float(polygon[i][0]), float(polygon[i][1])
        xj, yj = float(polygon[j][0]), float(polygon[j][1])
        intersects = ((yi > py) != (yj > py)) and (
            px < (xj - xi) * (py - yi) / ((yj - yi) if (yj - yi) != 0 else 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def redact_frame_privacy(
    image_bytes: bytes,
    redaction_boxes: Optional[Sequence[Tuple[int, int, int, int]]] = None,
    blur_radius: int = 16,
    fallback_top_strip_ratio: float = 0.25,
) -> bytes:
    """
    Apply Gaussian blur to sensitive bounding boxes (faces/plates) in `image_bytes`
    before saving or persisting evidence. If no explicit boxes are supplied, blurs
    the upper perimeter strip by default so unredacted bystander heads are obscured.
    """
    if not image_bytes:
        raise ValueError("Cannot redact empty image bytes.")
    if blur_radius < 4:
        raise ValueError("blur_radius must be >= 4 for effective privacy redaction.")

    with Image.open(io.BytesIO(image_bytes)) as src:
        img = src.convert("RGB")
        width, height = img.size
        boxes: List[Tuple[int, int, int, int]] = []
        if redaction_boxes:
            for box in redaction_boxes:
                x1, y1, x2, y2 = [int(v) for v in box]
                cx1 = max(0, min(width, min(x1, x2)))
                cy1 = max(0, min(height, min(y1, y2)))
                cx2 = max(0, min(width, max(x1, x2)))
                cy2 = max(0, min(height, max(y1, y2)))
                if cx2 > cx1 and cy2 > cy1:
                    boxes.append((cx1, cy1, cx2, cy2))
        if not boxes:
            strip_h = max(1, int(height * max(0.05, min(0.5, fallback_top_strip_ratio))))
            boxes.append((0, 0, width, strip_h))

        for box in boxes:
            region = img.crop(box)
            blurred = region.filter(ImageFilter.GaussianBlur(radius=blur_radius))
            img.paste(blurred, box)

        out = io.BytesIO()
        img.save(out, format="JPEG", quality=88)
        return out.getvalue()


def crop_roi_image(
    image_bytes: bytes,
    crop_box: Tuple[int, int, int, int],
) -> bytes:
    """Crop a waste-candidate region for AI classification."""
    with Image.open(io.BytesIO(image_bytes)) as src:
        img = src.convert("RGB")
        width, height = img.size
        x1, y1, x2, y2 = [int(v) for v in crop_box]
        cx1 = max(0, min(width - 1, min(x1, x2)))
        cy1 = max(0, min(height - 1, min(y1, y2)))
        cx2 = max(cx1 + 1, min(width, max(x1, x2)))
        cy2 = max(cy1 + 1, min(height, max(y1, y2)))
        cropped = img.crop((cx1, cy1, cx2, cy2))
        out = io.BytesIO()
        cropped.save(out, format="JPEG", quality=90)
        return out.getvalue()


@dataclass(frozen=True)
class CctvCameraProfile:
    camera_id: str
    locality: str
    ward_no: Optional[int]
    roi_polygon: Tuple[Tuple[float, float], ...]
    min_dwell_seconds: float = 15.0
    stream_protocol: str = "RTSP"
    connection_status: str = "PROPOSED_NOT_CONNECTED"


@dataclass(frozen=True)
class CctvEventRecord:
    event_id: str
    camera_id: str
    locality: str
    ward_no: Optional[int]
    detected_at_utc: datetime
    dwell_seconds: float
    predicted_category: str
    confidence_percent: float
    status: str  # Held_For_Review | Confirmed_Violation | Dismissed_False_Positive
    privacy_redacted: bool
    redacted_evidence_bytes: Optional[bytes] = None
    reviewed_by_username: Optional[str] = None
    reviewed_at_utc: Optional[datetime] = None
    review_notes: Optional[str] = None


class CctvPipelineDisabledError(RuntimeError):
    """Raised when CCTV frame evaluation is attempted while ENABLE_CCTV_PIPELINE=false."""


class CctvIllegalDumpingPipeline:
    """
    Software-side CCTV + MobileNetV2 illegal dumping evaluation coordinator.
    Strictly disabled when ENABLE_CCTV_PIPELINE is false (the default).
    """

    def __init__(
        self,
        classifier_fn: Optional[Callable[[Any], Tuple[str, float]]] = None,
        enabled_override: Optional[bool] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._cameras: Dict[str, CctvCameraProfile] = {}
        self._dwell_starts: Dict[Tuple[str, str], datetime] = {}
        self._events: Dict[str, CctvEventRecord] = {}
        self._classifier_fn = classifier_fn
        self._enabled_override = enabled_override

    def is_enabled(self) -> bool:
        if self._enabled_override is not None:
            return bool(self._enabled_override)
        return is_cctv_pipeline_enabled()

    def register_camera(self, profile: CctvCameraProfile) -> None:
        if is_dharwad_locality(profile.locality):
            raise ValueError(
                f"Camera locality '{profile.locality}' falls inside excluded Dharwad zone (Hubballi-only policy)."
            )
        if len(profile.roi_polygon) < 3:
            raise ValueError("Camera ROI polygon requires at least 3 vertices.")
        with self._lock:
            self._cameras[profile.camera_id] = profile

    def open_rtsp_stream(self, camera_id: str, rtsp_url: Optional[str] = None) -> None:
        """
        Fail-closed RTSP/ONVIF stream guard:
        - Refuses connection with CctvPipelineDisabledError when ENABLE_CCTV_PIPELINE=false.
        - Even when enabled, keeps live network RTSP sockets disabled in this stage.
        """
        if not self.is_enabled():
            raise CctvPipelineDisabledError(
                "CCTV pipeline is disabled (ENABLE_CCTV_PIPELINE=false). Live RTSP/ONVIF connections blocked."
            )
        raise NotImplementedError(
            f"Live RTSP/ONVIF stream ingestion for camera '{camera_id}' is PROPOSED_NOT_CONNECTED "
            "pending Phase 6B hardware authorization and homography calibration."
        )

    def list_cameras(self) -> List[CctvCameraProfile]:
        with self._lock:
            return list(self._cameras.values())

    def _classify_crop(self, crop_bytes: bytes) -> Tuple[str, float]:
        if self._classifier_fn is not None:
            return self._classifier_fn(io.BytesIO(crop_bytes))
        from services.image_classifier import classify_waste_image
        return classify_waste_image(io.BytesIO(crop_bytes))

    def evaluate_frame(
        self,
        camera_id: str,
        object_track_id: str,
        centroid_xy: Tuple[float, float],
        observed_at_utc: datetime,
        frame_bytes: bytes,
        crop_box: Tuple[int, int, int, int],
        redaction_boxes: Optional[Sequence[Tuple[int, int, int, int]]] = None,
        require_privacy_blur: bool = True,
    ) -> Dict[str, Any]:
        """
        Evaluate a candidate ROI detection frame when explicitly enabled.
        Never executes RTSP network calls; fails closed if ENABLE_CCTV_PIPELINE=false.
        """
        if not self.is_enabled():
            raise CctvPipelineDisabledError(
                "CCTV pipeline is disabled (ENABLE_CCTV_PIPELINE=false). Live camera processing blocked."
            )
        if not require_privacy_blur:
            raise ValueError("Unredacted CCTV evidence saving is prohibited by governance policy.")

        with self._lock:
            camera = self._cameras.get(camera_id)
        if camera is None:
            raise KeyError(f"Unknown CCTV camera '{camera_id}'.")

        if observed_at_utc.tzinfo is None:
            raise ValueError("observed_at_utc must be timezone-aware UTC datetime.")

        track_key = (camera_id, object_track_id)
        in_roi = point_in_polygon(centroid_xy, camera.roi_polygon)
        if not in_roi:
            with self._lock:
                self._dwell_starts.pop(track_key, None)
            return {
                "triggered": False,
                "reason": "outside_roi",
                "dwell_seconds": 0.0,
            }

        with self._lock:
            first_seen = self._dwell_starts.get(track_key)
            if first_seen is None:
                self._dwell_starts[track_key] = observed_at_utc
                return {
                    "triggered": False,
                    "reason": "dwell_started",
                    "dwell_seconds": 0.0,
                }
            dwell_seconds = max(0.0, (observed_at_utc - first_seen).total_seconds())

        if dwell_seconds < camera.min_dwell_seconds:
            return {
                "triggered": False,
                "reason": "below_dwell_threshold",
                "dwell_seconds": round(dwell_seconds, 2),
            }

        # Apply mandatory privacy redaction BEFORE classification/persistence
        redacted_frame = redact_frame_privacy(frame_bytes, redaction_boxes=redaction_boxes)
        crop_bytes = crop_roi_image(redacted_frame, crop_box=crop_box)
        category, confidence = self._classify_crop(crop_bytes)

        event = CctvEventRecord(
            event_id=f"CCTV-{uuid.uuid4().hex[:10].upper()}",
            camera_id=camera.camera_id,
            locality=camera.locality,
            ward_no=camera.ward_no,
            detected_at_utc=observed_at_utc,
            dwell_seconds=round(dwell_seconds, 2),
            predicted_category=str(category),
            confidence_percent=round(float(confidence), 2),
            status="Held_For_Review",
            privacy_redacted=True,
            redacted_evidence_bytes=redacted_frame,
        )
        with self._lock:
            self._events[event.event_id] = event

        return {
            "triggered": True,
            "event_id": event.event_id,
            "status": event.status,
            "predicted_category": event.predicted_category,
            "confidence_percent": event.confidence_percent,
            "privacy_redacted": event.privacy_redacted,
            "dwell_seconds": event.dwell_seconds,
        }

    def review_event(
        self,
        event_id: str,
        actor_role: str,
        actor_username: str,
        decision: str,
        notes: str = "",
        reviewed_at_utc: Optional[datetime] = None,
    ) -> CctvEventRecord:
        """Human-in-the-loop review transition restricted to municipal staff/admin."""
        if actor_role not in {"staff", "admin"}:
            raise PermissionError("Only municipal 'staff' or 'admin' roles may review CCTV events.")
        if decision not in ALLOWED_REVIEW_DECISIONS:
            raise ValueError(f"Unsupported review decision '{decision}'.")

        with self._lock:
            existing = self._events.get(event_id)
            if existing is None:
                raise KeyError(f"Unknown CCTV event '{event_id}'.")
            updated = CctvEventRecord(
                event_id=existing.event_id,
                camera_id=existing.camera_id,
                locality=existing.locality,
                ward_no=existing.ward_no,
                detected_at_utc=existing.detected_at_utc,
                dwell_seconds=existing.dwell_seconds,
                predicted_category=existing.predicted_category,
                confidence_percent=existing.confidence_percent,
                status=decision,
                privacy_redacted=existing.privacy_redacted,
                redacted_evidence_bytes=existing.redacted_evidence_bytes,
                reviewed_by_username=actor_username,
                reviewed_at_utc=reviewed_at_utc or datetime.now(timezone.utc),
                review_notes=notes.strip() or None,
            )
            self._events[event_id] = updated
            return updated

    def list_events(self, include_bytes: bool = False) -> List[Dict[str, Any]]:
        with self._lock:
            records = list(self._events.values())
        serialized: List[Dict[str, Any]] = []
        for ev in records:
            item = {
                "event_id": ev.event_id,
                "camera_id": ev.camera_id,
                "locality": ev.locality,
                "ward_no": ev.ward_no,
                "detected_at_utc": ev.detected_at_utc.isoformat(),
                "dwell_seconds": ev.dwell_seconds,
                "predicted_category": ev.predicted_category,
                "confidence_percent": ev.confidence_percent,
                "status": ev.status,
                "privacy_redacted": ev.privacy_redacted,
                "reviewed_by_username": ev.reviewed_by_username,
                "reviewed_at_utc": ev.reviewed_at_utc.isoformat() if ev.reviewed_at_utc else None,
                "review_notes": ev.review_notes,
            }
            if include_bytes:
                item["redacted_evidence_size_bytes"] = len(ev.redacted_evidence_bytes or b"")
            serialized.append(item)
        return serialized

    def get_pipeline_status(self) -> Dict[str, Any]:
        with self._lock:
            cameras = list(self._cameras.values())
            events = list(self._events.values())
        enabled = self.is_enabled()
        held_count = sum(1 for e in events if e.status == "Held_For_Review")
        return {
            "enabled": enabled,
            "enable_flag": "ENABLE_CCTV_PIPELINE",
            "status": "CONFIGURED_PENDING_STREAM" if enabled else "PROPOSED / NOT CONNECTED",
            "hardware_connection_state": "CONFIGURED_PENDING_STREAM" if enabled else "PROPOSED_NOT_CONNECTED",
            "active_rtsp_streams": 0,
            "registered_cameras_count": len(cameras),
            "held_for_review_count": held_count,
            "total_events_count": len(events),
            "privacy_redaction_required": True,
            "human_in_the_loop_required": True,
        }
