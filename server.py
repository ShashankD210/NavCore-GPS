#!/usr/bin/env python3
"""Small same-origin NavCore server with optional server-side OpenAI integration.

This stdlib server is for local development and private deployments behind a
proper TLS reverse proxy. Use a production WSGI/ASGI server for public traffic.
"""
import hashlib
import hmac
import ipaddress
import json
import mimetypes
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
MAX_BODY = 8 * 1024
MAX_PROVIDER_RESPONSE = 1024 * 1024
RATE_WINDOW = 60
RATE_LIMIT = 10
MAX_TRACKED_CLIENTS = 10_000
RATE_LIMIT_SECRET = os.environ.get("NAVCORE_RATE_LIMIT_SECRET") or secrets.token_hex(32)
TRUST_PROXY = os.environ.get("NAVCORE_TRUST_PROXY", "").lower() in ("1", "true", "yes")
_requests = defaultdict(deque)
_rate_limit_lock = threading.Lock()


def _client_bucket_key(address):
    """Use a keyed digest so raw client IP addresses are not retained in memory."""
    return hmac.new(
        RATE_LIMIT_SECRET.encode("utf-8"),
        str(address).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _effective_client_address(peer_address, forwarded_for, trust_proxy=False):
    """Trust one forwarded IP only when explicitly enabled and peer is private.

    The application must only be reachable from the trusted reverse-proxy
    network when NAVCORE_TRUST_PROXY is enabled. Multiple/invalid values fall
    back to the socket peer instead of trusting a caller-controlled chain.
    """
    try:
        peer = ipaddress.ip_address(str(peer_address))
    except ValueError:
        return str(peer_address)
    if not trust_proxy or not peer.is_private or not forwarded_for:
        return str(peer)
    candidate = forwarded_for.strip()
    if "," in candidate:
        return str(peer)
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return str(peer)


def _prune_rate_limits(now):
    """Drop expired buckets and bound memory under high-cardinality traffic."""
    for key, bucket in list(_requests.items()):
        while bucket and now - bucket[0] > RATE_WINDOW:
            bucket.popleft()
        if not bucket:
            _requests.pop(key, None)
    if len(_requests) > MAX_TRACKED_CLIENTS:
        oldest = sorted(_requests, key=lambda key: _requests[key][0] if _requests[key] else now)
        for key in oldest[:len(_requests) - MAX_TRACKED_CLIENTS]:
            _requests.pop(key, None)


class NavCoreHandler(SimpleHTTPRequestHandler):
    def setup(self):
        super().setup()
        # Prevent slow clients from holding a worker thread indefinitely.
        self.connection.settimeout(10)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "geolocation=(self)")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        super().end_headers()

    def _is_private_path(self):
        path = unquote(urlsplit(self.path).path)
        return any(part.startswith(".") for part in path.split("/") if part)

    def do_GET(self):
        if self._is_private_path():
            self.send_error(404)
            return
        if self.path == "/healthz":
            self._json(200, {"status": "ok", "ai_configured": bool(os.environ.get("OPENAI_API_KEY"))})
            return
        super().do_GET()

    def do_HEAD(self):
        if self._is_private_path():
            self.send_error(404)
            return
        super().do_HEAD()

    def do_POST(self):
        if self.path != "/api/assistant":
            self.send_error(404)
            return
        if not self.headers.get("Content-Type", "").lower().startswith("application/json"):
            self._json(415, {"error": "Content-Type must be application/json"})
            return
        try:
            length_header = self.headers.get("Content-Length")
            if length_header is None:
                raise ValueError("missing Content-Length")
            length = int(length_header)
        except (TypeError, ValueError):
            self._json(400, {"error": "A valid Content-Length header is required"})
            return
        if length < 1 or length > MAX_BODY:
            self._json(413, {"error": "Request must be between 1 byte and 8 KB"})
            return

        client_address = _effective_client_address(
            self.client_address[0],
            self.headers.get("X-Forwarded-For"),
            TRUST_PROXY,
        )
        now = time.monotonic()
        bucket_key = _client_bucket_key(client_address)
        with _rate_limit_lock:
            _prune_rate_limits(now)
            if bucket_key not in _requests and len(_requests) >= MAX_TRACKED_CLIENTS:
                self._json(503, {"error": "Assistant is temporarily busy. Try again shortly."})
                return
            bucket = _requests[bucket_key]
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
            "instructions": (
                "You are NavCore's navigation assistant. Give concise, safety-conscious "
                "navigation help. Do not claim to have live traffic, weather, GPS, or route "
                "data unless the user supplied it. Never encourage unsafe driving; tell users "
                "to stop safely before interacting."
            ),
            "input": message.strip(),
        }).encode("utf-8")
        req = Request(
            "https://api.openai.com/v1/responses",
            data=request_body,
            headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=20) as response:
                raw = response.read(MAX_PROVIDER_RESPONSE + 1)
            if len(raw) > MAX_PROVIDER_RESPONSE:
                raise ValueError("AI provider response exceeded the configured limit")
            data = json.loads(raw.decode("utf-8"))
            answer = data.get("output_text")
            if not answer:
                answer = " ".join(
                    part.get("text", "")
                    for item in data.get("output", [])
                    for part in item.get("content", [])
                    if part.get("type") == "output_text"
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
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        if self.path != "/api/assistant":
            super().log_message(fmt, *args)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "127.0.0.1")
    print("NavCore server: http://%s:%d/navcore.html" % (host, port))
    ThreadingHTTPServer((host, port), NavCoreHandler).serve_forever()
