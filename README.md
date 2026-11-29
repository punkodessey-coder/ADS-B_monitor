# ADS-B Monitor

Windows 11 desktop application for monitoring civil airline traffic in a user-defined geographic area.

## Current scope
- Create named groups of civil airline operators using three-character ICAO airline designators.
- Enable/disable groups independently.
- Define a circular monitoring zone by latitude, longitude and radius.
- Poll the OpenSky Network state-vector API and show matching flights inside the zone.
- Windows tray notifications on zone entry; one notification per entry, with re-alert after the aircraft leaves and re-enters.
- Local JSON settings and SQLite event history.

This project does not provide military-aircraft watchlists, military platform classification, or targeted tracking of military aircraft. Airline-prefix matching is intended for civil airline traffic and is not a guarantee of aircraft identity.

## Data source
The initial adapter uses the OpenSky Network REST API. It is not a Flightradar24 integration. Flightradar24 data requires an authorized API/product and compliance with its current terms; unofficial scraping is not included.

## Run from source
1. Install Python 3.11 or newer.
2. `py -m venv .venv`
3. Activate the environment.
4. `python -m pip install -r requirements.txt`
5. `python main.py`

## Build
GitHub Actions is configured for manual builds only:
1. Open **Actions**.
2. Select **Build Windows installer**.
3. Click **Run workflow**.
4. Download the `ADS-B-Monitor-Windows` artifact.

The artifact contains `ADS-B-Monitor-Setup.exe` and `ADS-B-Monitor-Portable.zip`. Normal commits do not start a build; the workflow listens only for `workflow_dispatch`.

## Notes
- OpenSky availability, update frequency and rate limits depend on its service and account policy. Default polling interval is 60 seconds.
- Position availability is not guaranteed for every aircraft.
- Coordinates are decimal degrees; radius is in kilometres.
- Settings and event history are stored under the current user's AppData directory.
