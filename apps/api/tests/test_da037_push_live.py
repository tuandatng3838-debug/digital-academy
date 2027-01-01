import base64
import importlib.util
import os
import secrets
import socket
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import main
from app.core import Config, groups, new_id
from app.modules import push_live as live
from app.modules.work import notify

_ENDPOINT = "https://fcm.googleapis.com/fcm/send/synthetic-live-fixture"
_ROUTE = "/api/push/live"


@skipUnless(importlib.util.find_spec("pywebpush"), "Optional live Web Push dependencies are unavailable")
class LivePushTests(TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        root = Path(self.enterContext(TemporaryDirectory()))
        fixture = Config(
            profile="lms", deployment_id="synthetic-live-lms",
            database_url=f"sqlite:///{root / 'test.sqlite3'}", storage_root=root / "storage",
            origin="https://synthetic.test", ai_mode="disabled", demo=True, cookie_secure=True,
            local_ai_url="http://127.0.0.1:18749/v1/chat/completions",
        )
        self.production = replace(fixture, demo=False)
        vapid, encryption = root / "vapid.pem", root / "encryption.key"
        for path, data in (
            (vapid, ec.generate_private_key(ec.SECP256R1()).private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
            )),
            (encryption, os.urandom(32)),
        ):
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode=0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
        self.env = {
            "ACADEMY_LIVE_PUSH": "1", "ACADEMY_LIVE_PUSH_EGRESS_APPROVED": "1",
            "ACADEMY_LIVE_PUSH_VAPID_FILE": str(vapid), "ACADEMY_LIVE_PUSH_ENCRYPTION_FILE": str(encryption),
            "ACADEMY_LIVE_PUSH_CONTACT": "mailto:synthetic@example.invalid",
        }
        self.policy = live.live_policy_from_env(self.production, self.env)
        public = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
        )
        self.body = {
            "endpoint": _ENDPOINT, "expirationTime": None,
            "keys": {"p256dh": self.encode(public), "auth": self.encode(os.urandom(16))},
        }
        self.password = secrets.token_urlsafe(24)
        self.enterContext(patch.dict("os.environ", {"ACADEMY_DEMO_PASSWORD": self.password}))
        with patch.object(main, "MODULES", tuple(dict.fromkeys((*main.MODULES, "push_live")))):
            self.app = main.create_app(fixture)
        self.enterContext(TestClient(self.app, base_url=fixture.origin))
        # Exercise production route policy against disposable SQLite. The real sender rejects SQLite.
        self.app.state.config = self.production
        self.app.state.live_push_policy = self.policy
        self.engine = self.app.state.engine

    @staticmethod
    def encode(raw):
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    def login(self, user):
        client = TestClient(self.app, base_url=self.production.origin)
        self.addCleanup(client.close)
        client.headers["Origin"] = self.production.origin
        result = client.post("/api/auth/login", json={"username": user, "password": self.password})
        self.assertEqual(result.status_code, 200, result.text)
        client.headers["X-CSRF-Token"] = result.json()["csrf_token"]
        return client, result.json()["user"]["id"]

    def test_disabled_by_default_and_production_gate(self):
        self.assertIsNone(live.live_policy_from_env(self.production, {}))
        for config, env in (
            (replace(self.production, profile="office"), self.env),
            (replace(self.production, demo=True), self.env),
            (replace(self.production, origin="http://synthetic.test"), self.env),
            (self.production, {**self.env, "ACADEMY_LIVE_PUSH_EGRESS_APPROVED": "0"}),
        ):
            with self.assertRaises(ValueError):
                live.live_policy_from_env(config, env)
        os.chmod(self.env["ACADEMY_LIVE_PUSH_ENCRYPTION_FILE"], 0o644)
        with self.assertRaisesRegex(ValueError, "configuration"):
            live.live_policy_from_env(self.production, self.env)
        with patch.object(live, "_send") as sender:
            self.assertEqual(live.deliver_pending_live_push(self.engine, self.production, policy=self.policy), 0)
            sender.assert_not_called()

    def test_vapid_encrypted_body_and_pinned_transport(self):
        def record(address):
            return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))

        connection = Mock()
        connection.getresponse.return_value.__enter__ = Mock(return_value=Mock(status=201))
        connection.getresponse.return_value.__exit__ = Mock(return_value=False)
        with patch("socket.getaddrinfo", return_value=[record("8.8.8.8")]), patch.object(
            live, "_DirectHTTPS", return_value=connection,
        ) as direct:
            self.assertEqual(live._send(self.policy, self.body), 201)
            self.assertEqual(direct.call_args.args, ("fcm.googleapis.com", "8.8.8.8", 5))
            self.assertEqual(connection.request.call_count, 1)
            args, options = connection.request.call_args
            self.assertEqual(args, ("POST", "/fcm/send/synthetic-live-fixture"))
            self.assertEqual(options["headers"]["Host"], "fcm.googleapis.com")
            header = {key.lower(): str(value) for key, value in options["headers"].items()}
            self.assertEqual(header["content-encoding"], "aes128gcm")
            self.assertTrue(header["authorization"].startswith("vapid "))
            self.assertNotIn(b"Digital Academy", options["body"])

        with patch("socket.socket") as wire, patch("ssl.create_default_context") as context:
            direct = live._DirectHTTPS("fcm.googleapis.com", "8.8.8.8", 5)
            direct.connect()
            wire.return_value.connect.assert_called_once_with(("8.8.8.8", 443))
            context.return_value.wrap_socket.assert_called_once_with(
                wire.return_value, server_hostname="fcm.googleapis.com",
            )

        for records in ([record("127.0.0.1")], [record("8.8.8.8"), record("192.168.0.1")]):
            with patch("socket.getaddrinfo", return_value=records), patch.object(live, "_DirectHTTPS") as direct:
                self.assertEqual(live._send(self.policy, self.body), 0)
                direct.assert_not_called()

        connection.request.reset_mock()
        connection.getresponse.return_value.__enter__.return_value.status = 302
        with patch("socket.getaddrinfo", return_value=[record("8.8.8.8")]), patch.object(
            live, "_DirectHTTPS", return_value=connection,
        ):
            self.assertEqual(live._send(self.policy, self.body), 302)
            self.assertEqual(connection.request.call_count, 1)

    def test_identity_ciphertext_claims_access_and_revocation(self):
        owner, owner_id = self.login("student1")
        other, _ = self.login("student2")
        teacher, _ = self.login("teacher1")
        wrong = {**self.body, "endpoint": "https://127.0.0.1/fcm/send/synthetic-denied"}
        self.assertEqual(owner.post(f"{_ROUTE}/subscriptions", json=wrong).status_code, 422)
        first = owner.post(f"{_ROUTE}/subscriptions", json=self.body)
        self.assertEqual(first.status_code, 201, first.text)
        sid = first.json()["id"]
        self.assertEqual(other.post(f"{_ROUTE}/subscriptions", json=self.body).status_code, 409)
        self.assertEqual(other.delete(f"{_ROUTE}/subscriptions/{sid}").status_code, 204)
        with self.engine.begin() as db:
            row = db.execute(select(live.live_subscriptions)).mappings().one()
            self.assertEqual(row["owner_id"], owner_id)
            self.assertNotIn(_ENDPOINT.encode(), row["sealed"])
            self.assertNotIn(self.body["keys"]["auth"].encode(), row["sealed"])
            course_id = db.scalar(select(groups.c.id).where(groups.c.kind == "course"))
            invisible_id = notify(db, owner_id, "synthetic.denied", "announcement", new_id())

        def publish():
            teacher.post("/api/announcements", json={
                "title": "Synthetic private material", "body": "Synthetic course body", "group_id": course_id,
            }).raise_for_status()

        publish()
        def sender(_policy, subscription):
            with self.engine.connect() as db:
                claimed = set(db.scalars(select(live.live_claims.c.notification_id)))
                self.assertGreaterEqual(len(claimed), 2)
                self.assertIn(invisible_id, claimed)
            self.assertEqual(subscription, {"endpoint": _ENDPOINT, "keys": self.body["keys"]})
            return 503

        transport = Mock(side_effect=sender)
        run = lambda: live.deliver_pending_live_push(self.engine, self.production, policy=self.policy, sender=transport)
        self.assertEqual(run(), 0)
        transport.assert_called_once()
        self.assertEqual(run(), 0)
        transport.assert_called_once()

        publish()
        claim_batch = live._claim_batch

        def claim_and_revoke(*args):
            claims = claim_batch(*args)
            self.assertTrue(claims)
            self.assertEqual(owner.delete(f"{_ROUTE}/subscriptions/{sid}").status_code, 204)
            return claims

        with patch.object(live, "_claim_batch", side_effect=claim_and_revoke):
            self.assertEqual(run(), 0)
        transport.assert_called_once()
