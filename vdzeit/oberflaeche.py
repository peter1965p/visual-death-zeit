"""Oberfläche der Zeitmaschine: Dateiliste eines Schnappschusses links, Zeitstrahl rechts, Wiederherstellen unten."""
import getpass
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QFile, QPointF, QRectF, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                             QMainWindow, QMessageBox, QPushButton, QScrollArea, QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import VERSION, farben as f, helfer, kern, update_ui

STIL = f"""
QWidget {{ background: {f.BG}; color: {f.TEXT}; font-size: 13px; }}
QPushButton {{ background: {f.KOPF}; border: 1px solid {f.RAND}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {f.BLAU}; }}
QPushButton:disabled {{ color: {f.GEDAEMPFT}; }}
QPushButton#haupt {{ background: {f.BLAU}; border-color: {f.BLAU}; color: white; font-weight: bold; }}
QPushButton#haupt:disabled {{ background: {f.KOPF}; border-color: {f.RAND}; color: {f.GEDAEMPFT}; }}
QTreeWidget {{ background: {f.KACHEL}; border: 1px solid {f.RAND}; border-radius: 10px; outline: 0; }}
QTreeWidget::item {{ padding: 4px; }}
QTreeWidget::item:selected {{ background: {f.BLAU}; color: white; }}
QHeaderView::section {{ background: {f.KOPF}; color: {f.GEDAEMPFT}; border: 0; padding: 6px; }}
QComboBox, QLineEdit, QSpinBox {{ background: {f.KOPF}; border: 1px solid {f.RAND}; border-radius: 6px; padding: 5px; }}
QScrollArea {{ border: 0; }}
QLabel#pfad {{ color: {f.GEDAEMPFT}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {f.GEDAEMPFT}; border-radius: 4px; background: {f.KOPF}; }}
QCheckBox::indicator:checked {{ background: {f.ORANGE}; border-color: {f.ORANGE}; }}
"""

STATUS = {"gleich": ("", f.TEXT), "geaendert": ("geändert", f.BLAU2), "geloescht": ("heute gelöscht", f.ORANGE), "neu": ("nur heute", f.GEDAEMPFT)}


def hilfsprogramm(name: str) -> list[str] | None:
    """Den installierten Wrapper (pkexec-fähig) suchen; ohne Installation gibt es keine Root-Aktionen."""
    pfad = shutil.which(name) or (f"/usr/bin/{name}" if os.path.exists(f"/usr/bin/{name}") else None)
    return ["pkexec", pfad] if pfad else None


