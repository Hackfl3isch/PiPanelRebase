"""Messwerte für alle Ansichten in einem gemeinsamen Datenbankabruf lesen."""

import logging
import math
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Optional

import mysql.connector

from config import OUTDOOR_NAMES, DatabaseConfigError, database_options

log = logging.getLogger(__name__)

WEATHER_NUMBERS = (
    "TemperaturMomentan", "TemperaturMinimalHeute", "TemperaturMaximalHeute",
    "TemperaturMinimalMorgen", "TemperaturMaximalMorgen",
)
SUN_TIMES = (
    "SonnenaufgangHeute", "SonnenuntergangHeute", "SonnenaufgangMorgen", "SonnenuntergangMorgen",
)
SOLAR_POWER = ("PV_Ost", "PV_West", "EnergiebedarfHaus")
SENSOR_NUMBERS = (
    *OUTDOOR_NAMES,
    "TemperaturSchuppen", "TemperaturTerasse", "TemperaturWohnzimmer",
    "LuftfeuchtigkeitWohnzimmer", "LuftdruckWohnzimmer", "AußentemperaturWärmepumpe",
    "StartsWärmepumpe", "StundenLaufzeitWärmepumpe", "TemperaturWasser",
    "LuftdruckWaschkeller", "LuftfeuchtigkeitWaschkeller", "TemperaturWaschkeller",
    "BMW_VerbleinderTank",
)
SENSOR_STATES = (
    "SensorStatusSchuppen", "StatusSensorTerasse", "SensorStatusWohnzimmer", "SensorStatusWaschkeller",
)
STATIONS = {
    name: {fuel: name.replace(" ", "_") + "_" + fuel for fuel in ("Diesel", "E10", "E5")}
    for name in ("BFT Rösrath", "JET", "BFT Hoffnungsthal", "Total", "Mundorf", "Roth")
}
FUEL_ALIASES = tuple(alias for fuels in STATIONS.values() for alias in fuels.values())
NUMBER_ALIASES = (
    *WEATHER_NUMBERS, *SOLAR_POWER, *SENSOR_NUMBERS, *FUEL_ALIASES,
    "Cheapest_Diesel", "SolarSOC",
)
STRING_ALIASES = (*SUN_TIMES, *SENSOR_STATES, "WetterStatusAktuell", "Cheapest_Name")


def read_values():
    """Je Datentyp eine Abfrage. Für jeden Datenpunkt zählt der neueste Eintrag."""
    values = {}
    with mysql.connector.connect(**database_options()) as conn, conn.cursor() as cursor:
        for table, aliases in (("ts_number", NUMBER_ALIASES), ("ts_string", STRING_ALIASES)):
            # Eine Ergebnisspalte pro Alias. Die Datenbank vergleicht Namen wie bisher
            # gemäß ihrer Kollation, auch wenn mehrere IDs zu einem Alias passen.
            latest = f"""(
                SELECT t.val FROM {table} AS t
                JOIN datapoints AS d ON d.id = t.id
                WHERE d.name = %s AND t.ts = (
                    SELECT MAX(history.ts) FROM {table} AS history
                    WHERE history.id = d.id
                )
                ORDER BY t.ts DESC LIMIT 1
            )"""
            names = tuple(OUTDOOR_NAMES.get(key, key) for key in aliases)
            cursor.execute("SELECT " + ", ".join([latest] * len(aliases)), names)
            for alias, value in zip(aliases, cursor.fetchone()):
                if value is not None:
                    values[alias] = value
    return values


def is_number(value):
    try:
        return math.isfinite(float(value))
    except (ValueError, TypeError, OverflowError):
        return False


def sun_time(value):
    try:
        return datetime.fromtimestamp(int(value) / 1000).strftime("%H:%M")
    except (ValueError, TypeError, OverflowError, OSError):
        # Manche Installationen liefern die Uhrzeit bereits als Text.
        return value


def pick(values, keys):
    return {key: values[key] for key in keys if key in values}


