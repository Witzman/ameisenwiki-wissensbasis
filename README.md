# Wissensbasis für das Ameisenwiki

Quellen, Prüfregeln und Agent-Anweisungen für das [Ameisenwiki](https://ameisenwiki.de).
So bleibt nachvollziehbar, warum etwas im Wiki steht. Die Wiki-Inhalte selbst liegen nicht hier.

## Fehler melden

Neues Issue mit der Vorlage "Fehlermeldung": welche Seite, was ist falsch, woher du es weißt.
Dafür brauchst du nur ein GitHub-Konto.

## Quelle oder Regel vorschlagen

Pull Request. Der Betreiber prüft und übernimmt ihn.

## Selbst bearbeiten, mit eigenem Agenten

Du brauchst:

- Python 3.9 oder neuer
- [GitHub CLI](https://cli.github.com) (`gh`), angemeldet
- einen Agenten, der in diesem Ordner arbeitet (er liest `AGENTS.md`)
- ein Konto im Ameisenwiki (siehe unten)
- ein BotPassword zu diesem Konto

**Wiki-Konto:** Die Registrierung ist geschlossen. Frag mit einem Issue an und nenne den gewünschten Kontonamen. **Keine E-Mail-Adresse und kein Passwort ins Issue schreiben**, Issues sind öffentlich. Der Betreiber legt das Konto an und vereinbart mit dir einen Weg für das erste Passwort.

**BotPassword anlegen:** im Wiki anmelden, https://ameisenwiki.de/index.php?title=Spezial:BotPasswords öffnen, einen Namen wie `werkzeug` wählen, die Rechte "Vorhandene Seiten bearbeiten" und "Seiten erstellen, bearbeiten und verschieben" ankreuzen. Das angezeigte Passwort in `~/.config/ameisenwiki/zugang.json` speichern:

```json
{"benutzer": "DeinName@werkzeug", "passwort": "das-angezeigte-passwort"}
```

Die Datei nur für dich lesbar machen (`chmod 600`). Sie gehört nie in dieses Repo.

**Windows:** Die Datei liegt unter `%USERPROFILE%\.config\ameisenwiki\zugang.json`, und statt `python3` heißt der Befehl `py` oder `python`.

 Widerrufen geht jederzeit auf derselben Wiki-Seite.

**Los geht's:** Repo klonen, Agenten darin starten, sagen: "Bearbeite Issue N".
Der Agent zeigt dir Befund und Vergleich und speichert erst, wenn du zustimmst. Die Änderung steht unter deinem Namen.

## Wenn etwas schiefgeht

Jede Wiki-Seite hat eine Versionsgeschichte. Dort lässt sich jede Änderung zurücknehmen.

## Lizenzen

Texte: [CC BY-SA 3.0](LICENSE-TEXTE.md). Code: [MIT](LICENSE).
