#!/usr/bin/env python3
"""Ameisenwiki über die MediaWiki-API lesen und ändern.

python3 werkzeug/wiki.py lesen TITEL DATEI    Seite als Paket (JSON) speichern
python3 werkzeug/wiki.py diff DATEI           Paket mit der Live-Fassung vergleichen
python3 werkzeug/wiki.py speichern DATEI --issue N --kommentar TEXT [--captcha ID ANTWORT]

Gespeichert wird nur, was vorher mit diff gezeigt wurde. Löschen und Verschieben gibt es nicht.
Zugang: ~/.config/ameisenwiki/zugang.json, {"benutzer": "Name@botname", "passwort": "..."}
"""
import argparse
import difflib
import hashlib
import html
import http.client
import http.cookiejar
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request

API = "https://ameisenwiki.de/api.php"
SEITE = "https://ameisenwiki.de/index.php"
REPO = "https://github.com/Witzman/ameisenwiki-wissensbasis"
ORDNER = pathlib.Path.home() / ".config" / "ameisenwiki"
KENNUNG = "ameisenwiki-werkzeug/1"


class WikiFehler(Exception):
    pass


class Captcha(WikiFehler):
    def __init__(self, kennung, frage):
        super().__init__(f"Captcha: {frage}")
        self.id, self.frage = kennung, frage


def zugang(pfad):
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8-sig"))
        return daten["benutzer"], daten["passwort"]
    except FileNotFoundError:
        raise WikiFehler(f"Zugangsdatei fehlt: {pfad}. BotPassword im Wiki unter {SEITE}?title=Spezial:BotPasswords "
                         'anlegen und als {"benutzer": "Name@botname", "passwort": "..."} speichern.') from None
    except (KeyError, TypeError, ValueError):
        raise WikiFehler(f'{pfad}: erwartet {{"benutzer": "Name@botname", "passwort": "..."}}') from None


def sitzung(cookie_datei):
    """senden(parameter) -> JSON; Cookies bleiben in cookie_datei erhalten."""
    kekse = http.cookiejar.MozillaCookieJar(str(cookie_datei))
    if cookie_datei.exists():
        kekse.load(ignore_discard=True)
    oeffner = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(kekse))
    oeffner.addheaders = [("User-Agent", KENNUNG)]

    def senden(parameter):
        daten = urllib.parse.urlencode({**parameter, "format": "json", "formatversion": "2"}).encode()
        with oeffner.open(API, daten, timeout=60) as antwort:
            roh = antwort.read()
        cookie_datei.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.close(os.open(cookie_datei, os.O_CREAT, 0o600))
        kekse.save(ignore_discard=True)
        try:
            return json.loads(roh)
        except ValueError:
            raise WikiFehler("Das Wiki antwortet nicht mit JSON (Wartung oder Störung?)") from None

    return senden


