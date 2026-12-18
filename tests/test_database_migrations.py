import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app.db.engine import create_database, require_migrated_schema


ROOT = Path(__file__).resolve().parents[1]


class TestDatabaseMigrations(unittest.TestCase):
    def test_empty_upgrade_downgrade_upgrade_and_schema_consistency(self):
        with tempfile.TemporaryDirectory(prefix="smartegrid-migrations-") as directory:
            database_path = Path(directory) / "migration.db"
            database_url = f"sqlite+aiosqlite:///{database_path}"

            def run(*arguments):
                environment = os.environ.copy()
                environment["DATABASE_URL"] = database_url
                return subprocess.run(
                    [sys.executable, "-m", "alembic", *arguments],
                    cwd=ROOT,
                    env=environment,
                    check=True,
                    capture_output=True,
                    text=True,
                )

            run("upgrade", "head")
            with sqlite3.connect(database_path) as connection:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                self.assertTrue({"meters", "telemetry_readings"} <= tables)

            run("downgrade", "base")
            with sqlite3.connect(database_path) as connection:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                self.assertNotIn("meters", tables)
                self.assertNotIn("telemetry_readings", tables)

            run("upgrade", "head")
            result = run("check")
            self.assertIn(
                "No new upgrade operations detected", result.stdout + result.stderr
            )


class TestMigrationStartupGate(unittest.IsolatedAsyncioTestCase):
    async def test_unmigrated_database_fails_with_actionable_message(self):
        with tempfile.TemporaryDirectory(prefix="smartegrid-unmigrated-") as directory:
            database_url = f"sqlite+aiosqlite:///{Path(directory) / 'empty.db'}"
            database = create_database(database_url)
            try:
                with self.assertRaisesRegex(RuntimeError, "alembic upgrade head"):
                    await require_migrated_schema(database)
            finally:
                await database.dispose()


if __name__ == "__main__":
    unittest.main()
