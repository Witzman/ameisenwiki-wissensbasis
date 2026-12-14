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

    def test_prs_nicht_auschecken(self):
        self.assertIn("gh pr diff", text("AGENTS.md"))
        self.assertIn("nicht auschecken", text("AGENTS.md"))

    def test_lizenz_wie_im_wiki(self):
        # Adresse laut siteinfo/rightsinfo des Wikis
        self.assertIn("(https://creativecommons.org/licenses/by-sa/3.0/)", text("LICENSE-TEXTE.md"))

    def test_anleitung_nennt_rechte_und_windows(self):
        for teil in ("Vorhandene Seiten bearbeiten", "Seiten erstellen, bearbeiten und verschieben", "%USERPROFILE%"):
            self.assertIn(teil, text("README.md"))

    def test_captcha_code(self):
        self.assertIn("Exit-Code 3", text("regeln/ablauf.md"))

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
