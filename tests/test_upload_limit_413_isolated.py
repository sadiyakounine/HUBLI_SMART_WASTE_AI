"""
Isolated Phase 1 Security & Upload Limits Tests — Issue 6:
16 MB Maximum Upload Size (MAX_CONTENT_LENGTH) and HTTP 413 Error Handling.

STRICT RESTRICTIONS ENFORCED:
- Zero real database connections, zero SQL execution, zero practice_db access, zero Redis calls.
- `flask_module.get_db` is patched to raise AssertionError if called.
"""

from __future__ import annotations

import io
import os
import re
import sys
import tempfile
import time
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402

EXPECTED_16MB_BYTES = 16 * 1024 * 1024


class IsolatedUploadLimit413Tests(unittest.TestCase):
    """Isolated verification suite for Issue 6: 16 MB upload limit and HTTP 413 handling."""

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        self._temp_dir = tempfile.TemporaryDirectory()
        self._orig_upload_folder = flask_module.UPLOAD_FOLDER
        flask_module.UPLOAD_FOLDER = self._temp_dir.name

        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        self._orig_classify = flask_module.classify_waste_image

        self.garbage_reports = []
        self.drainage_reports = []
        self.execute_calls = []

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        def _mock_query_all(sql, params=()):
            sql_l = sql.lower()
            if "from garbage_reports" in sql_l:
                return []
            if "from drainage_reports" in sql_l:
                return [dict(r) for r in reversed(self.drainage_reports)]
            return []

        def _mock_query_one(sql, params=()):
            sql_l = sql.lower()
            if "from cleanup_tasks" in sql_l and params:
                return {
                    "task_id": int(params[0]),
                    "report_id": 1,
                    "assigned_staff_id": 77,
                    "status": "In Progress",
                }
            return None

        def _mock_execute(sql, params=()):
            self.execute_calls.append((sql, params))
            sql_l = sql.lower()
            if "insert into garbage_reports" in sql_l:
                rid = len(self.garbage_reports) + 1
                self.garbage_reports.append({
                    "report_id": rid,
                    "tracking_code": params[0],
                    "reporter_name": params[1],
                    "location": params[2],
                    "area": params[3],
                    "image_path": params[8],
                    "description": params[7],
                })
                return rid
            if "insert into drainage_reports" in sql_l:
                did = len(self.drainage_reports) + 1
                self.drainage_reports.append({
                    "drainage_id": did,
                    "reporter_name": params[0],
                    "location": params[1],
                    "area": params[2],
                    "image_path": params[7],
                    "description": params[6],
                    "data_label": params[8],
                    "created_at": "2026-12-05 22:22:00",
                })
                return did
            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute
        flask_module.classify_waste_image = lambda src: {
            "success": True,
            "predicted_category": "Dry",
            "confidence": 92.5,
            "probabilities": {"Dry": 92.5, "Wet": 5.0, "Sanitary": 1.5, "Special-care": 1.0},
        }

        self.client = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.UPLOAD_FOLDER = self._orig_upload_folder
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute
        flask_module.classify_waste_image = self._orig_classify
        self._temp_dir.cleanup()

    def _get_csrf(self, path: str = "/report") -> str:
        res = self.client.get(path)
        self.assertEqual(res.status_code, 200)
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', res.data.decode("utf-8"))
        self.assertIsNotNone(m, f"CSRF token missing on {path}")
        return m.group(1)

    @staticmethod
    def _build_exact_size_multipart(target_total_bytes: int, filename: str = "exact.png") -> tuple[bytes, str]:
        """Build a raw multipart/form-data payload whose total Content-Length is exactly `target_total_bytes`."""
        boundary = "----HubliExactLimitBoundary123456"
        prefix = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="garbage_image"; filename="{filename}"\r\n'
            f"Content-Type: image/png\r\n\r\n"
        ).encode("utf-8")
        suffix = f"\r\n--{boundary}--\r\n".encode("utf-8")
        payload_len = target_total_bytes - len(prefix) - len(suffix)
        if payload_len < 16:
            raise ValueError("Target size too small for multipart framing")
        body = prefix + b"\x89PNG\r\n\x1a\n" + (b"A" * (payload_len - 8)) + suffix
        assert len(body) == target_total_bytes
        return body, boundary

    # --------------------------------------------------------------------------
    # 1. Exact MAX_CONTENT_LENGTH Configuration
    # --------------------------------------------------------------------------
    def test_01_max_content_length_is_exactly_16_mb(self) -> None:
        """Flask app MAX_CONTENT_LENGTH equals exactly 16 * 1024 * 1024 bytes."""
        self.assertEqual(flask_module.MAX_UPLOAD_BYTES, EXPECTED_16MB_BYTES)
        self.assertEqual(self.app.config.get("MAX_CONTENT_LENGTH"), EXPECTED_16MB_BYTES)
        self.assertEqual(self.app.config.get("MAX_CONTENT_LENGTH"), 16777216)

    # --------------------------------------------------------------------------
    # 2. Valid Upload Below the 16 MB Limit Preserved
    # --------------------------------------------------------------------------
    def test_02_valid_upload_below_limit_succeeds_and_saves_file(self) -> None:
        """Valid image uploads under 16 MB succeed on /report, /drainage, and /api/classify-image."""
        csrf_r = self._get_csrf("/report")
        small_png = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 1024)

        res_g = self.client.post(
            "/report",
            data={
                "csrf_token": csrf_r,
                "reporter_name": "Upload Citizen",
                "area": "Vidya Nagar",
                "location": "KLE Gate Road",
                "description": "Plastic waste dumped near campus gate.",
                "garbage_image": (io.BytesIO(small_png), "waste_photo.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(res_g.status_code, 302)
        self.assertEqual(len(self.garbage_reports), 1)
        stored_rel = self.garbage_reports[0]["image_path"]
        self.assertTrue(stored_rel.startswith("uploads/report_"))
        self.assertTrue(stored_rel.endswith("_waste_photo.png"))
        self.assertTrue(os.path.isfile(os.path.join(self._temp_dir.name, os.path.basename(stored_rel))))

        # Drainage upload below limit
        csrf_d = self._get_csrf("/drainage")
        res_d = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf_d,
                "form_action": "submit_complaint",
                "reporter_name": "Drainage Citizen",
                "area": "Court Circle",
                "location": "Station Road Drain",
                "pin_code": "580020",
                "description": "Blocked stormwater grate near court intersection.",
                "drainage_photo": (io.BytesIO(small_png), "drain_photo.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(res_d.status_code, 302)
        self.assertEqual(len(self.drainage_reports), 1)
        self.assertTrue(self.drainage_reports[0]["image_path"].startswith("uploads/drainage_"))

    # --------------------------------------------------------------------------
    # 3. Upload Exactly at the 16 MB Limit Accepted
    # --------------------------------------------------------------------------
    def test_03_request_exactly_at_16_mb_limit_is_accepted(self) -> None:
        """A multipart upload whose total Content-Length is exactly 16 * 1024 * 1024 bytes is not rejected with 413."""
        csrf = self._get_csrf("/report")
        exact_body, boundary = self._build_exact_size_multipart(EXPECTED_16MB_BYTES, "exact_16mb.png")

        res = self.client.post(
            "/api/classify-image",
            data=exact_body,
            headers={"X-CSRF-Token": csrf},
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        self.assertEqual(res.status_code, 200)
        payload = res.get_json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["predicted_category"], "Dry")

    # --------------------------------------------------------------------------
    # 4. Upload Exceeding 16 MB Returns HTTP 413 Across Upload Endpoints
    # --------------------------------------------------------------------------
    def test_04_upload_exceeding_16_mb_returns_413_without_db_insert_or_redirect(self) -> None:
        """
        Any upload exceeding 16 * 1024 * 1024 bytes (including 16 MB + 1 byte) fails
        with HTTP 413, zero redirects, zero saved files, and zero DB inserts.
        """
        csrf = self._get_csrf("/report")

        # 16 MB + 1 byte boundary check on API upload
        over_body, boundary = self._build_exact_size_multipart(EXPECTED_16MB_BYTES + 1, "over_1byte.png")
        res_api_over = self.client.post(
            "/api/classify-image",
            data=over_body,
            headers={"X-CSRF-Token": csrf},
            content_type=f"multipart/form-data; boundary={boundary}",
            follow_redirects=False,
        )
        self.assertEqual(res_api_over.status_code, 413)

        # Oversized multipart file upload on HTML routes: /report, /drainage, /ai/test-cv, /staff/complete/1
        oversized_file_bytes = b"\x89PNG\r\n\x1a\n" + (b"\x01" * EXPECTED_16MB_BYTES)

        res_report = self.client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "reporter_name": "Big File User",
                "area": "Vidya Nagar",
                "location": "KLE Gate",
                "description": "Large waste photo upload exceeding 16MB limit.",
                "garbage_image": (io.BytesIO(oversized_file_bytes), "huge_waste.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(res_report.status_code, 413)

        res_drain = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Big Drainage User",
                "area": "Court Circle",
                "location": "Court Underpass",
                "pin_code": "580020",
                "description": "Large drainage photo upload exceeding 16MB limit.",
                "drainage_photo": (io.BytesIO(oversized_file_bytes), "huge_drain.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(res_drain.status_code, 413)

        # Staff cleanup proof route also enforces 413
        with self.client.session_transaction() as sess:
            now_ts = time.time()
            sess["user"] = {"user_id": 77, "username": "staff77", "role": "staff", "full_name": "Staff 77"}
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts

        res_staff = self.client.post(
            "/staff/complete/1",
            data={
                "csrf_token": csrf,
                "notes": "Completed cleanup",
                "after_image": (io.BytesIO(oversized_file_bytes), "huge_after.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(res_staff.status_code, 413)

        self.assertEqual(len(self.garbage_reports), 0)
        self.assertEqual(len(self.drainage_reports), 0)
        self.assertEqual(len(self.execute_calls), 0)
        self.assertEqual(os.listdir(self._temp_dir.name), [])

    # --------------------------------------------------------------------------
    # 5. HTML Requests Receive User-Friendly 413 Response Without Sensitive Info
    # --------------------------------------------------------------------------
    def test_05_html_413_response_is_user_friendly_and_hides_internals(self) -> None:
        """HTML routes exceeding 16 MB return rendered user-friendly 413 HTML with zero tracebacks or file paths."""
        csrf = self._get_csrf("/report")
        oversized_file_bytes = b"\x89PNG\r\n\x1a\n" + (b"\x02" * EXPECTED_16MB_BYTES)

        res = self.client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "reporter_name": "HTML 413 User",
                "area": "Vidya Nagar",
                "location": "Main Road",
                "description": "Valid complaint description with huge upload.",
                "garbage_image": (io.BytesIO(oversized_file_bytes), "too_big.png"),
            },
            headers={"Accept": "text/html,application/xhtml+xml"},
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 413)
        self.assertIn("text/html", res.content_type)
        html = res.data.decode("utf-8")
        self.assertIn("16 MB", html)
        self.assertIn("HTTP 413", html)
        self.assertNotIn("Traceback", html)
        self.assertNotIn(self._temp_dir.name, html)
        self.assertNotIn("static\\uploads", html)

    # --------------------------------------------------------------------------
    # 6. JSON/API Requests Receive Consistent JSON Error With HTTP 413
    # --------------------------------------------------------------------------
    def test_06_json_and_api_requests_receive_consistent_413_json(self) -> None:
        """
        API routes (/api/classify-image, /api/gps/v1/locations/batch) and JSON-accepting
        callers receive valid structured JSON with HTTP 413 and zero HTML/tracebacks.
        """
        csrf = self._get_csrf("/report")
        over_body, boundary = self._build_exact_size_multipart(EXPECTED_16MB_BYTES + 512, "huge_api.png")

        res_cls = self.client.post(
            "/api/classify-image",
            data=over_body,
            headers={"X-CSRF-Token": csrf},
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        self.assertEqual(res_cls.status_code, 413)
        self.assertIn("application/json", res_cls.content_type)
        cls_json = res_cls.get_json()
        self.assertIsNotNone(cls_json)
        self.assertFalse(cls_json["success"])
        self.assertEqual(cls_json["error"], "PAYLOAD_TOO_LARGE")
        self.assertEqual(cls_json["max_upload_bytes"], EXPECTED_16MB_BYTES)
        self.assertIn("16 MB", cls_json["message"])

        # JSON-accepting caller on HTML endpoint also gets clean JSON 413
        res_accept_json = self.client.post(
            "/report",
            data=over_body,
            headers={"X-CSRF-Token": csrf, "Accept": "application/json"},
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        self.assertEqual(res_accept_json.status_code, 413)
        self.assertEqual(res_accept_json.get_json()["error"], "PAYLOAD_TOO_LARGE")

        # GPS API route preserves its own GPS 413 contract
        res_gps = self.client.post(
            "/api/gps/v1/locations/batch",
            data=b'{"locations": []}' + (b" " * (flask_module.MAX_BATCH_PAYLOAD_BYTES + 128)),
            content_type="application/json",
        )
        self.assertEqual(res_gps.status_code, 413)
        gps_json = res_gps.get_json()
        self.assertEqual(gps_json["error"], "PAYLOAD_TOO_LARGE")
        self.assertIn(str(flask_module.MAX_BATCH_PAYLOAD_BYTES), gps_json["message"])

    # --------------------------------------------------------------------------
    # 7. Existing Upload Validation & Client Limits Preserved
    # --------------------------------------------------------------------------
    def test_07_existing_extension_validation_and_frontend_16mb_alignment_intact(self) -> None:
        """
        Existing allowed_file extension checks (.pdf/.exe blocked with 400) remain intact,
        and HTML/JS forms expose matching 16 MB upload guards.
        """
        csrf = self._get_csrf("/report")
        res_bad_ext = self.client.post(
            "/api/classify-image",
            data={"garbage_image": (io.BytesIO(b"%PDF-1.4 bad"), "malicious.pdf")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_bad_ext.status_code, 400)
        self.assertIn("Invalid image format", res_bad_ext.get_json()["error"])

        res_drain_bad = self.client.post(
            "/drainage",
            data={
                "csrf_token": csrf,
                "form_action": "submit_complaint",
                "reporter_name": "Extension Checker",
                "area": "Court Circle",
                "location": "Main Gate",
                "pin_code": "580020",
                "description": "Invalid extension upload test description.",
                "drainage_photo": (io.BytesIO(b"MZ_EXE"), "payload.exe"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res_drain_bad.status_code, 400)
        self.assertIn("Invalid file format", res_drain_bad.data.decode("utf-8"))

        # Check frontend templates & JS carry matching 16 MB guards
        html_report = self.client.get("/report").data.decode("utf-8")
        html_drain = self.client.get("/drainage").data.decode("utf-8")
        self.assertIn(f'data-max-bytes="{EXPECTED_16MB_BYTES}"', html_report)
        self.assertIn(f'data-max-bytes="{EXPECTED_16MB_BYTES}"', html_drain)

        with open(os.path.join(PROJECT_ROOT, "static", "app.js"), "r", encoding="utf-8") as fh:
            js_src = fh.read()
        self.assertIn("setupFileSizeValidation", js_src)
        self.assertIn("16 * 1024 * 1024", js_src)


if __name__ == "__main__":
    unittest.main()
