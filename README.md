# Visual Death Zeit

Die Zeitmaschine für Visual Death OS: stündliche, schreibgeschützte **btrfs-Schnappschüsse** von `/home` und dem System, ein **Zeitstrahl** zum Durchblättern und Dateien oder Ordner aus der Vergangenheit **zurückholen**.

- **Zeitstrahl rechts:** „Jetzt“ und jeder Schnappschuss; Pfeiltasten, Bild auf/ab, Klick. Links der Ordner so, wie er damals war – mit Zustand je Eintrag: *geändert*, *heute gelöscht*, *nur heute*.
- **Wiederherstellen:** „Als Kopie“ legt die alte Fassung mit Datum im Namen neben die heutige; „Ersetzen“ schiebt die heutige in den Papierkorb (Dateien) bzw. hält sie in einem Schnappschuss fest (System) und setzt die alte an ihre Stelle.
- **Aufbewahrung:** 24 stündliche, 14 tägliche, 8 wöchentliche und 12 monatliche Stände (einstellbar). Von Hand angelegte („Jetzt sichern“) bleiben immer. Unter 10 % freiem Platz wird erst aufgeräumt, reicht es nicht, wird nichts angelegt.
- **Sicherungsziel (optional):** dieselben Schnappschüsse per `btrfs send/receive` auf ein zweites btrfs-Laufwerk, nach dem ersten Mal nur die Unterschiede.

Schnappschüsse sind keine Datensicherung gegen Plattenausfall – dafür ist das Sicherungsziel auf einem **anderen** Laufwerk da.

## Installieren

```
sudo sh install.sh               # Programm, Starter, Rechteregeln, stündlicher Zeitplan
sudo sh install.sh --entfernen   # wieder entfernen (Schnappschüsse bleiben)
```

Als Paket: `visualdeath-zeit` aus der Visual-Death-Paketquelle (`itlab-paketquelle-einrichten`). Voraussetzung: Dateisystem **btrfs** mit Subvolumes `@` und `@home` (Standard in Visual Death OS), Python 3, PyQt6, polkit.

## Wie es gebaut ist

| Teil | Aufgabe |
|---|---|
| `vdzeit/kern.py` | Namen, Auflisten, Aufbewahrung, Vergleich Schnappschuss ↔ heute (ohne Root, vollständig getestet) |
| `vdzeit/helfer.py` | Root-Helfer: anlegen, aufräumen, Sicherungsziel, Wiederherstellen, Einstellungen – prüft jede Eingabe (Namensmuster, kein Ausbruch aus dem Schnappschuss) |
| `vdzeit/oberflaeche.py` | Fenster mit Zeitstrahl |
| `system/` | systemd-Zeitplan (`vd-zeit.timer`), polkit-Regeln (Schnappschuss von Hand ohne Passwort, alles andere mit Anmeldung) |

Schnappschüsse liegen unter `/.zeitmaschine/<home|system>/<JJJJ-MM-TT_HHMMSS>`. Einstellungen: `/etc/visual-death-zeit.conf`.

## Tests

```
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests
sudo python3 tests/echt_btrfs.py      # echter btrfs-Test auf Wegwerf-Subvolumes (Anlegen, nur lesbar, Sicherung per send/receive, Wiederherstellen, Aufräumen)
```

Lizenz: GPL-3.0-or-later.
