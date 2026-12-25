"""Kern der Zeitmaschine: Schnappschüsse benennen, auflisten, nach Zeitplan aufbewahren, Ordner vergleichen.

Alles hier ist reine Logik ohne Qt und ohne Root-Rechte (die Namen und Aufbewahrungsregeln sind testbar);
das Anlegen und Löschen echter btrfs-Schnappschüsse macht `helfer.py` als root.

Ablage: `/.zeitmaschine/<quelle>/<JJJJ-MM-TT_HHMMSS>[_manuell]` – nur lesbare btrfs-Schnappschüsse.
Quellen: `home` (Subvolume @home, eingehängt unter /home) und `system` (Subvolume @, eingehängt unter /).
"""
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ARCHIV = Path("/.zeitmaschine")
QUELLEN = {"home": Path("/home"), "system": Path("/")}
NAME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})_(\d{2})(\d{2})(\d{2})(_manuell)?$")

# Wie lange was aufbewahrt wird: je Zeitstufe die neueste Sicherung von je N Stunden / Tagen / Wochen / Monaten
STANDARD_REGELN = {"stunden": 24, "tage": 14, "wochen": 8, "monate": 12}
MIN_FREI = 0.10        # unter 10 % freiem Platz wird nicht gesichert (und es wird aufgeräumt)


@dataclass(frozen=True, order=True)
class Schnappschuss:
    zeit: datetime
    quelle: str
    manuell: bool = False

    @property
    def name(self) -> str:
        return name_aus(self.zeit, self.manuell)

    @property
    def pfad(self) -> Path:
        return ARCHIV / self.quelle / self.name


def name_aus(zeit: datetime, manuell: bool = False) -> str:
    return zeit.strftime("%Y-%m-%d_%H%M%S") + ("_manuell" if manuell else "")


def name_lesen(name: str) -> tuple[datetime, bool] | None:
    """„2026-12-25_134500“ → (Zeit, manuell). Alles andere (auch Pfadtricks wie „..“) → None."""
    m = NAME.match(name)
    if not m:
        return None
    try:
        zeit = datetime(*(int(m.group(i)) for i in range(1, 7)))
    except ValueError:
        return None
    return zeit, bool(m.group(7))


def auflisten(quelle: str, archiv: Path = ARCHIV) -> list[Schnappschuss]:
    """Alle Schnappschüsse einer Quelle, älteste zuerst."""
    ordner = archiv / quelle
    if not ordner.is_dir():
        return []
    liste = []
    for p in ordner.iterdir():
        gelesen = name_lesen(p.name)
        if gelesen:
            liste.append(Schnappschuss(gelesen[0], quelle, gelesen[1]))
    return sorted(liste)


def _stufen(zeit: datetime) -> dict[str, tuple]:
    kw = zeit.isocalendar()
    return {"stunden": (zeit.year, zeit.month, zeit.day, zeit.hour), "tage": (zeit.year, zeit.month, zeit.day),
            "wochen": (kw[0], kw[1]), "monate": (zeit.year, zeit.month)}


