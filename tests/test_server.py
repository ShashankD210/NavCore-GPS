import json
import os
import threading
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from server import NavCoreHandler, _client_bucket_key, _effective_client_address, _requests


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

    def test_health_endpoint_does_not_require_provider_key(self):
        with patch.dict(os.environ, {}, clear=True):
            connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
            connection.request("GET", "/healthz")
            response = connection.getresponse()
            payload = json.loads(response.read())
            connection.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(payload, {"status": "ok", "ai_configured": False})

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

    def test_forwarded_ip_rejects_chains_and_invalid_values(self):
        self.assertEqual(
            _effective_client_address("172.20.0.2", "198.51.100.9, 203.0.113.8", True),
            "172.20.0.2",
        )
        self.assertEqual(
            _effective_client_address("172.20.0.2", "not-an-ip", True),
            "172.20.0.2",
        )

    def test_public_peer_cannot_supply_forwarded_ip(self):
        self.assertEqual(
            _effective_client_address("8.8.8.8", "198.51.100.9", True),
            "8.8.8.8",
        )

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
        with patch.dict(os.environ, {}, clear=True):
            status, payload = self.post(json.dumps({"message": "help"}).encode())
        self.assertEqual(status, 503)
        self.assertIn(b"OPENAI_API_KEY", payload)

    def test_rate_limit_returns_429(self):
        body = json.dumps({"message": "help"}).encode()
        with patch.dict(os.environ, {}, clear=True):
            statuses = [self.post(body)[0] for _ in range(11)]
        self.assertEqual(statuses[-1], 429)

    def test_rejects_oversized_http_body(self):
        body = b'{"message":"' + (b"x" * 9000) + b'"}'
        status, _ = self.post(body)
        self.assertEqual(status, 413)


if __name__ == "__main__":
    unittest.main()
