# NavCore GPS

A lightweight GPS navigation web application using OpenStreetMap data, browser geolocation, OSRM routing, and an optional server-backed AI assistant.

## Features

- **GPS tracking controls** — Pause and resume browser geolocation; permission remains controlled by the browser.
- **Route alternatives** — Request up to three OSRM driving routes, compare distance and ETA, and choose one.
- **Off-route recovery** — GPS navigation detects significant deviation and requests a fresh route with a cooldown.
- **Offline app shell** — Service Worker caches the app shell and supported static assets.
- **Opt-in map tile cache** — Caches viewed tiles from a same-origin self-hosted `/tiles/{z}/{x}/{y}.png` endpoint, capped at 300 entries. No bulk prefetching.
- **Secure AI backend** — Optional same-origin `/api/assistant` endpoint; provider credentials stay on the server.
- **Automated checks** — Python unit tests, Node.js GPS/routing tests, and HTML/JavaScript syntax validation.

## Quick Start

Python 3.9+ is required. Start the included server (rather than Python's static-only server) so the AI endpoint and service worker are available:

```bash
python3 server.py
# Visit http://localhost:8080/navcore.html
```

For another device or a public deployment, use HTTPS and deploy behind a production web server/reverse proxy. The included server binds to 127.0.0.1 and is intended for local development.

## Optional AI Configuration

Set the provider key only in the server environment. Never place it in `navcore.html`, browser storage, source control, or a client-side configuration file.

```bash
export OPENAI_API_KEY="your-server-side-key"
export OPENAI_MODEL="gpt-4.1-mini"  # optional
python3 server.py
```

The assistant endpoint applies an 8 KB request-body limit, a 2,000-character message limit, a per-IP in-memory rate limit, and a provider timeout. Configure stronger shared rate limiting, authentication, monitoring, and TLS at the deployment layer before exposing the service publicly. If no key is configured, the UI falls back to its built-in rule-based helper.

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

- Map tiles: CARTO, OpenStreetMap, Esri, and OpenTopoMap.
- Routing: public OSRM endpoint.
- Search and reverse geocoding: Nominatim.
- Weather: Open-Meteo.
- AI: OpenAI Responses API when configured on the server.

Public services have independent availability and rate limits. Use a production provider/service plan for high-volume traffic, and respect each service's usage policy.

## Browser Support

Modern Chrome, Edge, Firefox, and Safari. Service Workers and geolocation require a secure context. Map rendering also depends on the Leaflet CDN unless that asset has already been cached.

## License

Apache License 2.0. See [LICENSE](LICENSE).
