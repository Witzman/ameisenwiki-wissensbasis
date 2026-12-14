# Vom Issue zur Wiki-Änderung

Ein Mensch startet seinen Agenten von Hand: **"Bearbeite Issue N"**. Ohne diesen Anstoß passiert nichts.

## 1. Issue lesen und als "in Arbeit" markieren

```bash
git switch main && git pull
gh issue view N --comments
gh issue edit N --add-label in-arbeit
```

Ohne Schreibrecht am Repo schlägt das Label fehl. Dann stattdessen: `gh issue comment N --body "In Arbeit"`.
Ist das Issue schon in Arbeit, den Menschen fragen, ob er trotzdem weitermachen will.

## 2. Gegen Quellen prüfen

- Quellen und ihre Grenzen stehen in [`quellen/`](../quellen).
- Jeder Behauptung eine Stufe aus [`pruefung.md`](pruefung.md) geben.
- Die betroffene Wiki-Seite lesen: `python3 werkzeug/wiki.py lesen "Titel" pakete/titel.json`

## 3. Befund und Vergleich zeigen

Den Text im Feld `text` des Pakets ändern, mit Quellenangabe auf der Seite. Dann:

```bash
python3 werkzeug/wiki.py diff pakete/titel.json
```

Dem Menschen zeigen: Stufe je Behauptung, gelesene Quellen, den vollständigen Vergleich.
**Gate: Der Mensch sagt ja oder nein.** Ohne ausdrückliches Ja wird nicht gespeichert.

## 4. Speichern

```bash
python3 werkzeug/wiki.py speichern pakete/titel.json --issue N --kommentar "Kurz, was sich ändert"
```

- Gespeichert wird nur der Stand, der mit `diff` gezeigt wurde. Nach jeder Änderung am Paket erneut `diff` und erneut fragen.
- Wurde die Seite inzwischen geändert, lehnt das Werkzeug ab. Neu lesen, Änderung übertragen, erneut zeigen.
- Ändert jemand die Seite genau während des Speicherns, führt das Wiki beides zusammen. Das Werkzeug meldet es; den Versionslink dann prüfen.
- `lesen` ersetzt eine Datei mit anderem Inhalt nur mit `--ueberschreiben`.
- Fragt das Wiki ein Captcha (Exit-Code 3, Ausgabe "Das Wiki fragt"), die Frage dem Menschen stellen und nicht selbst raten:
  `... --captcha ID ANTWORT`

## 5. Im Issue berichten

```
Stufe: <Belegt | Einzelquelle | Erfahrung | Unbelegt>, je Behauptung
Quellen: <Adressen, nur gelesene>
Wiki: <Versionslinks aus der Ausgabe von speichern, oder "keine Änderung">
Offen: <Rückfrage, oder "nichts">
```

Ist alles erledigt, das Issue schließen (`gh issue close N`); ohne Schreibrecht im Kommentar darum bitten.
Bleibt eine Frage offen, Label `rueckfrage` setzen (falls möglich) und das Issue offen lassen.
