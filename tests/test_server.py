import json
import threading
import unittest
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
        status, payload = self.post(json.dumps({"message": "help"}).encode())
        self.assertIn(status, (200, 503))
        if status == 503:
            self.assertIn(b"OPENAI_API_KEY", payload)


if __name__ == "__main__":
    unittest.main()
