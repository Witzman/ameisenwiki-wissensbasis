import contextlib
import hashlib
import http.client
import http.server
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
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

    def test_interwiki_titel(self):
        fake = Fake({"query": {"interwiki": [{"title": "wikipedia:Ameise", "iw": "wikipedia"}]}})
        with self.assertRaisesRegex(wiki.WikiFehler, "Kein Titel in diesem Wiki"):
            wiki.Wiki(fake).lesen("wikipedia:Ameise")

    def test_spezialseite(self):
        fake = Fake({"query": {"pages": [{"title": "Spezial:Suche", "special": True}]}})
        with self.assertRaisesRegex(wiki.WikiFehler, "Spezialseite"):
            wiki.Wiki(fake).lesen("Spezial:Suche")

    def test_api_fehler(self):
        with self.assertRaisesRegex(wiki.WikiFehler, "readonly"):
            wiki.Wiki(Fake({"error": {"code": "readonly", "info": "x"}})).lesen("A")

    def test_kein_json(self):
        with tempfile.TemporaryDirectory() as t:
            senden = wiki.sitzung(pathlib.Path(t) / "s")
            with mock.patch("urllib.request.OpenerDirector.open", return_value=io.BytesIO(b"<html>Wartung</html>")):
                with self.assertRaises(wiki.WikiFehler):
                    senden({"action": "query"})


class Sitzung(unittest.TestCase):
    def test_cookies_bleiben_erhalten(self):
        gesehen = []

        class Antwort(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                gesehen.append(self.headers.get("Cookie"))
                self.send_response(200)
                self.send_header("Set-Cookie", "sitz=abc; Path=/")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Antwort)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as t, \
                mock.patch.object(wiki, "API", f"http://127.0.0.1:{server.server_port}/"):
            datei = pathlib.Path(t) / "unter" / "sitzung"
            wiki.sitzung(datei)({"action": "query"})
            wiki.sitzung(datei)({"action": "query"})
            self.assertEqual(datei.stat().st_mode & 0o077, 0 if os.name == "posix" else datei.stat().st_mode & 0o077)
        self.assertEqual(gesehen, [None, "sitz=abc"])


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
        _, out, *_ = lauf(["lesen", "A", str(self.ordner / "a.json")], seite(text="#WEITERLEITUNG [[B]]"))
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

    def test_unerwartete_antwort(self):
        self.paket()
        for antwort in ({}, {"query": {"pages": []}}):
            code, _, err, _ = lauf(["diff", str(self.datei)], antwort)
            self.assertEqual(code, 1)
            self.assertTrue(err.startswith("Fehler: "), err)

    def test_abgebrochene_antwort(self):
        self.paket()

        def senden(parameter):
            raise http.client.IncompleteRead(b"")

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(wiki.main(["diff", str(self.datei)], wiki.Wiki(senden)), 1)
        self.assertTrue(err.getvalue().startswith("Fehler: "))

    def test_paket_mit_bom(self):
        self.datei.write_text(json.dumps(paket()), encoding="utf-8-sig")
        code, *_ = lauf(["diff", str(self.datei)], seite(text="alt"))
        self.assertEqual(code, 0)

    def test_lesen_ueberschreibt_keine_aenderung(self):
        self.paket(text="meine Arbeit")
        code, _, err, _ = lauf(["lesen", "Messor", str(self.datei)], seite())
        self.assertEqual(code, 1)
        self.assertIn("--ueberschreiben", err)
        self.assertIn("meine Arbeit", self.datei.read_text(encoding="utf-8"))
        code, *_ = lauf(["lesen", "Messor", str(self.datei), "--ueberschreiben"], seite())
        self.assertEqual(code, 0)
        code, *_ = lauf(["lesen", "Messor", str(self.datei)], seite())
        self.assertEqual(code, 0)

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


TOKEN = {"query": {"tokens": {"csrftoken": "abc+\\", "logintoken": "log+\\"}}}
ERFOLG = {"edit": {"result": "Success", "oldrevid": 7, "newrevid": 9}}
CAPTCHA = {"edit": {"result": "Failure", "captcha": {"type": "question", "id": "5", "question": "Wieviele Beine?"}}}
ANGEMELDET = {"query": {"userinfo": {"id": 1, "name": "A"}}}
ANONYM = {"query": {"userinfo": {"id": 0, "name": "192.0.2.1", "anon": True}}}


def paket(revid=7, text="neu"):
    return {"title": "Messor", "revid": revid, "text": text}


