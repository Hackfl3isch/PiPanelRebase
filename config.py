"""Gemeinsame Einstellungen für Webpanel, MySQL und EVCC."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"), override=False, interpolate=False)

GRAFANA_PV_URL = os.getenv("GRAFANA_PV_URL", "").strip()
GRAFANA_HEIZUNG_URL = os.getenv("GRAFANA_HEIZUNG_URL", "").strip()

# Namen aus datapoints.name, Zuordnung zu den internen Schlüsseln.
OUTDOOR_NAMES = {
    "LuftfeuchtigkeitTerasse": os.getenv("TERRASSE_FEUCHTE", "LuftfeuchtigkeitTerasse"),
    "LuftdruckTerasse": os.getenv("TERRASSE_DRUCK", "LuftdruckTerasse"),
    "LuftfeuchtigkeitSchuppen": os.getenv("CARPORT_FEUCHTE", "LuftfeuchtigkeitSchuppen"),
    "LuftdruckSchuppen": os.getenv("CARPORT_DRUCK", "LuftdruckSchuppen"),
}

GRAFANA_URL = os.getenv("GRAFANA_URL", "http://192.168.178.118:3000").rstrip("/")
SERVICE_URLS = {
    "KitchenOwl": os.getenv("KITCHENOWL_URL", "http://192.168.178.118:32768/signin"),
    "Portainer": os.getenv("PORTAINER_URL", "http://192.168.178.118:9000/#!/auth"),
    "PiHole": os.getenv("PIHOLE_URL", "http://192.168.178.33/admin/login"),
}
EVCC_URL = os.getenv("EVCC_URL", "http://192.168.178.118:7070").rstrip("/")
# Nur eine ausdrückliche Aktivierung erlaubt Eingriffe. Im Zweifel gilt Testbetrieb.
EVCC_ENABLED = os.getenv("EVCC_ENABLED", "false").strip().lower() == "true"
EVCC_DRY_RUN = os.getenv("EVCC_DRY_RUN", "false").strip().lower() != "false"


class DatabaseConfigError(ValueError):
    """Die lokalen Verbindungsangaben sind unvollständig oder ungültig."""


def database_options():
    user = os.getenv("DB_USER")
    database = os.getenv("DB_NAME")
    if not user or not database:
        raise DatabaseConfigError("DB_USER und DB_NAME in .env oder Umgebung eintragen.")
    try:
        port = int(os.getenv("DB_PORT", "3306"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise DatabaseConfigError("DB_PORT muss zwischen 1 und 65535 liegen.") from None

    return {
        "host": os.getenv("DB_HOST") or "127.0.0.1",
        "port": port,
        "user": user,
        "password": os.getenv("DB_PASSWORD", ""),
        "database": database,
        "charset": "utf8mb4",
        "collation": "utf8mb4_general_ci",
        "connection_timeout": 3,
        "read_timeout": 3,
        "write_timeout": 3,
        "use_pure": True,
    }