class Wiki:
    def __init__(self, senden):
        self.senden = senden
        self.vorgaenger = None  # Fassung, auf die das letzte Speichern aufsetzte

    def anfrage(self, **parameter):
        antwort = self.senden(parameter)
        if "error" in antwort:
            fehler = antwort["error"]
            raise WikiFehler(f"Wiki meldet {fehler.get('code')}: {fehler.get('info')}")
        return antwort

    def lesen(self, titel):
        abfrage = self.anfrage(action="query", prop="revisions", rvprop="ids|content", rvslots="main",
                               titles=titel)["query"]
        if "interwiki" in abfrage:
            raise WikiFehler(f"Kein Titel in diesem Wiki: {titel!r}")
        seite = abfrage["pages"][0]
        if seite.get("special"):
            raise WikiFehler(f"Spezialseite, lässt sich nicht bearbeiten: {titel!r}")
        if seite.get("invalid"):
            raise WikiFehler(f"Ungültiger Titel: {titel!r}")
        fassung = seite.get("revisions", [None])[0]
        text = fassung["slots"]["main"]["content"] if fassung else ""
        return {"title": seite["title"], "revid": fassung["revid"] if fassung else 0, "text": text,
                "weiterleitung": bool(re.match(r"\s*#(WEITERLEITUNG|REDIRECT)", text, re.IGNORECASE))}

    def token(self, art):
        return self.anfrage(action="query", meta="tokens", type=art)["query"]["tokens"][f"{art}token"]

    def angemeldet(self):
        """Name des angemeldeten Kontos, oder None."""
        konto = self.anfrage(action="query", meta="userinfo")["query"]["userinfo"]
        return konto["name"] if konto["id"] else None

    def anmelden(self, benutzer, passwort):
        marke = self.token("login")
        ergebnis = self.anfrage(action="login", lgname=benutzer, lgpassword=passwort, lgtoken=marke)["login"]
        if ergebnis["result"] != "Success":
            raise WikiFehler(f"Anmeldung fehlgeschlagen: {ergebnis.get('reason', ergebnis['result'])}")

    def speichern(self, paket, zusammenfassung, captcha=None):
        """Neue Fassungsnummer, oder None wenn sich nichts geändert hat."""
        if not paket["text"].strip():
            raise WikiFehler("Der Text ist leer. Seiten werden nicht geleert.")
        live = self.lesen(paket["title"])
        if live["revid"] != paket["revid"]:
            raise WikiFehler("Die Seite wurde inzwischen geändert. Neu lesen und Änderung übertragen.")
        # assert=user: nie versehentlich anonym speichern
        parameter = {"action": "edit", "title": paket["title"], "text": paket["text"],
                     "summary": zusammenfassung, "assert": "user"}
        if paket["revid"]:
            parameter.update(baserevid=paket["revid"], nocreate=1)
        else:
            parameter.update(createonly=1)
        if captcha:
            parameter.update(captchaid=captcha[0], captchaword=captcha[1])
        parameter["token"] = self.token("csrf")
        ergebnis = self.anfrage(**parameter)["edit"]
        if "captcha" in ergebnis:
            raise Captcha(str(ergebnis["captcha"].get("id")), ergebnis["captcha"].get("question", "?"))
        if ergebnis["result"] != "Success":
            raise WikiFehler(f"Nicht gespeichert: {json.dumps(ergebnis, ensure_ascii=False)}")
        self.vorgaenger = ergebnis.get("oldrevid")
        return None if "nochange" in ergebnis else ergebnis["newrevid"]


def vergleich(alt, neu, titel):
    return "\n".join(difflib.unified_diff(alt.splitlines(), neu.splitlines(),
                                          f"{titel} (Wiki)", f"{titel} (Paket)", lineterm=""))


def paket_laden(datei):
    paket = json.loads(datei.read_text(encoding="utf-8-sig"))
    if not (isinstance(paket, dict) and isinstance(paket.get("title"), str)
            and isinstance(paket.get("revid"), int) and isinstance(paket.get("text"), str)):
        raise WikiFehler(f"{datei}: kein Paket (erwartet title, revid, text)")
    return paket


def pruefsumme(datei):
    return hashlib.sha256(datei.read_bytes()).hexdigest()


def merker(datei):
    return datei.with_name(datei.name + ".gezeigt")


def befehl_lesen(wiki, args):
    seite = wiki.lesen(args.titel)
    weiterleitung = seite.pop("weiterleitung")
    inhalt = json.dumps(seite, ensure_ascii=False, indent=1)
    if args.datei.exists() and not args.ueberschreiben and args.datei.read_text(encoding="utf-8-sig") != inhalt:
        raise WikiFehler(f"{args.datei} gibt es schon mit anderem Inhalt. Anderen Namen wählen oder --ueberschreiben.")
    args.datei.parent.mkdir(parents=True, exist_ok=True)
    args.datei.write_text(inhalt, encoding="utf-8")
    print(f"{seite['title']}: Fassung {seite['revid']} -> {args.datei}")
    if not seite["revid"]:
        print("Hinweis: Diese Seite gibt es noch nicht.")
    if weiterleitung:
        print(f"Hinweis: Weiterleitung, Ziel prüfen: {seite['text'].strip()}")
    return 0


def befehl_diff(wiki, args):
    paket = paket_laden(args.datei)
    live = wiki.lesen(paket["title"])
    merker(args.datei).unlink(missing_ok=True)
    print(vergleich(live["text"], paket["text"], live["title"]) or "Keine Änderung.")
    if live["revid"] != paket["revid"]:
        print(f"Achtung: Die Seite wurde inzwischen geändert (Fassung {live['revid']}, Paket {paket['revid']}). "
              "Neu lesen und Änderung übertragen.")
    else:
        merker(args.datei).write_text(json.dumps({"paket": pruefsumme(args.datei), "revid": live["revid"]}),
                                      encoding="utf-8")
    return 0


