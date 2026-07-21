# NavCore GPS

A free, offline-capable GPS navigation web application with turn-by-turn directions, real-time GPS tracking, and an AI assistant.

## Features

- **Free Routing** — No API key required. Uses OpenStreetMap data via OSRM.
- **Turn-by-turn navigation** — Real road directions with step-by-step instructions.
- **Live GPS tracking** — Real-time location, speed, and accuracy on the map.
- **Current location display** — Shows coordinates and place name in the header via reverse geocoding.
- **Weather conditions** — Live weather icon, temperature, humidity, wind, and precipitation probability for current location.
- **GPS navigation mode** — Switch from simulation to real GPS-based turn-by-turn navigation.
- **Offline-ready** — Cached map tiles work without internet. GPS continues offline.
- **AI Assistant** — Built-in navigation intelligence. Optional Claude AI with API key.
- **Multiple map layers** — Dark, Standard, Satellite, and Terrain views.
- **Destination search** — Nominatim-powered search with autocomplete suggestions.
- **Responsive design** — Mobile-first PWA-ready interface.

## Files

| File | Description |
|------|-------------|
| `navcore.html` | **Single-file release (v4.0).** Contains all features: routing, GPS, AI assistant, settings, and accessibility fixes. |
| `navcore-documentation.docx` | Project documentation. |
| `install.sh` | Linux / macOS install & run script. |
| `install.bat` | Windows (Command Prompt) install & run script. |
| `install.ps1` | Windows (PowerShell) install & run script. |
| `validate.py` | HTML/JS validation script. |

## Quick Start

### Recommended: Single File

Open `navcore.html` directly in a modern web browser. This unified file contains all features and requires no additional dependencies.

```bash
# Option 1: Open directly
open navcore.html

# Option 2: Serve via local HTTP server
python3 -m http.server 8080
# Then visit http://localhost:8080/navcore.html
```

### Install Scripts

Platform-specific install scripts are provided for easy setup:

| Platform | Script | Usage |
|----------|--------|-------|
| Linux / macOS | `install.sh` | `chmod +x install.sh && ./install.sh` |
| Windows (CMD) | `install.bat` | Double-click or run from Command Prompt |
| Windows (PowerShell) | `install.ps1` | Right-click → Run with PowerShell |

The scripts will:
1. Check that `navcore.html` is present
2. Verify Python or Node.js is installed
3. Run basic validation on the file
4. Start a local HTTP server and open the app in your browser

### Validation

To validate the HTML/JS files for common issues:

```bash
python3 validate.py
```

## Usage

1. **Allow location access** when prompted for GPS tracking.
2. **Current location** — The header shows your live coordinates, place name, and weather conditions as you move.
3. **Search** for a destination in the search bar, or tap the map to drop a pin.
4. **Route** — Tap "Route" to enter destination mode, then "Get Directions" to calculate a route via free OSRM routing.
5. **Navigate** — Tap "Go" to start turn-by-turn navigation simulation.
6. **GPS Navigation** — During navigation, tap **🛰️ GPS Nav** to switch to real GPS-based navigation mode.
7. **AI Assistant** — Tap "Ask AI" for context-aware navigation help.
8. **Map layers** — Tap the layer button (⊞) to switch between Dark / Standard / Satellite / Terrain.

## APIs & Data Sources

- **Map tiles** — CARTO, OpenStreetMap, Esri, OpenTopoMap
- **Routing** — OSRM (Open Source Routing Machine) — free, no key needed
- **Search** — Nominatim (OpenStreetMap) — free, no key needed
- **Weather** — Open-Meteo API — free, no key needed
- **Optional upgrades**:
  - OpenRouteService API key for enhanced routing
  - Anthropic API key for full Claude AI

## Browser Support

- Chrome, Edge, Firefox, Safari (desktop + mobile)
- Requires HTTPS for geolocation API (except localhost)
- Offline mode requires prior tile cache

## License

Open source — free to use and modify.