def aktionen(fake):
    return [a["action"] for a in fake.aufrufe]


class Speichern(unittest.TestCase):
    def speichern(self, *antworten, p=None, captcha=None):
        self.fake = Fake(*antworten)
        return wiki.Wiki(self.fake).speichern(p or paket(), "Text (Issue: x)", captcha)

    def test_parameter(self):
        self.assertEqual(self.speichern(seite(), TOKEN, ERFOLG), 9)
        a = self.fake.aufrufe[-1]
        self.assertEqual((a["action"], a["assert"], a["baserevid"], a["nocreate"], a["token"]),
                         ("edit", "user", 7, 1, "abc+\\"))
        self.assertEqual((a["title"], a["text"], a["summary"]), ("Messor", "neu", "Text (Issue: x)"))
        self.assertNotIn("bot", a)

    def test_neue_seite(self):
        self.speichern({"query": {"pages": [{"title": "Messor", "missing": True}]}}, TOKEN, ERFOLG, p=paket(revid=0))
        a = self.fake.aufrufe[-1]
        self.assertEqual(a["createonly"], 1)
        self.assertNotIn("baserevid", a)
        self.assertNotIn("nocreate", a)

    def test_seite_geaendert(self):
        with self.assertRaisesRegex(wiki.WikiFehler, "inzwischen geändert"):
            self.speichern(seite(revid=8))
        self.assertNotIn("edit", aktionen(self.fake))

    def test_leerer_text(self):
        with self.assertRaisesRegex(wiki.WikiFehler, "leer"):
            self.speichern(p=paket(text="  \n"))
        self.assertEqual(self.fake.aufrufe, [])

    def test_captcha(self):
        with self.assertRaises(wiki.Captcha) as c:
            self.speichern(seite(), TOKEN, CAPTCHA)
        self.assertEqual((c.exception.id, c.exception.frage), ("5", "Wieviele Beine?"))

    def test_captcha_antwort(self):
        self.speichern(seite(), TOKEN, ERFOLG, captcha=("5", "6"))
        a = self.fake.aufrufe[-1]
        self.assertEqual((a["captchaid"], a["captchaword"]), ("5", "6"))

    def test_keine_aenderung(self):
        self.assertIsNone(self.speichern(seite(), TOKEN, {"edit": {"result": "Success", "nochange": True}}))

    def test_abgelehnt(self):
        for antwort in ({"error": {"code": "blocked", "info": "x"}}, {"error": {"code": "editconflict", "info": "x"}},
                        {"edit": {"result": "Failure", "spamblacklist": "boese.example"}}):
            with self.assertRaises(wiki.WikiFehler, msg=antwort):
                self.speichern(seite(), TOKEN, antwort)


class Anmelden(unittest.TestCase):
    def test_login(self):
        fake = Fake(TOKEN, {"login": {"result": "Success"}})
        wiki.Wiki(fake).anmelden("A@b", "geheim")
        a = fake.aufrufe[-1]
        self.assertEqual((a["action"], a["lgname"], a["lgpassword"], a["lgtoken"]), ("login", "A@b", "geheim", "log+\\"))

    def test_login_fehlgeschlagen(self):
        with self.assertRaises(wiki.WikiFehler) as c:
            wiki.Wiki(Fake(TOKEN, {"login": {"result": "Failed", "reason": "falsch"}})).anmelden("A@b", "geheim")
        self.assertIn("falsch", str(c.exception))
        self.assertNotIn("geheim", str(c.exception))

    def test_angemeldet(self):
        self.assertEqual(wiki.Wiki(Fake(ANGEMELDET)).angemeldet(), "A")
        self.assertIsNone(wiki.Wiki(Fake(ANONYM)).angemeldet())

    def test_zugang_fehlt(self):
        with self.assertRaises(wiki.WikiFehler) as c:
            wiki.zugang(pathlib.Path("/gibt/es/nicht.json"))
        self.assertIn("/gibt/es/nicht.json", str(c.exception))
        self.assertIn("Spezial:BotPasswords", str(c.exception))

    def test_zugang_unvollstaendig(self):
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t) / "z.json"
            p.write_text('{"benutzer": "A@b"}', encoding="utf-8")
            with self.assertRaisesRegex(wiki.WikiFehler, "passwort"):
                wiki.zugang(p)


