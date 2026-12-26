import json
import os
import threading
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from server import NavCoreHandler, _requests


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
        _requests["127.0.0.1"].clear()

    def post(self, body, content_type="application/json"):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        connection.request("POST", "/api/assistant", body=body,
                           headers={"Content-Type": content_type})
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        return response.status, payload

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
        _requests["127.0.0.1"].clear()
        with patch.dict(os.environ, {}, clear=True):
            status, payload = self.post(json.dumps({"message": "help"}).encode())
        self.assertEqual(status, 503)
        self.assertIn(b"OPENAI_API_KEY", payload)

    def test_rate_limit_returns_429(self):
        _requests["127.0.0.1"].clear()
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
