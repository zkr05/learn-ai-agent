"""离线测试。使用临时数据库和假密钥，不连接真实模型服务。"""

import json
import os
import socket
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from api_server import app

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


class ProfileTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.db = root / "data" / "profiles.db"
        self.key = root / "keys" / "profiles.key"
        self.enterContext(patch.dict(os.environ, {
            "STUDY_PROFILE_DB": str(self.db),
            "STUDY_PROFILE_KEY_FILE": str(self.key),
            "STUDY_TASK_DB_PATH": str(root / "tasks.db"),
            "NOTES_CLOUD_URLS": "",
        }))
        self.client = TestClient(app, base_url="http://127.0.0.1:8001")
        self.addCleanup(self.client.close)
        dns = self.enterContext(patch("cloud_endpoint.socket.getaddrinfo"))
        dns.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        self.upstream = self.enterContext(patch("httpx.HTTPTransport.handle_request"))
        self.upstream.return_value = httpx.Response(200, json={"data": [{"id": "demo-model"}]})
        self.secret = "test-only-profile-credential"
        self.auth = {"Authorization": "Bearer " + self.secret}
        self.cloud = {"mode": "cloud", "base_url": "https://api.example.com/v1", "model": "demo-model"}
        self.draft = {"name": "personal-cloud", "connection": self.cloud}
        self.path = "/notes/profiles"
        self.test_path = "/notes/models/test"

    def create(self):
        response = self.client.post(self.path, json=self.draft, headers=self.auth)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertNotIn(self.secret, response.text)
        profile = response.json()
        self.ref = {"profile_id": profile["id"], "revision": 1}
        self.update_path = self.path + "/" + profile["id"] + "?revision="
        return profile

    def test_persist_and_resolve(self):
        self.assertEqual(self.client.get(self.path).json(), [])
        self.assertFalse(self.key.exists())
        profile = self.create()
        self.assertTrue(self.key.exists())
        raw = self.db.read_bytes()
        for value in [self.secret, self.draft["name"], self.cloud["base_url"], self.cloud["model"]]:
            self.assertNotIn(value.encode(), raw)
        self.assertNotIn(self.key.read_bytes(), raw)
        with TestClient(app, base_url="http://localhost:8001") as fresh:
            listing = fresh.get(self.path)
            self.assertEqual(listing.json(), [profile])
            self.assertEqual(listing.headers["cache-control"], "no-store")
            self.upstream.assert_not_called()
            result = fresh.post(self.test_path, json=self.ref)
            self.assertEqual(result.json(), {"models": ["demo-model"]})
            self.assertEqual(self.upstream.call_args.args[0].headers["authorization"], self.auth["Authorization"])
            self.upstream.return_value = httpx.Response(200, json={"choices": [{"message": {
                "content": json.dumps({"completed": [], "events": [], "next": None})}}]})
            result = fresh.post("/notes/review", json={
                "notes": [{"name": "a.txt", "text": "学了 SQL"}], "connection": self.ref})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertNotIn(self.secret, result.text)
            request = self.upstream.call_args.args[0]
            self.assertEqual(request.headers["authorization"], self.auth["Authorization"])
            self.assertEqual(request.headers["host"], "api.example.com")
            self.assertNotIn(self.secret.encode(), request.content)

    def test_update_delete_and_stale_revision(self):
        self.create()
        old = self.update_path + "1"
        self.assertEqual(self.client.post(self.path, json=self.draft, headers=self.auth).status_code, 409)
        draft = {"name": "new-name", "connection": {**self.cloud, "model": "new-model"}}
        saved = self.client.put(old, json=draft)
        self.assertEqual(saved.json()["revision"], 2)
        for response in [self.client.put(old, json=draft), self.client.delete(old),
                         self.client.post(self.test_path, json=self.ref)]:
            self.assertEqual(response.status_code, 409)
        self.upstream.assert_not_called()
        self.assertEqual(self.client.post(self.test_path, json={**self.ref, "revision": 2}).status_code, 200)
        self.assertEqual(self.upstream.call_args.args[0].headers["authorization"], self.auth["Authorization"])
        changed = {"Authorization": "Bearer replacement-test-only"}
        saved = self.client.put(self.update_path + "2", headers=changed, json=draft)
        self.assertEqual(saved.json()["revision"], 3)
        self.assertNotIn("replacement-test-only", saved.text)
        current = {**self.ref, "revision": 3}
        self.client.post(self.test_path, json=current)
        self.assertEqual(self.upstream.call_args.args[0].headers["authorization"], changed["Authorization"])
        self.assertEqual(self.client.delete(self.update_path + "3").status_code, 204)
        self.assertEqual(self.client.get(self.path).json(), [])
        self.assertEqual(self.client.post(self.test_path, json=current).status_code, 404)

    def test_forbid_retargeting_and_foreign_pages(self):
        self.create()
        other = {"base_url": "https://other.example.com"}
        update = {**self.draft, "connection": {**self.cloud, **other}}
        for response in [self.client.put(self.update_path + "1", json=update),
                         self.client.post(self.test_path, json={**self.ref, **other}),
                         self.client.post(self.test_path, json=self.ref, headers=self.auth),
                         self.client.post(self.path, json=self.draft),
                         self.client.post(self.path, json={**self.draft, "key": self.secret})]:
            self.assertEqual(response.status_code, 422)
            self.assertNotIn(self.secret, response.text)
        for headers in [{"Origin": "https://other.example.com"}, {"Host": "other.example.com"},
                        {"Sec-Fetch-Site": "cross-site"}, {"Origin": "http://127.0.0.1:9000"}]:
            self.assertEqual(self.client.get(self.path, headers=headers).status_code, 403)
            response = self.client.post(self.test_path, headers=headers, json=self.ref)
            self.assertEqual(response.status_code, 403)
        self.upstream.assert_not_called()

    def test_missing_wrong_key_and_tampering(self):
        profile = self.create()
        key = self.key.read_bytes()
        self.key.unlink()
        self.assertEqual(self.client.get(self.path).status_code, 503)
        self.assertEqual(self.client.post(self.path, json=self.draft, headers=self.auth).status_code, 503)
        self.assertFalse(self.key.exists())
        self.key.write_bytes(Fernet.generate_key())
        self.assertEqual(self.client.post(self.test_path, json=self.ref).status_code, 503)
        self.key.write_bytes(key)
        self.assertEqual(self.client.get(self.path).json(), [profile])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE profiles SET payload = ?", (b"broken",))
        self.assertEqual(self.client.get(self.path).status_code, 503)
        self.upstream.assert_not_called()

    def test_local_and_temporary(self):
        local = {"name": "offline", "connection": {"mode": "local", "model": "demo-model"}}
        self.assertEqual(self.client.post(self.path, json=local, headers=self.auth).status_code, 422)
        self.assertEqual(self.client.post(self.test_path, json=self.cloud, headers=self.auth).status_code, 200)
        self.assertFalse(self.key.exists())
        profile = self.client.post(self.path, json=local).json()
        result = self.client.post(self.test_path, json={"profile_id": profile["id"], "revision": 1})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.upstream.call_args.args[0].headers["authorization"], "Bearer ollama")

    def test_upstream_echo(self):
        self.create()
        self.upstream.return_value = httpx.Response(200, json={"data": [{"id": self.secret}]})
        result = self.client.post(self.test_path, json=self.ref)
        self.assertEqual(result.status_code, 422)
        self.assertNotIn(self.secret, result.text)

    def test_escaped_secret_in_advice(self):
        self.create()
        content = json.dumps({"completed": [], "events": [], "next": "echo " + self.secret})
        self.upstream.return_value = httpx.Response(200, json={
            "choices": [{"message": {"content": content.replace("-", "\\u002d")}}],
        })
        result = self.client.post("/notes/review", json={
            "notes": [{"name": "a.txt", "text": "学了 SQL"}], "connection": self.ref})
        self.assertEqual(result.status_code, 502)
        self.assertNotIn(self.secret, result.text)


if __name__ == "__main__":
    result = unittest.main(exit=False).result
    if not result.wasSuccessful():
        sys.exit(1)
    print("✅ 模型配置离线测试通过")