def build_panel(values):
    numbers = {
        key: values[key] for key in NUMBER_ALIASES if key in values and is_number(values[key])
    }
    watts = {key: float(numbers[key]) for key in SOLAR_POWER if key in numbers}
    kw = {key: round(value / 1000, 3) for key, value in watts.items()}
    total = None
    if "PV_Ost" in watts and "PV_West" in watts:
        total = round(watts["PV_Ost"] / 1000 + watts["PV_West"] / 1000, 3)

    startpage = {
        **pick(values, ("Cheapest_Name", "WetterStatusAktuell")),
        "SolarSOC": numbers.get("SolarSOC"),
        "TemperaturMomentan": numbers.get("TemperaturMomentan"),
        "Cheapest_Diesel": numbers.get("Cheapest_Diesel"),
        "PV_Ost": kw.get("PV_Ost"),
        "PV_West": kw.get("PV_West"),
        "PV_gesamt": total,
    }
    solar_values = {**kw, **pick(numbers, ("SolarSOC",))}
    return {
        "startpage": startpage,
        "wetter": {
            **pick(numbers, WEATHER_NUMBERS), **pick(values, ("WetterStatusAktuell",)),
            **{key: sun_time(values[key]) for key in SUN_TIMES if key in values},
        },
        "solar": {key: {"wert": value} for key, value in solar_values.items()},
        "sprit": {key: {"preis": numbers[key]} for key in FUEL_ALIASES if key in numbers},
        "sensoren": {**pick(numbers, SENSOR_NUMBERS), **pick(values, SENSOR_STATES)},
    }


@dataclass(frozen=True)
class Snapshot:
    panel: dict
    state: str
    updated_at: Optional[datetime]

    @property
    def timestamp(self):
        return self.updated_at.isoformat(timespec="seconds") if self.updated_at else None

    def database_status(self):
        message = ""
        if self.state == "unconfigured":
            message = "Datenbankzugang prüfen (.env oder Umgebungsvariablen)."
        elif self.state == "unavailable":
            message = "Datenbankdaten vorübergehend nicht verfügbar."
        if message and self.updated_at:
            message += self.updated_at.strftime(" Letzter erfolgreicher Abruf am %d.%m.%Y um %H:%M:%S.")
        return {"state": self.state, "updated_at": self.timestamp, "message": message}


class MeasurementStore:
    """Ein Leseversuch pro Prozess und Zeitfenster, auch bei parallelen HTTP-Anfragen."""

    FRESH_SECONDS = 5
    RETRY_SECONDS = 5 * 60

    def __init__(self, load=read_values, clock=time.monotonic):
        self._load = load
        self._clock = clock
        self._lock = threading.Lock()
        self._next_attempt = float("-inf")
        self._snapshot = Snapshot(build_panel({}), "pending", None)

    def get(self):
        with self._lock:
            if self._clock() < self._next_attempt:
                return self._snapshot

            try:
                values = self._load()
            except DatabaseConfigError as error:
                if self._snapshot.state != "unconfigured":
                    log.warning("Datenbankkonfiguration: %s", error)
                state = "unconfigured"
            except (mysql.connector.Error, OSError) as error:
                if self._snapshot.state != "unavailable":
                    log.warning("MySQL-Abruf fehlgeschlagen (%s, Fehlernummer %s).",
                                type(error).__name__, getattr(error, "errno", None))
                state = "unavailable"
            else:
                if self._snapshot.state in ("unavailable", "unconfigured"):
                    log.info("MySQL-Abruf wieder erfolgreich.")
                self._snapshot = Snapshot(build_panel(values), "ok", datetime.now().astimezone())
                self._next_attempt = self._clock() + self.FRESH_SECONDS
                return self._snapshot

            self._snapshot = replace(self._snapshot, state=state)
            self._next_attempt = self._clock() + self.RETRY_SECONDS
            retry = threading.Timer(self.RETRY_SECONDS, self.get)
            retry.daemon = True
            retry.start()
            return self._snapshot
