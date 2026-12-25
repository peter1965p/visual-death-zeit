import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["VDZEIT_KEIN_UPDATE"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PyQt6.QtWidgets import QApplication  # noqa: E402

from vdzeit import kern, oberflaeche  # noqa: E402

app = QApplication.instance() or QApplication([])
JETZT = datetime(2026, 12, 25, 14, 30)


class Fenster(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        wurzel = Path(self.t.name)
        self.archiv = wurzel / "archiv"
        self.alt = {kern.name_aus(JETZT - timedelta(hours=h)): None for h in (1, 2)}
        for name in self.alt:
            (self.archiv / "home" / name / "tester/Doku").mkdir(parents=True)
            (self.archiv / "home" / name / "tester/brief.txt").write_text("alt")
        (self.archiv / "home" / kern.name_aus(JETZT - timedelta(hours=1)) / "tester/weg.txt").write_text("war da")
        self.live = wurzel / "live"
        (self.live / "tester/Doku").mkdir(parents=True)
        (self.live / "tester/brief.txt").write_text("heute länger")
        self._alt_quellen = dict(kern.QUELLEN)
        kern.QUELLEN["home"] = self.live
        self._user = oberflaeche.getpass.getuser
        oberflaeche.getpass.getuser = lambda: "tester"

    def tearDown(self):
        kern.QUELLEN.update(self._alt_quellen)
        oberflaeche.getpass.getuser = self._user
        self.t.cleanup()

    def fenster(self):
        return oberflaeche.Hauptfenster(self.archiv, jetzt=lambda: JETZT)

    def namen(self, w):
        return [w.baum.topLevelItem(i).data(0, 256)[0] for i in range(w.baum.topLevelItemCount())]

    def test_zeitstrahl_zeigt_jetzt_und_die_schnappschuesse_neuester_zuerst(self):
        w = self.fenster()
        self.assertEqual([t for t, _ in w.zeitstrahl.eintraege], ["Jetzt", "heute 13:30", "heute 12:30"])
        self.assertEqual(w.zeitstrahl.aktiv, 1)                         # beim Start: neuester Schnappschuss
        self.assertIn("2 Schnappschüsse", w.status.text())

    def test_liste_zeigt_geloeschtes_und_geaendertes(self):
        w = self.fenster()
        zeilen = {w.baum.topLevelItem(i).data(0, 256)[0]: w.baum.topLevelItem(i).data(0, 256)[2] for i in range(w.baum.topLevelItemCount())}
        self.assertEqual(zeilen, {"Doku": "gleich", "brief.txt": "geaendert", "weg.txt": "geloescht"})
        w.zeitstrahl.waehlen(2)                                        # der ältere kennt weg.txt nicht
        self.assertEqual(sorted(self.namen(w)), ["Doku", "brief.txt"])

    def test_jetzt_wahl_zeigt_den_heutigen_stand_ohne_wiederherstellen(self):
        w = self.fenster()
        w.zeitstrahl.waehlen(0)
        self.assertEqual(sorted(self.namen(w)), ["Doku", "brief.txt"])
        w.baum.setCurrentItem(w.baum.topLevelItem(0))
        self.assertFalse(w.zurueck_knopf.isEnabled())

    def test_nur_unterschiede(self):
        w = self.fenster()
        w.nur_aenderungen.setChecked(True)
        self.assertEqual(sorted(self.namen(w)), ["brief.txt", "weg.txt"])

    def test_ordner_oeffnen_und_nach_oben(self):
        w = self.fenster()
        self.assertEqual(w.relativ, "tester")
        w.oeffnen(w.baum.topLevelItem(0))                               # „Doku“ (Ordner stehen oben)
        self.assertEqual(w.relativ, "tester/Doku")
        w.nach_oben()
        w.nach_oben()
        self.assertEqual(w.relativ, "")
        self.assertFalse(w.hoch.isEnabled())

    def test_wiederherstellen_als_kopie_und_ersetzen(self):
        w = self.fenster()
        s = w.gewaehlter()
        ziel = w.zurueckholen(s, "tester/weg.txt", "kopie")
        self.assertEqual(ziel.read_text(), "war da")
        self.assertFalse((self.live / "tester/weg.txt").exists())       # Kopie lässt Original in Ruhe
        w.zurueckholen(s, "tester/weg.txt", "ersetzen")
        self.assertEqual((self.live / "tester/weg.txt").read_text(), "war da")

    def test_leer_ohne_schnappschuesse(self):
        for p in (self.archiv / "home").iterdir():
            import shutil
            shutil.rmtree(p)
        w = self.fenster()
        self.assertEqual(w.zeitstrahl.aktiv, 0)
        self.assertIn("noch keine Schnappschüsse", w.status.text())

    def test_rendert(self):
        w = self.fenster()
        w.show()
        bild = w.grab()
        self.assertFalse(bild.isNull())
        pfad = os.environ.get("VDZEIT_BILD")
        if pfad:
            bild.save(pfad)


if __name__ == "__main__":
    unittest.main()
