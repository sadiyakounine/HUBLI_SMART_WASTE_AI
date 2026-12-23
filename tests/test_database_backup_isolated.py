# ==============================================================================
# Isolated Unit Tests for Municipal Database Backup Workflow
# Scope: Verifies backup success, database unavailable handling, backup failure,
# credential sanitization in user-facing messages, and role-gated access.
# Zero database connections, zero MySQL/Redis access, zero practice DB access.
# ==============================================================================

import os
import sys
import time
import unittest
from unittest.mock import patch, MagicMock
import mysql.connector

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import app as flask_module
import database.backup_restore as backup_restore_module
from database.backup_restore import backup_database, DatabaseBackupError
from database.db_config import DatabaseConfigurationError


class IsolatedDatabaseBackupTestSuite(unittest.TestCase):

    def setUp(self):
        self.app = flask_module.app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

        # Enforce zero database access rule
        self._orig_get_db = flask_module.get_db
        self._orig_query_all = flask_module.query_all
        self._orig_execute = flask_module.execute

        def _forbid_get_db():
            raise AssertionError("Real get_db() MUST NOT be called in isolated tests.")

        flask_module.get_db = _forbid_get_db
        flask_module.query_all = lambda sql, params=(): []
        flask_module.execute = lambda sql, params=(): 1

    def tearDown(self):
        flask_module.get_db = self._orig_get_db
        flask_module.query_all = self._orig_query_all
        flask_module.execute = self._orig_execute

    def _login_as_admin(self):
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 1,
                "username": "admin",
                "role": "admin",
                "status": "active"
            }
            sess["user_id"] = 1
            sess["role"] = "admin"
            sess["auth_issued_at"] = time.time()
            sess["last_activity_at"] = time.time()

    def _login_as_staff(self):
        with self.client.session_transaction() as sess:
            sess["user"] = {
                "user_id": 2,
                "username": "staff1",
                "role": "staff",
                "status": "active"
            }
            sess["user_id"] = 2
            sess["role"] = "staff"
            sess["auth_issued_at"] = time.time()
            sess["last_activity_at"] = time.time()

    # --------------------------------------------------------------------------
    # 1. Backup Success Handling
    # --------------------------------------------------------------------------
    @patch("app.backup_database")
    def test_01_backup_success_workflow(self, mock_backup):
        """Verify successful backup flashes filename and redirects to admin portal."""
        self._login_as_admin()
        mock_backup.return_value = r"C:\app\database\backups\backup_hdmc_20261127_120000.json"

        resp = self.client.post("/admin/backup", follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Database backup created successfully: backup_hdmc_20261127_120000.json", resp.data)
        mock_backup.assert_called_once()

    # --------------------------------------------------------------------------
    # 2. Database Unavailable Handling
    # --------------------------------------------------------------------------
    @patch("database.backup_restore.get_db")
    def test_02_database_unavailable_in_backup_function(self, mock_get_db):
        """Verify backup_database raises DatabaseBackupError when database connection fails."""
        mock_get_db.side_effect = mysql.connector.Error(
            msg="2003 (HY000): Can't connect to MySQL server on '127.0.0.1:3306' (10061)",
            errno=2003
        )

        with self.assertRaises(DatabaseBackupError) as ctx:
            backup_database()

        err_msg = str(ctx.exception)
        self.assertIn("unavailable or could not be reached", err_msg)
        # Ensure no technical strings leaked in exception message
        self.assertNotIn("3306", err_msg)
        self.assertNotIn("127.0.0.1", err_msg)
        self.assertNotIn("MySQL", err_msg)

    @patch("app.backup_database")
    def test_03_backup_database_unavailable_admin_flash(self, mock_backup):
        """Verify admin receives clear, sanitized error when database is unavailable."""
        self._login_as_admin()
        mock_backup.side_effect = DatabaseBackupError("The municipal database service is unavailable or could not be reached.")

        resp = self.client.post("/admin/backup", follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Backup failed: The municipal database service is unavailable or could not be reached.", resp.data)

    # --------------------------------------------------------------------------
    # 3. Backup Failure Handling (Filesystem / Query Failures)
    # --------------------------------------------------------------------------
    @patch("app.backup_database")
    def test_04_backup_unexpected_failure_handling(self, mock_backup):
        """Verify unexpected internal errors are caught and sanitized."""
        self._login_as_admin()
        mock_backup.side_effect = RuntimeError("Disk quota exceeded /dev/sda1 write error")

        resp = self.client.post("/admin/backup", follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        # Clean user-facing notification without stack trace
        self.assertIn(b"Backup failed: An internal system error occurred while generating the backup file.", resp.data)
        self.assertNotIn(b"/dev/sda1", resp.data)
        self.assertNotIn(b"Traceback", resp.data)

    # --------------------------------------------------------------------------
    # 4. Credential Sanitization: Passwords / Connection Strings Never Leaked
    # --------------------------------------------------------------------------
    @patch("app.backup_database")
    def test_05_credentials_never_leaked_in_messages(self, mock_backup):
        """Verify sensitive credentials, DB passwords, and ports never leak to user."""
        self._login_as_admin()
        sensitive_mysql_error = mysql.connector.Error(
            msg="Access denied for user 'root'@'localhost' (using password: SecretPassword123!) on port 3306",
            errno=1045
        )
        mock_backup.side_effect = sensitive_mysql_error

        resp = self.client.post("/admin/backup", follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        # Safe message shown
        self.assertIn(b"Backup failed: The municipal database service is currently unreachable.", resp.data)
        # Sensitive credentials strictly absent
        self.assertNotIn(b"SecretPassword123!", resp.data)
        self.assertNotIn(b"using password", resp.data)
        self.assertNotIn(b"3306", resp.data)
        self.assertNotIn(b"root'@'localhost", resp.data)

    # --------------------------------------------------------------------------
    # 5. Role & Authorization Enforcement
    # --------------------------------------------------------------------------
    def test_06_unauthenticated_backup_request_rejected(self):
        """Verify unauthenticated users cannot trigger database backups."""
        resp = self.client.post("/admin/backup")
        # Role-required decorator redirects unauthenticated requests to login
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers.get("Location", ""))

    def test_07_non_admin_backup_request_rejected(self):
        """Verify staff or non-admin roles cannot trigger database backups."""
        self._login_as_staff()
        resp = self.client.post("/admin/backup")
        # Role-required decorator redirects unauthorized roles to dashboard
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers.get("Location"), "/")

    # --------------------------------------------------------------------------
    # 6. Shared Configuration & Isolation Validation in backup_restore
    # --------------------------------------------------------------------------
    def test_08_backup_get_db_blocks_blank_password_and_forbidden_schemas(self):
        """Verify backup_restore.get_db uses shared validation with no empty-password fallback."""
        with patch("mysql.connector.connect", side_effect=AssertionError("Real MySQL connect forbidden")):
            # Blank/missing DB_PASSWORD must fail closed with DatabaseConfigurationError
            with patch.dict(os.environ, {"DB_USER": "root", "DB_HOST": "127.0.0.1", "DB_NAME": "hubli_smart_waste_ai"}, clear=True):
                with self.assertRaises(DatabaseConfigurationError) as ctx:
                    backup_restore_module.get_db()
                self.assertIn("DB_PASSWORD", str(ctx.exception))

            # Forbidden practice_db must be blocked
            sentinel = "BackupTestPass#2026"
            with patch.dict(
                os.environ,
                {"DB_USER": "root", "DB_HOST": "127.0.0.1", "DB_PASSWORD": sentinel, "DB_NAME": "practice_db"},
                clear=True,
            ):
                with self.assertRaises(DatabaseConfigurationError) as ctx:
                    backup_restore_module.get_db()
                self.assertIn("practice_db", str(ctx.exception))
                self.assertNotIn(sentinel, str(ctx.exception))

            # Development/staging mismatch blocked
            with patch.dict(
                os.environ,
                {"APP_ENV": "staging", "DB_USER": "root", "DB_HOST": "127.0.0.1", "DB_PASSWORD": sentinel, "DB_NAME": "hubli_smart_waste_ai"},
                clear=True,
            ):
                with self.assertRaises(DatabaseConfigurationError):
                    backup_restore_module.get_db()

            # Production rejects all staging schema patterns (*_staging, staging_*, *_staging_*)
            for prod_bad_stg in ("hubli_smart_waste_ai_staging", "staging_hubli", "hubli_staging_db"):
                with patch.dict(
                    os.environ,
                    {"APP_ENV": "production", "DB_USER": "root", "DB_HOST": "127.0.0.1", "DB_PASSWORD": sentinel, "DB_NAME": prod_bad_stg},
                    clear=True,
                ):
                    with self.assertRaises(DatabaseConfigurationError) as ctx:
                        backup_restore_module.get_db()
                    self.assertNotIn(sentinel, str(ctx.exception))

            # Production accepts valid non-staging databases via shared validation before connect
            for valid_prod_db in ("hubli_smart_waste_ai", "hubli_smart_waste_ai_prod"):
                with patch.dict(
                    os.environ,
                    {"APP_ENV": "production", "DB_USER": "root", "DB_HOST": "127.0.0.1", "DB_PASSWORD": sentinel, "DB_NAME": valid_prod_db},
                    clear=True,
                ):
                    with self.assertRaises(AssertionError):
                        backup_restore_module.get_db()

    def test_09_backup_database_uses_mock_and_env_separated_collision_free_path(self):
        """Verify backup metadata & path isolation inside temp directory without touching live DB or repo disk."""
        import json
        import tempfile

        fake_cursor = MagicMock()
        fake_cursor.fetchall.side_effect = [[{"Tables": "garbage_reports"}], [{"report_id": 1}]]
        fake_conn = MagicMock()
        fake_conn.database = "hubli_smart_waste_ai_staging"
        fake_conn.cursor.return_value = fake_cursor

        with tempfile.TemporaryDirectory() as tmpdir:
            fake_module_file = os.path.join(tmpdir, "database", "backup_restore.py")
            os.makedirs(os.path.dirname(fake_module_file), exist_ok=True)
            with patch.dict(os.environ, {"APP_ENV": "staging", "DB_NAME": "hubli_smart_waste_ai_staging"}, clear=True):
                with patch.object(backup_restore_module, "__file__", fake_module_file):
                    with patch("database.backup_restore.get_db", return_value=fake_conn):
                        out_path = backup_database()

            self.assertIn(os.path.join("backups", "staging"), out_path)
            self.assertIn("backup_staging_hubli_smart_waste_ai_staging_", os.path.basename(out_path))
            self.assertTrue(os.path.isfile(out_path))
            with open(out_path, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual(payload["database"], "hubli_smart_waste_ai_staging")
            self.assertEqual(payload["environment"], "staging")


if __name__ == "__main__":
    unittest.main()
