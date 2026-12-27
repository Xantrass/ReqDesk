# ReqDesk – schlankes Requirements-Management für den Privatgebrauch

ReqDesk ist eine kleine, selbst gehostete Web-App zum Erfassen, Strukturieren, Verlinken und Nachverfolgen von Anforderungen, angelehnt an die Arbeitsweise gängiger Requirements-Management-Tools (Live-Dokumente, Work Items, Traceability).

- **Keine Abhängigkeiten:** nur Python ≥ 3.9 (Standardbibliothek) und SQLite. Kein Docker, kein `pip install`, kein Node.
- **Schlank:** ~30–40 MB RAM im Leerlauf, Start in < 1 s. Läuft problemlos in einer kleinen Proxmox-VM oder einem LXC-Container (1 vCPU, 256–512 MB RAM).
- **Schnell:** 5 000 Elemente werden in ~60 ms geladen (≈ 120 KB komprimiert übers Netz).

## Einblicke

**Dokumentansicht** mit Gliederung, Inline-Bearbeitung und Detailbereich

![Dokumentansicht: links die Gliederung, in der Mitte das Lastenheft, rechts die Eigenschaften des gewählten Elements](screenshots/dokument.png)

**Tabellenansicht** mit Filtern, Spaltenauswahl und direkter Änderung von Status und Priorität

![Tabellenansicht: Liste der Testfälle mit Status, Priorität, Dokument und Anzahl der Links](screenshots/tabelle.png)

**Traceability-Matrix** zwischen Anforderungen und Testfällen

![Traceability-Matrix: Anforderungen als Zeilen, Testfälle als Spalten, Pfeile markieren Links](screenshots/traceability.png)

## Funktionen

