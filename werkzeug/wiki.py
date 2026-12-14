#!/usr/bin/env python3
"""Ameisenwiki über die MediaWiki-API lesen und Änderungen zeigen.

python3 werkzeug/wiki.py lesen TITEL DATEI    Seite als Paket (JSON) speichern
python3 werkzeug/wiki.py diff DATEI           Paket mit der Live-Fassung vergleichen
"""
import argparse
import difflib
import hashlib
import http.cookiejar
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request

API = "https://ameisenwiki.de/api.php"
ORDNER = pathlib.Path.home() / ".config" / "ameisenwiki"
KENNUNG = "ameisenwiki-werkzeug/1"


class WikiFehler(Exception):
    pass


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

    def anfrage(self, **parameter):
        antwort = self.senden(parameter)
        if "error" in antwort:
            fehler = antwort["error"]
            raise WikiFehler(f"Wiki meldet {fehler.get('code')}: {fehler.get('info')}")
        return antwort

    def lesen(self, titel):
        seite = self.anfrage(action="query", prop="revisions", rvprop="ids|content", rvslots="main",
                             titles=titel)["query"]["pages"][0]
        if seite.get("invalid"):
            raise WikiFehler(f"Ungültiger Titel: {titel!r}")
        fassung = seite.get("revisions", [None])[0]
        text = fassung["slots"]["main"]["content"] if fassung else ""
        return {"title": seite["title"], "revid": fassung["revid"] if fassung else 0, "text": text,
                "weiterleitung": bool(re.match(r"\s*#(WEITERLEITUNG|REDIRECT)", text, re.IGNORECASE))}


def vergleich(alt, neu, titel):
    return "\n".join(difflib.unified_diff(alt.splitlines(), neu.splitlines(),
                                          f"{titel} (Wiki)", f"{titel} (Paket)", lineterm=""))


def paket_laden(datei):
    paket = json.loads(datei.read_text(encoding="utf-8"))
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
    args.datei.parent.mkdir(parents=True, exist_ok=True)
    args.datei.write_text(json.dumps(seite, ensure_ascii=False, indent=1), encoding="utf-8")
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


def argumente(argv):
    parser = argparse.ArgumentParser(prog="wiki.py", description="Ameisenwiki lesen und ändern")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    p = befehle.add_parser("lesen", help="Seite als Paket speichern")
    p.add_argument("titel")
    p.add_argument("datei", type=pathlib.Path)
    p.set_defaults(tun=befehl_lesen)
    p = befehle.add_parser("diff", help="Paket mit der Live-Fassung vergleichen")
    p.add_argument("datei", type=pathlib.Path)
    p.set_defaults(tun=befehl_diff)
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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
