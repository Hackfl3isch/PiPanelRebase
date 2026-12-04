# PiPanel auf einem Ersatz-Raspberry-Pi einrichten

Diese Anleitung richtet Raspberry Pi OS mit Desktop, den Dienst `panel.service` und Chromium im Vollbild ein. Sie verwendet wie die getestete Installation den Benutzer `pi`, den Hostnamen `Bildschirm`, den Ordner `/home/pi/panel-app-test/PiPanel` und Port `5000`. Bei einem anderen Benutzernamen musst du die Pfade und `User=` im Dienst anpassen.

## 1. Raspberry Pi OS vorbereiten

1. Schreibe mit Raspberry Pi Imager **Raspberry Pi OS mit Desktop** auf die neue SD-Karte. Verwende nach Möglichkeit die 64-Bit-Version.
2. Lege in den Einstellungen des Imagers den Benutzer `pi` und den Hostnamen `Bildschirm` an. Aktiviere SSH und richte bei Bedarf WLAN ein.
3. Starte den Pi und melde dich an. Mit `hostname -I` siehst du seine IP-Adresse.
4. Installiere auf dem Pi die benötigten Pakete.

```bash
sudo apt update
sudo apt install python3-venv unzip curl chromium
```

Der folgende Browser-Autostart setzt Raspberry Pi OS Desktop mit **labwc** voraus. Eine ältere Desktop-Installation kann einen anderen Autostart verwenden.

## 2. Projekt kopieren und Python einrichten

Führe auf deinem Computer im Download-Ordner den folgenden Befehl aus. Ersetze `192.168.178.38` durch die IP-Adresse des Ersatz-Pi.

```bash
scp PiPanel-Fertig.zip pi@192.168.178.38:~/
```

Führe auf dem Pi aus:

```bash
mkdir -p ~/panel-app-test
unzip ~/PiPanel-Fertig.zip -d ~/panel-app-test
cd ~/panel-app-test/PiPanel
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## 3. Datenbankzugang einrichten

Wenn du die bisherige `.env` gesichert hast, kopiere sie neben `app.py` und setze die Dateirechte mit `chmod 600 .env`. Andernfalls verwende die mitgelieferte Vorlage:

```bash
cd ~/panel-app-test/PiPanel
test -e .env || install -m 600 .env.example .env
nano .env
```

| Einstellung | Eintrag |
|---|---|
| `DB_HOST` | Hostname oder IP-Adresse deines MySQL- oder MariaDB-Servers |
| `DB_PORT` | Standardwert `3306` |
| `DB_NAME` | Name der bestehenden Messdatenbank |
| `DB_USER` und `DB_PASSWORD` | Zugang mit Leserechten auf die Messdatentabellen |

Die Datenbank muss die Tabellen `datapoints`, `ts_number` und `ts_string` enthalten. Die Messwertabfragen nutzen den Primärschlüssel `(id, ts)` der beiden Zeitreihentabellen. Falls die Datenbank selbst auf dem ausgefallenen Pi lag, musst du sie aus einer eigenen Sicherung wiederherstellen. Das Projekt-ZIP enthält keine Messdatenbank.

Wenn sich Adressen in deinem Heimnetz geändert haben, prüfe die optionalen URLs in `.env.example`. Die EVCC-Ladeautomatik ist standardmäßig deaktiviert. Bewahre die echte `.env` mit deinen übrigen Sicherungen auf und lade für GitHub nur `.env.example` hoch.

Teste den Zugriff vom Pi aus:

```bash
.venv/bin/python -c 'from panel_data import read_values; print(len(read_values()), "Werte gelesen")'
```

Dein bisheriger Pi hat dabei 50 Werte gelesen. Die Anzahl kann sich je nach verfügbaren Messwerten ändern.

## 4. PiPanel beim Systemstart starten

Dieser Block gilt für einen frischen Pi ohne vorhandenen `panel.service`. Falls du das dokumentierte Setup auf dem bisherigen Pi aktualisierst, verwende den vorhandenen Dienst und dessen Autostart.

```bash
sudo tee /etc/systemd/system/panel.service >/dev/null <<'UNIT'
[Unit]
Description=Smart Panel Flask App
After=network.target

