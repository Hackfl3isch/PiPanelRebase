"""Optionale Ladeautomatik. Entscheidungen verwenden ausschließlich den Livezustand von EVCC."""

import logging
import time
from datetime import datetime

import requests

from config import EVCC_DRY_RUN, EVCC_URL

log = logging.getLogger(__name__)
LOADPOINT_ID = 1
CHECK_INTERVAL = 60


def charging_target(hour, soc):
    """True = einschalten, False = ausschalten, None = aktuellen Zustand beibehalten."""
    if hour < 9 or hour >= 19:
        return False
    on_threshold, off_threshold = (20, 15) if hour < 12 else (85, 75)
    if soc >= on_threshold:
        return True
    if soc < off_threshold:
        return False
    return None


def control_once(session):
    response = session.get(f"{EVCC_URL}/api/state", timeout=5)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Unerwartetes EVCC-Antwortformat")
    state = payload.get("result", payload)
    soc = float(state["battery"]["soc"])
    loadpoint = state["loadpoints"][LOADPOINT_ID - 1]
    mode, always_charge = loadpoint["mode"], loadpoint["alwaysCharge"]
    if not 0 <= soc <= 100 or not isinstance(mode, str) or always_charge is None:
        raise ValueError("Ungültiger EVCC-Zustand")

    target = charging_target(datetime.now().hour, soc)
    commands = []
    if target is True:
        if always_charge != "on":
            commands.append("alwayscharge/on")
        if mode != "smart":
            commands.append("mode/smart")
    elif target is False and mode != "off":
        commands.append("mode/off")

    for command in commands:
        path = f"/api/loadpoints/{LOADPOINT_ID}/{command}"
        if EVCC_DRY_RUN:
            log.info("EVCC-Testbetrieb: POST %s", path)
        else:
            session.post(f"{EVCC_URL}{path}", timeout=5).raise_for_status()
            log.info("EVCC geschaltet: %s", command)


def control_loop():
    with requests.Session() as session:
        while True:
            try:
                control_once(session)
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, OverflowError) as error:
                log.warning("EVCC-Zyklus fehlgeschlagen (%s).", type(error).__name__)
            time.sleep(CHECK_INTERVAL)
