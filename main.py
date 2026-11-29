from __future__ import annotations
import json, math, os, sqlite3, sys, time
from pathlib import Path
from typing import Any
import requests
from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QApplication, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSpinBox,
    QSystemTrayIcon, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QStyle,
    QListWidget, QAbstractItemView, QMenu)

APP_NAME="ADS-B Monitor"
APP_VERSION="0.1.0"
POLL_SECONDS=60
OPENSKY_URL="https://opensky-network.org/api/states/all"

def app_dir():
    p=Path(os.getenv("APPDATA", str(Path.home()))) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p
CONFIG_PATH=app_dir()/"settings.json"
DB_PATH=app_dir()/"events.sqlite3"

def default_config():
    return {"zone":{"name":"Monitoring zone","lat":51.0,"lon":5.9,"radius_km":100},
            "groups":[{"name":"My airline group","icao_prefixes":["KLM"],"enabled":True}],
            "poll_seconds":POLL_SECONDS}

def load_config():
    if not CONFIG_PATH.exists(): return default_config()
    try:
        d=json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(d,dict) or not isinstance(d.get("groups"),list): raise ValueError()
        return d
    except Exception: return default_config()

def save_config(d):
    CONFIG_PATH.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8")

def distance_km(a,b,c,d):
    r=6371.0088
    p1,p2=math.radians(a),math.radians(c)
    dp=math.radians(c-a); dl=math.radians(d-b)
    h=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(min(1,h)))

def normalize_prefixes(value):
    codes=sorted({x.strip().upper() for x in value.replace(";",",").split(",") if x.strip()})
    if any(len(x)!=3 or not x.isalnum() for x in codes):
        raise ValueError("Use three-character alphanumeric ICAO airline designators, separated by commas.")
    return codes