def befehl_speichern(wiki, args):
    paket = paket_laden(args.datei)
    try:
        gezeigt = json.loads(merker(args.datei).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise WikiFehler(f"Zuerst den Vergleich zeigen (erst diff {args.datei}).") from None
    if gezeigt["paket"] != pruefsumme(args.datei):
        raise WikiFehler("Das Paket wurde nach dem Vergleich geändert. erst diff, dann erneut bestätigen lassen.")
    if wiki.lesen(paket["title"])["revid"] != gezeigt["revid"]:
        raise WikiFehler("Die Seite wurde inzwischen geändert. Neu lesen und Änderung übertragen.")
    benutzer, passwort = zugang(ORDNER / "zugang.json")
    konto = benutzer.split("@")[0].replace("_", " ")
    konto = konto[:1].upper() + konto[1:]  # so schreibt MediaWiki Kontonamen
    angemeldet = wiki.angemeldet()
    if not angemeldet:
        wiki.anmelden(benutzer, passwort)
    elif angemeldet != konto:
        raise WikiFehler(f"Die gespeicherte Sitzung gehört {angemeldet}, die Zugangsdatei nennt {konto}. "
                         f"{ORDNER / 'sitzung'} löschen und erneut speichern.")
    try:
        neu = wiki.speichern(paket, f"{args.kommentar} (Issue: {REPO}/issues/{args.issue})", args.captcha)
    except Captcha as captcha:
        frage = html.unescape(re.sub(r"<[^>]+>", "", captcha.frage))
        print(f"Nicht gespeichert. Das Wiki fragt: {frage}")
        print(f"Antwort vom Menschen holen, dann denselben Befehl mit --captcha {captcha.id} ANTWORT wiederholen.")
        return 3
    merker(args.datei).unlink()
    if neu is None:
        print("Keine Änderung: Das Wiki hat diesen Text bereits.")
    else:
        vorher = wiki.vorgaenger or paket["revid"]
        alt = f"diff={neu}&oldid={vorher}" if paket["revid"] else f"oldid={neu}"
        print(f"Gespeichert: {SEITE}?{alt}")
        if paket["revid"] and vorher != paket["revid"]:
            print("Achtung: Während des Speicherns gab es eine andere Änderung, das Wiki hat beide zusammengeführt. "
                  "Versionslink mit dem Menschen prüfen.")
    return 0


def argumente(argv):
    parser = argparse.ArgumentParser(prog="wiki.py", description="Ameisenwiki lesen und ändern")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    p = befehle.add_parser("lesen", help="Seite als Paket speichern")
    p.add_argument("titel")
    p.add_argument("datei", type=pathlib.Path)
    p.add_argument("--ueberschreiben", action="store_true", help="vorhandene Datei ersetzen")
    p.set_defaults(tun=befehl_lesen)
    p = befehle.add_parser("diff", help="Paket mit der Live-Fassung vergleichen")
    p.add_argument("datei", type=pathlib.Path)
    p.set_defaults(tun=befehl_diff)
    p = befehle.add_parser("speichern", help="gezeigtes Paket ins Wiki schreiben")
    p.add_argument("datei", type=pathlib.Path)
    p.add_argument("--issue", type=int, required=True)
    p.add_argument("--kommentar", required=True)
    p.add_argument("--captcha", nargs=2, metavar=("ID", "ANTWORT"))
    p.set_defaults(tun=befehl_speichern)
    return parser.parse_args(argv)


def main(argv, wiki=None):
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(encoding="utf-8")
    args = argumente(argv)
    try:
        return args.tun(wiki or Wiki(sitzung(ORDNER / "sitzung")), args)
    except (WikiFehler, OSError, ValueError) as fehler:
        print(f"Fehler: {fehler}", file=sys.stderr)
        return 1
    except (KeyError, IndexError, TypeError, http.client.HTTPException) as fehler:
        print(f"Fehler: unerwartete Antwort des Wikis ({type(fehler).__name__}: {fehler})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