class Zeitstrahl(QWidget):
    """Senkrechter Zeitstrahl: oben „Jetzt“, darunter die Schnappschüsse, der gewählte leuchtet orange."""
    gewaehlt = pyqtSignal(int)          # Index: 0 = Jetzt, 1 = neuester Schnappschuss …
    ZEILE = 36

    def __init__(self):
        super().__init__()
        self.eintraege: list[tuple[str, str]] = [("Jetzt", "")]
        self.aktiv = 0
        self.setMinimumWidth(190)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.unter = -1

    def setzen(self, eintraege: list[tuple[str, str]], aktiv: int = 0):
        self.eintraege, self.aktiv = eintraege, min(aktiv, len(eintraege) - 1)
        self.setMinimumHeight(self.ZEILE * len(eintraege) + 20)
        self.update()

    def sizeHint(self):
        return QSize(200, self.ZEILE * len(self.eintraege) + 20)

    def _zeile_bei(self, y: float) -> int:
        i = int((y - 10) // self.ZEILE)
        return i if 0 <= i < len(self.eintraege) else -1

    def mousePressEvent(self, e):
        i = self._zeile_bei(e.position().y())
        if i >= 0:
            self.waehlen(i)

    def mouseMoveEvent(self, e):
        self.unter = self._zeile_bei(e.position().y())
        self.update()

    def leaveEvent(self, _):
        self.unter = -1
        self.update()

    def waehlen(self, i: int):
        i = max(0, min(i, len(self.eintraege) - 1))
        if i != self.aktiv:
            self.aktiv = i
            self.update()
            self.gewaehlt.emit(i)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Down, Qt.Key.Key_PageDown):
            self.waehlen(self.aktiv + (1 if e.key() == Qt.Key.Key_Down else 5))
        elif e.key() in (Qt.Key.Key_Up, Qt.Key.Key_PageUp):
            self.waehlen(self.aktiv - (1 if e.key() == Qt.Key.Key_Up else 5))
        elif e.key() == Qt.Key.Key_Home:
            self.waehlen(0)
        elif e.key() == Qt.Key.Key_End:
            self.waehlen(len(self.eintraege) - 1)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = 28
        n = len(self.eintraege)
        p.setPen(QPen(QColor(f.RAND), 2))
        p.drawLine(QPointF(x, 10 + self.ZEILE / 2), QPointF(x, 10 + self.ZEILE * (n - 1) + self.ZEILE / 2))
        for i, (titel, unter) in enumerate(self.eintraege):
            y = 10 + i * self.ZEILE + self.ZEILE / 2
            gewaehlt = i == self.aktiv
            if gewaehlt or i == self.unter:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(f.KOPF))
                p.drawRoundedRect(QRectF(2, y - self.ZEILE / 2 + 2, self.width() - 4, self.ZEILE - 4), 8, 8)
            p.setBrush(QColor(f.ORANGE if gewaehlt else (f.BLAU if i == 0 else f.GEDAEMPFT)))
            p.setPen(QPen(QColor(f.BG), 2))
            p.drawEllipse(QPointF(x, y), 7 if gewaehlt else 5, 7 if gewaehlt else 5)
            schrift = QFont(self.font())
            schrift.setBold(gewaehlt)
            p.setFont(schrift)
            p.setPen(QColor(f.TEXT if gewaehlt else f.GEDAEMPFT))
            p.drawText(QRectF(46, y - self.ZEILE / 2, self.width() - 52, self.ZEILE), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       titel + (f"  ·  {unter}" if unter else ""))


class _Aufruf(QThread):
    fertig = pyqtSignal(int, str)

    def __init__(self, befehl: list[str], eltern=None):
        super().__init__(eltern)
        self.befehl = befehl

    def run(self):
        try:
            r = subprocess.run(self.befehl, capture_output=True, text=True, timeout=1800)
            self.fertig.emit(r.returncode, (r.stdout + r.stderr).strip())
        except (OSError, subprocess.TimeoutExpired) as e:
            self.fertig.emit(1, str(e))


class Einstellungen(QDialog):
    def __init__(self, eltern, konf: dict):
        super().__init__(eltern)
        self.setWindowTitle("Einstellungen der Zeitmaschine")
        form = QFormLayout(self)
        self.felder = {}
        for schluessel, text in (("stunden", "Stündlich behalten (Stunden)"), ("tage", "Täglich behalten (Tage)"),
                                 ("wochen", "Wöchentlich behalten (Wochen)"), ("monate", "Monatlich behalten (Monate)")):
            sp = QSpinBox()
            sp.setRange(0, 400)
            sp.setValue(int(konf.get(schluessel, kern.STANDARD_REGELN[schluessel])))
            self.felder[schluessel] = sp
            form.addRow(text, sp)
        self.home = QCheckBox("Persönliche Dateien (/home)")
        self.system = QCheckBox("System (Programme und Einstellungen unter /)")
        aktiv = helfer.quellen(konf)
        self.home.setChecked("home" in aktiv)
        self.system.setChecked("system" in aktiv)
        form.addRow(self.home)
        form.addRow(self.system)
        self.ziel = QLineEdit(konf.get("ziel", ""))
        self.ziel.setPlaceholderText("leer = nur auf diesem Rechner; sonst Ordner auf einem btrfs-Laufwerk")
        form.addRow("Sicherungsziel", self.ziel)
        hinweis = QLabel("Auf dem Sicherungsziel liegen dieselben Schnappschüsse (btrfs send/receive, nach dem ersten Mal nur Änderungen).")
        hinweis.setWordWrap(True)
        hinweis.setObjectName("pfad")
        form.addRow(hinweis)
        knoepfe = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        knoepfe.accepted.connect(self.accept)
        knoepfe.rejected.connect(self.reject)
        form.addRow(knoepfe)

    def werte(self) -> dict:
        q = ",".join(n for n, c in (("home", self.home), ("system", self.system)) if c.isChecked()) or "home"
        return {**{k: str(sp.value()) for k, sp in self.felder.items()}, "quellen": q, "ziel": self.ziel.text().strip()}


