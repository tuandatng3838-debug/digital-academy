"""Essential in-app reminder delivery checks with synthetic SQLite deployments."""
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, insert, select, update

from app.core import Config, build_engine, groups, initialize, memberships, sessions, token_digest, users
from app.modules.work import deliver_due_reminders, reminder_deliveries, router


class ReminderDeliverySmoke(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def deployment(self, profile):
        origin = f"https://{profile}.test"
        config = Config(
            profile=profile, deployment_id=f"{profile}-synthetic",
            database_url=f"sqlite:///{self.root / profile}.db",
            storage_root=self.root / f"{profile}-files", origin=origin,
            ai_mode="disabled", demo=True, cookie_secure=True,
            local_ai_url="http://127.0.0.1",
        )
        engine = self.engine(config)
        app = FastAPI()
        app.state.config = config
        app.state.engine = engine
        app.include_router(router)
        client = self.enterContext(TestClient(app, base_url=origin))
        roles = ("staff", "staff") if profile == "office" else ("teacher", "student")
        with engine.begin() as db:
            for actor, role in zip(("synthetic-owner", "synthetic-member"), roles):
                db.execute(insert(users).values(
                    id=actor, username=actor, display_name=actor, role=role, active=True,
                ))
                db.execute(insert(sessions).values(
                    id=token_digest(actor), user_id=actor, csrf_token=f"csrf-{actor}",
                    expires_at="2099-12-31T00:00:00Z",
                ))
            db.execute(insert(groups).values(
                id="synthetic-group", name="Synthetic group", owner_id="synthetic-owner",
                kind="unit" if profile == "office" else "course",
            ))
            for actor in ("synthetic-owner", "synthetic-member"):
                db.execute(insert(memberships).values(group_id="synthetic-group", user_id=actor))
        return config, engine, client

    def engine(self, config):
        engine = build_engine(config)
        self.addCleanup(engine.dispose)
        initialize(engine, config)
        return engine

    def request(self, client, config, actor, method, endpoint, *, body=None, status=200):
        response = client.request(method, f"/api/{endpoint}", json=body, headers={
            "Cookie": f"{config.cookie_name}=synthetic-{actor}", "Origin": config.origin,
            "X-CSRF-Token": f"csrf-synthetic-{actor}",
        })
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def due_notices(self, client, config, actor):
        return [
            item for item in self.request(client, config, actor, "GET", "notifications")
            if item["kind"] == "reminder.due"
        ]

    def test_due_rollback_retry_and_restart(self):
        config, engine, client = self.deployment("office")
        now = datetime(2090, 1, 1, 12, tzinfo=UTC)
        due, future = (
            self.request(client, config, "owner", "POST", "reminders", status=201, body={
                "title": title, "remind_at": time,
            })
            for title, time in (
                ("Synthetic due now", "2090-01-01T12:00:00Z"),
                ("Synthetic later", "2090-01-01T12:00:00.100000Z"),
            )
        )
        with patch("app.modules.work.notify", side_effect=RuntimeError("Synthetic write failure")):
            with self.assertRaises(RuntimeError):
                deliver_due_reminders(engine, now=now)
        with engine.connect() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(reminder_deliveries)), 0)
        self.assertEqual(self.due_notices(client, config, "owner"), [])

        self.assertEqual(deliver_due_reminders(engine, now=now), 1)
        engine.dispose()
        restarted = self.engine(config)
        client.app.state.engine = restarted
        self.assertEqual(deliver_due_reminders(restarted, now=now), 0)
        notice, = self.due_notices(client, config, "owner")
        self.assertEqual(notice["source_id"], due["id"])
        self.assertEqual(notice["title"], due["title"])
        self.assertEqual(self.due_notices(client, config, "member"), [])
        endpoint = f"notifications/{notice['id']}/read"
        first = self.request(client, config, "owner", "POST", endpoint)
        self.assertEqual(first, self.request(client, config, "owner", "POST", endpoint))

        self.assertEqual(deliver_due_reminders(restarted, now=now.replace(microsecond=100000)), 1)
        self.assertEqual(
            {item["source_id"] for item in self.due_notices(client, config, "owner")},
            {due["id"], future["id"]},
        )

    def test_revoked_sources_and_inactive_owners(self):
        config, engine, client = self.deployment("lms")
        meeting = self.request(client, config, "owner", "POST", "calendar", status=201, body={
            "title": "Synthetic course meeting", "start_at": "2090-01-01T12:00:00Z",
            "group_id": "synthetic-group",
        })
        for day in (1, 2):
            self.request(client, config, "member", "POST", "reminders", status=201, body={
                "title": f"Synthetic reminder {day}", "remind_at": f"2090-01-0{day}T12:00:00Z",
                "source_type": "calendar_event", "source_id": meeting["id"],
            })
        self.request(client, config, "owner", "POST", "reminders", status=201, body={
            "title": "Synthetic inactive owner reminder", "remind_at": "2090-01-01T12:00:00Z",
        })
        with engine.begin() as db:
            db.execute(update(users).where(users.c.id == "synthetic-owner").values(active=False))
        now = datetime(2090, 1, 1, 12, tzinfo=UTC)
        self.assertEqual(deliver_due_reminders(engine, now=now), 1)
        existing, = self.due_notices(client, config, "member")
        with engine.begin() as db:
            db.execute(delete(memberships).where(memberships.c.user_id == "synthetic-member"))
        self.assertEqual(deliver_due_reminders(engine, now=now.replace(day=2)), 0)
        self.assertEqual(self.due_notices(client, config, "member"), [])
        self.request(client, config, "member", "POST", f"notifications/{existing['id']}/read", status=404)
        with engine.connect() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(reminder_deliveries)), 1)
