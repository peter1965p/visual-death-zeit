"""Echter btrfs-Test auf Wegwerf-Subvolumes (Root nötig):  sudo python3 tests/echt_btrfs.py
Prüft Schnappschuss anlegen, nur lesbar, auflisten, aufräumen, Sicherung auf ein zweites Laufwerk (erst voll, dann nur Unterschiede) und Wiederherstellen."""
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from vdzeit import helfer, kern  # noqa: E402

assert os.geteuid() == 0, "als root starten"


def sh(*a, **kw):
    return subprocess.run(a, check=True, capture_output=True, text=True, **kw)


# Ohne Loop-Geräte: auf dem vorhandenen btrfs (/var/tmp) eigene Wegwerf-Subvolumes anlegen; das „zweite Laufwerk“ ist ein weiterer Ordner
# (send/receive arbeitet auch innerhalb desselben Dateisystems). Es wird nur angefasst, was dieser Test selbst angelegt hat.
tmp = Path(tempfile.mkdtemp(prefix="vdzeit-echt-", dir="/var/tmp"))
subvolumes = []


def neues_subvolume(pfad):
    sh("btrfs", "subvolume", "create", str(pfad))
    subvolumes.append(pfad)


try:
    q, z = tmp / "quelle", tmp / "ziel"
    q.mkdir()
    z.mkdir()
    neues_subvolume(q / "home")
    (q / "home" / "peter").mkdir()
    (q / "home/peter/brief.txt").write_text("Version 1")
    kern.QUELLEN["home"] = q / "home"
    archiv = q / "archiv"
    kern.ARCHIV = archiv
    konf = {**helfer.VORGABE, "quellen": "home", "ziel": str(z / "sicherung")}
    (z / "sicherung").mkdir()

    t0 = datetime(2026, 12, 25, 10, 0, 0)
    s1 = helfer.anlegen("home", False, t0, archiv)
    (q / "home/peter/brief.txt").write_text("Version 2, länger")
    (q / "home/peter/neu.txt").write_text("neu")
    s2 = helfer.anlegen("home", False, t0 + timedelta(hours=1), archiv)
    assert [s.name for s in kern.auflisten("home", archiv)] == [s1.name, s2.name]
    assert (archiv / "home" / s1.name / "peter/brief.txt").read_text() == "Version 1"
    assert (archiv / "home" / s2.name / "peter/brief.txt").read_text() == "Version 2, länger"
    try:
        (archiv / "home" / s1.name / "peter/x").write_text("darf nicht gehen")
        raise SystemExit("Schnappschuss war beschreibbar!")
    except OSError:
        pass
    print("1 anlegen + nur lesbar: ok")

    erg = helfer.ziel_sichern(konf, archiv)
    assert erg["kopiert"] == [f"home/{s1.name}", f"home/{s2.name}"], erg
    assert (z / "sicherung/home" / s2.name / "peter/neu.txt").read_text() == "neu"
    s3 = helfer.anlegen("home", False, t0 + timedelta(hours=2), archiv)
    erg = helfer.ziel_sichern(konf, archiv)
    assert erg["kopiert"] == [f"home/{s3.name}"], erg
    print("2 Sicherung auf zweites Laufwerk (voll, dann nur Unterschiede): ok")

    # Wiederherstellen aus s1 (Version 1) als Kopie und ersetzen, mit echtem Schnappschuss davor
    ziel = helfer.wiederherstellen("home", s1.name, "peter/brief.txt", "kopie", archiv, t0 + timedelta(hours=3), live_wurzel=q / "home")
    assert ziel.read_text() == "Version 1"
    helfer.wiederherstellen("home", s1.name, "peter/brief.txt", "ersetzen", archiv, t0 + timedelta(hours=3), live_wurzel=q / "home")
    assert (q / "home/peter/brief.txt").read_text() == "Version 1"
    print("3 Wiederherstellen: ok")

    # Aufräumen: 3 Tage später sind nur noch Tages-/Wochenstände da
    jetzt = t0 + timedelta(days=40)
    for h in range(3, 24 * 5):
        helfer.anlegen("home", False, t0 + timedelta(days=39) - timedelta(hours=h), archiv)
    vorher = len(kern.auflisten("home", archiv))
    geloescht = helfer.aufraeumen({**konf, "stunden": "24", "tage": "14", "wochen": "4", "monate": "6"}, jetzt, archiv)
    nachher = len(kern.auflisten("home", archiv))
    assert nachher == vorher - len(geloescht) and geloescht, (vorher, nachher)
    print(f"4 Aufräumen: {vorher} → {nachher}: ok")
    print("ALLES OK")
finally:
    # alles unterhalb von tmp entfernen: Schnappschüsse und Subvolumes, tiefste Pfade zuerst (nur Pfade mit dem Namen dieses Tests)
    liste = subprocess.run(["btrfs", "subvolume", "list", "/"], capture_output=True, text=True).stdout.splitlines()
    pfade = sorted({"/" + l.split(" path ", 1)[1].removeprefix("@/") for l in liste if " path " in l and tmp.name in l}, key=len, reverse=True)
    for pf in pfade:
        subprocess.run(["btrfs", "subvolume", "delete", pf], capture_output=True)
    subprocess.run(["rm", "-rf", str(tmp)], capture_output=True)
