import base64
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import main
from app.core import Config, groups, new_id, users
from app.modules.push import deliver_pending_push, policy_from_env, push_deliveries, push_subscriptions
from app.modules.work import notify

_PUSH = "/api/push"
_ENDPOINT = "https://fcm.googleapis.com/fcm/send/synthetic-device"


def encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


_PUBLIC_KEY = encode(b"\x04" + bytes(range(64)))
_BROWSER_KEYS = {"p256dh": encode(b"\x04" + bytes(reversed(range(64)))), "auth": encode(bytes(range(16)))}


def browser_subscription(endpoint=_ENDPOINT):
    return {"endpoint": endpoint, "expirationTime": None, "keys": dict(_BROWSER_KEYS)}


class PushTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.password = secrets.token_urlsafe(24)
        self.enterContext(patch.dict("os.environ", {"ACADEMY_DEMO_PASSWORD": self.password}))
        self.policy = policy_from_env("lms", True, {
            "ACADEMY_PUSH_MODE": "mock", "ACADEMY_PUSH_PUBLIC_KEY": _PUBLIC_KEY,
        })

    def app(self, profile="lms", *, enabled=True):
        config = Config(
            profile=profile, deployment_id=f"{profile}-push-test",
            database_url=f"sqlite:///{self.root / (profile + '.sqlite3')}",
            storage_root=self.root / profile, origin=f"https://{profile}.test",
            ai_mode="disabled", demo=True, cookie_secure=True,
            local_ai_url="http://127.0.0.1:18749/v1/chat/completions",
        )
        with patch.object(main, "MODULES", tuple(dict.fromkeys((*main.MODULES, "push")))):
            app = main.create_app(config)
        app.state.push_policy = self.policy if enabled else None
        self.enterContext(TestClient(app, base_url=config.origin))
        return app

    def login(self, app, username):
        client = TestClient(app, base_url=app.state.config.origin)
        self.addCleanup(client.close)
        client.headers["Origin"] = app.state.config.origin
        login = client.post("/api/auth/login", json={"username": username, "password": self.password})
        self.assertEqual(login.status_code, 200, login.text)
        client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        return client, login.json()["user"]["id"]

    def test_default_disabled_and_office_fail_closed(self):
        lms = self.app(enabled=False)
        client, _ = self.login(lms, "student1")
        self.assertEqual(client.get(f"{_PUSH}/config").json(), {"enabled": False, "public_key": None})
        self.assertEqual(client.post(f"{_PUSH}/subscriptions", json=browser_subscription()).status_code, 404)
        self.assertEqual(deliver_pending_push(lms.state.engine, lms.state.config), ())
        office = self.app("office")
        office_client, _ = self.login(office, "staff1")
        self.assertEqual(office_client.get(f"{_PUSH}/config").json(), {"enabled": False, "public_key": None})
        self.assertEqual(office_client.post(f"{_PUSH}/subscriptions", json=browser_subscription()).status_code, 404)
        self.assertEqual(deliver_pending_push(office.state.engine, office.state.config, policy=self.policy), ())
        with self.assertRaises(RuntimeError):
            deliver_pending_push(office.state.engine, lms.state.config, policy=self.policy)
        for profile, demo, mode in (("office", True, "mock"), ("lms", False, "mock"), ("lms", True, "live")):
            with self.assertRaises(ValueError):
                policy_from_env(profile, demo, {"ACADEMY_PUSH_MODE": mode, "ACADEMY_PUSH_PUBLIC_KEY": _PUBLIC_KEY})

    def test_endpoint_validation_csrf_and_exclusive_owner(self):
        lms = self.app()
        client, owner_id = self.login(lms, "student1")
        other, _ = self.login(lms, "student2")
        self.assertEqual(client.get(f"{_PUSH}/config").json(), {"enabled": True, "public_key": _PUBLIC_KEY})
        self.assertEqual(client.post(
            f"{_PUSH}/subscriptions", json=browser_subscription(), headers={"X-CSRF-Token": "invalid"},
        ).status_code, 403)
        for endpoint in (
            "https://127.0.0.1/fcm/send/example",
            "https://[::1]/fcm/send/example",
            "https://fcm.googleapis.com@unknown.invalid/fcm/send/example",
            "https://fcm.googleapis.com.unknown.invalid/fcm/send/example",
            "http://fcm.googleapis.com/fcm/send/example",
            "https://fcm.googleapis.com:443/fcm/send/example",
            "https://fcm.googleapis.com/fcm/send/%2fexample",
            "https://fcm.googleapis.com/fcm/send/example?redirect=elsewhere",
            "https://fcm.googleapis.com/fcm/send/example#fragment",
        ):
            with self.subTest(endpoint=endpoint):
                response = client.post(f"{_PUSH}/subscriptions", json=browser_subscription(endpoint))
                self.assertEqual(response.status_code, 422)
                self.assertNotIn(endpoint, response.text)
        invalid = {**browser_subscription(), "owner_id": owner_id}
        response = client.post(f"{_PUSH}/subscriptions", json=invalid)
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(owner_id, response.text)

        first = client.post(f"{_PUSH}/subscriptions", json=browser_subscription())
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json(), client.post(f"{_PUSH}/subscriptions", json=browser_subscription()).json())
        self.assertEqual(other.post(f"{_PUSH}/subscriptions", json=browser_subscription()).status_code, 409)
        self.assertEqual(other.request("DELETE", f"{_PUSH}/subscriptions", json={"endpoint": _ENDPOINT}).status_code, 204)
        with lms.state.engine.connect() as db:
            row = db.execute(select(push_subscriptions)).mappings().one()
            self.assertEqual(row["owner_id"], owner_id)
            self.assertNotIn(_ENDPOINT, repr(row))
            self.assertNotIn(_BROWSER_KEYS["auth"], repr(row))
            self.assertNotIn(_BROWSER_KEYS["p256dh"], repr(row))

    def test_generic_delivery_visibility_deduplication_and_revocation(self):
        lms = self.app()
        teacher, _ = self.login(lms, "teacher1")
        owner, owner_id = self.login(lms, "student1")
        other, other_id = self.login(lms, "student2")
        engine = lms.state.engine
        with engine.begin() as db:
            course_id = db.scalar(select(groups.c.id).where(groups.c.kind == "course"))
            prior = notify(db, owner_id, "synthetic.prior", "announcement", new_id())
        owner_sub = owner.post(f"{_PUSH}/subscriptions", json=browser_subscription()).json()["id"]
        other.post(f"{_PUSH}/subscriptions", json=browser_subscription(
            "https://updates.push.services.mozilla.com/wpush/v2/synthetic-other",
        )).raise_for_status()
        result = teacher.post("/api/announcements", json={
            "title": "Synthetic private course title", "body": "Synthetic private course content",
            "group_id": course_id,
        })
        self.assertEqual(result.status_code, 201, result.text)

        with engine.begin() as db:
            denied = notify(db, owner_id, "synthetic.denied", "announcement", new_id())
            db.execute(users.update().where(users.c.id == other_id).values(active=False))
        delivered = deliver_pending_push(engine, lms.state.config, policy=self.policy)
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0].subscription_id, owner_sub)
        self.assertEqual(delivered[0].title, "Digital Academy")
        self.assertEqual(delivered[0].body, "Bạn có thông báo mới.")
        self.assertNotIn("Synthetic private", repr(delivered))
        self.assertEqual(deliver_pending_push(engine, lms.state.config, policy=self.policy), ())
        with engine.connect() as db:
            outcomes = dict(db.execute(select(
                push_deliveries.c.notification_id, push_deliveries.c.outcome,
            )).all())
            self.assertNotIn(prior, outcomes)
            self.assertEqual(outcomes.pop(denied), "suppressed")
            self.assertEqual(list(outcomes.values()), ["mock_sent"])

        lms.state.push_policy = None
        revoked = owner.request("DELETE", f"{_PUSH}/subscriptions", json={"endpoint": _ENDPOINT})
        self.assertEqual(revoked.status_code, 204)
        teacher.post("/api/announcements", json={
            "title": "Another synthetic announcement", "body": "Synthetic body", "group_id": course_id,
        }).raise_for_status()
        self.assertEqual(deliver_pending_push(engine, lms.state.config, policy=self.policy), ())
        with engine.connect() as db:
            self.assertIsNone(db.scalar(select(push_subscriptions.c.id).where(push_subscriptions.c.id == owner_sub)))