class BefehlSpeichern(Ordner):
    def setUp(self):
        super().setUp()
        self.zugangsdatei("A@b")
        patch = mock.patch.object(wiki, "ORDNER", self.ordner)
        patch.start()
        self.addCleanup(patch.stop)

    def zugangsdatei(self, benutzer):
        (self.ordner / "zugang.json").write_text(json.dumps({"benutzer": benutzer, "passwort": "geheim"}),
                                                 encoding="utf-8")

    def befehl(self, *antworten, extra=()):
        return lauf(["speichern", str(self.datei), "--issue", "12", "--kommentar", "Text", *extra], *antworten)

    def zeigen(self):
        self.paket()
        lauf(["diff", str(self.datei)], seite(text="alt"))

    def test_erfolg_nennt_link(self):
        self.zeigen()
        code, out, _, fake = self.befehl(seite(), ANGEMELDET, seite(), TOKEN, ERFOLG)
        self.assertEqual(code, 0)
        self.assertIn("https://ameisenwiki.de/index.php?diff=9&oldid=7", out)
        self.assertEqual(fake.aufrufe[-1]["summary"],
                         "Text (Issue: https://github.com/Witzman/ameisenwiki-wissensbasis/issues/12)")

    def test_angemeldet_kein_neuer_login(self):
        self.zeigen()
        *_, fake = self.befehl(seite(), ANGEMELDET, seite(), TOKEN, ERFOLG)
        self.assertNotIn("login", aktionen(fake))

    def test_meldet_sich_an(self):
        self.zeigen()
        code, _, _, fake = self.befehl(seite(), ANONYM, TOKEN, {"login": {"result": "Success"}},
                                       seite(), TOKEN, ERFOLG)
        self.assertEqual(code, 0)
        self.assertIn("login", aktionen(fake))

    def test_sitzung_eines_anderen_kontos(self):
        self.zeigen()
        self.zugangsdatei("anderes_Konto@b")
        code, _, err, fake = self.befehl(seite(), ANGEMELDET)
        self.assertEqual(code, 1)
        self.assertIn("sitzung", err)
        self.assertNotIn("edit", aktionen(fake))

    def test_kontoname_wie_im_wiki(self):
        self.zeigen()
        self.zugangsdatei("a@b")
        code, *_ = self.befehl(seite(), ANGEMELDET, seite(), TOKEN, ERFOLG)
        self.assertEqual(code, 0)

    def test_ohne_diff(self):
        self.paket()
        code, _, err, fake = self.befehl()
        self.assertEqual(code, 1)
        self.assertIn("erst diff", err)
        self.assertEqual(fake.aufrufe, [])

    def test_paket_nach_diff_geaendert(self):
        self.zeigen()
        self.paket(text="heimlich anders")
        code, _, err, fake = self.befehl()
        self.assertEqual(code, 1)
        self.assertEqual(fake.aufrufe, [])

    def test_live_revid_anders_als_gezeigt(self):
        self.zeigen()
        code, _, err, fake = self.befehl(seite(revid=8))
        self.assertEqual(code, 1)
        self.assertNotIn("edit", aktionen(fake))

    def test_captcha_ausgabe(self):
        self.zeigen()
        code, out, *_ = self.befehl(seite(), ANGEMELDET, seite(), TOKEN, CAPTCHA)
        self.assertEqual(code, 3)
        for teil in ("Nicht gespeichert", "Wieviele Beine?", "--captcha 5"):
            self.assertIn(teil, out)
        self.assertTrue(pathlib.Path(f"{self.datei}.gezeigt").exists())

    def test_captcha_ohne_html(self):
        self.zeigen()
        frage = {"edit": {"result": "Failure", "captcha": {"id": "5", "question": "Wie viele <b>Beine</b>&nbsp;?"}}}
        _, out, *_ = self.befehl(seite(), ANGEMELDET, seite(), TOKEN, frage)
        self.assertIn("Wie viele Beine\xa0?", out)

    def test_warnt_bei_zusammenfuehrung(self):
        self.zeigen()
        _, out, *_ = self.befehl(seite(), ANGEMELDET, seite(), TOKEN,
                                 {"edit": {"result": "Success", "oldrevid": 8, "newrevid": 9}})
        self.assertIn("zusammengeführt", out)
        self.assertIn("diff=9&oldid=8", out)

    def test_keine_aenderung(self):
        self.zeigen()
        code, out, *_ = self.befehl(seite(), ANGEMELDET, seite(), TOKEN,
                                    {"edit": {"result": "Success", "nochange": True}})
        self.assertEqual(code, 0)
        self.assertIn("Keine Änderung", out)


if __name__ == "__main__":
    unittest.main()
