from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import requests
from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QSpinBox, QSystemTrayIcon,
    QVBoxLayout, QWidget, QStyle, QListWidget, QAbstractItemView, QMenu,
    QSplitter, QGroupBox, QCheckBox
)
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings

APP_NAME = "ADS-B Monitor"
APP_VERSION = "0.4.0"
DEFAULT_POLL_SECONDS = 60
ADSB_FI_URL = "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{radius_nm}"
ADSB_FI_MAX_RADIUS_NM = 250
FEET_TO_METERS = 0.3048
KNOTS_TO_METERS_PER_SECOND = 0.514444


def app_dir() -> Path:
    p = Path(os.getenv("APPDATA", str(Path.home()))) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


DATA_DIR = app_dir()
CONFIG_PATH = DATA_DIR / "settings.json"
DB_PATH = DATA_DIR / "events.sqlite3"
LOG_PATH = DATA_DIR / "app.log"
logging.basicConfig(filename=LOG_PATH, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")


def resource_path(name: str) -> Path:
    """Resolve files both in a normal checkout and in a PyInstaller bundle."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    candidate = bundle_root / name
    if candidate.exists():
        return candidate
    return Path(__file__).resolve().parent / name


def default_config() -> dict[str, Any]:
    return {
        "zone": {"name": "Monitoring zone", "lat": 52.0, "lon": 5.0, "radius_km": 150},
        "groups": [{"name": "My airline group", "icao_prefixes": ["KLM"], "enabled": True}],
        "poll_seconds": DEFAULT_POLL_SECONDS,
        "map": {"lat": 52.0, "lon": 5.0, "zoom": 6},
    }


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return default_config()
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("groups"), list):
            raise ValueError("Invalid configuration")
        return data
    except Exception:
        return default_config()


def save_config(data: dict[str, Any]) -> None:
    CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(min(1.0, a)))


def normalize_prefixes(value: str) -> list[str]:
    codes = sorted({part.strip().upper() for part in value.replace(";", ",").split(",") if part.strip()})
    if any(len(code) != 3 or not code.isalnum() for code in codes):
        raise ValueError("Указывай трёхсимвольные ICAO-коды гражданских авиакомпаний через запятую.")
    return codes


class MapBridge(QObject):
    zoneChanged = Signal(float, float)
    mapReady = Signal()
    flightSelected = Signal(str)
    mapError = Signal(str)

    @Slot(float, float)
    def setZoneCenter(self, lat: float, lon: float) -> None:
        self.zoneChanged.emit(lat, lon)

    @Slot()
    def ready(self) -> None:
        self.mapReady.emit()

    @Slot(str)
    def selectFlight(self, icao24: str) -> None:
        self.flightSelected.emit(icao24)

    @Slot(str)
    def reportMapError(self, message: str) -> None:
        self.mapError.emit(message)


class PollWorker(QObject):
    finished = Signal(list, str)

    def __init__(self, zone: dict[str, Any], groups: list[dict[str, Any]]):
        super().__init__()
        self.zone = zone
        self.groups = groups

    def run(self) -> None:
        try:
            lat, lon = float(self.zone["lat"]), float(self.zone["lon"])
            radius = float(self.zone["radius_km"])
            # ADSB.fi public community API: ADS-B Exchange v2-compatible records.
            # The public point endpoint is limited to 250 NM per request.
            radius_nm = min(ADSB_FI_MAX_RADIUS_NM, max(1, math.ceil(radius / 1.852)))
            url = ADSB_FI_URL.format(lat=f"{lat:.5f}", lon=f"{lon:.5f}", radius_nm=radius_nm)
            response = requests.get(
                url, timeout=20,
                headers={
                    "User-Agent": f"ADS-B-Monitor/{APP_VERSION} (Windows desktop client)",
                    "Accept": "application/json",
                    "Accept-Encoding": "gzip",
                },
            )
            response.raise_for_status()
            payload = response.json()
            states = payload.get("ac") or []

            active_groups = [g for g in self.groups if g.get("enabled", True)]
            prefix_to_group = {
                prefix: group.get("name", "Group")
                for group in active_groups
                for prefix in group.get("icao_prefixes", [])
            }
            flights = []
            for state in states:
                # This release is intentionally limited to civilian airline groups.
                # dbFlags bit 0 marks military aircraft in the ADS-B Exchange v2 schema.
                db_flags = state.get("dbFlags", 0)
                if isinstance(db_flags, int) and (db_flags & 1):
                    continue
                if state.get("mil") is True:
                    continue
                if state.get("lat") is None or state.get("lon") is None:
                    continue
                callsign = (state.get("flight") or "").strip().upper()
                prefix = callsign[:3]
                if prefix not in prefix_to_group:
                    continue
                aircraft_lat, aircraft_lon = float(state["lat"]), float(state["lon"])
                distance = distance_km(lat, lon, aircraft_lat, aircraft_lon)
                if distance > radius:
                    continue

                altitude_ft = state.get("alt_baro")
                if not isinstance(altitude_ft, (int, float)):
                    altitude_ft = state.get("alt_geom")
                altitude_m = (
                    float(altitude_ft) * FEET_TO_METERS
                    if isinstance(altitude_ft, (int, float)) else None
                )
                speed_knots = state.get("gs")
                speed_ms = (
                    float(speed_knots) * KNOTS_TO_METERS_PER_SECOND
                    if isinstance(speed_knots, (int, float)) else None
                )
                flights.append({
                    "icao24": str(state.get("hex", "")).lower(),
                    "callsign": callsign or "Unknown",
                    "group": prefix_to_group[prefix],
                    "country": state.get("ownop") or "—",
                    "registration": state.get("r") or "—",
                    "aircraft_type": state.get("t") or "—",
                    "lat": aircraft_lat,
                    "lon": aircraft_lon,
                    "altitude_m": altitude_m,
                    "speed_ms": speed_ms,
                    "heading": float(state.get("track") or 0),
                    "vertical_rate": state.get("baro_rate"),
                    "on_ground": altitude_ft == "ground",
                    "distance_km": distance,
                    "last_contact": state.get("seen"),
                })
            self.finished.emit(flights, "")
        except Exception as exc:
            self.finished.emit([], str(exc))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.config = load_config()
        self.inside: set[str] = set()
        self.worker_thread: QThread | None = None
        self.worker: PollWorker | None = None
        self.map_loaded = False
        self.pending_flights: list[dict[str, Any]] = []
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1440, 900)
        self._init_db()
        self._build_ui()
        self._load_settings()
        self._setup_tray()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(max(5, min(300, int(self.config.get("poll_seconds", DEFAULT_POLL_SECONDS)))) * 1000)
        QTimer.singleShot(1800, self.poll)

    def _init_db(self) -> None:
        with sqlite3.connect(DB_PATH) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT DEFAULT CURRENT_TIMESTAMP,
                callsign TEXT, icao24 TEXT, group_name TEXT, lat REAL, lon REAL,
                altitude_m REAL, distance_km REAL)""")

    def _build_ui(self) -> None:
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(8, 8, 8, 8)
        header = QHBoxLayout()
        brand = QLabel(f"<b style='font-size:20px'>✈ ADS-B Monitor</b> <span style='color:#8b9bb0'>v{APP_VERSION}</span>")
        header.addWidget(brand)
        header.addStretch(1)
        self.connection = QLabel("● Ожидание данных")
        self.connection.setStyleSheet("color:#e0ad55;font-weight:600")
        header.addWidget(self.connection)
        self.refresh_button = QPushButton("↻ Обновить")
        self.refresh_button.clicked.connect(self.poll)
        header.addWidget(self.refresh_button)
        outer.addLayout(header)

        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        side = QWidget()
        side.setMinimumWidth(280)
        side.setMaximumWidth(360)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(4, 4, 8, 4)

        zone_box = QGroupBox("ЗОНА МОНИТОРИНГА")
        zone_form = QFormLayout(zone_box)
        self.zone_name = QLineEdit()
        self.lat = QDoubleSpinBox(); self.lat.setRange(-90, 90); self.lat.setDecimals(5)
        self.lon = QDoubleSpinBox(); self.lon.setRange(-180, 180); self.lon.setDecimals(5)
        self.radius = QSpinBox(); self.radius.setRange(10, 1500); self.radius.setSuffix(" км")
        zone_form.addRow("Название", self.zone_name)
        zone_form.addRow("Широта", self.lat)
        zone_form.addRow("Долгота", self.lon)
        zone_form.addRow("Радиус", self.radius)
        side_layout.addWidget(zone_box)

        zone_actions = QHBoxLayout()
        save_zone = QPushButton("Применить зону")
        save_zone.clicked.connect(self.apply_zone)
        center_hint = QLabel("Клик по карте — центр")
        center_hint.setStyleSheet("color:#8b9bb0;font-size:11px")
        zone_actions.addWidget(save_zone)
        zone_actions.addWidget(center_hint)
        side_layout.addLayout(zone_actions)

        group_box = QGroupBox("ГРУППЫ САМОЛЁТОВ")
        group_layout = QVBoxLayout(group_box)
        self.groups = QListWidget()
        self.groups.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.groups.currentRowChanged.connect(self._select_group)
        group_layout.addWidget(self.groups)
        self.group_name = QLineEdit(); self.group_name.setPlaceholderText("Название группы")
        self.prefixes = QLineEdit(); self.prefixes.setPlaceholderText("ICAO-коды: KLM, DLH, AFR")
        group_layout.addWidget(self.group_name)
        group_layout.addWidget(self.prefixes)
        group_buttons = QHBoxLayout()
        for caption, callback in [("＋", self.add_group), ("Сохранить", self.update_group), ("Удалить", self.delete_group)]:
            button = QPushButton(caption); button.clicked.connect(callback); group_buttons.addWidget(button)
        group_layout.addLayout(group_buttons)
        self.group_enabled = QCheckBox("Группа активна")
        self.group_enabled.setChecked(True)
        self.group_enabled.stateChanged.connect(self._toggle_selected_group)
        group_layout.addWidget(self.group_enabled)
        side_layout.addWidget(group_box, 1)

        options = QGroupBox("ОБНОВЛЕНИЕ")
        options_form = QFormLayout(options)
        self.interval = QSpinBox(); self.interval.setRange(5, 300); self.interval.setSuffix(" сек")
        options_form.addRow("Интервал", self.interval)
        source_note = QLabel('Источник: <a href="https://adsb.fi/">ADSB.fi</a> · до 250 NM (≈463 км) за запрос')
        source_note.setOpenExternalLinks(True)
        source_note.setWordWrap(True)
        source_note.setStyleSheet("color:#8b9bb0;font-size:11px")
        options_form.addRow(source_note)
        side_layout.addWidget(options)
        self.save_button = QPushButton("Сохранить настройки")
        self.save_button.clicked.connect(self.save_settings)
        side_layout.addWidget(self.save_button)
        side_layout.addStretch(1)

        map_panel = QWidget()
        map_layout = QVBoxLayout(map_panel)
        map_layout.setContentsMargins(0, 0, 0, 0)
        self.map_view = QWebEngineView()
        self.map_view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        # Allow local map.html to load remote Leaflet assets and OSM tiles.
        self.map_view.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        self.map_view.loadFinished.connect(self._map_document_loaded)
        self.bridge = MapBridge(self)
        self.channel = QWebChannel(self.map_view.page())
        self.channel.registerObject("bridge", self.bridge)
        self.map_view.page().setWebChannel(self.channel)
        self.bridge.zoneChanged.connect(self._map_zone_changed)
        self.bridge.mapReady.connect(self._map_ready)
        self.bridge.mapError.connect(self._map_error)
        self.bridge.flightSelected.connect(self._flight_selected)
        map_file = resource_path("map.html")
        self.map_view.setUrl(QUrl.fromLocalFile(str(map_file)))
        map_layout.addWidget(self.map_view, 1)
        self.map_status = QLabel("Карта загружается…")
        self.map_status.setStyleSheet("padding:5px 8px;color:#8b9bb0;background:#111b2a")
        map_layout.addWidget(self.map_status)

        splitter.addWidget(side)
        splitter.addWidget(map_panel)
        splitter.setSizes([320, 1100])
        outer.addWidget(splitter, 1)
        self.setCentralWidget(root)
        self.setStyleSheet("""
            QMainWindow,QWidget { background:#101927; color:#e7edf5; font-family:'Segoe UI'; font-size:13px; }
            QGroupBox { border:1px solid #2b3b50; border-radius:8px; margin-top:12px; padding:9px; font-weight:700; color:#9fb4ca; }
            QGroupBox::title { subcontrol-origin:margin; left:10px; padding:0 5px; }
            QLineEdit,QSpinBox,QDoubleSpinBox,QListWidget { background:#172437; border:1px solid #30445e; border-radius:5px; padding:6px; selection-background-color:#1d78d4; }
            QPushButton { background:#20344d; border:1px solid #38516f; border-radius:6px; padding:7px 10px; }
            QPushButton:hover { background:#2b4a6b; }
            QPushButton:pressed { background:#1b6bb5; }
            QCheckBox { spacing:7px; }
            QStatusBar { background:#101927; color:#8b9bb0; }
        """)
        self.statusBar().showMessage("Карта: OpenStreetMap · Данные рейсов: ADSB.fi (community ADS-B)")

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        menu = QMenu()
        show_action = QAction("Открыть ADS-B Monitor", self); show_action.triggered.connect(self.showNormal)
        exit_action = QAction("Выход", self); exit_action.triggered.connect(QApplication.quit)
        menu.addAction(show_action); menu.addAction(exit_action)
        self.tray.setContextMenu(menu); self.tray.setToolTip(APP_NAME); self.tray.show()

    def _load_settings(self) -> None:
        zone = self.config.get("zone", {})
        self.zone_name.setText(str(zone.get("name", "Monitoring zone")))
        self.lat.setValue(float(zone.get("lat", 52.0)))
        self.lon.setValue(float(zone.get("lon", 5.0)))
        self.radius.setValue(int(zone.get("radius_km", 150)))
        self.interval.setValue(int(self.config.get("poll_seconds", DEFAULT_POLL_SECONDS)))
        self._refresh_groups()
        m = self.config.get("map", {})
        self.initial_map = (float(m.get("lat", self.lat.value())), float(m.get("lon", self.lon.value())), int(m.get("zoom", 6)))

    def _refresh_groups(self, select: int = 0) -> None:
        self.groups.blockSignals(True)
        self.groups.clear()
        for group in self.config.get("groups", []):
            state = "●" if group.get("enabled", True) else "○"
            self.groups.addItem(f"{state}  {group.get('name', 'Group')}")
        self.groups.blockSignals(False)
        if self.groups.count():
            self.groups.setCurrentRow(min(max(0, select), self.groups.count() - 1))
        else:
            self.group_name.clear(); self.prefixes.clear(); self.group_enabled.setChecked(False)

    def _select_group(self, row: int) -> None:
        groups = self.config.get("groups", [])
        if 0 <= row < len(groups):
            group = groups[row]
            self.group_name.setText(group.get("name", ""))
            self.prefixes.setText(", ".join(group.get("icao_prefixes", [])))
            self.group_enabled.blockSignals(True)
            self.group_enabled.setChecked(group.get("enabled", True))
            self.group_enabled.blockSignals(False)

    def _toggle_selected_group(self, state: int) -> None:
        row = self.groups.currentRow()
        if 0 <= row < len(self.config.get("groups", [])):
            self.config["groups"][row]["enabled"] = bool(state)
            self._refresh_groups(row)

    def add_group(self) -> None:
        try:
            name = self.group_name.text().strip()
            prefixes = normalize_prefixes(self.prefixes.text())
            if not name or not prefixes:
                raise ValueError("Укажи название группы и хотя бы один ICAO-код.")
            self.config["groups"].append({"name": name, "icao_prefixes": prefixes, "enabled": True})
            self._refresh_groups(len(self.config["groups"]) - 1)
        except ValueError as exc:
            QMessageBox.warning(self, "Группа", str(exc))

    def update_group(self) -> None:
        row = self.groups.currentRow()
        if row < 0:
            return self.add_group()
        try:
            name = self.group_name.text().strip()
            prefixes = normalize_prefixes(self.prefixes.text())
            if not name or not prefixes:
                raise ValueError("Укажи название группы и хотя бы один ICAO-код.")
            enabled = self.config["groups"][row].get("enabled", True)
            self.config["groups"][row] = {"name": name, "icao_prefixes": prefixes, "enabled": enabled}
            self._refresh_groups(row)
        except ValueError as exc:
            QMessageBox.warning(self, "Группа", str(exc))

    def delete_group(self) -> None:
        row = self.groups.currentRow()
        if row >= 0:
            del self.config["groups"][row]
            self._refresh_groups(max(0, row - 1))

    def apply_zone(self) -> None:
        self.config["zone"] = {
            "name": self.zone_name.text().strip() or "Monitoring zone",
            "lat": self.lat.value(), "lon": self.lon.value(), "radius_km": self.radius.value()
        }
        self._push_zone_to_map()
        self.save_settings()
        self.poll()

    def _map_zone_changed(self, lat: float, lon: float) -> None:
        self.lat.setValue(lat); self.lon.setValue(lon)
        self.apply_zone()

    def _push_zone_to_map(self) -> None:
        if not self.map_loaded:
            return
        z = self.config["zone"]
        payload = json.dumps(z)
        self.map_view.page().runJavaScript(f"window.setZone({payload});")

    def _map_document_loaded(self, ok: bool) -> None:
        if not ok:
            self.map_status.setText("Не удалось открыть map.html. Проверьте комплектность установки.")

    def _map_error(self, message: str) -> None:
        self.map_status.setText(f"Ошибка карты: {message}")

    def _map_ready(self) -> None:
        self.map_loaded = True
        lat, lon, zoom = self.initial_map
        self.map_view.page().runJavaScript(f"window.initializeMapView({lat},{lon},{zoom});")
        self._push_zone_to_map()
        if self.pending_flights:
            self._push_flights(self.pending_flights)

    def save_settings(self) -> None:
        self.config["zone"] = {
            "name": self.zone_name.text().strip() or "Monitoring zone",
            "lat": self.lat.value(), "lon": self.lon.value(), "radius_km": self.radius.value()
        }
        self.config["poll_seconds"] = max(5, min(300, self.interval.value()))
        save_config(self.config)
        self.timer.setInterval(self.interval.value() * 1000)
        self.statusBar().showMessage(f"Настройки сохранены · {CONFIG_PATH}", 5000)

    def poll(self) -> None:
        if self.worker_thread and self.worker_thread.isRunning():
            return
        self.save_settings()
        self.connection.setText("● Получение данных…")
        self.connection.setStyleSheet("color:#e0ad55;font-weight:600")
        self.refresh_button.setEnabled(False)
        self.worker_thread = QThread(self)
        self.worker = PollWorker(self.config["zone"], self.config["groups"])
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.finished.connect(self._on_results)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self._poll_thread_finished)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker_thread.start()

    def _poll_thread_finished(self) -> None:
        # Do not keep a Python reference to a QThread already scheduled for deletion.
        self.worker_thread = None
        self.worker = None
        self.refresh_button.setEnabled(True)

    def _push_flights(self, flights: list[dict[str, Any]]) -> None:
        self.pending_flights = flights
        if self.map_loaded:
            payload = json.dumps(flights, ensure_ascii=False, allow_nan=False)
            self.map_view.page().runJavaScript(f"window.setFlights({payload});")

    def _on_results(self, flights: list[dict[str, Any]], error: str) -> None:
        if error:
            logging.error("Aircraft data request failed: %s", error)
            self.connection.setText("● Ошибка источника данных")
            self.connection.setStyleSheet("color:#e06b6b;font-weight:600")
            self.map_status.setText(f"Ошибка ADSB.fi: {error}")
            return
        self.connection.setText("● Онлайн · ADSB.fi")
        self.connection.setStyleSheet("color:#65c994;font-weight:600")
        range_note = " · источник ограничивает охват 250 NM (~463 км)" if self.config["zone"]["radius_km"] > ADSB_FI_MAX_RADIUS_NM * 1.852 else ""
        self.map_status.setText(f"Обновлено {time.strftime('%H:%M:%S')} · В зоне: {len(flights)} · Интервал: {self.interval.value()} сек{range_note}")
        current = {flight["icao24"] for flight in flights}
        for flight in flights:
            if flight["icao24"] not in self.inside:
                self._notify(flight)
        self.inside = current
        self._push_flights(flights)

    def _notify(self, flight: dict[str, Any]) -> None:
        with sqlite3.connect(DB_PATH) as db:
            db.execute(
                "INSERT INTO events(callsign,icao24,group_name,lat,lon,altitude_m,distance_km) VALUES(?,?,?,?,?,?,?)",
                (flight["callsign"], flight["icao24"], flight["group"], flight["lat"], flight["lon"],
                 flight["altitude_m"], flight["distance_km"])
            )
        text = f"{flight['callsign']} · {flight['group']}\nВ зоне «{self.config['zone']['name']}», {flight['distance_km']:.1f} км от центра"
        if self.tray.isVisible():
            self.tray.showMessage("Самолёт вошёл в зону", text, QSystemTrayIcon.MessageIcon.Information, 10000)

    def _flight_selected(self, icao24: str) -> None:
        flight = next((f for f in self.pending_flights if f["icao24"] == icao24), None)
        if not flight:
            return
        altitude = "—" if flight["altitude_m"] is None else f"{flight['altitude_m']:.0f} м"
        speed = "—" if flight["speed_ms"] is None else f"{flight['speed_ms'] * 3.6:.0f} км/ч"
        self.map_status.setText(
            f"{flight['callsign']} · {flight['group']} · {flight['country']} · "
            f"{altitude} · {speed} · курс {flight['heading']:.0f}° · "
            f"{flight.get('registration', '—')} · {flight.get('aircraft_type', '—')}"
        )

    def closeEvent(self, event) -> None:
        if self.tray.isVisible():
            self.hide()
            event.ignore()
        else:
            event.accept()


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    def report_unhandled_exception(exc_type, exc_value, exc_traceback):
        logging.critical("Unhandled application exception", exc_info=(exc_type, exc_value, exc_traceback))
        QMessageBox.critical(None, APP_NAME, f"Программа столкнулась с ошибкой.\n\n{exc_value}\n\nЖурнал: {LOG_PATH}")
    sys.excepthook = report_unhandled_exception
    app.setQuitOnLastWindowClosed(False)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
