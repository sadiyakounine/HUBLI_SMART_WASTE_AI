# ==============================================================================
# Isolated Unit Tests for P2-04 Task 1: DB Safety & Backup Integrity
# Scope: Verifies offline SHA-256 verification, sidecar tamper detection,
# SQL dump checks, secret-free DB safety summary, and test_full_suite target guard.
# Zero database connections, zero MySQL/Redis access, zero practice_db access.
# ==============================================================================

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
from database.backup_restore import (
    DatabaseBackupError,
    build_db_safety_summary,
    compute_file_sha256,
    verify_backup_integrity,
    verify_sql_dump_sidecar,
    write_sha256_sidecar,
)


class IsolatedDbSafetyAndIntegrityTests(unittest.TestCase):
    def setUp(self):
        self._orig_get_db = flask_module.get_db
        flask_module.get_db = lambda: (_ for _ in ()).throw(
            AssertionError("Real get_db() MUST NOT be called in isolated tests.")
        )

    def tearDown(self):
        flask_module.get_db = self._orig_get_db

    def test_01_json_backup_and_sidecar_sha256_verification(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "backup_test.json")
            payload = {
                "target_env": "development",
                "database": "hubli_smart_waste_ai",
                "tables": {"users": [{"id": 1}], "smart_bins": []},
            }
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)

            sidecar = write_sha256_sidecar(path)
            self.assertTrue(os.path.isfile(sidecar))
            result = verify_backup_integrity(path)
            self.assertTrue(result["verified"])
            self.assertTrue(result["checksum_checked"])
            self.assertEqual(result["table_count"], 2)
            self.assertEqual(result["total_rows"], 1)
            self.assertEqual(result["sha256"], compute_file_sha256(path))

            # Tamper with artifact without updating sidecar -> must fail closed
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(" ")
            with self.assertRaises(DatabaseBackupError):
                verify_backup_integrity(path)

    def test_02_sql_dump_sidecar_and_forbidden_db_rejection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sql_path = os.path.join(tmpdir, "dev_dump.sql")
            with open(sql_path, "w", encoding="utf-8") as handle:
                handle.write("-- Hubballi backup\nSELECT 1;\n")
            with self.assertRaises(DatabaseBackupError):
                verify_sql_dump_sidecar(sql_path)  # Missing sidecar fails closed

            write_sha256_sidecar(sql_path)
            ok = verify_sql_dump_sidecar(sql_path)
            self.assertTrue(ok["verified"])

            bad_sql = os.path.join(tmpdir, "bad_dump.sql")
            with open(bad_sql, "w", encoding="utf-8") as handle:
                handle.write("USE `practice_db`;\nDROP TABLE users;\n")
            write_sha256_sidecar(bad_sql)
            with self.assertRaises(DatabaseBackupError):
                verify_sql_dump_sidecar(bad_sql)

    def test_03_db_safety_summary_never_leaks_password(self):
        cfg = {
            "host": "127.0.0.1",
            "port": 3306,
            "user": "root",
            "password": "SUPER_SECRET_PASSWORD_123",
            "database": "hubli_smart_waste_ai",
        }
        with patch("database.db_config.get_app_env", return_value="development"):
            summary = build_db_safety_summary(cfg)
        serialized = json.dumps(summary)
        self.assertNotIn("SUPER_SECRET_PASSWORD_123", serialized)
        self.assertNotIn("password", {k for k in summary if k != "password_configured"})
        self.assertTrue(summary["is_development_target"])
        self.assertTrue(summary["forbidden_practice_db_blocked"])

    def test_04_test_full_suite_connectivity_guard_rejects_wrong_target_db(self):
        import tests.test_full_suite as full_suite
        suite = full_suite.HubliSmartWasteTestSuite("test_01_database_connectivity")
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = ("hubli_smart_waste_ai_staging",)
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        with patch.object(full_suite.app, "get_db_config", return_value={"database": "hubli_smart_waste_ai"}), \
             patch.object(full_suite.app, "get_db", return_value=mock_conn):
            with self.assertRaises(AssertionError):
                suite.test_01_database_connectivity()

    def test_05_build_db_safety_summary_without_explicit_config_uses_db_config(self):
        mock_cfg = {
            "host": "127.0.0.1",
            "user": "hubli_dev",
            "password": "DEV_ONLY_PASSWORD",
            "database": "hubli_smart_waste_ai",
            "app_env": "development",
        }
        with patch("database.db_config.get_db_config", return_value=mock_cfg), \
             patch("database.db_config.get_app_env", return_value="development"):
            summary = build_db_safety_summary()
        self.assertEqual(summary["app_env"], "development")
        self.assertEqual(summary["database"], "hubli_smart_waste_ai")
        self.assertTrue(summary["is_development_target"])
        self.assertFalse(summary["is_staging_target"])
        self.assertTrue(summary["password_configured"])
        self.assertNotIn("DEV_ONLY_PASSWORD", json.dumps(summary))


if __name__ == "__main__":
    unittest.main()
