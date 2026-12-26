#!/usr/bin/env python3
"""Small same-origin NavCore server with optional server-side OpenAI integration."""
import json
import mimetypes
import os
import time
from collections import defaultdict, deque
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
MAX_BODY = 8 * 1024
RATE_WINDOW = 60
RATE_LIMIT = 10
_requests = defaultdict(deque)


class NavCoreHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "geolocation=(self)")
        super().end_headers()

    def do_POST(self):
        if self.path != "/api/assistant":
            self.send_error(404)
            return
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            self._json(415, {"error": "Content-Type must be application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length < 1 or length > MAX_BODY:
            self._json(413, {"error": "Request must be between 1 byte and 8 KB"})
            return
        now = time.monotonic()
        bucket = _requests[self.client_address[0]]
        while bucket and now - bucket[0] > RATE_WINDOW:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT:
            self._json(429, {"error": "Too many assistant requests. Try again shortly."})
            return
        bucket.append(now)
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._json(400, {"error": "Invalid JSON"})
            return
        message = payload.get("message", "") if isinstance(payload, dict) else ""
        if not isinstance(message, str) or not message.strip() or len(message) > 2000:
            self._json(400, {"error": "Message must contain 1–2000 characters"})
            return
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            self._json(503, {"error": "AI backend is not configured. Set OPENAI_API_KEY on the server."})
            return
        model = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
        request_body = json.dumps({
            "model": model,
            "instructions": "You are NavCore's navigation assistant. Give concise, safety-conscious navigation help. Do not claim to have live traffic, weather, GPS, or route data unless the user supplied it. Never encourage unsafe driving; tell users to stop safely before interacting.",
            "input": message.strip()
        }).encode("utf-8")
        req = Request("https://api.openai.com/v1/responses", data=request_body,
                      headers={"Authorization": "Bearer " + api_key,
                               "Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(req, timeout=20) as response:
                data = json.loads(response.read().decode("utf-8"))
            answer = data.get("output_text")
            if not answer:
                answer = " ".join(
                    part.get("text", "") for item in data.get("output", [])
                    for part in item.get("content", []) if part.get("type") == "output_text"
                ).strip()
            if not answer:
                raise ValueError("AI provider returned no text")
            self._json(200, {"answer": answer[:6000]})
        except HTTPError as exc:
            self._json(502, {"error": "AI provider rejected the request (HTTP %s)." % exc.code})
        except (URLError, TimeoutError, ValueError, json.JSONDecodeError):
            self._json(502, {"error": "AI service is temporarily unavailable."})

    def _json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        if self.path != "/api/assistant":
            super().log_message(fmt, *args)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print("NavCore server: http://localhost:%d/navcore.html" % port)
    ThreadingHTTPServer(("127.0.0.1", port), NavCoreHandler).serve_forever()
