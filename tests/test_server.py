import json
import os
import threading
import unittest
import uuid
from unittest.mock import patch
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from server import (
    NavCoreHandler, _client_bucket_key, _check_rate_limit,
    _effective_client_address, _redis_rate_limit, _requests,
)


class FakeRedis:
    def __init__(self):
        self.counts = {}

    def eval(self, script, key_count, key, window):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), NavCoreHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        _requests.clear()

    def post(self, body, content_type="application/json"):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("POST", "/api/assistant", body=body,
                           headers={"Content-Type": content_type})
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        return response.status, payload

    def test_responses_include_generated_request_id(self):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("GET", "/healthz")
        response = connection.getresponse()
        response.read()
        request_id = response.getheader("X-Request-ID")
        connection.close()
        self.assertRegex(request_id or "", r"^[0-9a-f]{32}$")

    def test_structured_logs_omit_query_strings_and_correlate_request_id(self):
        with patch("builtins.print") as emit:
            connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
            connection.request("GET", "/healthz?token=do-not-log")
            response = connection.getresponse()
            response.read()
            self.assertEqual(response.status, 200)
            request_id = response.getheader("X-Request-ID")
            connection.close()
        self.assertEqual(emit.call_count, 1)
        event = json.loads(emit.call_args.args[0])
        self.assertEqual(event["event"], "http_request")
        self.assertEqual(event["path"], "/healthz")
        self.assertEqual(event["request_id"], request_id)
        self.assertNotIn("do-not-log", emit.call_args.args[0])

    def test_health_endpoint_does_not_require_provider_key(self):
        with patch.dict(os.environ, {}, clear=True):
            connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
            connection.request("GET", "/healthz")
            response = connection.getresponse()
            payload = json.loads(response.read())
            connection.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(payload, {
            "status": "ok", "ai_configured": False, "rate_limit_backend": "memory"
        })

    def test_ready_endpoint_without_redis(self):
        with patch.dict(os.environ, {"REDIS_URL": ""}, clear=False):
            connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
            connection.request("GET", "/readyz")
            response = connection.getresponse()
            payload = json.loads(response.read())
            connection.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(payload, {"status": "ready"})

    def test_hidden_environment_files_are_not_served(self):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("GET", "/.env")
        response = connection.getresponse()
        response.read()
        connection.close()
        self.assertEqual(response.status, 404)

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
        self.assertEqual(
            _effective_client_address("172.20.0.2", "not-an-ip", True),
            "172.20.0.2",
        )
        self.assertEqual(
            _effective_client_address("8.8.8.8", "198.51.100.9", True),
            "8.8.8.8",
        )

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

    def test_local_rate_limit_returns_false_after_limit(self):
        with patch("server.REDIS_URL", ""):
            results = [_check_rate_limit("203.0.113.11") for _ in range(11)]
        self.assertEqual(results, [True] * 10 + [False])

    def test_redis_failure_fails_closed(self):
        with patch("server.REDIS_URL", "redis://unavailable"), \
             patch("server._get_redis_client", side_effect=RuntimeError("offline")):
            with self.assertRaises(RuntimeError):
                _check_rate_limit("203.0.113.12")

    def test_rejects_wrong_content_type(self):
        status, _ = self.post(b'{}', "text/plain")
        self.assertEqual(status, 415)

    def test_rejects_invalid_json(self):
        status, _ = self.post(b'{')
        self.assertEqual(status, 400)

    def test_rejects_empty_message(self):
        status, _ = self.post(json.dumps({"message": " "}).encode())
        self.assertEqual(status, 400)

    def test_rejects_oversized_message(self):
        status, _ = self.post(json.dumps({"message": "x" * 2001}).encode())
        self.assertEqual(status, 400)

    def test_unconfigured_ai_is_explicit(self):
        with patch.dict(os.environ, {}, clear=True), patch("server.REDIS_URL", ""):
            status, payload = self.post(json.dumps({"message": "help"}).encode())
        self.assertEqual(status, 503)
        self.assertIn(b"OPENAI_API_KEY", payload)

    def test_rate_limit_returns_429(self):
        body = json.dumps({"message": "help"}).encode()
        with patch.dict(os.environ, {}, clear=True), patch("server.REDIS_URL", ""):
            statuses = [self.post(body)[0] for _ in range(11)]
        self.assertEqual(statuses[-1], 429)

    def test_rejects_oversized_http_body(self):
        body = b'{"message":"' + (b"x" * 9000) + b'"}'
        status, _ = self.post(body)
        self.assertEqual(status, 413)


if __name__ == "__main__":
    unittest.main()