| Bereich | Was geht |
|---|---|
| **Projekte** | Mehrere Projekte mit eigenem ID-Präfix (`SYS-1`, `SYS-2` …) und eigener Konfiguration |
| **Dokumentansicht** | Wie ein lebendes Dokument: nummerierte Überschriften (1, 1.1 …), Gliederung, Inline-Bearbeitung per Doppelklick, Einfügen/Verschieben/Ein- und Ausrücken (ganze Kapitel), Filter im Dokument, Tastaturbedienung |
| **Tabellenansicht** | Filter (Text, Typ, Status, Priorität, Dokument, Zuständig, Links/ohne Links/verdächtig), Sortierung, Spaltenauswahl, Status/Priorität direkt in der Zelle ändern, Mehrfachauswahl mit Sammelaktionen, CSV der gefilterten Ansicht |
| **Gespeicherte Ansichten** | Filter, Sortierung und Spalten der Tabelle unter einem Namen speichern; für alle im Projekt, auch per Link aufrufbar (`?view=…`) |
| **Papierkorb** | Gelöschte Elemente und Dokumente mit Links, Kommentaren und Baselines zurückholen; endgültig löschen nur Administratoren |
| **Work Items** | Typen, Status, Prioritäten, Zuständige, Tags, eigene Felder, Markdown-Beschreibung (Listen, Tabellen, Code, `[[ID]]`-Verweise), Kommentare, vollständige Änderungshistorie, frühere Stände ansehen und wiederherstellen |
| **Anforderungsart (IREB)** | Funktional, Qualität, Randbedingung: im Dokument direkt wählbar, in der Tabelle filterbar und per Sammelaktion setzbar, mit eigener Statistik |
| **Weitere IREB-Bausteine** | Verbindlichkeit (Muss/Soll/Kann), Abnahmekriterium, Elementtypen Ziel, Stakeholder und Glossarbegriff |
| **Bilder** | PNG, JPEG, GIF und WebP an Elemente hängen: per Strg+V in die Beschreibung, durch Hineinziehen (ins Textfeld, auf ein Element im Dokument oder in den Reiter „Bilder“) oder über die Dateiauswahl. Im Text eingebettet (`![Text](anhang:ID)`) oder als Vorschau unter dem Element, Klick öffnet die Großansicht. Große Fotos werden vor dem Hochladen verkleinert, höchstens 10 MB je Bild |
| **Flowcharts** | Mermaid-Flowcharts (```` ```mermaid ````) in jeder Beschreibung, als Grafik im Dokument sowie im HTML-/PDF-Export; ohne externe Bibliothek (kein `subgraph`, keine anderen Diagrammarten) |
| **Textsperre je Status** | Projekteinstellungen → Status → „Text änderbar“: ohne Haken sind Titel und Beschreibung in diesem Status gesperrt (auch beim CSV-Import) |
| **Verlinkung** | Rollen mit Vorwärts-/Rückwärtsnamen (verifiziert / wird verifiziert durch …), projektübergreifend möglich |
| **Verdächtige Links** | Ändert sich Titel oder Beschreibung eines Elements, werden darauf zeigende Links als ⚠ verdächtig markiert, bis sie bestätigt werden |
| **Traceability** | Matrix (Zeilen/Spalten nach Typ und Dokument, Links per Klick anlegen/entfernen), Abdeckungsregeln, Ad-hoc-Lückenanalyse, Trace-Baum (ein- und ausgehend), Liste verdächtiger Links |
| **Statistiken** | Kennzahlen, Verteilung nach Status/Typ/Priorität/Dokument/Zuständigen/Linkrollen, Abdeckung, Aktivität der letzten 12 Wochen, letzte Änderungen (Balken klicken → gefilterte Tabelle) |
| **Baselines** | Eingefrorene Dokumentstände ansehen und mit dem aktuellen Stand vergleichen |
| **Import** | CSV (Excel, Trennzeichen und Kodierung werden erkannt, Aktualisieren über ID), ReqIF / ReqIFz (Austausch mit gängigen Requirements-Management-Tools), ReqDesk-JSON |
| **ReqIF-Abgleich** | ReqIF-Datei mit einem bestehenden Dokument abgleichen: geänderte, neue und fehlende Elemente sowie die Reihenfolge vorher prüfen, einzeln auswählen und in einem Schritt übernehmen (vorher automatisch eine Baseline) |
| **Export** | Projekt: JSON (verlustfrei, mit Bildern), ReqIF, CSV · Dokument: HTML (auch für Word), Druck/PDF, Markdown, CSV, ReqIF · Bilder sind in HTML und Markdown eingebettet; mit Bildern wird ReqIF zum ReqIFz-Archiv |
| **Mehrbenutzer (eingeschränkt)** | Benutzerkonten, Live-Aktualisierung (Polling alle 4 s), Bearbeitungssperren pro Element (🔒 „wird gerade von X bearbeitet“), Konflikterkennung über Versionsnummern |
| **Sonstiges** | Heller/dunkler Modus, globale Suche (`/`), Datenbanksicherung per Klick und täglich automatisch |

### Tastenkürzel in der Dokumentansicht

`↑`/`↓` auswählen · `Enter` bearbeiten · `Strg+Enter` speichern · `Esc` abbrechen · `Alt+↑/↓` verschieben (Überschriften samt Kapitel) · `Tab`/`Umschalt+Tab` Überschriftenebene · `N` neues Element (gleicher Typ wie ausgewählt) · `H` neue Überschrift · `I` Detailpanel · `Entf` löschen · Ziehen am Griff `⠿` links neben einem Element verschiebt es (Überschriften samt Kapitel), Ablegen auf einem Dokument in der Projektleiste verschiebt es ans Ende dieses Dokuments · `G` „Gehe zu“: ID eingeben (z. B. `LM-42` oder nur `42`) und Enter, springt zum Element, auch in einem anderen Dokument

## Schnellstart (lokal ausprobieren)

```powershell
python server.py --port 8080
```

Dann <http://localhost:8080> öffnen. Beim ersten Aufruf legst du das Administratorkonto an und kannst optional ein Demo-Projekt erzeugen.

## Installation auf einer Proxmox-VM (Debian/Ubuntu)

1. Ordner auf die VM kopieren, z. B. `scp -r ReqDesk user@vm:/tmp/reqdesk`
2. Auf der VM:
   ```sh
   cd /tmp/reqdesk
   sudo sh deploy/install.sh
   ```
   Das Skript installiert ggf. `python3`, legt den Systembenutzer `reqdesk` an, kopiert die App nach `/opt/reqdesk`, die Daten liegen in `/var/lib/reqdesk`, und richtet den systemd-Dienst `reqdesk` (Port 8080) sowie die tägliche Sicherung ein.
3. Browser: `http://<IP-der-VM>:8080`

**Update:** neue Dateien wie bei der Installation in den Ordner auf der VM kopieren und `sudo sh deploy/install.sh` erneut ausführen. Das Skript sichert zuerst die Datenbank (`/var/lib/reqdesk/backups/vor-update-…db`), tauscht die Dateien aus und startet den Dienst neu. Die Daten bleiben erhalten.

**Logs:** `journalctl -u reqdesk -f`

### Konfiguration

Kommandozeile oder Umgebungsvariablen (in der systemd-Unit anpassbar):

| Option | Umgebungsvariable | Standard |
|---|---|---|
| `--host` | `REQDESK_HOST` | `0.0.0.0` |
| `--port` | `REQDESK_PORT` | `8080` |
| `--data` | `REQDESK_DATA` | `./data` |
| `--secure-cookie` | `REQDESK_SECURE_COOKIE=1` | aus (einschalten hinter HTTPS-Proxy) |
| `--verbose` | – | Zugriffe protokollieren |

Hilfsbefehle:

```sh
# Passwort zurücksetzen bzw. Admin anlegen
sudo -u reqdesk python3 /opt/reqdesk/server.py --data /var/lib/reqdesk --set-password admin
# Sicherung erstellen
sudo -u reqdesk python3 /opt/reqdesk/server.py --data /var/lib/reqdesk --backup /tmp/reqdesk.db
```

### Datensicherung

- In der App: *Benutzer & Sicherung → Datenbank herunterladen* (konsistenter Snapshot).
- Automatisch täglich um 3 Uhr nach `/var/lib/reqdesk/backups` (14 Stände), eingerichtet durch `install.sh`. Prüfen mit `systemctl list-timers reqdesk-backup`, sofort auslösen mit `sudo systemctl start reqdesk-backup`.
- Diese Stände liegen auf derselben Platte wie die App. Den Container deshalb zusätzlich in den Proxmox-Backupplan aufnehmen.
- Wiederherstellen:
  ```sh
  sudo systemctl stop reqdesk
  sudo rm -f /var/lib/reqdesk/reqdesk.db-wal /var/lib/reqdesk/reqdesk.db-shm
  sudo install -o reqdesk -g reqdesk -m 640 /var/lib/reqdesk/backups/DATEI.db /var/lib/reqdesk/reqdesk.db
  sudo systemctl start reqdesk
  ```

### Zugriff von außen / HTTPS

ReqDesk ist für das Heimnetz gedacht. Für Zugriff von unterwegs am besten über VPN (WireGuard/Tailscale). Wenn du es über das Internet erreichbar machen willst, nur hinter einem Reverse-Proxy mit TLS (z. B. Caddy oder nginx) betreiben und `--secure-cookie` setzen. Beispiel Caddy:

```
reqdesk.example.de {
    reverse_proxy 127.0.0.1:8080
}
```

## Bedienkonzept in Kürze

- **Projekt** → enthält **Dokumente** und **Elemente** (Work Items). Elemente können in einem Dokument stehen oder frei existieren (nur in der Tabelle sichtbar).
- **Überschriften** sind Elemente vom Typ `heading`; sie bilden die Gliederung und werden automatisch nummeriert.
- **Links** haben eine Richtung: *Quelle → Rolle → Ziel*, z. B. „Testfall *verifiziert* Anforderung“. Beim Ziel erscheint die Gegenrichtung („wird verifiziert durch“).
- **Abdeckungsregeln** (Projekteinstellungen) definieren, was „vollständig verlinkt“ heißt, z. B. jede Anforderung braucht einen eingehenden `verifies`-Link von einem Testfall.
- Typen, Status, Prioritäten, Linkrollen, eigene Felder und Abdeckungsregeln sind pro Projekt frei konfigurierbar.

## Mehrbenutzerbetrieb – was geht und was nicht

Bewusst einfach gehalten:

- Mehrere Personen können gleichzeitig arbeiten; Änderungen anderer erscheinen nach spätestens ~4 s automatisch.
- Wer ein Element bearbeitet, sperrt es für andere (Sperre läuft nach 90 s Inaktivität ab).
- Versucht jemand eine veraltete Version zu speichern, gibt es einen Konfliktdialog (Überschreiben oder neu laden).
- **Nicht** vorhanden: gleichzeitiges Tippen im selben Text (kein Google-Docs-Echtzeit-Editing), feingranulare Rechte (alle angemeldeten Benutzer dürfen alles bearbeiten, Administratoren zusätzlich Benutzer verwalten und Projekte löschen).

## Projektstruktur

```
server.py        HTTP-Server, Routing, REST-API
store.py         Datenmodell & SQLite-Zugriff, Sperren, Änderungsprotokoll, Statistik
exchange.py      Import/Export: CSV, JSON, ReqIF, HTML, Markdown, Demo-Projekt
static/          Frontend (Vanilla JS, kein Build-Schritt)
deploy/          systemd-Units (Dienst, tägliche Sicherung), Installations- und Backup-Skript
tests/           API-Smoke-Test und Lasttest
```

Tests ausführen:

```powershell
python tests/smoke_test.py
```

```powershell
python tests/perf_test.py 5000
```

## Mögliche Erweiterungen

Anhänge anderer Dateitypen, feinere Rollen und Rechte, Volltextsuche mit SQLite FTS5, Word-Export (.docx), Echtzeit-Updates per Server-Sent Events.
