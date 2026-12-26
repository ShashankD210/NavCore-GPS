# NavCore GPS

A lightweight GPS navigation web application using OpenStreetMap data, browser geolocation, OSRM routing, and an optional server-backed AI assistant. The backend uses Starlette ASGI served by Uvicorn.

## Features

- **GPS tracking controls** — Pause and resume browser geolocation; permission remains controlled by the browser.
- **Route alternatives** — Request up to three OSRM driving routes, compare distance and ETA, and choose one.
- **Off-route recovery** — GPS navigation detects significant deviation and requests a fresh route with a cooldown.
- **Offline app shell** — Service Worker caches the app shell and supported static assets.
- **Opt-in map tile cache** — Caches viewed tiles from a same-origin self-hosted `/tiles/{z}/{x}/{y}.png` endpoint, capped at 300 entries. No bulk prefetching.
- **Secure AI backend** — Optional same-origin `/api/assistant` endpoint; provider credentials stay on the server.
- **Shared rate limiting** — Optional Redis fixed-window counters for consistent assistant limits across app replicas; in-memory limiting remains the local default.
- **AI daily usage guard** — Optional daily request ceiling, shared through Redis across replicas or enforced per process for local development.
- **Automated checks** — Python unit tests, Node.js GPS/routing tests, HTML/JavaScript syntax validation, Docker build checks, and CodeQL analysis.

## Quick Start

Python 3.9+ is required. Start the included Uvicorn-powered ASGI server (rather than a static-only file server) so the AI endpoint and service worker are available:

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

Copy the printed value into `NAVCORE_RATE_LIMIT_SECRET`. This secret HMACs client identifiers in memory; it is not an OpenAI API key.

A valid OpenAI API key must be issued by OpenAI. Set it only in the server environment as `OPENAI_API_KEY`; never put it in browser code, browser storage, or source control. If no provider key is configured, the AI endpoint returns a clear `503`.

## Production environment preflight

Before starting the public Compose deployment, validate the local `.env` file without printing its values:

```bash
python3 scripts/preflight.py --env-file .env
chmod 600 .env
```

The check rejects placeholder domains and secrets, verifies Redis URL/password consistency when Redis is enabled, and enforces restrictive `.env` file permissions. It does not contact external services or prove that DNS, TLS, provider credentials, or the host firewall are correctly configured.

## Container setup

Build and run the local container:

```bash
docker build -t navcore-gps .
docker run --rm -p 8080:8080 --env-file .env navcore-gps
```

The image runs as a non-root user and installs the Starlette/Uvicorn ASGI runtime plus the Redis client dependency. Redis is not required for local development; without `REDIS_URL`, the server uses its bounded in-process limiter.

## Production deployment with automatic HTTPS

For public deployment, use the included Docker Compose stack with Caddy as the only published service. Caddy obtains and renews HTTPS certificates automatically; the app and optional Redis remain on a private Docker network.

1. Point a DNS A/AAAA record for your domain at the deployment host.
2. Copy `.env.example` to `.env`, set `NAVCORE_DOMAIN`, and generate `NAVCORE_RATE_LIMIT_SECRET`.
3. Add a real provider-issued `OPENAI_API_KEY` only if AI is needed.
4. Run `docker compose up --build -d`.
5. Confirm `https://YOUR_DOMAIN/healthz` responds with `status: ok`.

Ports 80 and 443 must be reachable for certificate issuance and HTTPS. Persist Caddy volumes and keep `.env` private. Do not use the example domain.

### Optional shared Redis rate limiting

For multi-instance deployments, enable the bundled Redis service. Generate a long random password and put it in `REDIS_PASSWORD` in `.env`. Set `REDIS_URL` to the matching authenticated URL, for example `redis://:YOUR_REDIS_PASSWORD@redis:6379/0` (URL-encode special characters in the password). Then start the profile:

```bash
docker compose --profile redis up --build -d
```

Redis is not published to the host; it is reachable only on the private Compose network, requires authentication, persists its data, and has memory/CPU/process limits. Do not use an empty or example password. The app uses an atomic Redis counter with a 60-second expiry; all replicas sharing the same Redis instance enforce the same limit. If Redis is configured but unavailable, assistant requests fail closed with HTTP 503 rather than silently switching to weaker per-process limits. The `/readyz` endpoint and app health check also report the unavailable dependency. Leave `REDIS_URL` empty to use the local in-memory limiter.

The rate limiter is not user authentication. For public consumer access, add an identity provider or authenticated API gateway with per-user quotas and abuse controls before enabling expensive AI features. Do not put a shared bearer secret in browser JavaScript.