class Hauptfenster(QMainWindow):
    def __init__(self, archiv: Path | None = None, jetzt=datetime.now):
        super().__init__()
        self.archiv = archiv or kern.ARCHIV
        self.jetzt = jetzt
        self.setWindowTitle(f"Visual Death Zeit {VERSION}")
        self.resize(1100, 700)
        self.setStyleSheet(STIL)
        self.quelle = "home"
        self.relativ = getpass.getuser() if (kern.QUELLEN["home"] / getpass.getuser()).is_dir() else ""
        self.liste: list[kern.Schnappschuss] = []
        self.konf = helfer.konfig_lesen()
        self.arbeit = None

        mitte = QWidget()
        self.setCentralWidget(mitte)
        gesamt = QVBoxLayout(mitte)
        kopf = QHBoxLayout()
        titel = QLabel("<span style='font-size:20px;font-weight:bold'>Zeitmaschine</span>")
        self.quellwahl = QComboBox()
        self.quellwahl.addItem("Persönliche Dateien", "home")
        self.quellwahl.addItem("System", "system")
        self.quellwahl.currentIndexChanged.connect(self._quelle_gewechselt)
        self.status = QLabel("")
        self.status.setObjectName("pfad")
        self.sichern_knopf = QPushButton("Jetzt sichern")
        self.sichern_knopf.clicked.connect(self.jetzt_sichern)
        self.einst_knopf = QPushButton("Einstellungen")
        self.einst_knopf.clicked.connect(self.einstellungen)
        for w in (titel, self.quellwahl):
            kopf.addWidget(w)
        kopf.addWidget(self.status, 1)
        kopf.addWidget(self.sichern_knopf)
        kopf.addWidget(self.einst_knopf)
        gesamt.addLayout(kopf)

        koerper = QHBoxLayout()
        links = QVBoxLayout()
        leiste = QHBoxLayout()
        self.hoch = QPushButton("↑")
        self.hoch.setFixedWidth(40)
        self.hoch.clicked.connect(self.nach_oben)
        self.pfad = QLabel("")
        self.pfad.setObjectName("pfad")
        self.nur_aenderungen = QCheckBox("Nur Unterschiede zu heute")
        self.nur_aenderungen.toggled.connect(self.aktualisieren)
        leiste.addWidget(self.hoch)
        leiste.addWidget(self.pfad, 1)
        leiste.addWidget(self.nur_aenderungen)
        links.addLayout(leiste)
        self.baum = QTreeWidget()
        self.baum.setHeaderLabels(["Name", "Zustand", "Größe"])
        self.baum.setRootIsDecorated(False)
        self.baum.setColumnWidth(0, 440)
        self.baum.setColumnWidth(1, 170)
        self.baum.itemDoubleClicked.connect(self.oeffnen)
        self.baum.itemSelectionChanged.connect(self._auswahl)
        links.addWidget(self.baum, 1)
        koerper.addLayout(links, 1)
        self.zeitstrahl = Zeitstrahl()
        self.zeitstrahl.gewaehlt.connect(lambda _: self.aktualisieren())
        rolle = QScrollArea()
        rolle.setWidget(self.zeitstrahl)
        rolle.setWidgetResizable(True)
        rolle.setFixedWidth(240)
        koerper.addWidget(rolle)
        gesamt.addLayout(koerper, 1)

        unten = QHBoxLayout()
        self.meldung = QLabel("")
        self.meldung.setObjectName("pfad")
        self.zurueck_knopf = QPushButton("Wiederherstellen …")
        self.zurueck_knopf.setObjectName("haupt")
        self.zurueck_knopf.setEnabled(False)
        self.zurueck_knopf.clicked.connect(self.wiederherstellen)
        unten.addWidget(self.meldung, 1)
        unten.addWidget(self.zurueck_knopf)
        gesamt.addLayout(unten)
        self.laden()
        if not os.environ.get("VDZEIT_KEIN_UPDATE"):
            QTimer.singleShot(8000, lambda: update_ui.suchen(self))

    def hinweis(self, text: str):
        self.meldung.setText(text)

    # ---- Daten ----
    def laden(self):
        self.liste = list(reversed(kern.auflisten(self.quelle, self.archiv)))       # neuester zuerst
        jetzt = self.jetzt()
        eintraege = [("Jetzt", "")] + [(kern.zeit_text(s.zeit, jetzt), "von Hand" if s.manuell else "") for s in self.liste]
        self.zeitstrahl.setzen(eintraege, 1 if self.liste else 0)
        frei = kern.frei_anteil("/")
        ziel = f" · Ziel: {self.konf['ziel']}" if self.konf.get("ziel") else ""
        wo = "" if self.liste else " – noch keine Schnappschüsse (stündlich automatisch, oder „Jetzt sichern“)"
        self.status.setText(f"{len(self.liste)} Schnappschüsse · {frei * 100:.0f} % frei{ziel}{wo}")
        self.aktualisieren()

    def gewaehlter(self) -> kern.Schnappschuss | None:
        i = self.zeitstrahl.aktiv
        return self.liste[i - 1] if 1 <= i <= len(self.liste) else None

    def aktualisieren(self, *_):
        s = self.gewaehlter()
        heute = kern.live_pfad(self.quelle, self.relativ)
        self.pfad.setText(f"/{self.relativ}" if self.relativ else "/")
        self.baum.clear()
        self.hoch.setEnabled(bool(self.relativ))
        if s is None:
            eintraege = kern.vergleich(heute, heute)
            self.hinweis("So sieht der Ordner jetzt aus. Wähle rechts einen früheren Zeitpunkt.")
        else:
            alt = self.archiv / self.quelle / s.name / self.relativ
            eintraege = kern.vergleich(alt, heute)
            self.hinweis(f"Stand: {s.zeit:%d.%m.%Y %H:%M:%S}" + (" (von Hand)" if s.manuell else ""))
            if not alt.is_dir():
                self.hinweis(self.meldung.text() + " – diesen Ordner gab es damals noch nicht")
        for e in eintraege:
            if self.nur_aenderungen.isChecked() and s is not None and e.status == "gleich":
                continue
            text, farbe = STATUS[e.status]
            it = QTreeWidgetItem([("📁 " if e.ordner else "") + e.name, text, "" if e.ordner else kern.groesse_text(e.groesse)])
            it.setData(0, Qt.ItemDataRole.UserRole, (e.name, e.ordner, e.status))
            for c in range(3):
                it.setForeground(c, QBrush(QColor(farbe)))
            self.baum.addTopLevelItem(it)
        self._auswahl()

    def _auswahl(self):
        gew = self.baum.selectedItems()
        s = self.gewaehlter()
        ok = bool(gew) and s is not None and gew[0].data(0, Qt.ItemDataRole.UserRole)[2] != "neu"
        self.zurueck_knopf.setEnabled(ok)

    # ---- Navigation ----
    def oeffnen(self, item, _=0):
        name, ordner, status = item.data(0, Qt.ItemDataRole.UserRole)
        if ordner:
            self.relativ = f"{self.relativ}/{name}".lstrip("/")
            self.aktualisieren()

    def nach_oben(self):
        self.relativ = self.relativ.rpartition("/")[0]
        self.aktualisieren()

    def _quelle_gewechselt(self):
        self.quelle = self.quellwahl.currentData()
        self.relativ = getpass.getuser() if self.quelle == "home" and (kern.QUELLEN["home"] / getpass.getuser()).is_dir() else ""
        self.laden()

    # ---- Aktionen ----
    def _fertig(self, text_ok: str):
        def schluss(code: int, ausgabe: str):
            self.sichern_knopf.setEnabled(True)
            if code == 0:
                self.hinweis(text_ok)
                self.konf = helfer.konfig_lesen()
                self.laden()
            elif "dismissed" in ausgabe.lower() or code in (126, 127):
                self.hinweis("Abgebrochen.")
            else:
                QMessageBox.warning(self, "Zeitmaschine", ausgabe[:600] or "Fehlgeschlagen.")
        return schluss

    def _root(self, befehl: str, args: list[str], ok: str, wrapper: str = "vd-zeit-helfer"):
        pk = hilfsprogramm(wrapper)
        if pk is None:
            QMessageBox.information(self, "Zeitmaschine", "Die Systemteile (Zeitplan, Helfer) sind nicht installiert: sudo sh install.sh im Programmordner.")
            return
        self.sichern_knopf.setEnabled(False)
        self.hinweis("Läuft …")
        self.arbeit = _Aufruf([*pk, befehl, *args], self)
        self.arbeit.fertig.connect(self._fertig(ok))
        self.arbeit.start()

    def jetzt_sichern(self):
        self._root("schnappschuss", ["--manuell"], "Schnappschuss angelegt.", "vd-zeit-sichern")

    def einstellungen(self):
        d = Einstellungen(self, self.konf)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        w = d.werte()
        self._root("konfig", [f"{k}={v}" for k, v in w.items()], "Einstellungen gespeichert.")

    def wiederherstellen(self):
        gew, s = self.baum.selectedItems(), self.gewaehlter()
        if not gew or s is None:
            return
        name, ordner, status = gew[0].data(0, Qt.ItemDataRole.UserRole)
        relativ = f"{self.relativ}/{name}".lstrip("/")
        frage = QMessageBox(self)
        frage.setWindowTitle("Wiederherstellen")
        frage.setText(f"„{name}“ vom {s.zeit:%d.%m.%Y %H:%M} zurückholen?")
        frage.setInformativeText("Als Kopie: die alte Fassung kommt mit Datum im Namen neben die heutige.\nErsetzen: die heutige Fassung kommt in den Papierkorb (Dateien) bzw. bleibt in einem Schnappschuss (System), die alte tritt an ihre Stelle.")
        kopie = frage.addButton("Als Kopie", QMessageBox.ButtonRole.AcceptRole)
        ersetzen = frage.addButton("Ersetzen", QMessageBox.ButtonRole.DestructiveRole)
        frage.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        frage.exec()
        modus = "kopie" if frage.clickedButton() is kopie else "ersetzen" if frage.clickedButton() is ersetzen else None
        if modus is None:
            return
        try:
            ziel = self.zurueckholen(s, relativ, modus)
        except PermissionError:
            if self.archiv != kern.ARCHIV:
                raise
            return self._root("wiederherstellen", [self.quelle, s.name, relativ, modus], "Wiederhergestellt.")
        except (OSError, ValueError) as e:
            return QMessageBox.warning(self, "Wiederherstellen", str(e))
        self.hinweis(f"Wiederhergestellt: {ziel}")
        self.aktualisieren()

    def zurueckholen(self, s: kern.Schnappschuss, relativ: str, modus: str) -> Path:
        """Ohne Root, solange die Zieldatei dem Benutzer gehört; sonst PermissionError (dann übernimmt der Helfer)."""
        wurzel = kern.QUELLEN[s.quelle]
        if modus == "ersetzen":
            heute = (wurzel / relativ).resolve()
            if heute.exists() and not QFile.moveToTrash(str(heute)):
                raise PermissionError(str(heute))
        return helfer.wiederherstellen(s.quelle, s.name, relativ, "kopie" if modus == "kopie" else "ersetzen", self.archiv, self.jetzt(), live_wurzel=wurzel)


def main(argv: list[str]) -> int:
    app = QApplication(argv)
    app.setApplicationName("visual-death-zeit")
    app.setDesktopFileName("visual-death-zeit")
    app.setStyleSheet(STIL)
    symbol = Path(__file__).parent / "assets" / "vdzeit.svg"
    if symbol.exists():
        app.setWindowIcon(QIcon(str(symbol)))
    fenster = Hauptfenster()
    fenster.show()
    code = app.exec()
    if getattr(fenster, "neustart", False):
        os.execv(sys.executable, [sys.executable, "-m", "vdzeit", *argv[1:]])
    return code
