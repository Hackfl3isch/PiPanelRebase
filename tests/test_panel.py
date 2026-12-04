import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event
from unittest.mock import MagicMock, Mock, patch

import mysql.connector
import requests
from mysql.connector.errors import ReadTimeoutError

import app as web
import evcc
from config import DatabaseConfigError, database_options
from panel_data import MeasurementStore, build_panel, read_values


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.load = Mock()
        self.store = MeasurementStore(self.load, lambda: self.now)
        timer = patch("panel_data.threading.Timer")
        self.timer = timer.start()
        self.addCleanup(timer.stop)
        patcher = patch.object(web, "measurements", self.store)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = web.app.test_client()

    def test_cold_start_without_database(self):
        self.load.side_effect = mysql.connector.InterfaceError(errno=2003)
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Datenbankdaten vorübergehend nicht verfügbar", page.get_data(as_text=True))
        for section in ("startpage", "wetter", "solar", "sprit", "sensoren", "scriptable", "dashboard"):
            result = self.client.get("/api/" + section)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.headers["X-PiPanel-DB-State"], "unavailable")
        widget = self.client.get("/api/scriptable").json
        self.assertIsNone(widget["pv_gesamt_kw"])
        self.assertIsNone(widget["aktualisiert"])
        self.load.assert_called_once()

    def test_last_complete_read_survives_failure_and_recovers(self):
        self.load.side_effect = [
            {"PV_Ost": Decimal("1222"), "PV_West": 333, "JET_Diesel": 1.58},
            mysql.connector.OperationalError(errno=2013),
            {"PV_Ost": 0, "PV_West": 0},
        ]
        first = self.client.get("/api/dashboard").json
        self.assertEqual(first["startpage"]["PV_gesamt"], 1.555)
        self.now += self.store.FRESH_SECONDS
        stale = self.client.get("/api/dashboard").json
        self.assertEqual(stale["database"]["state"], "unavailable")
        self.assertEqual(stale["database"]["updated_at"], first["database"]["updated_at"])
        self.assertEqual(stale["sprit"], {"JET_Diesel": {"preis": 1.58}})
        widget = self.client.get("/api/scriptable").json
        self.assertEqual(widget["aktualisiert"], first["database"]["updated_at"])
        self.assertEqual(widget["pv_gesamt_kw"], 1.555)

        self.now += self.store.RETRY_SECONDS - 1
        self.assertEqual(self.store.get().state, "unavailable")
        self.assertEqual(self.load.call_count, 2)
        self.now += 1
        recovered = self.client.get("/api/dashboard").json
        self.assertEqual(recovered["database"]["state"], "ok")
        self.assertEqual(recovered["startpage"]["PV_gesamt"], 0)
        self.assertEqual(recovered["sprit"], {})
        self.assertEqual(self.load.call_count, 3)

    def test_retries_every_five_minutes_without_http_until_success(self):
        error = mysql.connector.InterfaceError(errno=2003)
        self.load.side_effect = [error, error, {"SolarSOC": 50}]
        self.assertEqual(self.store.get().state, "unavailable")

        for expected_calls in (1, 2):
            self.assertEqual(self.timer.call_count, expected_calls)
            delay, callback = self.timer.call_args.args
            self.assertEqual(delay, 300)
            self.now += delay
            callback()

        self.assertEqual(self.timer.call_count, 2)
        self.assertEqual(self.load.call_count, 3)
        self.assertEqual(self.store.get().panel["startpage"]["SolarSOC"], 50)

    def test_concurrent_requests_share_one_attempt(self):
        started, release = Event(), Event()

        def delayed_failure():
            started.set()
            self.assertTrue(release.wait(5))
            raise mysql.connector.InterfaceError(errno=2003)

        self.load.side_effect = delayed_failure
        with ThreadPoolExecutor(max_workers=8) as pool:
            first = pool.submit(self.store.get)
            self.assertTrue(started.wait(5))
            rest = [pool.submit(self.store.get) for _ in range(7)]
            release.set()
        self.assertTrue(all(job.result().state == "unavailable" for job in [first, *rest]))
        self.load.assert_called_once()

    def test_service_endpoint_works_independently(self):
        with patch("app.requests.get", side_effect=requests.ConnectionError):
            services = self.client.get("/api/services").json
        self.assertEqual(set(services), {"KitchenOwl", "Portainer", "PiHole"})
        self.assertTrue(all(not service["online"] and service["code"] is None for service in services.values()))
        self.load.assert_not_called()

    def test_missing_and_invalid_configuration(self):
        for env in ({}, {"DB_NAME": "test", "DB_USER": "test", "DB_PORT": "abc"}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                result = MeasurementStore().get()
                self.assertEqual(result.state, "unconfigured")
                with self.assertRaises(DatabaseConfigError):
                    database_options()

    def test_missing_watts_do_not_become_zero(self):
        data = build_panel({
            "PV_Ost": "defekt", "PV_West": Decimal("1900.1"), "SolarSOC": 0,
            "TemperaturMomentan": None, "SonnenaufgangHeute": "07:15",
            "BMW_VerbleinderTank": 24, "SensorStatusWohnzimmer": "online",
        })
        self.assertIsNone(data["startpage"]["PV_gesamt"])
        self.assertEqual(data["solar"], {"PV_West": {"wert": 1.9}, "SolarSOC": {"wert": 0}})
        self.assertEqual(data["wetter"], {"SonnenaufgangHeute": "07:15"})
        self.assertEqual(data["sensoren"]["BMW_VerbleinderTank"], 24)

    def test_cursor_and_connection_close_on_second_query_failure(self):
        connection, cursor = MagicMock(), MagicMock()
        connection.__enter__.return_value = connection
        connection.cursor.return_value.__enter__.return_value = cursor
        cursor.execute.side_effect = [None, ReadTimeoutError()]
        cursor.fetchone.return_value = (900,)
        with patch("panel_data.database_options", return_value={}), \
                patch("panel_data.mysql.connector.connect", return_value=connection):
            with self.assertRaises(mysql.connector.Error):
                read_values()
        connection.cursor.return_value.__exit__.assert_called_once()
        connection.__exit__.assert_called_once()


class EvccTests(unittest.TestCase):
    def test_existing_time_windows_and_thresholds(self):
        for hour, soc, target in [
            (8, 100, False), (9, 20, True), (11, 15, None), (11, 14.9, False),
            (12, 85, True), (18, 75, None), (18, 74.9, False), (19, 100, False),
        ]:
            with self.subTest(hour=hour, soc=soc):
                self.assertIs(evcc.charging_target(hour, soc), target)

    def test_dry_run_and_incomplete_state_never_send_commands(self):
        session = Mock()
        payload = {"battery": {"soc": 90}, "loadpoints": [{"mode": "off", "alwaysCharge": "off"}]}
        session.get.return_value.json.return_value = {"result": payload}
        with patch("evcc.EVCC_DRY_RUN", True), patch("evcc.datetime") as clock:
            clock.now.return_value.hour = 13
            evcc.control_once(session)
        session.post.assert_not_called()
        del payload["battery"]["soc"]
        with self.assertRaises(KeyError):
            evcc.control_once(session)
        session.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
