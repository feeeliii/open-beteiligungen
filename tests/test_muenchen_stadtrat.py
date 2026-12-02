"""Tests für den Stadtrats-Extraktor. Tabellenzeilen aus dem echten Amtsblatt 4/2026 (S. 3–6), gekürzt;
Lage der Tabellen (Spalte, Oberkante) nachgestellt wie im zweispaltigen Original."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.extract.muenchen_stadtrat import parse, person

FIX = Path(__file__).parent / "fixtures" / "muenchen_stadtrat" / "tabellen.json"
CFG = {
    "koerperschaft": {"id": "muenchen", "ags": "09162000", "name": "Landeshauptstadt München", "typ": "Stadt"},
    "quelle": {"id": "test-sr"},
    "mandat": {"funktion": "Stadtrat", "von": "2026-05-01", "bis": "2032-04-30"},
}


class TestPerson(unittest.TestCase):
    def test_name_umdrehen(self):
        p = person("Baumgärtner Clemens, LL.M.Eur., Berufsmäßiger Stadtrat\na.D., BA-Mitglied, 1976")
        self.assertEqual((p["name"], p["titel"]), ("Clemens Baumgärtner", None))

    def test_titel(self):
        p = person("Dr. Menges Evelyne, Geschäftsführerin Tierrettung, ea.\nStadträtin")
        self.assertEqual((p["name"], p["titel"]), ("Evelyne Menges", "Dr."))

    def test_mehrteiliger_nachname(self):
        self.assertEqual(person("Dueñas Martin Del Campo Alejandro, Büroleiter, 1980")["name"],
                         "Alejandro Dueñas Martin Del Campo")


class TestStadtrat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        seiten = json.loads(FIX.read_text(encoding="utf-8"))
        cls.tab, cls.bericht = parse(seiten, CFG, Path(cls.tmp.name))
        cls.namen = {p["id"]: p["name"] for p in cls.tab["person"]}
        cls.mandate = {cls.namen[m["person_id"]]: m for m in cls.tab["ratsmandat"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_nur_gewaehlte(self):
        self.assertIn("Clemens Baumgärtner", self.mandate)
        self.assertIn("Thomas Schmid", self.mandate)              # Nr. 12 von 19: gewählt
        self.assertNotIn("Winfried Kaum", self.mandate)           # Nr. 20: Listennachfolger
        self.assertNotIn("Dominik Krause", self.mandate)          # Grüne Nr. 22 > 21 Sitze

    def test_liste_aus_kopf_trotz_lesereihenfolge(self):
        # AfD-Kopf steht links unten, die Gewählten rechts oben: trotzdem richtig zugeordnet
        self.assertEqual(self.mandate["Daniel Stanke"]["fraktion"], "Alternative für Deutschland")
        self.assertEqual(self.mandate["Mona Fuchs"]["fraktion"], "BÜNDNIS 90/DIE GRÜNEN")
        self.assertEqual(self.mandate["Michael Piazolo"]["fraktion"], "FREIE WÄHLER Bayern / FW FREIE WÄHLER München")

    def test_davor_und_danach_nichts(self):
        self.assertNotIn("Ignaz Irgendwer", self.mandate)        # vor der ersten Übersicht
        self.assertNotIn("Testperson Ba Mitglied", self.mandate)
        self.assertNotIn("Mitglied Ba", self.mandate)            # nach der zweiten Übersicht (Bezirksausschuss)
        self.assertNotIn("Zweiter Ba", self.mandate)

    def test_liste_ohne_sitze_hat_keine_tabelle(self):
        # Wie S. 13 im Original: Bayernpartei (0 Sitze) ohne Personentabelle, die Köpfe stehen erst unter
        # der ersten Tabelle von Bündnis Kultur. Kathrin Schäfer gehört trotzdem zu Bündnis Kultur.
        self.assertEqual(self.mandate["Kathrin Schäfer"]["fraktion"], "Bündnis Kultur")
        self.assertNotIn("Christiane Pfau", self.mandate)        # Nr. 2 > 1 Sitz
        self.assertNotIn("Dritter Ba", self.mandate)             # Bezirksausschuss

    def test_zeitraum_und_bericht(self):
        m = self.mandate["Mona Fuchs"]
        self.assertEqual((m["funktion"], m["von"], m["bis"]), ("Stadtrat", "2026-05-01", "2032-04-30"))
        afd = next(b for b in self.bericht if b["sitze"] == 5)
        self.assertEqual(afd["gelesen"], 5)
        self.assertEqual(len(self.tab["_hinweise"]), 1, self.tab["_hinweise"])  # nur die verschobene Zeile auf S. 4

    def test_liste_ohne_kopf_ueber_zaehlung(self):
        # SPD hat im Fixture keinen Kopf "Wahlvorschlag": Zuordnung über den Neustart bei Nr. 1
        self.assertEqual(self.mandate["Verena Dietl"]["fraktion"], "SozialdemokratischeParteiDeutschlands")
        self.assertEqual(self.mandate["Simone Burger"]["fraktion"], "SozialdemokratischeParteiDeutschlands")
        gruene = next(b for b in self.bericht if b["sitze"] == 21)
        self.assertEqual(gruene["gelesen"], 3)   # Fuchs, Gökmenoğlu, Langmeier (Nr. 16); nicht die SPD-Leute
