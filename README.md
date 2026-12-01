# ADS-B Monitor

A Windows 11 graphical air-traffic monitor. The map is the main workspace: live map tiles, aircraft markers, a movable circular monitoring zone, editable aircraft groups and Windows notifications.

## Features
- Online OpenStreetMap map with pan and zoom.
- Live aircraft positions from the ADSB.fi community ADS-B API.
- Map displays ADS-B aircraft matching enabled callsign-prefix groups and located inside the monitoring circle. Records are shown according to the provider's published feed; identification is not guaranteed.
- Click the map to move the zone centre; drag the zone marker to reposition it.
- Set zone radius and coordinates in the sidebar.
- Create, edit, enable/disable and delete aircraft groups using callsign prefixes 2–12 characters long (e.g. KLM, DLH, NATO, AWACS).
- Click an aircraft for callsign, group, operator (when available), altitude, speed, heading and distance from the zone centre.
- Windows tray notification on entry to the zone, with re-alert after the aircraft leaves and later re-enters.
- SQLite event history and JSON settings stored in %APPDATA%\ADS-B Monitor.

Groups match the beginning of an ADS-B callsign using the configured prefix (2–12 characters). This can match airline or other known callsign prefixes, but it is only a heuristic: callsigns may be missing, changed, shared or withheld, and it does not identify aircraft type or operator authoritatively.

## Data providers and limitations
- Aircraft state vectors: ADSB.fi public community API (`opendata.adsb.fi`), using its documented v3 geographic endpoint and readsb-compatible live position records. This is not Flightradar24 data and does not guarantee complete coverage.
- Map tiles: OpenStreetMap standard tile service. Online connectivity is required. Leaflet JavaScript/CSS are bundled into the installer, so map rendering does not depend on an external CDN. Follow the tile usage policy; do not bulk-download or prefetch tiles.
- ADS-B coverage is incomplete. Some aircraft may have no position or callsign and will not be matched.
- Polling interval is configurable from 5 to 300 seconds. ADSB.fi public endpoints support up to 1 request/second; the app minimum is 5 seconds to avoid excessive polling. The public v3 point query is limited to 250 NM (~463 km) per request. If the monitoring circle is larger, the app warns that the outer part is beyond the source query range.
- This is an initial graphical release, not a feature-complete replacement for commercial flight-tracking services.

## Data attribution and use
Flight data: ADSB.fi community network. The public API is intended for personal, non-commercial use. This application does not connect to Flightradar24 and does not scrape its website.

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
