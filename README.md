# ADS-B Monitor

A Windows 11 graphical air-traffic monitor. The map is the main workspace: live map tiles, aircraft markers, a movable circular monitoring zone, editable civil-airline groups and Windows notifications.

## Features
- Online OpenStreetMap map with pan and zoom.
- Live aircraft positions from the currently configured aircraft data provider.
- Map displays civil airline flights matching enabled groups and located inside the monitoring circle.
- Click the map to move the zone centre; drag the zone marker to reposition it.
- Set zone radius and coordinates in the sidebar.
- Create, edit, enable/disable and delete groups of civil airlines using three-character ICAO airline designators (e.g. KLM, DLH, AFR).
- Click an aircraft for callsign, group, country, altitude, speed, heading and distance from the zone centre.
- Windows tray notification on entry to the zone, with re-alert after the aircraft leaves and later re-enters.
- SQLite event history and JSON settings stored in %APPDATA%\ADS-B Monitor.

This application is designed for civil airline traffic. It does not provide military-aircraft watchlists, military platform classification, or targeted tracking of military aircraft. A callsign prefix is a heuristic airline match and is not authoritative aircraft identification.

## Data providers and limitations
- Aircraft state vectors: currently OpenSky Network API. This is not yet a Flightradar24 integration. FR24 provides a separate paid API with bearer-token authentication and credit-based billing; access requires a separate API subscription, not a standard Flightradar24 website plan. Check its current API terms and permitted use before connecting it.
- Map tiles: OpenStreetMap standard tile service. Online connectivity is required. Leaflet JavaScript/CSS are bundled into the installer, so map rendering does not depend on an external CDN. Follow the tile usage policy; do not bulk-download or prefetch tiles.
- ADS-B coverage is incomplete. Some flights may have no position, callsign or airline prefix and will not be matched.
- Polling interval is configurable from 5 to 300 seconds. A shorter interval increases requests and may hit provider rate limits or incur additional API charges.
- This is an initial graphical release, not a feature-complete replacement for commercial flight-tracking services.

## Run from source
Python 3.11+:
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

## Build
GitHub Actions is manual-only. Open **Actions → Build Windows installer → Run workflow**. Normal commits do not start a build. The artifact includes:
- `ADS-B-Monitor-Setup.exe` — Windows installer only.

The first launch needs an internet connection for map tiles and live aircraft data.
