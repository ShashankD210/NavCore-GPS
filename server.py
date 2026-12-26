#!/usr/bin/env python3
"""Small same-origin NavCore server with optional server-side OpenAI integration.

This stdlib server is for local development and private deployments behind a
proper TLS reverse proxy. Use a production WSGI/ASGI server for public traffic.
"""
import datetime
import hashlib
import ipaddress
import hmac
import json
import mimetypes
import os
import secrets
import threading
import time
import uuid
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
REDIS_URL = os.environ.get("REDIS_URL", "").strip()
TRUST_PROXY = os.environ.get("NAVCORE_TRUST_PROXY", "").lower() in ("1", "true", "yes")
_requests = defaultdict(deque)
_rate_limit_lock = threading.Lock()
_redis_client = None
_redis_client_lock = threading.Lock()

_REDIS_INCREMENT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return count
"""


def _client_bucket_key(address):
    """Use a keyed digest so raw client IP addresses are not retained."""
    return hmac.new(
        RATE_LIMIT_SECRET.encode("utf-8"),
        str(address).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _effective_client_address(peer_address, forwarded_for, trust_proxy=False):
    """Trust one forwarded IP only from a private reverse-proxy peer.

    Enable this only when the application is isolated from direct public access
    and the proxy overwrites X-Forwarded-For rather than appending client input.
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


def _get_redis_client():
    """Create one lazy Redis connection pool; no Redis dependency when unset."""
    global _redis_client
    if not REDIS_URL:
        return None
    if _redis_client is None:
        with _redis_client_lock:
            if _redis_client is None:
                try:
                    import redis
                except ImportError as exc:
                    raise RuntimeError("REDIS_URL is set but the redis package is unavailable") from exc
                _redis_client = redis.Redis.from_url(
                    REDIS_URL,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                    health_check_interval=30,
                    decode_responses=True,
                )
    return _redis_client


def _redis_rate_limit(redis_client, bucket_key):
    """Atomically increment a fixed-window counter shared by all app instances."""
    count = redis_client.eval(
        _REDIS_INCREMENT_SCRIPT,
        1,
        "navcore:assistant:rate:" + bucket_key,
        RATE_WINDOW,
    )
    return int(count) <= RATE_LIMIT


def _prune_rate_limits(now):
    """Drop expired local buckets and bound memory under high-cardinality traffic."""
    for key, bucket in list(_requests.items()):
        while bucket and now - bucket[0] > RATE_WINDOW:
            bucket.popleft()
        if not bucket:
            _requests.pop(key, None)
    if len(_requests) > MAX_TRACKED_CLIENTS:
        oldest = sorted(_requests, key=lambda key: _requests[key][0] if _requests[key] else now)
        for key in oldest[:len(_requests) - MAX_TRACKED_CLIENTS]:
            _requests.pop(key, None)


def _check_rate_limit(client_address):
    """Use Redis when configured; fail closed if shared limiting is unavailable."""
    bucket_key = _client_bucket_key(client_address)
    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            return _redis_rate_limit(redis_client, bucket_key)
        except Exception as exc:
            raise RuntimeError("Shared rate limiter is unavailable") from exc

    now = time.monotonic()
    with _rate_limit_lock:
        _prune_rate_limits(now)
        if bucket_key not in _requests and len(_requests) >= MAX_TRACKED_CLIENTS:
            raise RuntimeError("Local rate limiter is at capacity")
        bucket = _requests[bucket_key]
        if len(bucket) >= RATE_LIMIT:
            return False
        bucket.append(now)
        return True


class NavCoreHandler(SimpleHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        request_id = getattr(self, "_request_id", None)
        if request_id:
            self.send_header("X-Request-ID", request_id)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "geolocation=(self)")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        super().end_headers()

    def _is_private_path(self):
        path = unquote(urlsplit(self.path).path)
        return any(part.startswith(".") for part in path.split("/") if part)

    def _observe_request(self, handler):
        self._request_id = uuid.uuid4().hex
        self._request_started = time.monotonic()
        self._response_status = 500
        try:
            handler()
        finally:
            event = {
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "event": "http_request",
                "request_id": self._request_id,
                "method": self.command,
                "path": urlsplit(self.path).path,
                "status": self._response_status,
                "duration_ms": round((time.monotonic() - self._request_started) * 1000, 2),
            }
            print(json.dumps(event, separators=(",", ":")), flush=True)

    def send_response(self, code, message=None):
        self._response_status = code
        super().send_response(code, message)

    def do_GET(self):
        self._observe_request(self._do_get)

    def _do_get(self):
        if self._is_private_path():
            self.send_error(404)
            return
        if urlsplit(self.path).path == "/healthz":
            self._json(200, {
                "status": "ok",
                "ai_configured": bool(os.environ.get("OPENAI_API_KEY")),
                "rate_limit_backend": "redis" if REDIS_URL else "memory",
            })
            return
        if urlsplit(self.path).path == "/readyz":
            if REDIS_URL:
                try:
                    _get_redis_client().ping()
                except Exception:
                    self._json(503, {"status": "not_ready", "reason": "shared_rate_limiter_unavailable"})
                    return
            self._json(200, {"status": "ready"})
            return
        super().do_GET()

    def do_HEAD(self):
        self._observe_request(self._do_head)

    def _do_head(self):
        if self._is_private_path():
            self.send_error(404)
            return
        super().do_HEAD()

    def do_POST(self):
        self._observe_request(self._do_post)

    def _do_post(self):
        if urlsplit(self.path).path != "/api/assistant":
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

        try:
            client_address = _effective_client_address(
                self.client_address[0],
                self.headers.get("X-Forwarded-For"),
                TRUST_PROXY,
            )
            allowed = _check_rate_limit(client_address)
        except RuntimeError:
            self._json(503, {"error": "Assistant protection is temporarily unavailable. Try again shortly."})
            return
        if not allowed:
            self._json(429, {"error": "Too many assistant requests. Try again shortly."})
            return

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
        # Request metadata is emitted once by _observe_request as structured JSON.
        # Avoid the default formatter, which includes unstructured client details.
        return


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "127.0.0.1")
    print("NavCore server: http://%s:%d/navcore.html" % (host, port))
    ThreadingHTTPServer((host, port), NavCoreHandler).serve_forever()
