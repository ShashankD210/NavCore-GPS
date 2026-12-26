import json
import os
import unittest
import uuid
from unittest.mock import patch

from starlette.testclient import TestClient

import server
from server import (
    app, _check_rate_limit, _client_bucket_key, _effective_client_address,
    _redis_rate_limit, _requests, _check_daily_budget,
)


class FakeRedis:
    def __init__(self):
        self.counts = {}

    def eval(self, script, key_count, key, window):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]


class ServerTests(unittest.TestCase):
    def setUp(self):
        _requests.clear()
        self.client = TestClient(app)

    def test_responses_include_generated_request_id_and_security_headers(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.headers.get("x-request-id", ""), r"^[0-9a-f]{32}$")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["x-frame-options"], "DENY")

    def test_structured_logs_omit_query_strings_and_correlate_request_id(self):
        with patch("builtins.print") as emit:
            response = self.client.get("/healthz?token=do-not-log")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(emit.call_count, 1)
        event = json.loads(emit.call_args.args[0])
        self.assertEqual(event["event"], "http_request")
        self.assertEqual(event["path"], "/healthz")
        self.assertEqual(event["request_id"], response.headers["x-request-id"])
        self.assertNotIn("do-not-log", emit.call_args.args[0])

    def test_health_endpoint_does_not_require_provider_key(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(server, "REDIS_URL", ""):
            response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "status": "ok", "ai_configured": False, "rate_limit_backend": "memory"
        })

    def test_ready_endpoint_without_redis(self):
        with patch.object(server, "REDIS_URL", ""):
            response = self.client.get("/readyz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready"})

    def test_ready_endpoint_fails_closed_when_redis_is_unavailable(self):
        with patch.object(server, "REDIS_URL", "redis://unavailable"), \
             patch.object(server, "_get_redis_client", side_effect=RuntimeError("offline")):
            response = self.client.get("/readyz")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "not_ready")

    def test_hidden_environment_files_are_not_served(self):
        response = self.client.get("/.env")
        self.assertEqual(response.status_code, 404)

    def test_static_app_is_served_and_root_redirects(self):
        response = self.client.get("/navcore.html")
        self.assertEqual(response.status_code, 200)
        self.assertIn("NavCore", response.text)
        home = self.client.get("/", follow_redirects=False)
        self.assertEqual(home.status_code, 307)
        self.assertEqual(home.headers["location"], "/navcore.html")

    def test_repository_source_and_deployment_files_are_not_served(self):
        for path in ("/server.py", "/README.md", "/Dockerfile", "/compose.yaml",
                     "/requirements.txt", "/tests/test_server.py"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_rate_limit_bucket_does_not_store_raw_ip(self):
        self.assertNotEqual(_client_bucket_key("127.0.0.1"), "127.0.0.1")

    def test_forwarded_ip_is_used_only_when_trusted_proxy_is_enabled(self):
        self.assertEqual(
            _effective_client_address("172.20.0.2", "198.51.100.9", True),
            "198.51.100.9",
        )
        self.assertEqual(
            _effective_client_address("172.20.0.2", "198.51.100.9", False),
            "172.20.0.2",
        )

    def test_forwarded_ip_rejects_chains_invalid_values_and_public_peers(self):
        self.assertEqual(
            _effective_client_address("172.20.0.2", "198.51.100.9, 203.0.113.8", True),
            "172.20.0.2",
        )
        self.assertEqual(_effective_client_address("172.20.0.2", "not-an-ip", True), "172.20.0.2")
        self.assertEqual(_effective_client_address("8.8.8.8", "198.51.100.9", True), "8.8.8.8")

    def test_redis_rate_limit_is_shared_and_enforces_limit(self):
        fake = FakeRedis()
        key = _client_bucket_key("203.0.113.10")
        self.assertTrue(_redis_rate_limit(fake, key))
        for _ in range(9):
            self.assertTrue(_redis_rate_limit(fake, key))
        self.assertFalse(_redis_rate_limit(fake, key))

    @unittest.skipUnless(os.environ.get("NAVCORE_TEST_REDIS_URL"), "Redis integration service not configured")
    def test_real_redis_rate_limit_and_expiry(self):
        import redis

        client = redis.Redis.from_url(os.environ["NAVCORE_TEST_REDIS_URL"], socket_timeout=3)
        key = "integration-" + uuid.uuid4().hex
        try:
            self.assertTrue(client.ping())
            self.assertEqual([_redis_rate_limit(client, key) for _ in range(10)], [True] * 10)
            self.assertFalse(_redis_rate_limit(client, key))
            self.assertGreater(client.ttl("navcore:assistant:rate:" + key), 0)
        finally:
            client.delete("navcore:assistant:rate:" + key)
            client.close()

    def test_local_daily_ai_budget_enforces_configured_ceiling(self):
        with patch.object(server, "REDIS_URL", ""), patch.object(server, "AI_DAILY_REQUEST_LIMIT", 2):
            server._daily_budget_day = None
            server._daily_budget_count = 0
            self.assertTrue(_check_daily_budget())
            self.assertTrue(_check_daily_budget())
            self.assertFalse(_check_daily_budget())

    def test_daily_ai_budget_is_disabled_by_default(self):
        with patch.object(server, "AI_DAILY_REQUEST_LIMIT", 0):
            self.assertTrue(_check_daily_budget())

    def test_redis_daily_ai_budget_uses_shared_atomic_counter(self):
        fake = FakeRedis()
        from server import _redis_daily_budget
        self.assertTrue(_redis_daily_budget(fake, 2, "20991231", 86400))
        self.assertTrue(_redis_daily_budget(fake, 2, "20991231", 86400))
        self.assertFalse(_redis_daily_budget(fake, 2, "20991231", 86400))

    def test_local_rate_limit_returns_false_after_limit(self):
        with patch.object(server, "REDIS_URL", ""):
            results = [_check_rate_limit("203.0.113.11") for _ in range(11)]
        self.assertEqual(results, [True] * 10 + [False])

    def test_redis_failure_fails_closed(self):
        with patch.object(server, "REDIS_URL", "redis://unavailable"), \
             patch("server._get_redis_client", side_effect=RuntimeError("offline")):
            with self.assertRaises(RuntimeError):
                _check_rate_limit("203.0.113.12")

    def test_rejects_wrong_content_type(self):
        response = self.client.post("/api/assistant", content=b"{}", headers={"content-type": "text/plain"})
        self.assertEqual(response.status_code, 415)

    def test_rejects_invalid_json(self):
        response = self.client.post("/api/assistant", content=b"{",
                                    headers={"content-type": "application/json"})
        self.assertEqual(response.status_code, 400)

    def test_rejects_empty_message(self):
        response = self.client.post("/api/assistant", json={"message": " "})
        self.assertEqual(response.status_code, 400)

    def test_rejects_oversized_message(self):
        response = self.client.post("/api/assistant", json={"message": "x" * 2001})
        self.assertEqual(response.status_code, 400)

    def test_unconfigured_ai_is_explicit(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(server, "REDIS_URL", ""):
            response = self.client.post("/api/assistant", json={"message": "help"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("OPENAI_API_KEY", response.text)

    def test_rate_limit_returns_429(self):
        body = {"message": "help"}
        with patch.dict(os.environ, {}, clear=True), patch.object(server, "REDIS_URL", ""):
            statuses = [self.client.post("/api/assistant", json=body).status_code for _ in range(11)]
        self.assertEqual(statuses[-1], 429)

    def test_rejects_oversized_http_body(self):
        body = b'{"message":"' + (b"x" * 9000) + b'"}'
        response = self.client.post("/api/assistant", content=body,
                                    headers={"content-type": "application/json"})
        self.assertEqual(response.status_code, 413)


if __name__ == "__main__":
    unittest.main()
