import contextlib
import hashlib
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

import wiki


def seite(titel="Messor", revid=7, text="Ameise ♀"):
    return {"query": {"pages": [{"title": titel, "revisions": [{"revid": revid, "slots": {"main": {"content": text}}}]}]}}


class Fake:
    """senden() mit vorgegebenen Antworten; merkt sich die Aufrufe."""

    def __init__(self, *antworten):
        self.antworten, self.aufrufe = list(antworten), []

    def __call__(self, parameter):
        self.aufrufe.append(parameter)
        return self.antworten.pop(0)


def lauf(argv, *antworten):
    fake, out, err = Fake(*antworten), io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = wiki.main(argv, wiki.Wiki(fake))
    return code, out.getvalue(), err.getvalue(), fake


class Ordner(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = pathlib.Path(t.name)
        self.datei = self.ordner / "p.json"

    def paket(self, text="neu", revid=7, titel="Messor"):
        self.datei.write_text(json.dumps({"title": titel, "revid": revid, "text": text}), encoding="utf-8")


class Lesen(unittest.TestCase):
    def test_vorhandene_seite(self):
        self.assertEqual(wiki.Wiki(Fake(seite())).lesen("Messor"),
                         {"title": "Messor", "revid": 7, "text": "Ameise ♀", "weiterleitung": False})

    def test_fehlende_seite(self):
        s = wiki.Wiki(Fake({"query": {"pages": [{"title": "Neu", "missing": True}]}})).lesen("Neu")
        self.assertEqual((s["revid"], s["text"]), (0, ""))

    def test_weiterleitung(self):
        for text in ("#WEITERLEITUNG [[B]]", "#redirect [[B]]"):
            self.assertTrue(wiki.Wiki(Fake(seite(text=text))).lesen("A")["weiterleitung"], text)

    def test_ungueltiger_titel(self):
        fake = Fake({"query": {"pages": [{"title": "A|", "invalid": True, "invalidreason": "Zeichen"}]}})
        with self.assertRaises(wiki.WikiFehler):
            wiki.Wiki(fake).lesen("A|")

    def test_api_fehler(self):
        with self.assertRaisesRegex(wiki.WikiFehler, "readonly"):
            wiki.Wiki(Fake({"error": {"code": "readonly", "info": "x"}})).lesen("A")

    def test_kein_json(self):
        with tempfile.TemporaryDirectory() as t:
            senden = wiki.sitzung(pathlib.Path(t) / "s")
            with mock.patch("urllib.request.OpenerDirector.open", return_value=io.BytesIO(b"<html>Wartung</html>")):
                with self.assertRaises(wiki.WikiFehler):
                    senden({"action": "query"})


class Vergleich(unittest.TestCase):
    def test_gleich_ist_leer(self):
        self.assertEqual(wiki.vergleich("a\nb", "a\nb", "T"), "")

    def test_aenderung(self):
        d = wiki.vergleich("alt", "neu", "T")
        self.assertIn("-alt", d)
        self.assertIn("+neu", d)


class Befehle(Ordner):
    def test_lesen_schreibt_paket(self):
        code, *_ = lauf(["lesen", "Messor", str(self.datei)], seite())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.datei.read_text(encoding="utf-8")),
                         {"title": "Messor", "revid": 7, "text": "Ameise ♀"})

    def test_lesen_meldet_neu_und_weiterleitung(self):
        _, out, *_ = lauf(["lesen", "Neu", str(self.datei)], {"query": {"pages": [{"title": "Neu", "missing": True}]}})
        self.assertIn("gibt es noch nicht", out)
        _, out, *_ = lauf(["lesen", "A", str(self.datei)], seite(text="#WEITERLEITUNG [[B]]"))
        self.assertIn("Weiterleitung", out)

    def test_diff_merkt_gezeigt(self):
        self.paket()
        code, out, *_ = lauf(["diff", str(self.datei)], seite(text="alt"))
        self.assertEqual(code, 0)
        self.assertIn("+neu", out)
        gezeigt = json.loads(pathlib.Path(f"{self.datei}.gezeigt").read_text(encoding="utf-8"))
        self.assertEqual(gezeigt, {"paket": hashlib.sha256(self.datei.read_bytes()).hexdigest(), "revid": 7})

    def test_diff_warnt_bei_neuerer_fassung(self):
        self.paket(revid=6)
        _, out, *_ = lauf(["diff", str(self.datei)], seite(text="alt"))
        self.assertIn("inzwischen geändert", out)
        self.assertFalse(pathlib.Path(f"{self.datei}.gezeigt").exists())

    def test_fehler_ohne_traceback(self):
        code, _, err, _ = lauf(["diff", str(self.ordner / "fehlt.json")])
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("Fehler: "), err)

    def test_kaputtes_paket(self):
        self.datei.write_text('{"title": "A"}', encoding="utf-8")
        code, _, err, _ = lauf(["diff", str(self.datei)])
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("Fehler: "), err)

    def test_diff_cp1252(self):
        self.paket(text="♀ neu")
        puffer = io.BytesIO()
        konsole = io.TextIOWrapper(puffer, encoding="cp1252")
        with mock.patch.object(sys, "stdout", konsole):
            code = wiki.main(["diff", str(self.datei)], wiki.Wiki(Fake(seite(text="alt"))))
        konsole.flush()
        self.assertEqual(code, 0)
        self.assertIn("♀ neu", puffer.getvalue().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
