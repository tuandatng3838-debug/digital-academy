"""Synthetic conversation authorization smoke. Model transport is mocked."""
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from app.core import Config
from app.main import create_app
from app.modules.copilot import Proposal
from app.modules.messaging import conversation_members


class ConversationDraft(unittest.TestCase):
    def test_source_checks(self):
        password = secrets.token_hex(16)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ACADEMY_DEMO_PASSWORD=password):
            folder = Path(tmp)
            origin = "http://testserver"
            cfg = Config("office", "synthetic", "sqlite:///" + str(folder / "demo.db"),
                         folder / "files", origin, "local", True, False,
                         "http://127.0.0.1:18749/v1/chat/completions")
            app = create_app(cfg)
            with TestClient(app) as client:
                def login(name):
                    response = client.post("/api/auth/login", headers={"Origin": origin},
                                           json={"username": name, "password": password})
                    self.assertEqual(response.status_code, 200)
                    client.headers.update({"Origin": origin, "X-CSRF-Token": response.json()["csrf_token"]})
                    return response.json()["user"]["id"]

                other = login("staff2")
                owner = login("staff1")
                cid = client.post("/api/conversations", json={
                    "title": "Demo", "member_ids": [other]}).json()["id"]
                url = f"/api/conversations/{cid}/messages"
                for index in range(5):
                    self.assertLess(client.post(url, json={"text": str(index) * 350}).status_code, 300)
                data = {"text": "Tạo việc", "source_type": "conversation", "source_id": cid}
                with patch("app.modules.copilot.local", new_callable=AsyncMock,
                           return_value=Proposal(title="Report")) as mock:
                    login("admin")
                    self.assertEqual(client.post("/api/copilot/draft", json=data).status_code, 404)
                    mock.assert_not_awaited()
                    login("staff1")
                    draft = client.post("/api/copilot/draft", json=data).json()
                    self.assertEqual(mock.await_args.args[2], [str(i)*320 for i in range(1, 5)])
                path = "/api/copilot/drafts/" + draft["id"]
                client.post(url, json={"text": "changed"})
                self.assertEqual(client.post(path + "/confirm",json={"version":1}).status_code, 409)
                with app.state.engine.begin() as db:
                    db.execute(conversation_members.delete().where(
                        conversation_members.c.user_id == owner,
                        conversation_members.c.conversation_id == cid))
                self.assertEqual(client.get("/api/copilot/drafts").json(), [])
                self.assertEqual(client.get(path).status_code, 404)
                self.assertEqual(client.post(path + "/confirm",json={"version":1}).status_code, 404)
                self.assertEqual(client.get("/api/tasks").json(), [])
