"""Tests für den abgeordnetenwatch-Extraktor (Aufbau der API-Antwort nachgebaut, siehe fixtures/)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.extract.abgeordnetenwatch import parse
from pipeline.ids import Register

FIX = Path(__file__).parent / "fixtures" / "abgeordnetenwatch"
CFG = {
    "koerperschaft": {"id": "berlin", "ags": "11000000", "name": "Land Berlin", "typ": "Stadtstaat"},
    "quelle": {"id": "test-agh"}, "mandat": {"funktion": "Abgeordnetenhaus"},
}
PERIODE = {"id": 133, "label": "2021–2026", "von": "2021-10-04", "bis": "2026-10-28"}


class TestAbgeordnetenwatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)
        # Erika Musterfrau sitzt schon (aus den Beteiligungsdaten) im Register: gleiche ID erwartet
        reg = Register("person", self.ordner)
        self.muster = reg.id_fuer("Erika Musterfrau", "berlin")
        reg.speichern()
        daten = json.loads((FIX / "periode-133.json").read_text(encoding="utf-8"))
        self.tab = parse({133: (PERIODE, daten)}, CFG, self.ordner)
        self.m = {r["person_id"]: r for r in self.tab["ratsmandat"]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_gleiche_person_gleiche_id(self):
        self.assertIn(self.muster, self.m)
        self.assertEqual(self.m[self.muster]["fraktion"], "SPD")
        self.assertEqual((self.m[self.muster]["von"], self.m[self.muster]["bis"]), ("2021-10-04", "2026-10-28"))

    def test_titel_und_nachruecker(self):
        p = next(p for p in self.tab["person"] if p["name"] == "Max Beispiel")
        self.assertEqual(p["titel"], "Dr.")
        self.assertEqual(self.m[p["id"]]["von"], "2025-05-02")

    def test_fraktionswechsel_letzte_fraktion(self):
        p = next(p for p in self.tab["person"] if p["name"] == "Anna Wechsel")
        self.assertEqual(self.m[p["id"]]["fraktion"], "fraktionslos")


class TestSauber(unittest.TestCase):
    def test_weicher_trennstrich(self):
        from pipeline.extract.abgeordnetenwatch import sauber
        self.assertEqual(sauber("BÜNDNIS 90/\u00adDIE GRÜNEN"), "BÜNDNIS 90/DIE GRÜNEN")
