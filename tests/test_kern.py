import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from vdzeit import kern  # noqa: E402
from vdzeit.kern import Schnappschuss  # noqa: E402

JETZT = datetime(2026, 12, 25, 14, 30, 0)


def reihe(stunden_zurueck: int, quelle="home") -> list[Schnappschuss]:
    """Jede volle Stunde ein Schnappschuss, soweit zurück wie angegeben."""
    spitze = JETZT.replace(minute=0)
    return [Schnappschuss(spitze - timedelta(hours=h), quelle) for h in range(stunden_zurueck)]


class Namen(unittest.TestCase):
    def test_hin_und_zurueck(self):
        s = Schnappschuss(datetime(2026, 12, 25, 13, 5, 9), "home", True)
        self.assertEqual(s.name, "2026-12-25_130509_manuell")
        self.assertEqual(kern.name_lesen(s.name), (datetime(2026, 12, 25, 13, 5, 9), True))
        self.assertEqual(kern.name_lesen("2026-12-25_130509"), (datetime(2026, 12, 25, 13, 5, 9), False))

    def test_ungueltige_namen_werden_abgelehnt(self):
        for name in ("..", "../etc", "2026-12-25", "2026-13-01_000000", "2026-12-25_130509_x", "2026-12-25_130509/../..", "", " 2026-12-25_130509"):
            self.assertIsNone(kern.name_lesen(name), name)

    def test_auflisten_ignoriert_fremdes_und_sortiert(self):
        with tempfile.TemporaryDirectory() as t:
            a = Path(t)
            for n in ("2026-12-25_100000", "2026-12-24_100000_manuell", "unsinn", "2026-12-25_090000"):
                (a / "home" / n).mkdir(parents=True)
            liste = kern.auflisten("home", a)
            self.assertEqual([s.name for s in liste], ["2026-12-24_100000_manuell", "2026-12-25_090000", "2026-12-25_100000"])
            self.assertEqual(kern.auflisten("system", a), [])


class Aufbewahrung(unittest.TestCase):
    def test_wenige_bleiben_alle(self):
        liste = reihe(5)
        self.assertEqual(kern.zu_loeschen(liste, JETZT), [])

    def test_stuendlich_dann_taeglich_dann_woechentlich_dann_monatlich(self):
        liste = reihe(24 * 400)        # über ein Jahr stündlich
        bleiben = kern.behalten(liste, JETZT)
        # 24 Stunden + 14 Tage + 8 Wochen + 12 Monate, mit Überschneidungen: deutlich weniger als vorher, aber nicht zu wenig
        self.assertLess(len(bleiben), 80)
        self.assertGreater(len(bleiben), 45)
        neueste = sorted(bleiben)[-1]
        self.assertEqual(neueste.zeit, JETZT.replace(minute=0))
        # die letzten 24 Stunden sind vollständig
        for h in range(24):
            self.assertIn(Schnappschuss(JETZT.replace(minute=0) - timedelta(hours=h), "home"), bleiben, h)
        # vor 3 Tagen nur noch einer pro Tag
        vor3 = [s for s in bleiben if s.zeit.date() == (JETZT - timedelta(days=3)).date()]
        self.assertEqual(len(vor3), 1)
        # Jahr alter Stand ist weg
        self.assertFalse([s for s in bleiben if s.zeit < JETZT - timedelta(days=370)])

    def test_manuelle_bleiben_immer_und_der_neueste_auch(self):
        alt = Schnappschuss(JETZT - timedelta(days=900), "home", True)
        sehr_alt = Schnappschuss(JETZT - timedelta(days=800), "home")
        self.assertEqual(kern.behalten([alt, sehr_alt], JETZT), {alt, sehr_alt})      # alt ist manuell, sehr_alt der neueste
        liste = [Schnappschuss(JETZT - timedelta(days=900), "home"), alt]
        bleiben = kern.behalten(liste, JETZT)
        self.assertIn(alt, bleiben)

    def test_zukunft_wird_nicht_ueber_regeln_behalten(self):
        spaeter = Schnappschuss(JETZT + timedelta(days=3), "home")
        normal = Schnappschuss(JETZT - timedelta(hours=1), "home")
        bleiben = kern.behalten([normal, spaeter], JETZT)
        self.assertIn(normal, bleiben)

    def test_ohne_regeln_bleibt_nur_neuester_und_manuelles(self):
        liste = reihe(48)
        bleiben = kern.behalten(liste, JETZT, {"stunden": 0, "tage": 0, "wochen": 0, "monate": 0})
        self.assertEqual(bleiben, {max(liste)})


class Anzeige(unittest.TestCase):
    def test_zeit_text(self):
        self.assertEqual(kern.zeit_text(datetime(2026, 12, 25, 9, 0), JETZT), "heute 09:00")
        self.assertEqual(kern.zeit_text(datetime(2026, 12, 24, 18, 5), JETZT), "gestern 18:05")
        self.assertEqual(kern.zeit_text(datetime(2026, 12, 21, 8, 0), JETZT), "Mo 21.12. 08:00")
        self.assertEqual(kern.zeit_text(datetime(2025, 3, 2, 8, 0), JETZT), "02.03.2025")

    def test_groesse(self):
        self.assertEqual(kern.groesse_text(12), "12 B")
        self.assertEqual(kern.groesse_text(2048), "2,0 KB")
        self.assertEqual(kern.groesse_text(5 * 1024 ** 3), "5,0 GB")


class Vergleich(unittest.TestCase):
    def test_gleich_geaendert_geloescht_neu(self):
        with tempfile.TemporaryDirectory() as t:
            alt, heute = Path(t) / "alt", Path(t) / "heute"
            for d in (alt, heute):
                d.mkdir()
            (alt / "gleich.txt").write_text("x")
            (heute / "gleich.txt").write_text("x")
            os.utime(heute / "gleich.txt", (1_700_000_000, 1_700_000_000))
            os.utime(alt / "gleich.txt", (1_700_000_000, 1_700_000_000))
            (alt / "geaendert.txt").write_text("kurz")
            (heute / "geaendert.txt").write_text("viel länger")
            (alt / "weg.txt").write_text("war da")
            (heute / "neu.txt").write_text("nur heute")
            (alt / "ordner").mkdir()
            (heute / "ordner").mkdir()
            (alt / "alter_ordner").mkdir()
            e = {x.name: x for x in kern.vergleich(alt, heute)}
            self.assertEqual({n: x.status for n, x in e.items()},
                             {"gleich.txt": "gleich", "geaendert.txt": "geaendert", "weg.txt": "geloescht", "neu.txt": "neu", "ordner": "gleich", "alter_ordner": "geloescht"})
            self.assertTrue(e["ordner"].ordner and e["alter_ordner"].ordner and not e["weg.txt"].ordner)
            self.assertEqual(e["weg.txt"].groesse, 6)
            namen = [x.name for x in kern.vergleich(alt, heute)]
            self.assertEqual(namen[:2], ["alter_ordner", "ordner"])        # Ordner zuerst

    def test_nicht_vorhandener_ordner_ist_kein_fehler(self):
        with tempfile.TemporaryDirectory() as t:
            heute = Path(t)
            (heute / "a.txt").write_text("a")
            self.assertEqual([x.status for x in kern.vergleich(Path(t) / "gibt-es-nicht", heute)], ["neu"])


if __name__ == "__main__":
    unittest.main()
