# ADS-B Monitor

A Windows 11 graphical air-traffic monitor. The map is the main workspace: live map tiles, aircraft markers, a movable circular monitoring zone, editable civil-airline groups and Windows notifications.

## Features
- Online OpenStreetMap map with pan and zoom.
- Live aircraft positions from the OpenSky Network REST API.
- Map displays civil airline flights matching enabled groups and located inside the monitoring circle.
- Click the map to move the zone centre; drag the zone marker to reposition it.
- Set zone radius and coordinates in the sidebar.
- Create, edit, enable/disable and delete groups of civil airlines using three-character ICAO airline designators (e.g. KLM, DLH, AFR).
- Click an aircraft for callsign, group, country, altitude, speed, heading and distance from the zone centre.
- Windows tray notification on entry to the zone, with re-alert after the aircraft leaves and later re-enters.
- SQLite event history and JSON settings stored in %APPDATA%\ADS-B Monitor.

This application is designed for civil airline traffic. It does not provide military-aircraft watchlists, military platform classification, or targeted tracking of military aircraft. A callsign prefix is a heuristic airline match and is not authoritative aircraft identification.

## Data providers and limitations
- Aircraft state vectors: OpenSky Network API. This is not a Flightradar24 integration. Access, rate limits, update cadence and coverage depend on OpenSky and may require an account or credentials as its policies evolve.
- Map tiles: OpenStreetMap standard tile service. Online connectivity is required. Follow the tile usage policy; do not bulk-download or prefetch tiles.
- ADS-B coverage is incomplete. Some flights may have no position, callsign or airline prefix and will not be matched.
- Polling defaults to 60 seconds; the app enforces a 30-second minimum to avoid excessive API requests.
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
- `ADS-B-Monitor-Setup.exe` — Windows installer.
- `ADS-B-Monitor-Portable.zip` — portable application directory.

The first launch needs an internet connection for map tiles and live aircraft data.
