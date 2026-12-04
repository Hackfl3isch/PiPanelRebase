# PiPanel

PiPanel zeigt Wetter, Solarleistung, Sensoren und Spritpreise auf dem Raspberry Pi an. Alle Ansichten und das Scriptable-Widget lesen dieselbe Datenbankkonfiguration.

[Vollständige Wiederaufbau-Anleitung für den Raspberry Pi](INSTALLATION.md)

## Einrichten und starten

Entpacke das Projekt auf dem Pi und wechsle in den Ordner mit `app.py`. Für die Installation brauchst du Python 3.9 oder neuer und das Paket `python3-venv`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
test -e .env || install -m 600 .env.example .env
nano .env
```

Trage in `.env` die Werte aus deiner bisherigen Installation ein.

| Einstellung | Wert |
|---|---|
| `DB_HOST` | Hostname oder IP-Adresse deiner MySQL- oder MariaDB-Instanz |
| `DB_PORT` | Standardmäßig `3306` |
| `DB_NAME` | Datenbank mit den Tabellen `datapoints`, `ts_number` und `ts_string` |
| `DB_USER` | Benutzer mit Leserechten auf diesen Tabellen |
| `DB_PASSWORD` | Passwort des Datenbankbenutzers |

Setze ein Passwort mit Leerzeichen oder `#` in einfache Anführungszeichen. Dollarzeichen bleiben beim Laden der Datei erhalten. PiPanel liest `.env` neben `app.py`, auch beim Start aus einem anderen Arbeitsverzeichnis. Bereits gesetzte Umgebungsvariablen haben Vorrang. Git ignoriert die lokale `.env`.

```bash
.venv/bin/python app.py
```

Öffne auf dem Pi [das Panel](http://localhost:5000). Im Heimnetz erreichst du es über die IP-Adresse des Pi auf Port `5000`. Bei einem bestehenden Autostart verwende den Python-Interpreter aus dieser virtuellen Umgebung und den vollständigen Pfad zur neuen `app.py`. Änderungen an `.env` werden beim nächsten Start geladen.

## Wenn die Datenbank ausfällt

Das Panel begrenzt die Wartezeit für Verbindungsaufbau, Lesen und Schreiben auf jeweils drei Sekunden. Nach jedem fehlgeschlagenen Abruf versucht der Server es nach fünf Minuten erneut, auch bei geschlossenem Browser. Ein erfolgreicher Versuch beendet die Wiederholungen und die regelmäßige Aktualisierung im geöffneten Panel läuft weiter.

- **Beim ersten Start** erscheint ein Hinweis. Für fehlende Werte zeigt das Panel einen Strich. Uhr, Navigation und Dienstprüfung funktionieren weiter.
- **Im laufenden Betrieb** zeigt das Panel die zuletzt erfolgreich gelesenen Werte mit ihrer Abrufzeit. Der Zwischenstand liegt im Arbeitsspeicher und gilt für den laufenden Prozess.
- **Nach der Rückkehr der Datenbank** ersetzt der nächste erfolgreiche Abruf den Zwischenstand. Der Hinweis verschwindet automatisch.

Eine Aktualisierung liest alle benötigten Messwerte mit einer Verbindung und zwei SQL-Abfragen. Für den neuesten Messwert jeder ID nutzen die Abfragen den Zeitstempel `ts` und den Primärschlüssel `(id, ts)`. Seitenaufrufe und API-Abfragen innerhalb von fünf Sekunden verwenden denselben Stand. Ein fehlender PV-Messwert erscheint als Strich, gemessene Null als `0 kW`.

## Schnittstellen und Ladeautomatik

Die einzelnen Datenansichten sind über `/api/startpage`, `/api/wetter`, `/api/sprit`, `/api/solar` und `/api/sensoren` erreichbar. `/api/services` prüft die drei HTTP-Dienste unabhängig von MySQL. `/api/dashboard` bündelt die Messwerte und enthält unter `database` den Status `ok`, `unavailable` oder `unconfigured`.

Die Messdaten-APIs geben auch während eines Ausfalls HTTP 200 zurück. Der Header `X-PiPanel-DB-State` enthält den Datenbankstatus. `X-PiPanel-Updated-At` erscheint ab dem ersten erfolgreichen Abruf. Beim Widget unter `/api/scriptable` enthält `aktualisiert` diesen Zeitpunkt und davor `null`.

Die Adressen von Grafana, KitchenOwl, Portainer, Pi-hole und EVCC lassen sich bei Bedarf in derselben `.env` ändern. Die Ladeautomatik ist standardmäßig deaktiviert. Zum Prüfen der bestehenden Regeln beim Start über `app.py` setzt du `EVCC_ENABLED=true` und `EVCC_DRY_RUN=true`. In diesem Modus stehen die geplanten Schaltbefehle im Protokoll. Mit `EVCC_DRY_RUN=false` sendet die aktivierte Automatik die Befehle an Ladepunkt 1.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```
