from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import Config, build_engine, groups, initialize, memberships, new_id, sessions, token_digest, users
from app.modules.files import MAX_BYTES, files, router
from app.modules.messaging import conversation_members, conversations

_ORIGIN = "http://testserver"
_FILES = "/api/files"


class FileSmoke(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        self.config = Config(
            "lms", "lms-files-test", f"sqlite:///{base / 'test.db'}", base / "files",
            _ORIGIN, "disabled", True, False, "http://127.0.0.1:18749/v1/chat/completions",
        )
        self.root = self.config.storage_root
        self.engine = build_engine(self.config)
        self.addCleanup(self.engine.dispose)
        initialize(self.engine, self.config)
        self.conversation, self.course, self.teacher, self.student, admin = [new_id() for _ in range(5)]
        self.headers = {}
        with self.engine.begin() as db:
            for name, user, role in (
                ("teacher", self.teacher, "teacher"), ("student", self.student, "student"), ("admin", admin, "admin"),
            ):
                db.execute(users.insert().values(id=user, username=name, display_name=name, role=role, active=True))
                token = new_id()
                db.execute(sessions.insert().values(
                    id=token_digest(token), user_id=user, csrf_token="synthetic-csrf",
                    expires_at="9999-01-01T00:00:00+00:00",
                ))
                self.headers[name] = {
                    "Cookie": f"{self.config.cookie_name}={token}", "Origin": _ORIGIN, "X-CSRF-Token": "synthetic-csrf",
                }
            db.execute(groups.insert().values(id=self.course, name="Synthetic Course", kind="course", owner_id=self.teacher))
            for user in (self.teacher, self.student):
                db.execute(memberships.insert().values(user_id=user, group_id=self.course))
            db.execute(conversations.insert().values(id=self.conversation, title="Synthetic Chat", created_at="2026-01-01"))
            for user in (self.teacher, self.student):
                db.execute(conversation_members.insert().values(conversation_id=self.conversation, user_id=user))
        app = FastAPI()
        app.state.config, app.state.storage_root, app.state.engine = self.config, self.root, self.engine
        app.include_router(router)
        self.client = self.enterContext(TestClient(app))

    def upload(self, *, actor="teacher", parent_type="conversation", parent=None,
               name="fixture.txt", content=b"synthetic fixture\n", mime="text/plain"):
        return self.client.post(
            _FILES, headers=self.headers[actor],
            data={"parent_type": parent_type, "parent_id": parent or self.conversation},
            files={"file": (name, content, mime)},
        )

    def get(self, file_id, actor):
        return self.client.get(f"{_FILES}/{file_id}", headers=self.headers[actor])

    def test_round_trip_and_live_revocation(self):
        pdf = b"%PDF-1.4\n% synthetic PDF\n%%EOF"
        created = self.upload(name="học.pdf", content=pdf, mime="application/pdf")
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["media_type"], "application/pdf")
        file_id = created.json()["id"]
        download = self.get(file_id, "student")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, pdf)
        self.assertEqual(download.headers["Content-Type"], "application/octet-stream")
        self.assertEqual(download.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("attachment; filename*=UTF-8''", download.headers["Content-Disposition"])
        self.assertEqual(self.get(file_id, "admin").status_code, 404)
        with self.engine.begin() as db:
            db.execute(conversation_members.delete().where(conversation_members.c.user_id == self.student))
        self.assertEqual(self.get(file_id, "student").status_code, 404)
        with self.engine.begin() as db:
            db.execute(files.update().where(files.c.id == file_id).values(profile="office"))
        self.assertEqual(self.get(file_id, "teacher").status_code, 404)
        with self.engine.begin() as db:
            db.execute(files.update().where(files.c.id == file_id).values(
                profile="lms", deployment_id="another-lms-deployment",
            ))
        self.assertEqual(self.get(file_id, "teacher").status_code, 404)

    def test_course_and_object_permissions(self):
        self.assertEqual(self.upload(parent_type="task").status_code, 422)
        self.assertEqual(self.upload(parent=new_id()).status_code, 404)
        self.assertEqual(self.upload(actor="admin").status_code, 404)
        self.assertEqual(self.upload(actor="student", parent_type="course", parent=self.course).status_code, 404)
        created = self.upload(parent_type="course", parent=self.course)
        self.assertEqual(created.status_code, 201, created.text)
        file_id = created.json()["id"]
        self.assertEqual(self.get(file_id, "student").status_code, 200)
        with self.engine.begin() as db:
            db.execute(memberships.delete().where(memberships.c.user_id == self.student))
        self.assertEqual(self.get(file_id, "student").status_code, 404)
        self.assertEqual(self.get("not-a-uuid", "teacher").status_code, 404)

    def test_rejected_uploads_and_cleanup(self):
        self.assertEqual(self.upload(name="../outside.txt").status_code, 422)
        self.assertEqual(self.upload(name=r"C:\outside.txt").status_code, 422)
        self.assertEqual(self.upload(name="fixture.pdf", mime="application/pdf").status_code, 415)
        self.assertEqual(self.upload(content=b"x" * (MAX_BYTES + 1)).status_code, 413)
        with patch("app.modules.files.os.link", side_effect=OSError("synthetic storage failure")):
            self.assertEqual(self.upload().status_code, 500)
        self.assertEqual([path.name for path in self.root.iterdir()], [".deployment"])
        with self.engine.begin() as db:
            self.assertIsNone(db.scalar(select(files.c.id)))

    def test_symlink_is_refused(self):
        file_id = self.upload().json()["id"]
        original = self.root / file_id
        external = self.root.parent / "synthetic-external"
        original.rename(external)
        original.symlink_to(external)
        self.assertEqual(self.get(file_id, "teacher").status_code, 500)
        self.assertEqual(external.read_bytes(), b"synthetic fixture\n")
