#!/usr/bin/env python3
"""NavCore ASGI application with bounded requests and optional OpenAI integration."""
import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import time
import threading
import uuid
from collections import defaultdict, deque
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request as URLRequest, urlopen

import anyio
import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
MAX_BODY = 8 * 1024
MAX_PROVIDER_RESPONSE = 1024 * 1024
RATE_WINDOW = 60
RATE_LIMIT = 10
AI_DAILY_REQUEST_LIMIT = max(0, int(os.environ.get("NAVCORE_AI_DAILY_REQUEST_LIMIT", "0")))
MAX_TRACKED_CLIENTS = 10_000
RATE_LIMIT_SECRET = os.environ.get("NAVCORE_RATE_LIMIT_SECRET") or secrets.token_hex(32)
REDIS_URL = os.environ.get("REDIS_URL", "").strip()
TRUST_PROXY = os.environ.get("NAVCORE_TRUST_PROXY", "").lower() in ("1", "true", "yes")
_requests = defaultdict(deque)
_redis_client = None
_redis_client_lock = threading.Lock()
_rate_limit_lock = threading.Lock()
_daily_budget_lock = threading.Lock()
_daily_budget_day = None
_daily_budget_count = 0

_REDIS_INCREMENT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return count
"""

_REDIS_DAILY_BUDGET_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
end
return count
"""


def _client_bucket_key(address):
    """Use a keyed digest so raw client IP addresses are not retained."""
    return hmac.new(RATE_LIMIT_SECRET.encode(), str(address).encode(), hashlib.sha256).hexdigest()


def _effective_client_address(peer_address, forwarded_for, trust_proxy=False):
    """Trust one forwarded IP only from a private reverse-proxy peer."""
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
    """Create a lazy Redis connection pool; Redis is optional."""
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
                    REDIS_URL, socket_connect_timeout=2, socket_timeout=2,
                    health_check_interval=30, decode_responses=True,
                )
    return _redis_client


def _redis_rate_limit(redis_client, bucket_key):
    count = redis_client.eval(
        _REDIS_INCREMENT_SCRIPT, 1, "navcore:assistant:rate:" + bucket_key, RATE_WINDOW
    )
    return int(count) <= RATE_LIMIT


def _redis_daily_budget(redis_client, limit, day_key, ttl):
    count = int(redis_client.eval(
        _REDIS_DAILY_BUDGET_SCRIPT, 1, "navcore:assistant:daily:" + day_key, limit, ttl
    ))
    return count <= limit


