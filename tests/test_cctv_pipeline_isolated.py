# ==============================================================================
# Isolated Unit Tests for P2-04 Task 4: CCTV + AI Illegal Dumping Pipeline
# Scope: Verifies ENABLE_CCTV_PIPELINE=false default lock, zero RTSP connections,
# ROI polygon containment, dwell-time trigger, PIL Gaussian privacy redaction
# before evidence save, MobileNetV2 classifier hook, and Held_For_Review RBAC.
# ==============================================================================

import io
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from PIL import Image

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from services.cctv_pipeline import (
    CctvCameraProfile,
    CctvIllegalDumpingPipeline,
    CctvPipelineDisabledError,
    is_cctv_pipeline_enabled,
    point_in_polygon,
    redact_frame_privacy,
)


def _make_sample_frame_bytes(width: int = 160, height: int = 120) -> bytes:
    img = Image.new("RGB", (width, height), color=(180, 120, 60))
    # Draw distinct high-contrast patch in face/plate top zone (0..40, 0..30)
    for x in range(10, 40):
        for y in range(5, 25):
            img.putpixel((x, y), (255, 0, 0) if (x + y) % 2 == 0 else (0, 255, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class IsolatedCctvPipelineTests(unittest.TestCase):
    def setUp(self):
        self._orig_get_db = flask_module.get_db
        flask_module.get_db = lambda: (_ for _ in ()).throw(
            AssertionError("Real get_db() MUST NOT be called in isolated CCTV tests.")
        )
        self.t0 = datetime(2026, 12, 7, 16, 0, 0, tzinfo=timezone.utc)
        self.camera = CctvCameraProfile(
            camera_id="CAM-CBT-01",
            locality="CBT Area",
            ward_no=47,
            roi_polygon=((10.0, 10.0), (140.0, 10.0), (140.0, 110.0), (10.0, 110.0)),
            min_dwell_seconds=15.0,
        )

    def tearDown(self):
        flask_module.get_db = self._orig_get_db

    def test_01_feature_flag_disabled_by_default_and_blocks_processing(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ENABLE_CCTV_PIPELINE", None)
            self.assertFalse(is_cctv_pipeline_enabled())

        pipeline = CctvIllegalDumpingPipeline()
        pipeline.register_camera(self.camera)
        status = pipeline.get_pipeline_status()
        self.assertFalse(status["enabled"])
        self.assertEqual(status["hardware_connection_state"], "PROPOSED_NOT_CONNECTED")
        self.assertEqual(status["active_rtsp_streams"], 0)

        with self.assertRaises(CctvPipelineDisabledError):
            pipeline.evaluate_frame(
                "CAM-CBT-01",
                "trk-1",
                (50.0, 50.0),
                self.t0,
                _make_sample_frame_bytes(),
                (40, 40, 120, 100),
            )

    def test_02_roi_dwell_privacy_blur_and_human_review_rbac(self):
        self.assertTrue(point_in_polygon((50.0, 50.0), self.camera.roi_polygon))
        self.assertFalse(point_in_polygon((5.0, 5.0), self.camera.roi_polygon))

        mock_classifier = lambda file_like: ("Dry", 94.25)
        pipeline = CctvIllegalDumpingPipeline(classifier_fn=mock_classifier, enabled_override=True)
        pipeline.register_camera(self.camera)

        raw_bytes = _make_sample_frame_bytes()
        # Unredacted save must be rejected
        with self.assertRaises(ValueError):
            pipeline.evaluate_frame(
                "CAM-CBT-01",
                "trk-9",
                (60.0, 60.0),
                self.t0,
                raw_bytes,
                (40, 40, 120, 100),
                require_privacy_blur=False,
            )

        # First frame in ROI starts dwell timer
        first = pipeline.evaluate_frame(
            "CAM-CBT-01", "trk-9", (60.0, 60.0), self.t0, raw_bytes, (40, 40, 120, 100),
            redaction_boxes=[(10, 5, 40, 25)],
        )
        self.assertFalse(first["triggered"])
        self.assertEqual(first["reason"], "dwell_started")

        # Frame after 20s triggers Held_For_Review event with Gaussian redaction applied
        triggered = pipeline.evaluate_frame(
            "CAM-CBT-01", "trk-9", (62.0, 61.0), self.t0 + timedelta(seconds=20),
            raw_bytes, (40, 40, 120, 100), redaction_boxes=[(10, 5, 40, 25)],
        )
        self.assertTrue(triggered["triggered"])
        self.assertEqual(triggered["status"], "Held_For_Review")
        self.assertTrue(triggered["privacy_redacted"])
        self.assertEqual(triggered["predicted_category"], "Dry")

        # Citizen role cannot review event
        with self.assertRaises(PermissionError):
            pipeline.review_event(triggered["event_id"], "citizen", "citizen1", "Confirmed_Violation")

        # Staff role can confirm violation
        reviewed = pipeline.review_event(
            triggered["event_id"], "staff", "staff1", "Confirmed_Violation", notes="Verified illegal dump."
        )
        self.assertEqual(reviewed.status, "Confirmed_Violation")
        self.assertEqual(reviewed.reviewed_by_username, "staff1")

        # Confirm redacted bytes differ visually in blurred zone
        redacted_direct = redact_frame_privacy(raw_bytes, redaction_boxes=[(10, 5, 40, 25)])
        with Image.open(io.BytesIO(raw_bytes)) as orig_img, Image.open(io.BytesIO(redacted_direct)) as red_img:
            self.assertNotEqual(orig_img.getpixel((20, 15)), red_img.getpixel((20, 15)))

    def test_03_flask_cctv_routes_enforced(self):
        flask_module.app.config["TESTING"] = True
        client = flask_module.app.test_client()

        unauth = client.get("/api/cctv/v1/status")
        self.assertIn(unauth.status_code, (401, 403))

        with client.session_transaction() as sess:
            sess["user"] = {"user_id": 1, "username": "admin", "role": "admin", "status": "active"}
            sess["user_id"] = 1
            sess["role"] = "admin"
            sess["auth_issued_at"] = 9999999999.0
            sess["last_activity_at"] = 9999999999.0

        ok = client.get("/api/cctv/v1/status")
        self.assertEqual(ok.status_code, 200)
        body = ok.get_json()
        self.assertFalse(body["enabled"])
        self.assertEqual(body["hardware_connection_state"], "PROPOSED_NOT_CONNECTED")

    def test_04_flask_cctv_events_rbac_and_status_fields(self):
        flask_module.app.config["TESTING"] = True
        client = flask_module.app.test_client()

        # Citizen role must be rejected from CCTV events queue
        with client.session_transaction() as sess:
            sess["user"] = {"user_id": 5, "username": "citizen1", "role": "citizen", "status": "active"}
            sess["user_id"] = 5
            sess["role"] = "citizen"
            sess["auth_issued_at"] = 9999999999.0
            sess["last_activity_at"] = 9999999999.0
        forbidden = client.get("/api/cctv/v1/events")
        self.assertIn(forbidden.status_code, (401, 403))

        # Staff role receives status + empty held queue when pipeline disabled
        with client.session_transaction() as sess:
            sess["user"] = {"user_id": 2, "username": "staff1", "role": "staff", "status": "active"}
            sess["user_id"] = 2
            sess["role"] = "staff"
            sess["auth_issued_at"] = 9999999999.0
            sess["last_activity_at"] = 9999999999.0
        allowed = client.get("/api/cctv/v1/events")
        self.assertEqual(allowed.status_code, 200)
        payload = allowed.get_json()
        self.assertFalse(payload["status"]["enabled"])
        self.assertEqual(payload["status"]["active_rtsp_streams"], 0)
        self.assertEqual(payload["status"]["status"], "PROPOSED / NOT CONNECTED")
        self.assertEqual(payload["events"], [])

    def test_05_dharwad_camera_rejected_and_rtsp_always_blocked(self):
        pipeline = CctvIllegalDumpingPipeline()
        dharwad_cam = CctvCameraProfile(
            camera_id="CAM-DHW-01",
            locality="Malmaddi",
            ward_no=None,
            roi_polygon=((10.0, 10.0), (100.0, 10.0), (100.0, 100.0)),
        )
        with self.assertRaises(ValueError):
            pipeline.register_camera(dharwad_cam)

        # Disabled pipeline blocks RTSP with CctvPipelineDisabledError
        with self.assertRaises(CctvPipelineDisabledError):
            pipeline.open_rtsp_stream("CAM-CBT-01", "rtsp://example.invalid/stream1")

        # Even if override enabled in test, live RTSP socket remains blocked
        enabled_pipeline = CctvIllegalDumpingPipeline(enabled_override=True)
        with self.assertRaises(NotImplementedError):
            enabled_pipeline.open_rtsp_stream("CAM-CBT-01", "rtsp://example.invalid/stream1")

    def test_06_flask_cctv_evaluate_503_and_review_rbac_csrf(self):
        orig_csrf = flask_module.app.config.get("WTF_CSRF_ENABLED", True)
        orig_cctv_inst = flask_module._CCTV_SERVICE_INSTANCE
        try:
            flask_module.app.config["TESTING"] = True
            flask_module.app.config["WTF_CSRF_ENABLED"] = True
            client = flask_module.app.test_client()

            # Stage a single Held_For_Review event via offline test pipeline
            staged_pipe = CctvIllegalDumpingPipeline(
                classifier_fn=lambda _: ("Wet", 91.5),
                enabled_override=True,
            )
            staged_pipe.register_camera(self.camera)
            raw_bytes = _make_sample_frame_bytes()
            staged_pipe.evaluate_frame(
                "CAM-CBT-01", "trk-rev", (50.0, 50.0), self.t0, raw_bytes, (40, 40, 120, 100)
            )
            created = staged_pipe.evaluate_frame(
                "CAM-CBT-01", "trk-rev", (50.0, 50.0), self.t0 + timedelta(seconds=20),
                raw_bytes, (40, 40, 120, 100),
            )
            ev_id = created["event_id"]
            flask_module._CCTV_SERVICE_INSTANCE = staged_pipe

            # Missing CSRF on staff POST must fail closed with 403
            now_ts = time.time()
            with client.session_transaction() as sess:
                sess["user"] = {"user_id": 2, "username": "staff1", "role": "staff", "status": "active"}
                sess["user_id"] = 2
                sess["role"] = "staff"
                sess["auth_issued_at"] = now_ts
                sess["last_activity_at"] = now_ts
                sess["_csrf_token"] = "valid-cctv-csrf-token"

            no_csrf = client.post(
                f"/api/cctv/v1/events/{ev_id}/review",
                json={"decision": "Confirmed_Violation"},
            )
            self.assertEqual(no_csrf.status_code, 403)

            # Valid CSRF + staff review transitions Held_For_Review -> Confirmed_Violation
            ok_review = client.post(
                f"/api/cctv/v1/events/{ev_id}/review",
                json={"decision": "Confirmed_Violation", "notes": "Reviewed by municipal officer"},
                headers={"X-CSRF-Token": "valid-cctv-csrf-token"},
            )
            self.assertEqual(ok_review.status_code, 200)
            self.assertEqual(ok_review.get_json()["status"], "Confirmed_Violation")

            # Unknown event ID returns 404
            missing_ev = client.post(
                "/api/cctv/v1/events/CCTV-MISSING/review",
                json={"decision": "Confirmed_Violation"},
                headers={"X-CSRF-Token": "valid-cctv-csrf-token"},
            )
            self.assertEqual(missing_ev.status_code, 404)

            # Disabled default pipeline rejects /api/cctv/v1/evaluate with 503 CCTV_PIPELINE_DISABLED
            flask_module._CCTV_SERVICE_INSTANCE = CctvIllegalDumpingPipeline(enabled_override=False)
            eval_disabled = client.post(
                "/api/cctv/v1/evaluate",
                json={"camera_id": "CAM-CBT-01"},
                headers={"X-CSRF-Token": "valid-cctv-csrf-token"},
            )
            self.assertEqual(eval_disabled.status_code, 503)
            self.assertEqual(eval_disabled.get_json()["error"], "CCTV_PIPELINE_DISABLED")
        finally:
            flask_module.app.config["WTF_CSRF_ENABLED"] = orig_csrf
            flask_module._CCTV_SERVICE_INSTANCE = orig_cctv_inst

    def test_07_static_ddl_and_project_docs_status_disclosure(self):
        ddl_path = os.path.join(PROJECT_ROOT, "database", "migration_phase6a_cctv.sql")
        self.assertTrue(os.path.isfile(ddl_path))
        with open(ddl_path, "r", encoding="utf-8") as handle:
            sql_text = handle.read()
        executable_sql = "\n".join(
            line for line in sql_text.splitlines() if not line.lstrip().startswith("--")
        )
        self.assertIn("Held_For_Review", executable_sql)
        self.assertNotIn("DROP ", executable_sql.upper())
        self.assertNotIn("practice_db", executable_sql.lower())

        flask_module.app.config["TESTING"] = True
        client = flask_module.app.test_client()
        docs_resp = client.get("/project-docs")
        self.assertEqual(docs_resp.status_code, 200)
        html = docs_resp.data.decode("utf-8")
        self.assertIn("ENABLE_CCTV_PIPELINE=false", html)
        self.assertIn("migration_phase6a_cctv.sql", html)
        self.assertIn("PROPOSED_NOT_CONNECTED", html)


if __name__ == "__main__":
    unittest.main()
