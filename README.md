# NavCore GPS

A lightweight GPS navigation web application using OpenStreetMap data, browser geolocation, OSRM routing, and an optional server-backed AI assistant.

## Features

- **GPS tracking controls** — Pause and resume browser geolocation; permission remains controlled by the browser.
- **Route alternatives** — Request up to three OSRM driving routes, compare distance and ETA, and choose one.
- **Off-route recovery** — GPS navigation detects significant deviation and requests a fresh route with a cooldown.
- **Offline app shell** — Service Worker caches the app shell and supported static assets.
- **Opt-in map tile cache** — Caches viewed tiles from a same-origin self-hosted `/tiles/{z}/{x}/{y}.png` endpoint, capped at 300 entries. No bulk prefetching.
- **Secure AI backend** — Optional same-origin `/api/assistant` endpoint; provider credentials stay on the server.
- **Automated checks** — Python unit tests, Node.js GPS/routing tests, HTML/JavaScript syntax validation, Docker build checks, and CodeQL analysis.

## Quick Start

Python 3.9+ is required. Start the included server (rather than Python's static-only server) so the AI endpoint and service worker are available:

```bash
python3 server.py
# Visit http://localhost:8080/navcore.html
```

The local server binds to `127.0.0.1` by default. Set `HOST=0.0.0.0` only inside a container or behind a trusted reverse proxy; do not expose this development server directly to the public internet.

## Environment and random secrets

Copy `.env.example` to `.env` for local configuration. Generate a cryptographically random NavCore rate-limit privacy secret with:

```bash
python3 generate_secret.py
```

Copy the printed value into `NAVCORE_RATE_LIMIT_SECRET` in your local `.env`. This secret is generated using Python's `secrets` module and is used to HMAC client identifiers before they are held in the in-memory rate limiter. It is **not** an OpenAI API key and cannot authenticate with OpenAI.

A valid OpenAI API key must be issued by OpenAI. A random string cannot be used as a provider credential. Set that real key only in the server environment as `OPENAI_API_KEY`; never put it in `navcore.html`, browser storage, source control, or a client-side configuration file. The repository intentionally contains no live key.

For a shell session, export the variables before starting the server:

```bash
export NAVCORE_RATE_LIMIT_SECRET="paste-generated-secret-here"
export OPENAI_API_KEY="your-provider-issued-key"
export OPENAI_MODEL="gpt-4.1-mini"  # optional
python3 server.py
```

If no provider key is configured, the AI endpoint returns a clear `503` and the UI falls back to its built-in rule-based helper. The `/healthz` endpoint reports basic process health and whether AI is configured; it never returns secret values.

## Container setup

Build and run the local container:

```bash
docker build -t navcore-gps .
docker run --rm -p 8080:8080 --env-file .env navcore-gps
```

The image runs as a non-root user and exposes port 8080. Provide `.env` locally; it is ignored by Git. For public use, terminate TLS at a reverse proxy, use shared rate limiting/authentication, set resource limits, and prefer a production-grade application server. The included standard-library server is intended for development and private testing, not high-volume public hosting.

## Production deployment with automatic HTTPS

For a public deployment, use the included Docker Compose stack with Caddy as the only published service. Caddy obtains and renews HTTPS certificates automatically; the application container stays on a private Docker network and is not published directly to the internet.

1. Point a DNS A/AAAA record for your domain at the deployment host.
2. Copy `.env.example` to `.env`, set `NAVCORE_DOMAIN` to your real domain, and generate `NAVCORE_RATE_LIMIT_SECRET` with `python3 generate_secret.py`.
3. Add a real provider-issued `OPENAI_API_KEY` only if the AI assistant is needed. Keep `.env` private and out of source control.
4. Run `docker compose up --build -d`.
5. Confirm `https://YOUR_DOMAIN/healthz` responds with `status: ok`.

Ports 80 and 443 must be reachable for certificate issuance and HTTPS. Persist the Caddy data/config volumes so certificates survive container replacement. Do not use the example domain. If running behind another load balancer, configure that edge to terminate TLS and preserve the real client IP securely.

Caddy adds HSTS and baseline security headers, caps assistant request bodies at the edge, and forwards to the private app service. The application also enforces its own body limit and connection timeout. In Compose, `NAVCORE_TRUST_PROXY=true` is set only for the private app service: Caddy overwrites `X-Forwarded-For` with the actual TCP peer address, and the app accepts a single forwarded IP only when the connecting peer is private. Do not enable this setting if clients can connect directly to the application or if the proxy does not sanitize the header. This ensures separate internet clients do not all share Caddy's rate-limit bucket and prevents direct clients from spoofing the forwarded address.

The in-process rate limiter remains a process-local safety net, not a distributed abuse-control system; add a managed WAF/API gateway or Redis-backed shared rate limiter before multi-instance or high-traffic deployment. Enable authentication before exposing the assistant to untrusted users if the app is not intended to be public. Compose also applies memory, CPU, and process-count limits to both services; tune these to the host and expected workload.

The Docker Compose configuration runs the app read-only, as a non-root user, with dropped Linux capabilities and no-new-privileges. Keep Docker and the host OS patched, back up Caddy volumes, and monitor container health and provider usage.

## Optional AI Configuration

The assistant endpoint applies an 8 KB request-body limit, a 2,000-character message limit, bounded per-client in-memory rate-limit state, a provider timeout, and a 1 MB provider-response limit. Client IPs are HMACed in memory rather than stored as raw addresses. The built-in limiter is process-local; use a shared gateway or Redis-backed limiter for multi-worker production deployments.

## Offline Maps and Tile Caching

NavCore registers `sw.js` on secure origins (HTTPS or localhost). The app shell and selected third-party static assets can be cached. Map tile caching is **off by default** and must be enabled in Settings. The Service Worker only caches same-origin tile requests under `/tiles/{z}/{x}/{y}.png`, only as they are viewed, and caps the cache at 300 entries; users can clear it from Settings. Point the map layer at a self-hosted or contractually licensed tile endpoint using that path pattern to enable offline tile reuse.

This is best-effort offline support, not a downloadable offline map package. Public tile providers have different licensing and caching rules, and some explicitly prohibit offline use or real-time navigation. NavCore therefore does not cache public tile hosts by default. OpenStreetMap's standard tile service prohibits offline use; CARTO's basemap terms restrict real-time turn-by-turn navigation and limit end-user cache retention. Use self-hosted tiles or a provider whose licence explicitly permits both this navigation use and client-side caching. Do not bulk-download tiles. Cached tiles can be evicted, and search, routing, reverse geocoding, and weather still need a network connection.

GPS may continue offline if the device and browser provide location updates. Geolocation requires HTTPS except on localhost and can be paused in NavCore or revoked through browser site permissions.

## Tests and Validation

Python 3 and Node.js 22+:

```bash
python3 -m unittest discover -s tests -v
node --test tests/*.test.js
python3 validate.py
```

GitHub Actions runs these checks for pushes and pull requests.

## Data Sources and Usage

- Map tiles: OpenStreetMap, Esri, and OpenTopoMap; use only providers whose terms permit the intended navigation use.
- Routing: public OSRM endpoint.
- Search and reverse geocoding: Nominatim.
- Weather: Open-Meteo.
- AI: OpenAI Responses API when configured on the server.

Public services have independent availability and rate limits. Use a production provider/service plan for high-volume traffic, and respect each service's usage policy.

## Browser Support

Modern Chrome, Edge, Firefox, and Safari. Service Workers and geolocation require a secure context. Map rendering also depends on the Leaflet CDN unless that asset has already been cached.

## License

Apache License 2.0. See [LICENSE](LICENSE).
