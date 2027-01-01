import importlib
import os
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL

from app.core import Config, build_engine, initialize, metadata
from migrations.runner import upgrade

_REPO = Path(__file__).resolve().parents[3]
_SCRIPT = _REPO / "scripts" / "database.py"
_CONTENT = b"synthetic recovered attachment\n"
_PROFILE = "office"
_DEPLOYMENT = "synthetic-recovery"


class DatabaseRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source_files = self.root / "source-files"
        self.restored_files = self.root / "restored-files"
        self.snapshot = self.root / "snapshot"
        self.file_id = str(uuid4())

    def command(self, url, root, *args, profile=_PROFILE, deployment_id=_DEPLOYMENT, success=True):
        env = {key: value for key, value in os.environ.items() if not key.startswith("ACADEMY_")}
        env.update(
            ACADEMY_PROFILE=profile, ACADEMY_DEPLOYMENT_ID=deployment_id,
            ACADEMY_DATABASE_URL=url, ACADEMY_STORAGE_ROOT=str(root), ACADEMY_DEMO="1",
        )
        result = subprocess.run(
            [sys.executable, "-B", str(_SCRIPT), *map(str, args)], env=env, capture_output=True, text=True, timeout=45,
        )
        self.assertEqual(result.returncode, 0 if success else 1, result.stdout + result.stderr)
        return result

    def seed(self, engine):
        uid = str(uuid4())
        with engine.begin() as db:
            db.execute(text("""
                INSERT INTO users (id, username, display_name, role, active)
                VALUES (:id, 'synthetic', 'Synthetic', 'staff', TRUE)
            """), {"id": uid})
            db.execute(text("""
                INSERT INTO sessions (id, user_id, csrf_token, expires_at)
                VALUES ('synthetic-cookie', :uid, 'synthetic-token', '2027-01-02T00:00:00Z')
            """), {"uid": uid})
            db.execute(text("""
                INSERT INTO files (id, profile, deployment_id, parent_type, parent_id,
                    uploader_id, name, media_type, size_bytes, created_at)
                VALUES (:id, :profile, :deployment, 'conversation', :parent, :uid,
                    'fixture.txt', 'text/plain', :size, '2027-01-01T00:00:00Z')
            """), {
                "id": self.file_id, "profile": _PROFILE, "deployment": _DEPLOYMENT,
                "parent": str(uuid4()), "uid": uid, "size": len(_CONTENT),
            })
        (self.source_files / self.file_id).write_bytes(_CONTENT)
        (self.source_files / ".abandoned.upload").write_bytes(b"synthetic staging")

    def seed_live_receipts(self, engine):
        # Disposable rows assert that backup/restore cannot reactivate external deliveries.
        with engine.begin() as db:
            uid=db.scalar(text("SELECT id FROM users"))
            sid,nid=str(uuid4()),str(uuid4())
            db.execute(text("INSERT INTO notifications (id,recipient_id,kind,source_type,source_id,created_at) VALUES (:id,:uid,'synthetic','task',:source,'2027-01-01T00:00:00Z')"), {"id":nid,"uid":uid,"source":str(uuid4())})
            db.execute(text("INSERT INTO push_live_subscriptions (id,owner_id,fingerprint,vapid_key_id,sealed,opted_in_at) VALUES (:id,:uid,:fingerprint,:key,:sealed,'2027-01-01T00:00:00Z')"), {"id":sid,"uid":uid,"fingerprint":"a"*64,"key":"b"*64,"sealed":b"synthetic ciphertext"})
            db.execute(text("INSERT INTO push_live_claims (subscription_id,notification_id,claimed_at) VALUES (:sid,:nid,'2027-01-01T00:00:00Z')"), {"sid":sid,"nid":nid})

    def assert_restored(self, engine):
        with engine.begin() as db:
            self.assertEqual(db.scalar(text("SELECT username FROM users")), "synthetic")
            self.assertEqual(db.scalar(text("SELECT id FROM files")), self.file_id)
            self.assertIsNone(db.scalar(text("SELECT id FROM sessions LIMIT 1")))
            self.assertIsNone(db.scalar(text("SELECT id FROM push_live_subscriptions LIMIT 1")))
            self.assertIsNone(db.scalar(text("SELECT subscription_id FROM push_live_claims LIMIT 1")))
        self.assertEqual((self.restored_files / self.file_id).read_bytes(), _CONTENT)
        self.assertEqual((self.restored_files / ".deployment").read_text(), f"{_PROFILE}\n{_DEPLOYMENT}\n")
        self.assertEqual(len(list(self.restored_files.iterdir())), 2)

    def test_sqlite_offline_recovery_and_denials(self):
        for name in ("directory", "lms", "messaging", "work", "files", "copilot", "accounts", "push", "push_live"):
            importlib.import_module(f"app.modules.{name}")
        path = self.root / "source.db"
        url = f"sqlite:///{path}"
        config = Config(_PROFILE, _DEPLOYMENT, url, self.source_files,
                        "http://testserver", "disabled", True, False, "http://127.0.0.1:18749/v1/chat/completions")
        engine = build_engine(config)
        self.addCleanup(engine.dispose)
        initialize(engine, config)
        self.seed(engine)
        self.seed_live_receipts(engine)
        self.command(url, self.source_files, "backup", self.snapshot, "--offline")
        with sqlite3.connect(path) as source:
            self.assertEqual(source.execute("SELECT count(*) FROM sessions").fetchone(), (1,))
            self.assertEqual(source.execute("SELECT count(*) FROM push_live_subscriptions").fetchone(), (1,))
            self.assertEqual(source.execute("SELECT count(*) FROM push_live_claims").fetchone(), (1,))
        target = self.root / "restored.db"
        target_url = f"sqlite:///{target}"
        self.command(target_url, self.restored_files, "restore", self.snapshot, "--offline", deployment_id="wrong",
                     success=False)
        self.assertFalse(self.restored_files.exists())
        self.command(target_url, self.restored_files, "restore", self.snapshot, "--offline")
        recovered = create_engine(target_url)
        self.addCleanup(recovered.dispose)
        self.assert_restored(recovered)
        self.command(target_url, self.root / "other-files", "restore", self.snapshot, "--offline", success=False)
        self.assertFalse((self.root / "other-files").exists())
        (self.snapshot / "attachments" / self.file_id).write_bytes(b"corrupt")
        self.command(f"sqlite:///{self.root / 'corrupt.db'}", self.root / "corrupt-files",
                     "restore", self.snapshot, "--offline", success=False)
        self.assertFalse((self.root / "corrupt.db").exists())

    @unittest.skipUnless(os.environ.get("ACADEMY_TEST_POSTGRES_PORT"), "isolated PostgreSQL runtime not requested")
    def test_postgres_revisions_rollback_and_offline_recovery(self):
        for name in ("directory", "lms", "messaging", "work", "files", "copilot", "accounts", "push", "push_live"):
            importlib.import_module(f"app.modules.{name}")
        port = int(os.environ["ACADEMY_TEST_POSTGRES_PORT"])
        server = URL.create("postgresql+psycopg", username="academy_test", password=os.environ.get("ACADEMY_TEST_POSTGRES_PASSWORD"), host="127.0.0.1",port=port).render_as_string(hide_password=False)
        admin = create_engine(f"{server}/postgres", isolation_level="AUTOCOMMIT")
        self.addCleanup(admin.dispose)
        suffix = uuid4().hex
        source_name, target_name = f"academy_test_{suffix}", f"academy_restore_office_{suffix}"
        with admin.connect() as db:
            for name in (source_name, target_name):
                db.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
        source_url = f"{server}/{source_name}"
        source = create_engine(source_url)
        self.addCleanup(source.dispose)
        with self.assertRaisesRegex(RuntimeError, "synthetic rollback"):
            with source.begin() as db:
                upgrade(db, _PROFILE, _DEPLOYMENT, through="0001")
                raise RuntimeError("synthetic rollback")
        self.assertEqual(inspect(source).get_table_names(schema="public"), [])
        self.command(source_url, self.source_files, "migrate", "--through", "0001")
        self.assertEqual(
            set(inspect(source).get_table_names(schema="public")),
            (set(metadata.tables) - {"account_enrollments","work_reminder_deliveries","push_subscriptions","push_deliveries","push_live_subscriptions","push_live_claims"}) | {"academy_schema_revisions"},
        )
        self.source_files.mkdir(mode=0o700)
        (self.source_files / ".deployment").write_text(f"{_PROFILE}\n{_DEPLOYMENT}\n")
        self.seed(source)
        self.command(source_url, self.source_files, "migrate", profile="lms", success=False)
        self.command(source_url, self.source_files, "migrate")
        self.command(source_url, self.source_files, "migrate")
        with source.begin() as db:
            self.assertEqual(db.execute(text("SELECT revision FROM academy_schema_revisions ORDER BY revision")).all(),
                             [("0001",), ("0002",), ("0003",), ("0004",), ("0005",)])
            self.assertIsNotNone(db.scalar(text("SELECT to_regclass('public.ix_da_files_parent_lookup')")))
            self.assertEqual(set(inspect(source).get_table_names(schema="public")),set(metadata.tables)|{"academy_schema_revisions"})
            self.assertEqual(db.scalar(text("SELECT count(*) FROM users")), 1)
        self.seed_live_receipts(source)
        self.command(source_url, self.source_files, "backup", self.snapshot, "--offline")
        target_url = f"{server}/{target_name}"
        self.command(target_url, self.restored_files, "restore", self.snapshot, "--offline")
        target = create_engine(target_url)
        self.addCleanup(target.dispose)
        self.assert_restored(target)
        self.command(target_url, self.root / "other-files", "restore", self.snapshot, "--offline", success=False)
        self.assertFalse((self.root / "other-files").exists())
        self.assert_restored(target)


if __name__ == "__main__":
    unittest.main()