class PollWorker(QObject):
    finished=Signal(list,str)
    def __init__(self,zone,groups):
        super().__init__(); self.zone=zone; self.groups=groups
    def run(self):
        try:
            lat,lon,rad=float(self.zone["lat"]),float(self.zone["lon"]),float(self.zone["radius_km"])
            dlat=rad/111.0; dlon=rad/max(15.0,111.0*math.cos(math.radians(lat)))
            params={"lamin":max(-90,lat-dlat),"lomin":max(-180,lon-dlon),
                    "lamax":min(90,lat+dlat),"lomax":min(180,lon+dlon)}
            r=requests.get(OPENSKY_URL,params=params,timeout=20,
                          headers={"User-Agent":"ADS-B-Monitor/0.1"})
            r.raise_for_status()
            states=r.json().get("states") or []
            active=[g for g in self.groups if g.get("enabled")]
            prefixes={c for g in active for c in g.get("icao_prefixes",[])}
            group_for={c:g.get("name","Group") for g in active for c in g.get("icao_prefixes",[])}
            found=[]
            for s in states:
                if len(s)<14 or s[5] is None or s[6] is None: continue
                callsign=(s[1] or "").strip().upper()
                prefix=callsign[:3]
                if prefix not in prefixes: continue
                alon,alat=float(s[5]),float(s[6])
                dist=distance_km(lat,lon,alat,alon)
                if dist>rad: continue
                found.append({"callsign":callsign or "Unknown","group":group_for.get(prefix,"Group"),
                    "country":s[2] or "","lat":alat,"lon":alon,
                    "altitude_m":s[7] if s[7] is not None else s[13],
                    "speed_ms":s[9],"distance_km":dist,"icao24":s[0]})
            self.finished.emit(found,"")
        except Exception as e: self.finished.emit([],str(e))

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}"); self.resize(980,650)
        self.config=load_config(); self.inside=set(); self.worker_thread=None; self.worker=None
        self._init_db(); self._build_ui(); self._load_zone(); self._refresh_groups(); self._setup_tray()
        self.timer=QTimer(self); self.timer.timeout.connect(self.poll)
        self.timer.start(max(30,int(self.config.get("poll_seconds",POLL_SECONDS)))*1000)
        QTimer.singleShot(1200,self.poll)
    def _init_db(self):
        with sqlite3.connect(DB_PATH) as db:
            db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT DEFAULT CURRENT_TIMESTAMP, callsign TEXT, group_name TEXT, lat REAL, lon REAL, distance_km REAL)")
    def _build_ui(self):
        root=QWidget(); layout=QVBoxLayout(root); form=QFormLayout()
        self.zone_name=QLineEdit()
        self.lat=QDoubleSpinBox(); self.lat.setRange(-90,90); self.lat.setDecimals(5)
        self.lon=QDoubleSpinBox(); self.lon.setRange(-180,180); self.lon.setDecimals(5)
        self.radius=QSpinBox(); self.radius.setRange(1,1500); self.radius.setSuffix(" km")
        self.interval=QSpinBox(); self.interval.setRange(30,3600); self.interval.setSuffix(" sec")
        for label,w in [("Zone name",self.zone_name),("Center latitude",self.lat),("Center longitude",self.lon),("Radius",self.radius),("Polling interval",self.interval)]: form.addRow(label,w)
        layout.addLayout(form)
        row=QHBoxLayout(); self.groups=QListWidget(); self.groups.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection); self.groups.currentRowChanged.connect(self._select_group); row.addWidget(self.groups,1)
        editor=QVBoxLayout(); self.group_name=QLineEdit(); self.group_name.setPlaceholderText("Group name")
        self.prefixes=QLineEdit(); self.prefixes.setPlaceholderText("Civil airline ICAO codes, e.g. KLM, DLH")
        editor.addWidget(QLabel("Selected group")); editor.addWidget(self.group_name); editor.addWidget(self.prefixes)
        buttons=QHBoxLayout()
        for label,fn in [("Add group",self.add_group),("Save group",self.update_group),("Delete group",self.delete_group)]:
            b=QPushButton(label); b.clicked.connect(fn); buttons.addWidget(b)
        editor.addLayout(buttons); b=QPushButton("Toggle enabled"); b.clicked.connect(self.toggle_group); editor.addWidget(b)
        row.addLayout(editor,2); layout.addLayout(row)
        actions=QHBoxLayout()
        b=QPushButton("Save settings"); b.clicked.connect(self.save_settings); actions.addWidget(b)
        b=QPushButton("Check now"); b.clicked.connect(self.poll); actions.addWidget(b)
        layout.addLayout(actions)
        self.status=QLabel("Ready"); layout.addWidget(self.status)
        self.table=QTableWidget(0,7); self.table.setHorizontalHeaderLabels(["Callsign","Group","Country","Altitude (m)","Speed (m/s)","Distance (km)","Position"]); self.table.horizontalHeader().setStretchLastSection(True); layout.addWidget(self.table,1)
        self.setCentralWidget(root); self.statusBar().showMessage(f"Data: OpenSky Network · Version {APP_VERSION}")
    def _setup_tray(self):
        self.tray=QSystemTrayIcon(self); self.tray.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        menu=QMenu(); a=QAction("Open ADS-B Monitor",self); a.triggered.connect(self.showNormal); menu.addAction(a)
        a=QAction("Exit",self); a.triggered.connect(QApplication.quit); menu.addAction(a)
        self.tray.setContextMenu(menu); self.tray.setToolTip(APP_NAME); self.tray.show()
    def _load_zone(self):
        z=self.config.get("zone",{}); self.zone_name.setText(str(z.get("name","Monitoring zone")))
        self.lat.setValue(float(z.get("lat",51))); self.lon.setValue(float(z.get("lon",5.9)))
        self.radius.setValue(int(z.get("radius_km",100))); self.interval.setValue(int(self.config.get("poll_seconds",POLL_SECONDS)))
    def _refresh_groups(self,select=0):
        self.groups.clear()
        for g in self.config.get("groups",[]): self.groups.addItem(f"{g.get('name','Group')} [{'ON' if g.get('enabled',True) else 'OFF'}]")
        if self.groups.count(): self.groups.setCurrentRow(min(max(0,select),self.groups.count()-1))
        else: self.group_name.clear(); self.prefixes.clear()
    def _select_group(self,row):
        gs=self.config.get("groups",[])
        if 0<=row<len(gs):
            self.group_name.setText(gs[row].get("name","")); self.prefixes.setText(", ".join(gs[row].get("icao_prefixes",[])))
    def add_group(self):
        try:
            name=self.group_name.text().strip(); codes=normalize_prefixes(self.prefixes.text())
            if not name or not codes: raise ValueError("Enter a group name and at least one airline code.")
            self.config["groups"].append({"name":name,"icao_prefixes":codes,"enabled":True}); self._refresh_groups(len(self.config["groups"])-1)
        except ValueError as e: QMessageBox.warning(self,"Group",str(e))
    def update_group(self):
        i=self.groups.currentRow()
        if i<0: return self.add_group()
        try:
            name=self.group_name.text().strip(); codes=normalize_prefixes(self.prefixes.text())
            if not name or not codes: raise ValueError("Enter a group name and at least one airline code.")
            enabled=self.config["groups"][i].get("enabled",True)
            self.config["groups"][i]={"name":name,"icao_prefixes":codes,"enabled":enabled}; self._refresh_groups(i)
        except ValueError as e: QMessageBox.warning(self,"Group",str(e))
    def delete_group(self):
        i=self.groups.currentRow()
        if i>=0: del self.config["groups"][i]; self._refresh_groups(max(0,i-1))
    def toggle_group(self):
        i=self.groups.currentRow()
        if i>=0:
            g=self.config["groups"][i]; g["enabled"]=not g.get("enabled",True); self._refresh_groups(i)
    def save_settings(self):
        self.config["zone"]={"name":self.zone_name.text().strip() or "Monitoring zone","lat":self.lat.value(),"lon":self.lon.value(),"radius_km":self.radius.value()}
        self.config["poll_seconds"]=self.interval.value(); save_config(self.config); self.timer.setInterval(self.interval.value()*1000)
        self.status.setText("Settings saved.")
    def poll(self):
        if self.worker_thread and self.worker_thread.isRunning(): return
        self.save_settings(); self.worker_thread=QThread(self); self.worker=PollWorker(self.config["zone"],self.config["groups"])
        self.worker.moveToThread(self.worker_thread); self.worker_thread.started.connect(self.worker.run)
        self.worker.finished.connect(self._on_results); self.worker.finished.connect(self.worker_thread.quit); self.worker.finished.connect(self.worker.deleteLater); self.worker_thread.finished.connect(self.worker_thread.deleteLater); self.worker_thread.start()
        self.status.setText("Querying OpenSky…")
    def _on_results(self,aircraft,error):
        if error: self.status.setText(f"Data source error: {error}"); return
        self.status.setText(f"Last update: {time.strftime('%H:%M:%S')} · {len(aircraft)} matching aircraft in zone")
        self.table.setRowCount(len(aircraft)); now=set()
        for r,item in enumerate(aircraft):
            now.add(item["icao24"])
            vals=[item["callsign"],item["group"],item["country"],"-" if item["altitude_m"] is None else str(round(item["altitude_m"])),"-" if item["speed_ms"] is None else str(round(item["speed_ms"],1)),f"{item['distance_km']:.1f}",f"{item['lat']:.4f}, {item['lon']:.4f}"]
            for c,v in enumerate(vals): self.table.setItem(r,c,QTableWidgetItem(v))
            if item["icao24"] not in self.inside: self._notify(item)
        self.inside=now
    def _notify(self,item):
        with sqlite3.connect(DB_PATH) as db:
            db.execute("INSERT INTO events(callsign,group_name,lat,lon,distance_km) VALUES(?,?,?,?,?)",(item["callsign"],item["group"],item["lat"],item["lon"],item["distance_km"]))
        msg=f"{item['callsign']} · {item['group']}\nInside {self.config['zone']['name']} · {item['distance_km']:.1f} km from center"
        if self.tray.isVisible(): self.tray.showMessage("Aircraft entered monitoring zone",msg,QSystemTrayIcon.MessageIcon.Information,10000)
    def closeEvent(self,event):
        if self.tray.isVisible(): self.hide(); event.ignore()
        else: event.accept()

def main():
    app=QApplication(sys.argv); app.setApplicationName(APP_NAME); app.setQuitOnLastWindowClosed(False)
    w=MainWindow(); w.show(); sys.exit(app.exec())
if __name__=="__main__": main()