def _check_daily_budget():
    """Enforce an optional UTC-day AI request ceiling; Redis shares it across replicas."""
    global _daily_budget_day, _daily_budget_count
    if AI_DAILY_REQUEST_LIMIT <= 0:
        return True
    now = datetime.datetime.now(datetime.timezone.utc)
    day_key = now.strftime("%Y%m%d")
    next_day = (now + datetime.timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    ttl = max(1, int((next_day - now).total_seconds()) + 60)
    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            return _redis_daily_budget(redis_client, AI_DAILY_REQUEST_LIMIT, day_key, ttl)
        except Exception as exc:
            raise RuntimeError("Shared AI daily budget is unavailable") from exc
    with _daily_budget_lock:
        if _daily_budget_day != day_key:
            _daily_budget_day = day_key
            _daily_budget_count = 0
        if _daily_budget_count >= AI_DAILY_REQUEST_LIMIT:
            return False
        _daily_budget_count += 1
        return True


def _prune_rate_limits(now):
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
    # ASGI handlers run concurrently; protect the process-local fallback.
    with _rate_limit_lock:
        _prune_rate_limits(now)
        if bucket_key not in _requests and len(_requests) >= MAX_TRACKED_CLIENTS:
            raise RuntimeError("Local rate limiter is at capacity")
        bucket = _requests[bucket_key]
        if len(bucket) >= RATE_LIMIT:
            return False
        bucket.append(now)
        return True



async def healthz(request):
    return JSONResponse({
        "status": "ok",
        "ai_configured": bool(os.environ.get("OPENAI_API_KEY")),
        "rate_limit_backend": "redis" if REDIS_URL else "memory",
    })


async def readyz(request):
    if REDIS_URL:
        try:
            client = await anyio.to_thread.run_sync(_get_redis_client)
            await anyio.to_thread.run_sync(client.ping)
        except Exception:
            return JSONResponse(
                {"status": "not_ready", "reason": "shared_rate_limiter_unavailable"},
                status_code=503,
            )
    return JSONResponse({"status": "ready"})


def _call_openai(api_key, model, message):
    body = json.dumps({
        "model": model,
        "instructions": (
            "You are NavCore's navigation assistant. Give concise, safety-conscious "
            "navigation help. Do not claim to have live traffic, weather, GPS, or route "
            "data unless the user supplied it. Never encourage unsafe driving; tell users "
            "to stop safely before interacting."
        ),
        "input": message,
    }).encode()
    req = URLRequest(
        "https://api.openai.com/v1/responses", data=body,
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
        method="POST",
    )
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
    return answer[:6000]


async def assistant(request):
    if not request.headers.get("content-type", "").lower().startswith("application/json"):
        return JSONResponse({"error": "Content-Type must be application/json"}, status_code=415)
    length_header = request.headers.get("content-length")
    try:
        if length_header is None:
            raise ValueError
        length = int(length_header)
    except (TypeError, ValueError):
        return JSONResponse({"error": "A valid Content-Length header is required"}, status_code=400)
    if length < 1 or length > MAX_BODY:
        return JSONResponse({"error": "Request must be between 1 byte and 8 KB"}, status_code=413)

    peer = request.client.host if request.client else "unknown"
    address = _effective_client_address(peer, request.headers.get("x-forwarded-for"), TRUST_PROXY)
    try:
        allowed = await anyio.to_thread.run_sync(_check_rate_limit, address)
    except RuntimeError:
        return JSONResponse(
            {"error": "Assistant protection is temporarily unavailable. Try again shortly."},
            status_code=503,
        )
    if not allowed:
        return JSONResponse({"error": "Too many assistant requests. Try again shortly."}, status_code=429)

    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_BODY:
            return JSONResponse({"error": "Request body exceeds 8 KB"}, status_code=413)
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)
    message = payload.get("message", "") if isinstance(payload, dict) else ""
    if not isinstance(message, str) or not message.strip() or len(message) > 2000:
        return JSONResponse({"error": "Message must contain 1–2000 characters"}, status_code=400)

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return JSONResponse(
            {"error": "AI backend is not configured. Set OPENAI_API_KEY on the server."},
            status_code=503,
        )
    try:
        if not await anyio.to_thread.run_sync(_check_daily_budget):
            return JSONResponse(
                {"error": "The configured daily AI request budget has been reached."},
                status_code=429,
            )
    except RuntimeError:
        return JSONResponse(
            {"error": "AI usage protection is temporarily unavailable. Try again shortly."},
            status_code=503,
        )
    try:
        answer = await anyio.to_thread.run_sync(
            _call_openai, api_key, os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"), message.strip()
        )
        return JSONResponse({"answer": answer})
    except HTTPError as exc:
        return JSONResponse(
            {"error": "AI provider rejected the request (HTTP %s)." % exc.code}, status_code=502
        )
    except (URLError, TimeoutError, ValueError, json.JSONDecodeError):
        return JSONResponse({"error": "AI service is temporarily unavailable."}, status_code=502)


async def request_observability(request, call_next):
    request_id = uuid.uuid4().hex
    started = time.monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(self)"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        return response
    finally:
        event = {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "event": "http_request",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": status,
            "duration_ms": round((time.monotonic() - started) * 1000, 2),
        }
        print(json.dumps(event, separators=(",", ":")), flush=True)


async def reject_private_paths(request, call_next):
    if any(part.startswith(".") for part in request.url.path.split("/") if part):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return await call_next(request)


class WebAssetsOnly(StaticFiles):
    """Serve browser assets only; never expose source, deployment files, or docs."""
    ALLOWED_SUFFIXES = {".html", ".js", ".css", ".png", ".jpg", ".jpeg", ".svg",
                        ".ico", ".webp", ".woff", ".woff2"}

    async def get_response(self, path, scope):
        if Path(path).suffix.lower() not in self.ALLOWED_SUFFIXES:
            return JSONResponse({"detail": "Not found"}, status_code=404)
        return await super().get_response(path, scope)


async def home(request):
    from starlette.responses import RedirectResponse
    return RedirectResponse("/navcore.html", status_code=307)


routes = [
    Route("/", home, methods=["GET", "HEAD"]),
    Route("/healthz", healthz, methods=["GET", "HEAD"]),
    Route("/readyz", readyz, methods=["GET", "HEAD"]),
    Route("/api/assistant", assistant, methods=["POST"]),
    Mount("/", app=WebAssetsOnly(directory=str(ROOT), html=True), name="static"),
]
app = Starlette(
    debug=False,
    routes=routes,
    middleware=[
        Middleware(BaseHTTPMiddleware, dispatch=request_observability),
        Middleware(BaseHTTPMiddleware, dispatch=reject_private_paths),
    ],
)


if __name__ == "__main__":
    uvicorn.run(
        "server:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8080")),
        proxy_headers=False,
        server_header=False,
        date_header=False,
    )
