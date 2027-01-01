import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import delete, update
from starlette.websockets import WebSocketDisconnect

from app.core import Config, memberships, sessions, token_digest
from app.main import create_app


class ConversationRealtimeTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.password = secrets.token_urlsafe(24)
        self.enterContext(patch.dict("os.environ", {"ACADEMY_DEMO_PASSWORD": self.password}))

    def app(self, profile, suffix="a"):
        instance = f"{profile}-{suffix}"
        config = Config(
            profile=profile, deployment_id=instance,
            database_url=f"sqlite:///{self.root / (instance + '.sqlite3')}",
            storage_root=self.root / instance, origin=f"https://{instance}.test",
            ai_mode="disabled", demo=True, cookie_secure=True,
            local_ai_url="http://127.0.0.1:18749/v1/chat/completions",
        )
        app = create_app(config)
        self.enterContext(TestClient(app, base_url=config.origin))
        return app

    def login(self, app, name):
        client = TestClient(app, base_url=app.state.config.origin)
        self.addCleanup(client.close)
        client.headers["Origin"] = app.state.config.origin
        response = client.post("/api/auth/login", json={"username": name, "password": self.password})
        self.assertEqual(response.status_code, 200, response.text)
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        return client, response.json()["user"]["id"]

    def conversation(self, client, *members):
        response = client.post("/api/conversations", json={"title": "Synthetic", "member_ids": members})
        self.assertEqual(response.status_code, 201, response.text)
        return f"/api/conversations/{response.json()['id']}"

    def ws_url(self, client, room):
        return f"wss://{client.base_url.host}{room}/ws"

    def socket(self, client, room):
        config = client.app.state.config
        token = client.cookies[config.cookie_name]
        return client.websocket_connect(
            self.ws_url(client, room), headers={"Cookie": f"{config.cookie_name}={token}"},
        )

    def assert_policy_close(self, socket):
        with self.assertRaises(WebSocketDisconnect) as closed:
            socket.receive_json()
        self.assertEqual(closed.exception.code, 1008)

    def test_exact_handshake_and_profile_and_deployment_isolation(self):
        office = self.app("office")
        owner, _ = self.login(office, "staff1")
        member, member_id = self.login(office, "staff2")
        room = self.conversation(owner, member_id)
        admin, _ = self.login(office, "admin")
        with self.assertRaises(WebSocketDisconnect):
            with self.socket(admin, room):
                self.fail("An uninvited admin connected")
        url = self.ws_url(member, room)
        config = office.state.config
        token = member.cookies[config.cookie_name]
        cookies = {"Cookie": f"{config.cookie_name}={token}"}
        for target, headers in (
            (url, {**cookies, "Origin": ""}),
            (url, {**cookies, "Origin": "https://wrong.test"}),
            (url, {**cookies, "Host": "wrong.test"}),
            (url, {**cookies, "Origin": config.origin + "/"}),
            (url + "?room=another", cookies),
        ):
            with self.subTest(target=target, headers=set(headers)):
                with self.assertRaises(WebSocketDisconnect) as closed:
                    with member.websocket_connect(target, headers=headers):
                        self.fail("WebSocket connected with invalid upgrade headers")
                self.assertEqual(closed.exception.code, 1008)
        for instance in (self.app("office", "b"), self.app("lms")):
            other = instance.state.config
            with TestClient(instance, base_url=other.origin) as client:
                for cookie in ({}, {"Cookie": f"{other.cookie_name}={token}"}):
                    with self.assertRaises(WebSocketDisconnect):
                        with client.websocket_connect(
                            self.ws_url(client, room), headers={"Origin": other.origin, **cookie},
                        ):
                            self.fail("Other deployment accepted an unauthenticated upgrade")

    def test_committed_content_free_change_and_exact_session_revocation(self):
        office = self.app("office")
        owner, _ = self.login(office, "staff1")
        member, member_id = self.login(office, "staff2")
        second_session, _ = self.login(office, "staff2")
        admin, admin_id = self.login(office, "admin")
        room = self.conversation(owner, member_id)
        other_room = self.conversation(owner, admin_id)
        with self.socket(member, room) as first, self.socket(second_session, room) as second:
            with self.socket(admin, other_room) as unrelated:
                result = owner.post(f"{room}/messages", json={"text": "Synthetic private content"})
                self.assertEqual(result.status_code, 201, result.text)
                for socket in (first, second):
                    self.assertEqual(socket.receive_json(), {"type": "conversation.changed"})
                # A signal for the other room would arrive before the expiry close.
                with office.state.engine.begin() as db:
                    key = token_digest(admin.cookies[office.state.config.cookie_name])
                    db.execute(update(sessions).where(sessions.c.id == key).values(
                        expires_at="2000-01-01T00:00:00+00:00",
                    ))
                self.assert_policy_close(unrelated)
            self.assertEqual(member.post("/api/auth/logout").status_code, 200)
            self.assert_policy_close(first)
            result = owner.post(f"{room}/messages", json={"text": "Another synthetic message"})
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(second.receive_json(), {"type": "conversation.changed"})
            second.send_json({"action": "subscribe"})
            self.assert_policy_close(second)

    def test_lms_course_loss_disconnects_even_while_idle(self):
        lms = self.app("lms")
        teacher, _ = self.login(lms, "teacher1")
        student, student_id = self.login(lms, "student1")
        room = self.conversation(teacher, student_id)
        with self.socket(student, room) as socket:
            with lms.state.engine.begin() as db:
                db.execute(delete(memberships).where(memberships.c.user_id == student_id))
            self.assert_policy_close(socket)
        with self.assertRaises(WebSocketDisconnect):
            with self.socket(teacher, room):
                self.fail("Conversation still has access after losing its common course")