Set `NAVCORE_AI_DAILY_REQUEST_LIMIT` to a positive integer to cap assistant-provider attempts per UTC day (for example, `250`); `0` disables the ceiling. With Redis configured, the counter is atomic and shared across app replicas, and the endpoint fails closed with HTTP 503 if that shared budget cannot be checked. Without Redis, the limit is process-local and is not a reliable global cap for multi-replica deployments. This is a request-count guard, not a currency-denominated billing limit: configure provider-side budgets and alerts separately. It does not provide per-user quotas until requests are authenticated and associated with verified user identities.

Caddy adds HSTS and baseline security headers, caps assistant request bodies at the edge, and proxies to the private app service. It overwrites X-Forwarded-For with the actual TCP peer address; the app trusts a single forwarded IP only when NAVCORE_TRUST_PROXY is enabled and its direct peer is private. This is enabled only in the Compose app service, which is not published to the host. Do not enable proxy trust for a directly reachable app or an edge proxy that does not sanitize this header. The application enforces its own body limit and connection timeout. The Compose stack applies memory, CPU, and process-count limits; tune them to your host and workload. Keep Docker and the host OS patched, back up persistent volumes, and monitor container health and provider usage.

## Persistent volume backup and restore

The Compose stack stores TLS certificates/configuration and optional Redis state in named volumes. Back these up regularly and keep copies encrypted and off-host. The repository includes a helper that archives the configured volumes and writes a SHA-256 manifest:

```bash
python3 scripts/volume_backup.py backup --destination ./backups
```

The backup helper flushes Redis with `SAVE` when its service is running, pauses running containers that use the target volumes while the archives are copied, then resumes them. It creates a private timestamped directory under `./backups`. Backups contain sensitive Caddy certificate material and Redis state: restrict access, encrypt them before off-host transfer, and never commit them to Git.

To restore, first select and verify the intended backup directory. Restore is destructive: it stops the Compose stack and replaces the contents of the named volumes listed in the manifest. It requires an explicit confirmation flag:

```bash
python3 scripts/volume_backup.py restore ./backups/navcore-YYYYMMDDTHHMMSSZ --confirm-restore YES
docker compose up -d
```

The restore helper verifies each archive checksum and rejects unsafe archive paths and symlinks before stopping services. Test restores periodically on an isolated host/project before relying on these backups for disaster recovery.

### Encrypted backups with age

Install the `age` command on the Docker deployment host. Generate a dedicated identity and protect it separately from the backup destination:

```bash
sudo install -d -m 0700 /etc/navcore
sudo age-keygen -o /etc/navcore/age-identity.txt
sudo chmod 600 /etc/navcore/age-identity.txt
sudo age-keygen -y /etc/navcore/age-identity.txt
```

The last command prints the public recipient. Put that value in the host-only `AGE_RECIPIENT` environment variable; set `AGE_IDENTITY_FILE=/etc/navcore/age-identity.txt` for restores. Never commit or upload the private identity alongside the encrypted backups. Store a protected recovery copy separately.

Create an encrypted backup (the default retention is 30 days):

```bash
AGE_RECIPIENT=age1... python3 scripts/encrypted_volume_backup.py backup --destination /var/backups/navcore --retention-days 30
```

Restore decrypts into a temporary private directory, checks both ciphertext and plaintext SHA-256 digests, and then calls the existing safe restore validator:

```bash
AGE_IDENTITY_FILE=/etc/navcore/age-identity.txt python3 scripts/encrypted_volume_backup.py restore /var/backups/navcore/navcore-encrypted-YYYYMMDDTHHMMSSZ
```

After a successful restore, review the host's `.env` and start the stack with `docker compose up -d`. Keep the identity file available only to authorized restore operators. The encrypted wrapper uses the existing Docker volume backup helper and does not store plaintext archives in the final backup directory.

### Host scheduling and failure alerts

The repository includes systemd unit templates in `deploy/systemd/`. Install the repository at `/opt/navcore` (or adjust the paths in the units), install `age`, and create `/etc/navcore/backup.env` readable only by root:

```ini
AGE_RECIPIENT=age1...
AGE_IDENTITY_FILE=/etc/navcore/age-identity.txt
```

Then install the service, timer, and alert unit:

```bash
sudo install -d -m 0700 /etc/navcore /var/backups/navcore
sudo install -m 0644 deploy/systemd/navcore-backup.service /etc/systemd/system/
sudo install -m 0644 deploy/systemd/navcore-backup.timer /etc/systemd/system/
sudo install -m 0644 'deploy/systemd/navcore-backup-alert@.service' /etc/systemd/system/
sudo chmod 600 /etc/navcore/backup.env
sudo systemctl daemon-reload
sudo systemctl enable --now navcore-backup.timer
sudo systemctl list-timers navcore-backup.timer
```

The service runs daily at 02:30 host-local time with up to 15 minutes of randomized delay. It runs as root so it can access the Docker daemon and named volumes; restrict host access accordingly. Install an executable at `/usr/local/sbin/navcore-backup-alert` to deliver failure notifications to the monitoring channel you choose. The alert unit passes the failed unit name as its argument. A sample contract is documented in `deploy/systemd/README.md`.

