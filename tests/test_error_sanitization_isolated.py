"""
Isolated Phase 1 Security & Error Handling Tests — Issue 7:
Sanitized Error Responses (HTML 500, JSON/API 500, DB/Config Errors, Server Logging,
Zero Stack Traces / SQL / Paths / Credentials Leaks, Preserved 400/404/413).

STRICT RESTRICTIONS ENFORCED:
- Zero real database connections, zero SQL execution, zero practice_db access, zero Redis calls.
- `flask_module.get_db` is patched to raise AssertionError if called.
"""

from __future__ import annotations

import io
import os
import re
import sys
import unittest

import mysql.connector

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module  # noqa: E402


class IsolatedErrorSanitizationTests(unittest.TestCase):
    """Isolated verification suite for Issue 7: Sanitized Error Responses."""

    def setUp(self) -> None:
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.app.config["PROPAGATE_EXCEPTIONS"] = False

        self._orig_get_db = flask_module.get_db
        self._orig_query_one = flask_module.query_one
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute
        self._orig_classify = flask_module.classify_waste_image

        self.garbage_reports = []
        self.query_all_exception = None

        def _forbid_get_db():
            raise AssertionError("Real database get_db() MUST NOT be called in isolated tests.")

        def _mock_query_all(sql, params=()):
            if self.query_all_exception is not None:
                raise self.query_all_exception
            sql_l = sql.lower()
            if "count(*) as n" in sql_l and "group by" not in sql_l:
                return [{"n": 1}]
            if "from garbage_reports" in sql_l:
                if "group by waste_category" in sql_l:
                    return [{"waste_category": "Dry", "n": 1}]
                if "group by" in sql_l:
                    return []
                return [dict(r) for r in reversed(self.garbage_reports)]
            return []

        def _mock_query_one(sql, params=()):
            sql_l = sql.lower()
            if "from garbage_reports" in sql_l and "where tracking_code = %s" in sql_l:
                code = str(params[0]).upper()
                for r in self.garbage_reports:
                    if (r.get("tracking_code") or "").upper() == code:
                        return dict(r)
            return None

        def _mock_execute(sql, params=()):
            sql_l = sql.lower()
            if "insert into garbage_reports" in sql_l:
                rid = len(self.garbage_reports) + 1
                self.garbage_reports.append({
                    "report_id": rid,
                    "tracking_code": params[0],
                    "reporter_name": params[1],
                    "location": params[2],
                    "area": params[3],
                    "description": params[7],
                    "status": "Reported",
                    "created_at": "2026-12-05 22:36:00",
                })
                return rid
            return 1

        flask_module.get_db = _forbid_get_db
        flask_module.query_one = _mock_query_one
        flask_module.query_all = _mock_query_all
        flask_module.execute = _mock_execute

        self.client = self.app.test_client()

    def tearDown(self) -> None:
        flask_module.get_db = self._orig_get_db
        flask_module.query_one = self._orig_query_one
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute
        flask_module.classify_waste_image = self._orig_classify

    def _get_csrf(self, path: str = "/report") -> str:
        res = self.client.get(path)
        self.assertEqual(res.status_code, 200)
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', res.data.decode("utf-8"))
        self.assertIsNotNone(m, f"CSRF token missing on {path}")
        return m.group(1)

    # --------------------------------------------------------------------------
    # 1. Unexpected HTML Route Exceptions Return Sanitized HTTP 500
    # --------------------------------------------------------------------------
    def test_01_unexpected_html_exception_returns_sanitized_500_and_logs_server_side(self) -> None:
        """Unexpected runtime exception on an HTML route renders safe 500 HTML and logs details."""
        secret_err = "RuntimeSecretLeak: failed opening C:\\Users\\admin\\keys\\db.pem with token=SuperSecretTok99"
        self.query_all_exception = RuntimeError(secret_err)

        with self.assertLogs(flask_module.logger, level="ERROR") as log_ctx:
            res = self.client.get("/violations")

        self.assertEqual(res.status_code, 500)
        self.assertIn("text/html", res.content_type)
        html = res.data.decode("utf-8")
        self.assertIn("HTTP 500", html)
        self.assertIn("Something went wrong on our side", html)
        for leak in ("RuntimeSecretLeak", "C:\\Users\\admin", "db.pem", "SuperSecretTok99", "Traceback"):
            self.assertNotIn(leak, html)

        # Confirm technical detail was preserved in server logs only
        self.assertTrue(any("RuntimeSecretLeak" in msg for msg in log_ctx.output))

    # --------------------------------------------------------------------------
    # 2. Unexpected JSON/API Exceptions Return Sanitized JSON HTTP 500
    # --------------------------------------------------------------------------
    def test_02_unexpected_api_and_json_exceptions_return_sanitized_500_json(self) -> None:
        """Unexpected errors on /api/* or JSON-accepting requests return sanitized 500 JSON."""
        self.query_all_exception = RuntimeError(
            "InternalCrash /opt/hubli/ml/secret_weights.h5 host=10.20.30.40 pwd=RootPass123"
        )
        res_map = self.client.get("/api/map-data")
        self.assertEqual(res_map.status_code, 500)
        self.assertIn("application/json", res_map.content_type)
        map_json = res_map.get_json()
        self.assertFalse(map_json["success"])
        self.assertEqual(map_json["error"], "INTERNAL_SERVER_ERROR")
        self.assertNotIn("secret_weights.h5", res_map.get_data(as_text=True))
        self.assertNotIn("RootPass123", res_map.get_data(as_text=True))
        self.assertNotIn("10.20.30.40", res_map.get_data(as_text=True))

        # JSON-accepting caller on HTML endpoint also receives clean JSON 500
        res_accept = self.client.get("/violations", headers={"Accept": "application/json"})
        self.assertEqual(res_accept.status_code, 500)
        self.assertEqual(res_accept.get_json()["error"], "INTERNAL_SERVER_ERROR")
        self.assertNotIn("RootPass123", res_accept.get_data(as_text=True))

        # /api/classify-image catches internal ML failure without returning str(e)
        self.query_all_exception = None
        csrf = self._get_csrf("/report")

        def _boom(_f):
            raise ValueError("Model load error at C:\\internal\\models\\secret_cfg.json SELECT * FROM model_keys")

        flask_module.classify_waste_image = _boom
        res_cls = self.client.post(
            "/api/classify-image",
            data={"garbage_image": (io.BytesIO(b"\x89PNG\r\n\x1a\n123456"), "test.png")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_cls.status_code, 500)
        cls_json = res_cls.get_json()
        self.assertFalse(cls_json["success"])
        self.assertEqual(cls_json["error"], "INTERNAL_ERROR")
        self.assertNotIn("secret_cfg.json", res_cls.get_data(as_text=True))
        self.assertNotIn("SELECT * FROM model_keys", res_cls.get_data(as_text=True))

    # --------------------------------------------------------------------------
    # 3. SQL / Database & Configuration Errors Sanitized (HTML & JSON)
    # --------------------------------------------------------------------------
    def _authenticated_client(self):
        import time as _time
        client = self.app.test_client()
        now_ts = _time.time()
        with client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 501,
                "username": "err_test_citizen",
                "full_name": "Error Test Citizen",
                "role": "citizen",
                "locality": "Vidyanagar",
            }
            sess["auth_issued_at"] = now_ts
            sess["last_activity_at"] = now_ts
        return client

    def test_03_sql_database_and_config_errors_never_leak_db_details(self) -> None:
        """
        mysql.connector.Error and DatabaseConfigurationError return HTTP 500 without
        leaking SQL statements, table names, hosts, ports, credentials, or file paths.
        """
        auth_client = self._authenticated_client()
        db_err = mysql.connector.Error(
            msg="1146 (42S02): Table 'hubli_waste.secret_audit' doesn't exist; host=192.168.1.99 user='dbadmin' password=YES SQL='SELECT secret_col FROM users'",
            errno=1146,
        )
        self.query_all_exception = db_err

        # Authenticated dashboard except Error path
        res_dash = auth_client.get("/")
        self.assertEqual(res_dash.status_code, 500)
        html_dash = res_dash.data.decode("utf-8")
        for forbidden in ("hubli_waste.secret_audit", "192.168.1.99", "dbadmin", "SELECT secret_col", "1146"):
            self.assertNotIn(forbidden, html_dash)

        # Global @app.errorhandler(Error) HTML & JSON paths
        res_html_db = self.client.get("/violations")
        self.assertEqual(res_html_db.status_code, 500)
        html_viol = res_html_db.data.decode("utf-8")
        for forbidden in ("hubli_waste.secret_audit", "192.168.1.99", "SELECT secret_col"):
            self.assertNotIn(forbidden, html_viol)

        res_json_db = self.client.get("/api/map-data")
        self.assertEqual(res_json_db.status_code, 500)
        self.assertEqual(res_json_db.get_json()["error"], "DATABASE_UNAVAILABLE")
        self.assertNotIn("hubli_waste.secret_audit", res_json_db.get_data(as_text=True))

        # DatabaseConfigurationError on HTML & API
        self.query_all_exception = flask_module.DatabaseConfigurationError(
            "Invalid DB_PASSWORD='TopSecretPassword!' in C:\\prod\\.env mysql://root@10.0.0.8:3306"
        )
        res_cfg_html = auth_client.get("/")
        self.assertEqual(res_cfg_html.status_code, 500)
        self.assertNotIn("TopSecretPassword!", res_cfg_html.data.decode("utf-8"))
        self.assertNotIn("10.0.0.8", res_cfg_html.data.decode("utf-8"))

        res_cfg_api = self.client.get("/api/map-data")
        self.assertEqual(res_cfg_api.status_code, 500)
        self.assertEqual(res_cfg_api.get_json()["error"], "DATABASE_CONFIGURATION_ERROR")
        self.assertNotIn("TopSecretPassword!", res_cfg_api.get_data(as_text=True))

    # --------------------------------------------------------------------------
    # 4 & 5. Internal Paths, Stack Traces & Raw Exception Strings Absent
    # --------------------------------------------------------------------------
    def test_04_and_05_filesystem_paths_stack_traces_and_exception_names_never_exposed(self) -> None:
        """Unexpected errors strip traceback frames, local Windows/POSIX paths, and exception class names."""
        self.assertFalse(self.app.debug)
        with open(os.path.join(PROJECT_ROOT, "app.py"), "r", encoding="utf-8") as fh:
            self.assertNotIn("app.run(debug=True", fh.read())
        self.query_all_exception = KeyError("SECRET_INTERNAL_COLUMN_AT_C:\\Users\\hp\\Downloads\\HUBLI_SMART_WASTE_AI_ANTIGRAVITY\\app.py")

        res_html = self.client.get("/green")
        self.assertEqual(res_html.status_code, 500)
        body_html = res_html.data.decode("utf-8")
        for token in (
            "Traceback",
            "SECRET_INTERNAL_COLUMN",
            "C:\\Users\\hp",
            "app.py",
            "KeyError",
            "HUBLI_SMART_WASTE_AI_ANTIGRAVITY",
        ):
            self.assertNotIn(token, body_html)

        res_json = self.client.get("/api/map-data")
        self.assertEqual(res_json.status_code, 500)
        body_json = res_json.get_data(as_text=True)
        for token in ("Traceback", "SECRET_INTERNAL_COLUMN", "C:\\Users\\hp", "KeyError"):
            self.assertNotIn(token, body_json)

    # --------------------------------------------------------------------------
    # 6. Existing 400, 404 & 413 Handlers Remain Intact
    # --------------------------------------------------------------------------
    def test_06_existing_400_404_and_413_handlers_preserved(self) -> None:
        """Existing 400 validation, 404 not found, GPS JSON errors, and Issue 6 413 handling remain intact."""
        # 400 invalid tracking format
        res_400 = self.client.get("/track?code=9999")
        self.assertEqual(res_400.status_code, 400)

        # 404 missing HTML page & GPS API JSON 404
        res_404 = self.client.get("/this-route-does-not-exist-issue7")
        self.assertEqual(res_404.status_code, 404)

        res_gps_404 = self.client.get("/api/gps/v1/unknown-endpoint")
        self.assertEqual(res_gps_404.status_code, 404)
        self.assertEqual(res_gps_404.get_json()["error"], "ENDPOINT_NOT_FOUND")

        # 413 oversized payload (> 16 MB) on HTML & JSON API
        csrf = self._get_csrf("/report")
        oversized = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (16 * 1024 * 1024 + 64))
        res_413_html = self.client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "reporter_name": "Test User",
                "area": "Vidya Nagar",
                "location": "KLE Gate",
                "description": "Valid description exceeding 16MB test.",
                "garbage_image": (io.BytesIO(oversized), "big.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res_413_html.status_code, 413)
        self.assertIn("16 MB", res_413_html.data.decode("utf-8"))

        res_413_api = self.client.post(
            "/api/classify-image",
            data={"garbage_image": (io.BytesIO(oversized), "big.png")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_413_api.status_code, 413)
        self.assertEqual(res_413_api.get_json()["error"], "PAYLOAD_TOO_LARGE")

    # --------------------------------------------------------------------------
    # 7 & 8. Valid Routes, Privacy, Tracking & Dharwad Exclusion Unchanged
    # --------------------------------------------------------------------------
    def test_07_and_08_valid_routes_privacy_tracking_and_dharwad_exclusion_intact(self) -> None:
        """Unauthenticated '/' renders public dashboard with guest login section; authenticated dashboard, valid /api/map-data, complaint filing, tracking masking, and Dharwad block still work."""
        res_unauth = self.client.get("/", follow_redirects=False)
        self.assertEqual(res_unauth.status_code, 200)
        self.assertIn(b'id="dashboardLoginSection"', res_unauth.data)

        auth_client = self._authenticated_client()
        res_dash = auth_client.get("/")
        self.assertEqual(res_dash.status_code, 200)
        self.assertNotIn(b'id="dashboardLoginSection"', res_dash.data)

        res_api = self.client.get("/api/map-data")
        self.assertEqual(res_api.status_code, 200)
        self.assertIn("localities", res_api.get_json())

        csrf = self._get_csrf("/report")
        res_ok = self.client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "reporter_name": "Deepak Kulkarni",
                "area": "Vidya Nagar",
                "location": "Vidyanagar Bus Stop",
                "description": "Overflowing community waste bin along footpath.",
                "waste_category": "Wet",
                "priority": "High",
            },
            follow_redirects=False,
        )
        self.assertEqual(res_ok.status_code, 302)
        code = re.search(r"code=(HBL-2026-[A-F0-9]{6})", res_ok.headers["Location"]).group(1)

        res_track = self.client.get(f"/track?code={code}")
        self.assertEqual(res_track.status_code, 200)
        html_track = res_track.data.decode("utf-8")
        self.assertIn(code, html_track)
        self.assertIn("D***** K*******", html_track)
        self.assertNotIn("Deepak Kulkarni", html_track)

        # Dharwad rejection still returns 400
        res_dhw = self.client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "reporter_name": "Deepak Kulkarni",
                "area": "Saptapur",
                "location": "Saptapur Circle",
                "description": "Blocked drain near Saptapur main road.",
            },
        )
        self.assertEqual(res_dhw.status_code, 400)


if __name__ == "__main__":
    unittest.main()