def _alter_in(stufe: str, zeit: datetime, jetzt: datetime) -> int:
    """Wie viele Stunden/Tage/Wochen/Monate liegt `zeit` zurück (0 = aktuell)?"""
    if stufe == "stunden":
        return int((jetzt - zeit).total_seconds() // 3600)
    if stufe == "tage":
        return (jetzt.date() - zeit.date()).days
    if stufe == "wochen":
        return (jetzt.date() - timedelta(days=jetzt.weekday())).toordinal() // 7 - (zeit.date() - timedelta(days=zeit.weekday())).toordinal() // 7
    return (jetzt.year - zeit.year) * 12 + jetzt.month - zeit.month


def behalten(liste: list[Schnappschuss], jetzt: datetime, regeln: dict | None = None) -> set[Schnappschuss]:
    """Welche Schnappschüsse bleiben. Je Zeitstufe zählt der *neueste* Schnappschuss jedes Zeitfensters; von Hand
    angelegte („_manuell“) bleiben immer, der neueste auch. Alles andere kann weg."""
    regeln = regeln or STANDARD_REGELN
    bleiben = {s for s in liste if s.manuell}
    if liste:
        bleiben.add(max(liste))
    for stufe, anzahl in regeln.items():
        fenster: dict[tuple, Schnappschuss] = {}
        for s in sorted(liste):
            if s.zeit > jetzt or _alter_in(stufe, s.zeit, jetzt) >= anzahl:
                continue
            fenster[_stufen(s.zeit)[stufe]] = s          # später überschreibt früher: der neueste je Fenster
        bleiben.update(fenster.values())
    return bleiben


def zu_loeschen(liste: list[Schnappschuss], jetzt: datetime, regeln: dict | None = None) -> list[Schnappschuss]:
    bleiben = behalten(liste, jetzt, regeln)
    return [s for s in sorted(liste) if s not in bleiben]


def frei_anteil(pfad: Path | str = "/") -> float:
    gesamt, _, frei = shutil.disk_usage(pfad)
    return frei / gesamt if gesamt else 0.0


def zeit_text(zeit: datetime, jetzt: datetime | None = None) -> str:
    """Kurzer lesbarer Zeitpunkt: „heute 13:45“, „gestern 09:00“, „Mo 21.12. 18:00“, „03.10.2026“."""
    jetzt = jetzt or datetime.now()
    tage = (jetzt.date() - zeit.date()).days
    if tage == 0:
        return f"heute {zeit:%H:%M}"
    if tage == 1:
        return f"gestern {zeit:%H:%M}"
    wochentag = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")[zeit.weekday()]
    if tage < 7:
        return f"{wochentag} {zeit:%d.%m. %H:%M}"
    if zeit.year == jetzt.year:
        return f"{wochentag} {zeit:%d.%m.} {zeit:%H:%M}"
    return f"{zeit:%d.%m.%Y}"


@dataclass(frozen=True)
class Eintrag:
    name: str
    ordner: bool
    status: str          # "gleich" | "geaendert" | "geloescht" (nur im Schnappschuss) | "neu" (nur heute)
    groesse: int = 0


def vergleich(alt: Path, heute: Path) -> list[Eintrag]:
    """Inhalt eines Ordners im Schnappschuss (`alt`) gegen den heutigen Stand (`heute`), ohne in Unterordner zu gehen.
    „geaendert“: Größe oder Änderungszeit verschieden. Nicht lesbare Einträge werden übersprungen, nie ein Fehler."""
    def lesen(p: Path) -> dict[str, Path]:
        try:
            return {e.name: e for e in p.iterdir()}
        except OSError:
            return {}

    a, h = lesen(alt), lesen(heute)
    ergebnis = []
    for name in sorted(set(a) | set(h), key=lambda n: (not ((a.get(n) or h[n]).is_dir() and not (a.get(n) or h[n]).is_symlink()), n.lower())):
        ea, eh = a.get(name), h.get(name)
        try:
            ordner = bool((ea or eh).is_dir() and not (ea or eh).is_symlink())
            if ea is None:
                status, gr = "neu", 0
            elif eh is None:
                status, gr = "geloescht", 0 if ordner else ea.lstat().st_size
            else:
                sa, sh = ea.lstat(), eh.lstat()
                gleich = ordner and (eh.is_dir() and not eh.is_symlink()) or (sa.st_size == sh.st_size and int(sa.st_mtime) == int(sh.st_mtime))
                status, gr = ("gleich" if gleich else "geaendert"), (0 if ordner else sa.st_size)
        except OSError:
            continue
        ergebnis.append(Eintrag(name, ordner, status, gr))
    return ergebnis


def groesse_text(n: int) -> str:
    for einheit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or einheit == "TB":
            return f"{n} B" if einheit == "B" else f"{n:.1f} {einheit}".replace(".", ",")
        n /= 1024
    return ""


def live_pfad(quelle: str, relativ: str) -> Path:
    """Pfad im laufenden System zu einem Pfad innerhalb eines Schnappschusses der Quelle."""
    return QUELLEN[quelle] / relativ.lstrip("/")