#### Optional Amazon S3 off-site copy

The encrypted backup helper can upload the completed age-encrypted directory to S3 after local creation. Install and configure AWS CLI on the host using an instance/task role or another short-lived credential mechanism with least-privilege access to one dedicated bucket/prefix. Do not put AWS access keys in this repository or in the backup manifest.

Set `BACKUP_S3_URI=s3://your-private-bucket/navcore` in the root-only `/etc/navcore/backup.env`. The upload uses S3 server-side AES256 encryption in addition to age client-side encryption, then checks that every uploaded object's remote size matches its local encrypted file. It uploads only the encrypted directory, never the temporary plaintext archives. The S3 upload is optional; omit the variable to use local encrypted backups only.

The timer invokes the helper with its environment, so no unit change is needed. After setting the variable, run a manual backup and verify the resulting objects in the bucket. Configure a bucket lifecycle rule for the selected prefix (for example, transition/expire according to your recovery objectives), enable bucket versioning if appropriate, block public access, enforce TLS, and consider Object Lock if immutable retention is required. Size checks detect incomplete/missing objects but are not a substitute for an isolated decrypt-and-restore drill. AWS account, bucket, IAM role, lifecycle policy, and credentials must be provisioned by the operator.

This is a host-side deployment template, not an active schedule: it must be installed on the real Docker host and tested there. The repository does not have access to that host. S3 upload support is available but remains disabled until a private bucket and host IAM role are configured. For disaster recovery, keep an encrypted copy off-host and separately protect the age identity; run an isolated-host restore drill before treating the backup as production-ready.

## Operations, observability, and recovery

The application emits one-line JSON request events to stdout for GET, HEAD, and POST requests. Events include a generated request ID, method, URL path (without query parameters), response status, UTC timestamp, and duration. They deliberately omit client IP addresses, request bodies, authorization headers, and query strings. Responses include the matching `X-Request-ID` header so an operator can correlate a browser report with container logs. Compose uses Docker's rotating `local` log driver with a 10 MB size and five-file retention per service; forward logs to a protected centralized log service for longer retention and alerting.

Check `/healthz` for process health and `/readyz` for readiness, including the configured Redis dependency. Alert on repeated 5xx responses, 429 spikes, failed readiness checks, container restarts, and Redis memory pressure. Do not expose log aggregation or monitoring dashboards publicly without authentication.

Before public launch, put an authenticated identity-aware gateway (for example, an OIDC-capable gateway or managed access proxy) in front of the app and enforce per-user quotas there. The current assistant endpoint has abuse protection but no user authentication; the rate limiter is not an identity system. Keep provider keys in server-side secrets, restrict who can deploy or read them, and configure provider-side project budgets/usage notifications plus independent billing alerts. Provider budget notifications may not be a hard spending cap, so retain application-side quotas and monitor actual usage.

Back up persistent Caddy and Redis volumes using a tested host-level backup process. For Redis, use Redis persistence/AOF and periodically test restore into an isolated instance before relying on it for shared rate-limit state. Rate-limit data is ephemeral protection state, so after a restore expect counters to reflect the restored snapshot rather than an exact live count.

The backend is a Starlette ASGI application served by Uvicorn. The application preserves request-size limits, readiness semantics, proxy trust boundaries, request IDs, structured logs, and the existing same-origin routes. Keep Uvicorn updated and retain the reverse-proxy boundary; ASGI support does not replace identity-aware access controls, per-user quotas, or production monitoring.

## Optional AI Configuration

The assistant endpoint applies an 8 KB request-body limit, a 2,000-character message limit, rate limiting, a provider timeout, and a 1 MB provider-response limit. Client IPs are HMACed before rate-limit storage. Use Redis for shared limits across replicas; the local limiter is process-local.

## Offline Maps and Tile Caching

NavCore registers `sw.js` on secure origins (HTTPS or localhost). The app shell and selected third-party static assets can be cached. Map tile caching is **off by default** and must be enabled in Settings. The Service Worker only caches same-origin tile requests under `/tiles/{z}/{x}/{y}.png`, only as they are viewed, and caps the cache at 300 entries; users can clear it from Settings. Point the map layer at a self-hosted or contractually licensed tile endpoint using that path pattern to enable offline tile reuse.

This is best-effort offline support, not a downloadable offline map package. Public tile providers have different licensing and caching rules, and some prohibit offline use or real-time navigation. Use self-hosted tiles or a provider whose licence explicitly permits the intended navigation use and client-side caching. Do not bulk-download tiles. Search, routing, reverse geocoding, and weather still need a network connection.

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

## Security Reporting

Please use GitHub's private vulnerability reporting feature rather than public issues for security vulnerabilities. See [SECURITY.md](SECURITY.md) for reporting guidance and deployment security expectations.
