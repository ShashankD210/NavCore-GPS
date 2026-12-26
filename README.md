# NavCore GPS

A lightweight, single-file GPS navigation web application using OpenStreetMap data, public routing services, browser geolocation, and a built-in rule-based navigation helper.

## Features

- **Free routing** — OSRM public routing by default; no API key required.
- **Turn-by-turn directions** — Road routes and maneuver instructions from OSRM.
- **Live GPS tracking** — Browser geolocation, speed, and reported accuracy.
- **Location lookup** — Reverse geocoding with Nominatim.
- **Weather** — Current conditions from Open-Meteo when online.
- **Navigation modes** — Route simulation and GPS-based progress tracking.
- **Map layers** — Dark, Standard, Satellite, and Terrain.
- **Destination search** — Nominatim search suggestions.
- **Built-in navigation helper** — Rule-based answers for common navigation questions; it is not a connected LLM service.
- **Optional routing upgrade** — OpenRouteService credentials can be configured locally in browser storage.

## Files

| File | Description |
|------|-------------|
| `navcore.html` | Single-file application containing the UI, map, routing, GPS, and navigation helper. |
| `navcore-documentation.docx` | Project documentation. |
| `install.sh` | Linux / macOS install & run script. |
| `install.bat` | Windows Command Prompt install & run script. |
| `install.ps1` | Windows PowerShell install & run script. |
| `validate.py` | HTML structure, duplicate-ID, and JavaScript syntax checks. |

## Quick Start

Open `navcore.html` in a modern browser, or serve the folder over localhost:

```bash
python3 -m http.server 8080
# Visit http://localhost:8080/navcore.html
```

For GPS access on other devices or non-localhost deployments, serve the app over HTTPS.

## Validation

Python 3 is sufficient for the repository checks. Node.js is optional but enables JavaScript syntax validation.

```bash
python3 validate.py
```

The same validation runs automatically on pushes and pull requests through GitHub Actions.

## Usage

1. Allow location access when prompted.
2. Search for a destination or tap the map to place a pin.
3. Select **Route** and calculate directions.
4. Start navigation to use route simulation, or switch to GPS navigation for live position-based progress.
5. Use the map controls to change map layers.

## Network and Offline Limitations

NavCore is **not a fully offline navigation application or an installable PWA yet**. Previously viewed map tiles may be available from the browser cache, but tile availability is not guaranteed. GPS tracking can continue while offline if the browser and device provide location updates; destination search, routing, reverse geocoding, and weather require network access. Plan and inspect the route while online.

## Data Sources and Third-Party Services

- Map tiles: CARTO, OpenStreetMap, Esri, and OpenTopoMap.
- Routing: OSRM; optional OpenRouteService routing.
- Search and reverse geocoding: Nominatim.
- Weather: Open-Meteo.
- Location fallback: ipapi.co when browser geolocation is unavailable.

These public services have their own availability, usage policies, and rate limits. Avoid high-volume automated requests.

## Browser Support

Modern Chrome, Edge, Firefox, and Safari. Geolocation requires HTTPS except on localhost and may be restricted by browser permissions or device settings.

## License

Apache License 2.0. See [LICENSE](LICENSE).
