import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from vdzeit import helfer, kern  # noqa: E402

JETZT = datetime(2026, 12, 25, 14, 30, 0)


class FalschesBtrfs:
    """Ersetzt `btrfs`: legt Ordner an/löscht sie und merkt sich die Aufrufe."""
    def __init__(self, fehler=False):
        self.aufrufe, self.fehler = [], fehler

    def __call__(self, cmd, **kw):
        self.aufrufe.append(cmd)
        if self.fehler:
            return SimpleNamespace(returncode=1, stdout="", stderr="kaputt")
        if cmd[1:3] == ["subvolume", "snapshot"]:
            Path(cmd[-1]).mkdir(parents=True)
        elif cmd[1:3] == ["subvolume", "delete"]:
            os.rmdir(cmd[-1])
        return SimpleNamespace(returncode=0, stdout="", stderr="")


class Sichern(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.archiv = Path(self.t.name)
        self.konf = dict(helfer.VORGABE)

    def tearDown(self):
        self.t.cleanup()

    def test_legt_je_quelle_einen_lesbaren_schnappschuss_an(self):
        r = FalschesBtrfs()
        erg = helfer.sichern(self.konf, False, JETZT, self.archiv, r, frei=lambda _: 0.5)
        self.assertEqual(erg["angelegt"], ["home/2026-12-25_143000", "system/2026-12-25_143000"])
        snap = [c for c in r.aufrufe if c[1:3] == ["subvolume", "snapshot"]]
        self.assertTrue(all("-r" in c for c in snap))          # nur lesbare Schnappschüsse
        self.assertEqual(snap[0][-2], "/home")
        self.assertEqual(snap[1][-2], "/")

    def test_zweimal_in_der_selben_sekunde_legt_nichts_doppelt_an(self):
        r = FalschesBtrfs()
        helfer.sichern(self.konf, False, JETZT, self.archiv, r, frei=lambda _: 0.5)
        erg = helfer.sichern(self.konf, False, JETZT, self.archiv, r, frei=lambda _: 0.5)
        self.assertEqual(erg["angelegt"], [])

    def test_raeumt_nach_der_regel_auf(self):
        r = FalschesBtrfs()
        for h in range(24 * 40):
            helfer.anlegen("home", False, JETZT - timedelta(hours=h + 1), self.archiv, r)
        vorher = len(kern.auflisten("home", self.archiv))
        erg = helfer.sichern({**self.konf, "quellen": "home"}, False, JETZT, self.archiv, r, frei=lambda _: 0.5)
        nachher = len(kern.auflisten("home", self.archiv))
        self.assertLess(nachher, vorher)
        self.assertTrue(erg["geloescht"])
        self.assertEqual(nachher, vorher + 1 - len(erg["geloescht"]))

    def test_von_hand_raeumt_nicht_auf(self):
        r = FalschesBtrfs()
        for h in range(100):
            helfer.anlegen("home", False, JETZT - timedelta(hours=h + 1), self.archiv, r)
        erg = helfer.sichern({**self.konf, "quellen": "home"}, True, JETZT, self.archiv, r, frei=lambda _: 0.5)
        self.assertEqual(erg["geloescht"], [])
        self.assertIn("home/2026-12-25_143000_manuell", erg["angelegt"])

    def test_zu_wenig_platz_legt_nichts_an(self):
        r = FalschesBtrfs()
        erg = helfer.sichern(self.konf, False, JETZT, self.archiv, r, frei=lambda _: 0.02)
        self.assertEqual(erg["angelegt"], [])
        self.assertEqual(erg["uebersprungen"], "zu wenig freier Platz")

    def test_btrfs_fehler_wird_zur_meldung(self):
        with self.assertRaises(RuntimeError) as e:
            helfer.anlegen("home", False, JETZT, self.archiv, FalschesBtrfs(fehler=True))
        self.assertIn("kaputt", str(e.exception))


class Konfig(unittest.TestCase):
    def test_lesen_schreiben_pruefen(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "z.conf"
            self.assertEqual(helfer.konfig_lesen(d)["stunden"], "24")
            helfer.konfig_schreiben({"stunden": "6", "ziel": "/run/media/peter/Platte/zeit", "quellen": "home"}, d)
            k = helfer.konfig_lesen(d)
            self.assertEqual((k["stunden"], k["ziel"], k["quellen"]), ("6", "/run/media/peter/Platte/zeit", "home"))
            self.assertEqual(helfer.regeln(k)["stunden"], 6)
            for schlecht in ({"stunden": "abc"}, {"stunden": "999"}, {"quellen": "root"}, {"ziel": "relativ"}, {"ziel": "/a/../b"}, {"ziel": "/a\nquellen=x"}, {"foo": "1"}):
                with self.assertRaises(ValueError, msg=str(schlecht)):
                    helfer.konfig_schreiben(schlecht, d)
            self.assertEqual(helfer.konfig_lesen(d)["stunden"], "6")           # Fehler ändern nichts

    def test_unsinn_in_der_datei_wird_ignoriert(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "z.conf"
            d.write_text("# x\nstunden = zwölf\nfremd = 1\nquellen = home\n")
            k = helfer.konfig_lesen(d)
            self.assertEqual(helfer.regeln(k)["stunden"], 24)
            self.assertNotIn("fremd", k)


class Wiederherstellen(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        wurzel = Path(self.t.name)
        self.archiv, self.live = wurzel / "archiv", wurzel / "live"
        self.name = "2026-12-25_100000"
        snap = self.archiv / "home" / self.name
        (snap / "peter/Doku").mkdir(parents=True)
        (snap / "peter/brief.txt").write_text("alter Inhalt")
        (snap / "peter/Doku/a.txt").write_text("a")
        (self.live / "peter").mkdir(parents=True)
        (self.live / "peter/brief.txt").write_text("heutiger Inhalt")
        (wurzel / "geheim.txt").write_text("nicht antasten")
        (snap / "link").symlink_to(wurzel / "geheim.txt")

    def tearDown(self):
        self.t.cleanup()

    def test_kopie_laesst_das_original_in_ruhe(self):
        ziel = helfer.wiederherstellen("home", self.name, "peter/brief.txt", "kopie", self.archiv, JETZT, live_wurzel=self.live)
        self.assertEqual((self.live / "peter/brief.txt").read_text(), "heutiger Inhalt")
        self.assertEqual(ziel.read_text(), "alter Inhalt")
        self.assertEqual(ziel.name, "brief (wiederhergestellt 2026-12-25 14.30).txt")

    def test_ersetzen_ueberschreibt(self):
        helfer.wiederherstellen("home", self.name, "peter/brief.txt", "ersetzen", self.archiv, JETZT, live_wurzel=self.live)
        self.assertEqual((self.live / "peter/brief.txt").read_text(), "alter Inhalt")

    def test_ordner_als_kopie(self):
        ziel = helfer.wiederherstellen("home", self.name, "peter/Doku", "kopie", self.archiv, JETZT, live_wurzel=self.live)
        self.assertEqual((ziel / "a.txt").read_text(), "a")
        self.assertEqual(ziel.name, "Doku (wiederhergestellt 2026-12-25 14.30)")

    def test_ausbruchsversuche_scheitern(self):
        for rel in ("../../geheim.txt", "peter/../../../geheim.txt", "link"):
            with self.assertRaises(ValueError, msg=rel):
                helfer.wiederherstellen("home", self.name, rel, "kopie", self.archiv, JETZT, live_wurzel=self.live)
        for quelle, name in (("root", self.name), ("home", "../x"), ("home", "2026-12-25_100000/..")):
            with self.assertRaises(ValueError):
                helfer.wiederherstellen(quelle, name, "peter", "kopie", self.archiv, JETZT, live_wurzel=self.live)
        with self.assertRaises(ValueError):
            helfer.wiederherstellen("home", self.name, "peter/brief.txt", "loeschen", self.archiv, JETZT, live_wurzel=self.live)
        self.assertEqual((Path(self.t.name) / "geheim.txt").read_text(), "nicht antasten")

    def test_gibt_es_nicht(self):
        with self.assertRaises(FileNotFoundError):
            helfer.wiederherstellen("home", self.name, "peter/nix.txt", "kopie", self.archiv, JETZT, live_wurzel=self.live)


class Aufruf(unittest.TestCase):
    def test_ohne_root_verweigert_der_helfer(self):
        if os.geteuid() == 0:
            self.skipTest("läuft als root")
        env = {k: v for k, v in os.environ.items() if k != "VDZEIT_KEIN_ROOT"}
        import subprocess
        r = subprocess.run([sys.executable, "-m", "vdzeit.helfer", "status"], capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."), env=env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("root", r.stderr)



class OhneZiel(unittest.TestCase):
    def test_ohne_ziel_ist_kein_fehler_mit_unerreichbarem_ziel_schon(self):
        konf = dict(helfer.VORGABE)
        self.assertEqual(helfer.ziel_sichern(konf)["kopiert"], [])
        with self.assertRaises(RuntimeError):
            helfer.ziel_sichern({**konf, "ziel": "/gibt/es/nicht"})


if __name__ == "__main__":
    unittest.main()
