import pathlib
import re
import unittest

WURZEL = pathlib.Path(__file__).resolve().parent.parent


def text(pfad):
    return (WURZEL / pfad).read_text(encoding="utf-8")


class Dokumente(unittest.TestCase):
    def test_links(self):
        seiten = [p for p in WURZEL.rglob("*.md") if ".superpowers" not in p.parts]
        self.assertTrue(seiten)
        for seite in seiten:
            for ziel in re.findall(r"\]\(([^)\s]+)\)", seite.read_text(encoding="utf-8")):
                if not ziel.startswith(("http://", "https://", "#")):
                    self.assertTrue((seite.parent / ziel.split("#")[0]).exists(), f"{seite.name}: {ziel}")

    def test_befehle(self):
        anweisungen = text("AGENTS.md") + text("regeln/ablauf.md")
        for befehl in ("wiki.py lesen", "wiki.py diff", "wiki.py speichern", "--captcha"):
            self.assertIn(befehl, anweisungen)
        self.assertIn("wiki.py speichern", text("AGENTS.md"))

    def test_claude_liest_agents(self):
        self.assertEqual(text("CLAUDE.md").strip(), "@AGENTS.md")

    def test_stufen(self):
        for stufe in ("Belegt", "Einzelquelle", "Erfahrung", "Unbelegt"):
            self.assertIn(f"| {stufe} |", text("regeln/pruefung.md"))

    def test_quellen(self):
        namen = "antcat antwiki antweb gbif gabi kass-2022 wong-2023 rote-liste wikipedia foren".split()
        self.assertEqual(sorted(p.stem for p in (WURZEL / "quellen").glob("*.md")), sorted(namen))
        for name in namen:
            for kopf in ("Adresse", "Lizenz", "Zugriff", "Übernehmen", "Grenzen", "Stand"):
                self.assertIn(f"## {kopf}\n", text(f"quellen/{name}.md"), f"{name}: {kopf}")


if __name__ == "__main__":
    unittest.main()