[Service]
User=pi
WorkingDirectory=/home/pi/panel-app-test/PiPanel
ExecStart=/home/pi/panel-app-test/PiPanel/.venv/bin/python /home/pi/panel-app-test/PiPanel/app.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now panel.service
```

Prüfe nach dem Start, ob der Webserver und der Datenbankabruf funktionieren:

```bash
systemctl status panel.service --no-pager -l
curl -sS -D - -o /dev/null http://127.0.0.1:5000/api/dashboard
```

`HTTP 200` bestätigt, dass das Panel erreichbar ist. `X-PiPanel-DB-State: ok` bestätigt, dass der Datenbankabruf funktioniert. Bei einem Ausfall bleiben die zuletzt gelesenen Werte mit ihrer Abrufzeit sichtbar. Das Panel versucht alle fünf Minuten erneut zu lesen, bis ein Abruf erfolgreich ist.

## 5. Chromium am Bildschirm automatisch öffnen

1. Starte auf dem Pi `sudo raspi-config`. Wähle unter **System Options → Boot / Auto Login** die Option **Desktop Autologin**.
2. Erstelle als Benutzer `pi` ein Startskript. Es wartet auf die Web-App und öffnet Chromium, sobald das Panel erreichbar ist. Bei einem Datenbankausfall erscheint dadurch die Panel-Seite mit ihrem Datenbankhinweis.

```bash
mkdir -p ~/bin ~/.config/labwc
cat > ~/bin/pipanel-kiosk.sh <<'SCRIPT'
#!/bin/sh
url=http://127.0.0.1:5000/
until curl --fail --silent --max-time 8 "$url" >/dev/null; do
    sleep 2
done
exec chromium --kiosk --no-first-run --noerrdialogs "$url"
SCRIPT
chmod +x ~/bin/pipanel-kiosk.sh
nano ~/.config/labwc/autostart
```

3. Ergänze am Ende der Autostart-Datei diese Zeile und behalte vorhandene Einträge bei:

```sh
"$HOME/bin/pipanel-kiosk.sh" &
```

4. Starte den Pi mit `sudo reboot` neu. Der Desktop sollte sich anmelden, Chromium im Vollbild öffnen und das Panel auf dem angeschlossenen Bildschirm anzeigen.

[Offizielle Raspberry-Pi-Anleitung zum Chromium-Kioskmodus](https://www.raspberrypi.com/tutorials/how-to-use-a-raspberry-pi-in-kiosk-mode/)

## 6. Fehler eingrenzen

| Symptom | Prüfung |
|---|---|
| Chromium zeigt „Verbindung verweigert“ | `systemctl status panel.service --no-pager -l` und `sudo journalctl -u panel.service -n 40 --no-pager` zeigen, ob die App gestartet ist. |
| Die Seite öffnet sich manuell, aber nicht beim Booten | Prüfe Desktop-Autologin und den Eintrag in `~/.config/labwc/autostart`. Teste `~/bin/pipanel-kiosk.sh` in einem Terminal am Desktop. |
| Das Panel zeigt keine Daten | Prüfe `.env`, die Erreichbarkeit des Datenbankservers und die Meldungen im Journal. Nach einer Änderung an `.env` starte den Dienst mit `sudo systemctl restart panel.service` neu. |
| Das Entpacken meldet einen Fehler | Kopiere die ZIP-Datei erneut vom Computer und prüfe den freien Platz mit `df -h ~`. |

## Auf GitHub hochladen

Entpacke `PiPanel-Fertig.zip` auf deinem Computer. Übernimm **den Inhalt** des Ordners `PiPanel` in das Stammverzeichnis deines GitHub-Repositories. Dazu gehören die versteckten Dateien `.env.example` und `.gitignore`. Die lokale `.env` und die virtuelle Umgebung `.venv` gehören nur auf den Pi.
