"""Flask-Einstiegspunkt für das Raspberry-Pi-Panel."""

import logging
from threading import Thread

import requests
from flask import Flask, jsonify, render_template

from car import get_car_data
from config import EVCC_ENABLED, GRAFANA_URL, GRAFANA_PV_URL, GRAFANA_HEIZUNG_URL, SERVICE_URLS
from evcc import control_loop
from panel_data import STATIONS, MeasurementStore

app = Flask(__name__)
measurements = MeasurementStore()


@app.get("/")
def index():
    snapshot = measurements.get()
    return render_template(
        "index.html", panel=snapshot.panel, database=snapshot.database_status(),
        stations=STATIONS, grafana_url=GRAFANA_URL,
        grafana_pv_url=GRAFANA_PV_URL, grafana_heizung_url=GRAFANA_HEIZUNG_URL,
    )


def measurement_response(data, snapshot):
    response = jsonify(data)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-PiPanel-DB-State"] = snapshot.state
    if snapshot.timestamp:
        response.headers["X-PiPanel-Updated-At"] = snapshot.timestamp
    return response


@app.get("/api/dashboard")
def api_dashboard():
    snapshot = measurements.get()
    return measurement_response({**snapshot.panel, "database": snapshot.database_status()}, snapshot)


@app.get("/api/<any(startpage,wetter,sprit,solar,sensoren):section>")
def api_section(section):
    snapshot = measurements.get()
    return measurement_response(snapshot.panel[section], snapshot)


@app.get("/api/scriptable")
def api_scriptable():
    snapshot = measurements.get()
    panel = snapshot.panel
    startpage = panel["startpage"]
    return measurement_response({
        "WetterStatusAktuell": startpage.get("WetterStatusAktuell"),
        "batterie_soc_prozent": startpage["SolarSOC"],
        "pv_gesamt_kw": startpage["PV_gesamt"],
        "pv_ost_kw": startpage["PV_Ost"],
        "pv_west_kw": startpage["PV_West"],
        "hausverbrauch_kw": panel["solar"].get("EnergiebedarfHaus", {}).get("wert"),
        "sensoren": panel["sensoren"],
        "aktualisiert": snapshot.timestamp,
    }, snapshot)


@app.get("/api/auto")
def api_auto():
    response = jsonify(get_car_data())
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/services")
def api_services():
    result = {}
    for name, url in SERVICE_URLS.items():
        try:
            with requests.get(url, timeout=3, stream=True) as response:
                code = response.status_code
        except requests.RequestException:
            code = None
        result[name] = {"url": url, "online": code is not None and code < 500, "code": code}
    return jsonify(result)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if EVCC_ENABLED:
        Thread(target=control_loop, name="evcc", daemon=True).start()
    app.run(host="0.0.0.0", port=5000, debug=False)
