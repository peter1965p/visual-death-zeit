"""Root-Helfer der Zeitmaschine: legt btrfs-Schnappschüsse an, räumt auf, löscht, sichert auf ein Laufwerk, stellt Systemdateien wieder her.

Aufruf (als root, vom systemd-Zeitplan oder über pkexec aus der Oberfläche):
    python3 -m vdzeit.helfer schnappschuss [--manuell]
    python3 -m vdzeit.helfer aufraeumen
    python3 -m vdzeit.helfer loeschen QUELLE NAME
    python3 -m vdzeit.helfer ziel
    python3 -m vdzeit.helfer wiederherstellen QUELLE NAME RELATIV [kopie|ersetzen]
    python3 -m vdzeit.helfer konfig SCHLUESSEL=WERT …
    python3 -m vdzeit.helfer status

Sicherheit: QUELLE ist `home` oder `system`, NAME muss genau das Namensmuster eines Schnappschusses haben, RELATIV darf den
Schnappschuss nicht verlassen (kein `..`, keine Links nach außen). Alles andere bricht ab.
Einstellungen: /etc/visual-death-zeit.conf (Zeilen `schluessel = wert`).
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import kern

KONFIG = Path(os.environ.get("VDZEIT_KONFIG", "/etc/visual-death-zeit.conf"))
VORGABE = {"quellen": "home,system", "ziel": "", "stunden": "24", "tage": "14", "wochen": "8", "monate": "12"}


def konfig_lesen(datei: Path | None = None) -> dict:
    werte = dict(VORGABE)
    try:
        for zeile in (datei or KONFIG).read_text(encoding="utf-8").splitlines():
            zeile = zeile.strip()
            if zeile and not zeile.startswith("#") and "=" in zeile:
                k, v = zeile.split("=", 1)
                if k.strip() in VORGABE:
                    werte[k.strip()] = v.strip()
    except OSError:
        pass
    return werte


def regeln(konf: dict) -> dict:
    ergebnis = {}
    for stufe, standard in kern.STANDARD_REGELN.items():
        try:
            ergebnis[stufe] = max(0, min(int(konf.get(stufe, standard)), 400))
        except ValueError:
            ergebnis[stufe] = standard
    return ergebnis


def quellen(konf: dict) -> list[str]:
    return [q for q in (x.strip() for x in konf["quellen"].split(",")) if q in kern.QUELLEN]


def _btrfs(*args: str, runner=subprocess.run):
    r = runner(["btrfs", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"btrfs {' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def anlegen(quelle: str, manuell: bool = False, jetzt: datetime | None = None, archiv: Path | None = None, runner=subprocess.run) -> kern.Schnappschuss | None:
    """Einen lesbaren Schnappschuss der Quelle anlegen (None, wenn es diese Sekunde schon einen gibt)."""
    archiv = archiv or kern.ARCHIV
    s = kern.Schnappschuss((jetzt or datetime.now()).replace(microsecond=0), quelle, manuell)
    ziel = archiv / quelle / s.name
    if ziel.exists():
        return None
    ziel.parent.mkdir(parents=True, exist_ok=True)
    _btrfs("subvolume", "snapshot", "-r", str(kern.QUELLEN[quelle]), str(ziel), runner=runner)
    return s


def loeschen(s: kern.Schnappschuss, archiv: Path | None = None, runner=subprocess.run) -> None:
    pfad = (archiv or kern.ARCHIV) / s.quelle / s.name
    _btrfs("subvolume", "delete", str(pfad), runner=runner)


def aufraeumen(konf: dict, jetzt: datetime | None = None, archiv: Path | None = None, runner=subprocess.run) -> list[str]:
    geloescht = []
    jetzt = jetzt or datetime.now()
    for q in quellen(konf):
        for s in kern.zu_loeschen(kern.auflisten(q, archiv or kern.ARCHIV), jetzt, regeln(konf)):
            loeschen(s, archiv, runner)
            geloescht.append(f"{q}/{s.name}")
    return geloescht


def sichern(konf: dict, manuell: bool = False, jetzt: datetime | None = None, archiv: Path | None = None, runner=subprocess.run, frei=kern.frei_anteil) -> dict:
    """Schnappschüsse aller eingestellten Quellen anlegen, dann aufräumen. Bei zu wenig freiem Platz erst aufräumen; reicht es
    danach immer noch nicht, wird nichts angelegt (die Sicherung füllt die Platte nie)."""
    ergebnis = {"angelegt": [], "geloescht": [], "uebersprungen": ""}
    if frei("/") < kern.MIN_FREI:
        ergebnis["geloescht"] += aufraeumen(konf, jetzt, archiv, runner)
        if frei("/") < kern.MIN_FREI:
            ergebnis["uebersprungen"] = "zu wenig freier Platz"
            return ergebnis
    for q in quellen(konf):
        s = anlegen(q, manuell, jetzt, archiv, runner)
        if s:
            ergebnis["angelegt"].append(f"{q}/{s.name}")
    if not manuell:
        ergebnis["geloescht"] += aufraeumen(konf, jetzt, archiv, runner)
    return ergebnis


def ziel_sichern(konf: dict, archiv: Path | None = None, runner=subprocess.run) -> dict:
    """Fehlende Schnappschüsse auf ein btrfs-Laufwerk kopieren (btrfs send/receive, nach dem ersten Mal nur die Unterschiede).
    Ziel: ein Ordner auf einem eingehängten btrfs-Dateisystem; darin entsteht je Quelle ein Unterordner."""
    archiv = archiv or kern.ARCHIV
    if not konf["ziel"]:
        return {"kopiert": [], "hinweis": "kein Sicherungsziel eingestellt"}
    ziel = Path(konf["ziel"])
    if not ziel.is_dir():
        raise RuntimeError("Sicherungsziel nicht erreichbar (Laufwerk eingesteckt und eingehängt?)")
    kopiert = []
    for q in quellen(konf):
        dort = ziel / q
        dort.mkdir(parents=True, exist_ok=True)
        lokal = kern.auflisten(q, archiv)
        vorhanden = {s.name for s in kern.auflisten(q, ziel)}
        letzter_gemeinsamer = None
        for s in lokal:
            if s.name in vorhanden:
                letzter_gemeinsamer = s
                continue
            vorgaenger = ["-p", str(archiv / q / letzter_gemeinsamer.name)] if letzter_gemeinsamer else []
            cmd_send = ["btrfs", "send", "-q", *vorgaenger, str(archiv / q / s.name)]
            sender = subprocess.Popen(cmd_send, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            empfaenger = runner(["btrfs", "receive", str(dort)], stdin=sender.stdout, capture_output=True, text=True)
            sender.stdout.close()
            fehler_send = sender.stderr.read().decode(errors="replace")
            if sender.wait() != 0 or empfaenger.returncode != 0:
                raise RuntimeError(f"Sicherung von {q}/{s.name} fehlgeschlagen: {(fehler_send or empfaenger.stderr).strip()[:300]}")
            kopiert.append(f"{q}/{s.name}")
            letzter_gemeinsamer = s
        # Auf dem Laufwerk gilt dieselbe Aufbewahrung – aber der jüngste gemeinsame Stand bleibt immer, damit die nächste Sicherung auf ihm aufbauen kann
        for s in kern.zu_loeschen(kern.auflisten(q, ziel), datetime.now(), regeln(konf)):
            if letzter_gemeinsamer is not None and s.name == letzter_gemeinsamer.name:
                continue
            _btrfs("subvolume", "delete", str(ziel / q / s.name), runner=runner)
    return {"kopiert": kopiert}


def sicherer_pfad(quelle: str, name: str, relativ: str, archiv: Path | None = None) -> Path:
    """Pfad im Schnappschuss prüfen: gültige Quelle, genaues Namensmuster, kein Ausbruch aus dem Schnappschuss."""
    if quelle not in kern.QUELLEN:
        raise ValueError("unbekannte Quelle")
    if kern.name_lesen(name) is None:
        raise ValueError("ungültiger Schnappschuss-Name")
    wurzel = ((archiv or kern.ARCHIV) / quelle / name).resolve()
    ziel = (wurzel / relativ.lstrip("/")).resolve()
    if ziel != wurzel and wurzel not in ziel.parents:
        raise ValueError("Pfad verlässt den Schnappschuss")
    return ziel


def wiederherstellen(quelle: str, name: str, relativ: str, modus: str = "kopie", archiv: Path | None = None, jetzt: datetime | None = None,
                     runner=subprocess.run, live_wurzel: Path | None = None) -> Path:
    """Datei oder Ordner aus dem Schnappschuss zurückholen. „kopie“: neben das Original, mit Zeitstempel im Namen.
    „ersetzen“: erst ein Schnappschuss von Hand (so bleibt der heutige Stand erreichbar), dann überschreiben."""
    if modus not in ("kopie", "ersetzen"):
        raise ValueError("Modus: kopie oder ersetzen")
    quelle_pfad = sicherer_pfad(quelle, name, relativ, archiv)
    if not quelle_pfad.exists():
        raise FileNotFoundError(str(quelle_pfad))
    wurzel = (live_wurzel or kern.QUELLEN[quelle]).resolve()
    heute = (wurzel / relativ.lstrip("/")).resolve()          # Links werden aufgelöst: geschrieben wird nie durch einen Link nach außen
    if heute != wurzel and wurzel not in heute.parents:
        raise ValueError("Ziel liegt außerhalb der Quelle")
    stempel = (jetzt or datetime.now()).strftime("%Y-%m-%d %H.%M")
    if modus == "kopie":
        ziel = heute.with_name(f"{heute.stem} (wiederhergestellt {stempel}){heute.suffix}") if not quelle_pfad.is_dir() else heute.with_name(f"{heute.name} (wiederhergestellt {stempel})")
    else:
        ziel = heute
        if heute.exists() and live_wurzel is None:
            anlegen(quelle, True, jetzt, archiv, runner)
    if quelle_pfad.is_dir():
        shutil.copytree(quelle_pfad, ziel, symlinks=True, dirs_exist_ok=(modus == "ersetzen"))
    else:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(quelle_pfad, ziel)
    return ziel


def konfig_schreiben(aenderungen: dict, datei: Path | None = None) -> dict:
    """Einstellungen speichern. Nur bekannte Schlüssel; Zahlen müssen Zahlen sein, `quellen` nur home/system, `ziel` ein absoluter Pfad ohne Zeilenumbruch."""
    konf = konfig_lesen(datei)
    for k, v in aenderungen.items():
        v = str(v).strip()
        if k not in VORGABE:
            raise ValueError(f"unbekannter Schlüssel: {k}")
        if k in kern.STANDARD_REGELN and not (v.isdigit() and 0 <= int(v) <= 400):
            raise ValueError(f"{k}: Zahl von 0 bis 400 erwartet")
        if k == "quellen" and not ({x.strip() for x in v.split(",")} <= set(kern.QUELLEN) and v):
            raise ValueError("quellen: home und/oder system")
        if k == "ziel" and v and (not v.startswith("/") or "\n" in v or "\r" in v or ".." in v.split("/")):
            raise ValueError("ziel: absoluter Pfad erwartet")
        konf[k] = v
    ziel = datei or KONFIG
    ziel.write_text("# Visual Death Zeit – Einstellungen (von der Oberfläche geschrieben)\n" + "".join(f"{k} = {konf[k]}\n" for k in VORGABE), encoding="utf-8")
    return konf


def status(konf: dict, archiv: Path | None = None) -> dict:
    return {"quellen": {q: [s.name for s in kern.auflisten(q, archiv or kern.ARCHIV)] for q in quellen(konf)},
            "frei": round(kern.frei_anteil("/"), 3), "ziel": konf["ziel"]}


def main(argv: list[str]) -> int:
    if os.geteuid() != 0 and not os.environ.get("VDZEIT_KEIN_ROOT"):
        print("Der Helfer läuft nur als root (systemd oder pkexec).", file=sys.stderr)
        return 2
    konf = konfig_lesen()
    try:
        befehl, rest = (argv[0] if argv else ""), argv[1:]
        if befehl == "schnappschuss":
            print(json.dumps(sichern(konf, "--manuell" in rest)))
        elif befehl == "aufraeumen":
            print(json.dumps({"geloescht": aufraeumen(konf)}))
        elif befehl == "loeschen" and len(rest) == 2:
            gelesen = kern.name_lesen(rest[1])
            if rest[0] not in kern.QUELLEN or gelesen is None:
                raise ValueError("ungültige Angaben")
            loeschen(kern.Schnappschuss(gelesen[0], rest[0], gelesen[1]))
        elif befehl == "ziel":
            print(json.dumps(ziel_sichern(konf)))
        elif befehl == "wiederherstellen" and len(rest) in (3, 4):
            print(wiederherstellen(rest[0], rest[1], rest[2], rest[3] if len(rest) == 4 else "kopie"))
        elif befehl == "konfig" and rest:
            konfig_schreiben(dict(a.split("=", 1) for a in rest if "=" in a))
        elif befehl == "status":
            print(json.dumps(status(konf)))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (RuntimeError, ValueError, OSError) as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
