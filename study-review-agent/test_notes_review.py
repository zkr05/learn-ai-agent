"""验证笔记复盘接口的来源核对与空文件处理。"""

import json
import os
import socket
import sys
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from api_server import app
from note_classification import NoteAnalysis, NoteEvent


class NotesReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.classify = self.enterContext(patch("api_server.classify_locally"))

    def test_only_reports_actual_errors_with_verified_sources(self) -> None:
        error = "我把 COUNT 放在 WHERE 里，运行时报错。"
        fix = "挪到 HAVING 后跑通了。"
        plan = "选做题预期会报错，我还没运行。"
        self.classify.return_value = NoteAnalysis(completed=[], events=[
            NoteEvent(kind="actual_error", source_id=2, quote=error,
                      issue=error, fix="改用 HAVING", fix_quote=fix),
            NoteEvent(kind="not_run", source_id=3, quote=plan,
                      issue=plan, fix=None, fix_quote=None),
            NoteEvent(kind="actual_error", source_id=3, quote=error,
                      issue="引用到了错误的段落", fix=None, fix_quote=None),
        ], next=None)

        response = self.client.post("/notes/review", json={"notes": [
            {"name": "练习.md", "text": f"# SQL\r\n\r\n先写了查询。\r\n{error}\r\n{fix}"},
            {"name": "计划.txt", "text": plan},
        ]})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["paragraph_count"], 3)
        self.assertEqual(payload["report"]["issues"], [{
            "summary": error,
            "source": {"file": "练习.md", "line": 4, "text": error},
            "fix": {"file": "练习.md", "line": 5, "text": fix},
        }])
        markdown = payload["markdown"]
        self.assertIn(f"来源：练习.md 第 4 行\n\n  > {error}", markdown)
        self.assertIn(f"来源：练习.md 第 5 行\n\n  > {fix}", markdown)
        self.assertNotIn(plan, markdown)
        self.assertNotIn("引用到了错误的段落", markdown)
        self.assertIn("1 条候选问题无法核对出处", markdown)

    def test_repeated_fragment_requires_unambiguous_source_line(self) -> None:
        self.classify.return_value = NoteAnalysis(completed=[], events=[
            NoteEvent(kind="actual_error", source_id=1, quote="TypeError",
                      issue="无法定位", fix=None, fix_quote=None),
            NoteEvent(kind="actual_error", source_id=1, quote="运行后出现 TypeError",
                      issue="类型错误", fix=None, fix_quote=None),
        ], next=None)
        response = self.client.post("/notes/review", json={"notes": [
            {"name": "异常.md", "text": "预期 TypeError。\n运行后出现 TypeError。"},
        ]})
        report = response.json()["report"]
        self.assertEqual(report["rejected_issues"], 1)
        self.assertEqual(report["issues"][0]["source"]["line"], 2)

    def test_keeps_error_even_if_fix_has_no_matching_quote(self) -> None:
        error = "运行时提示 id 不明确。"
        invented_fix = "把 id 改成 s.id 后跑通了。"
        self.classify.return_value = NoteAnalysis(completed=[], events=[
            NoteEvent(kind="actual_error", source_id=1, quote=error,
                      issue=error, fix=invented_fix, fix_quote=invented_fix),
        ], next=None)

        response = self.client.post("/notes/review", json={"notes": [
            {"name": "随手记.md", "text": f"{error}\n准备试一下表别名，还没改。"},
        ]})

        self.assertEqual(response.status_code, 200)
        markdown = response.json()["markdown"]
        self.assertIn(error, markdown)
        self.assertIn("修正记录：未找到可核对的原文。", markdown)
        self.assertNotIn(invented_fix, markdown)

    def test_rejects_blank_notes_before_calling_model(self) -> None:
        response = self.client.post("/notes/review", json={"notes": [
            {"name": "空白.txt", "text": "\ufeff\n \t\r\n"},
        ]})

        self.assertEqual(response.status_code, 422)
        self.classify.assert_not_called()

    def test_does_not_treat_a_quoted_plan_as_a_fix(self) -> None:
        error = "运行时提示 id 不明确。"
        plan = "准备试一下表别名，还没改。"
        for quote in (plan, "试一下表别名"):
            with self.subTest(quote=quote):
                self.classify.return_value = NoteAnalysis(completed=[], events=[
                    NoteEvent(kind="actual_error", source_id=1, quote=error,
                              issue=error, fix="用了表别名", fix_quote=quote),
                ], next=None)
                response = self.client.post("/notes/review", json={"notes": [
                    {"name": "随手记.md", "text": f"{error}\n{plan}"},
                ]})

                self.assertEqual(response.status_code, 200)
                markdown = response.json()["markdown"]
                self.assertIn(error, markdown)
                self.assertIn("修正记录：未找到可核对的原文。", markdown)
                self.assertNotIn(quote, markdown)


class ModelSwitchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.dict(os.environ, {"NOTES_CLOUD_URLS": "", "NOTES_FAKE_IP": "0"}))
        self.dns = self.enterContext(patch("cloud_endpoint.socket.getaddrinfo"))
        self.dns.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.local = self.enterContext(patch("api_server.classify_locally"))
        self.local.return_value = NoteAnalysis(completed=[], events=[], next=None)
        self.upstream = self.enterContext(patch("httpx.HTTPTransport.handle_request"))
        self.headers = {"Authorization": "Bearer test-only-secret"}
        self.cloud = {"mode": "cloud", "model": "deepseek-flash", "base_url": "https://api.deepseek.com"}
        self.notes = [{"name": "练习.md", "text": "今天练习了 JOIN。"}]

    def review(self, connection: dict, headers: dict):
        return self.client.post("/notes/review", headers=headers, json={
            "notes": self.notes, "connection": connection,
        })

    def test_test_connection_only_lists_models(self) -> None:
        self.upstream.return_value = httpx.Response(200, json={"data": [{"id": "deepseek-flash"}]})
        response = self.client.post("/notes/models/test", json=self.cloud, headers=self.headers)
        self.assertEqual(response.json(), {"models": ["deepseek-flash"]})
        sent = self.upstream.call_args.args[0]
        self.assertEqual(str(sent.url), "https://93.184.216.34/models")
        self.assertEqual(sent.headers["host"], "api.deepseek.com")
        self.assertEqual(sent.extensions["sni_hostname"], "api.deepseek.com")
        self.assertEqual(sent.method, "GET")
        self.assertEqual(sent.content, b"")
        self.assertEqual(sent.headers["authorization"], self.headers["Authorization"])
        self.local.assert_not_called()

    def test_cloud_generates_and_local_switch_drops_credentials(self) -> None:
        analysis = {"completed": [{"source_id": 1, "quote": "练习了 JOIN", "activity": "练习 JOIN"}],
                    "events": [], "next": None}
        self.upstream.return_value = httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(analysis)}}],
        })
        response = self.review(self.cloud, self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["report"]["progress"][0]["source"]["line"], 1)
        self.assertNotIn("test-only-secret", response.text)
        sent = self.upstream.call_args.args[0]
        self.assertEqual(str(sent.url), "https://93.184.216.34/chat/completions")
        self.assertEqual(sent.headers["host"], "api.deepseek.com")
        body = json.loads(sent.content)
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertEqual(body["response_format"]["type"], "json_object")
        self.assertIn("今天练习了 JOIN", body["messages"][1]["content"])
        self.assertNotIn("test-only-secret", sent.content.decode())
        self.local.assert_not_called()
        self.assertEqual(self.review({"mode": "local", "model": "qwen2.5:3b"}, {}).status_code, 200)
        self.assertEqual(self.local.call_args.kwargs["model"], "qwen2.5:3b")
        self.upstream.assert_called_once()
        self.assertEqual(self.review(self.cloud, {}).status_code, 422)

    def test_bad_settings_never_make_a_request(self) -> None:
        for connection, headers in [
            (self.cloud, {}),
            (self.cloud | {"model": ""}, self.headers),
            (self.cloud | {"base_url": "https://api.deepseek.com.example.org"}, self.headers),
            (self.cloud | {"base_url": "http://localhost"}, self.headers),
            (self.cloud | {"api_key": "test-only-secret"}, {}),
            ({"mode": "local"}, self.headers),
            ({"mode": "auto"}, self.headers),
        ]:
            with self.subTest(connection=connection):
                response = self.review(connection, headers)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("test-only-secret", response.text)
        self.upstream.assert_not_called()
        self.local.assert_not_called()

    def test_custom_endpoint_for_both_requests(self) -> None:
        connection = self.cloud | {
            "base_url": "  https://Other.example.org:8443/api/v1/chat/completions/  ",
            "model": "custom-model",
        }
        self.upstream.return_value = httpx.Response(200, json={"data": [{"id": "custom-model"}]})
        result = self.client.post("/notes/models/test", json=connection, headers=self.headers)
        self.assertEqual(result.json(), {"models": ["custom-model"]})
        sent = self.upstream.call_args.args[0]
        self.assertEqual(str(sent.url), "https://93.184.216.34:8443/api/v1/models")
        self.assertEqual(sent.headers["host"], "other.example.org:8443")
        self.assertEqual(sent.extensions["sni_hostname"], "other.example.org")
        self.dns.assert_called_once_with("other.example.org", 8443, type=socket.SOCK_STREAM)
        self.upstream.return_value = httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps({"completed": [], "events": [], "next": None})}}],
        })
        self.assertEqual(self.review(connection, self.headers).status_code, 200)
        sent = self.upstream.call_args.args[0]
        self.assertEqual(sent.url.path, "/api/v1/chat/completions")
        self.assertNotIn("thinking", json.loads(sent.content))
        self.assertEqual(json.loads(sent.content)["model"], "custom-model")

    def test_invalid_or_restricted_urls_are_blocked_before_dns(self) -> None:
        for url in ["", "https://localhost", "https://127.0.0.1", "http://service.example.org",
                    "https://[::1]/v1", "https://test-only-secret@service.example.org",
                    "https://service.example.org/v1?key=test-only-secret", "https://service.example.org/#frag",
                    "https://service.example.org/service/models/chat/completions",
                    "https://host.docker.internal", "https://service.example.org:99999"]:
            settings = self.cloud | {"base_url": url}
            for result in (self.review(settings, self.headers),
                           self.client.post("/notes/models/test", json=settings, headers=self.headers)):
                self.assertEqual(result.status_code, 422)
                self.assertNotIn("test-only-secret", result.text)
        with patch.dict(os.environ, {"NOTES_CLOUD_URLS": "https://allowed.example.org/v1"}):
            result = self.review(self.cloud | {"base_url": "https://other.example.org"}, self.headers)
            self.assertEqual(result.status_code, 422)
        self.dns.assert_not_called()
        self.upstream.assert_not_called()

    def test_non_public_dns_is_rejected_including_mixed_answers(self) -> None:
        public = self.dns.return_value[0]
        for address in ["10.0.0.1", "127.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1",
                        "fe80::1", "198.18.0.95"]:
            self.dns.return_value = [public, (0, 0, 0, "", (address, 443))]
            response = self.client.post("/notes/models/test", json=self.cloud, headers=self.headers)
            self.assertEqual(response.status_code, 422)
            self.assertIn("非公网地址", response.json()["detail"])
            self.assertEqual(self.review(self.cloud, self.headers).status_code, 502)
        self.upstream.assert_not_called()
        self.dns.return_value = [(0, 0, 0, "", ("198.18.0.95", 443))]
        self.upstream.return_value = httpx.Response(200, json={"data": [{"id": "custom-model"}]})
        with patch.dict(os.environ, {"NOTES_FAKE_IP": "1"}):
            result = self.client.post("/notes/models/test", json=self.cloud, headers=self.headers)
            self.assertEqual(result.status_code, 200)

    def test_upstream_failures_are_redacted_and_no_retry_or_fallback(self) -> None:
        for code in (401, 402, 429, 500, 307, 200):
            self.upstream.return_value = httpx.Response(code, text="test-only-secret",
                                                        headers={"Location": "https://example.org/"})
            response = self.review(self.cloud, self.headers)
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("test-only-secret", response.text)
            self.upstream.assert_called_once()
            self.upstream.reset_mock()
        self.local.assert_not_called()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    unittest.main()
