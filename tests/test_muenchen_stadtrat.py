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


class TestStadtrat2020(unittest.TestCase):
    """Aufbau des Amtsblatts 3/2020: Kopf "Ordnungs- zahl", keine Wahlvorschlag-Köpfe, Fortsetzungen ohne
    Kopfzeile, teils leere erste Spalte, nur drei Spalten (ohne Bewerber-Nr.). Zeilen aus dem Original, gekürzt."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        seiten = json.loads((FIX.parent / "tabellen_2020.json").read_text(encoding="utf-8"))
        cfg = dict(CFG, mandat={"funktion": "Stadtrat", "von": "2020-05-01", "bis": "2026-04-30"})
        cls.tab, cls.bericht = parse(seiten, cfg, Path(cls.tmp.name))
        namen = {p["id"]: p["name"] for p in cls.tab["person"]}
        cls.mandate = {namen[m["person_id"]]: m for m in cls.tab["ratsmandat"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_sitze_je_liste(self):
        self.assertEqual([(b["sitze"], b["gelesen"]) for b in self.bericht], [(3, 3), (2, 2), (1, 1)])

    def test_zuordnung(self):
        self.assertEqual(self.mandate["Hans Theiss"]["fraktion"], "Christlich-Soziale Union in Bayern e.V. (CSU)")
        self.assertEqual(self.mandate["Katrin Habenschaden"]["fraktion"], "BÜNDNIS 90/DIE GRÜNEN (GRÜNE)")
        self.assertEqual(self.mandate["Hans-Peter Mehling"]["bis"], "2026-04-30")
        self.assertNotIn("Dieter Reiter", self.mandate)          # OB-Wahl-Tabelle ist keine Übersicht
        self.assertNotIn("Bertha Bezirk", self.mandate)          # Bezirksausschuss
        self.assertEqual(self.tab["_hinweise"], [])


class TestNachtrag(unittest.TestCase):
    def test_nachtrag_nur_wenn_fehlend(self):
        seiten = json.loads((FIX.parent / "tabellen_2020.json").read_text(encoding="utf-8"))
        cfg = dict(CFG, mandat={"funktion": "Stadtrat", "von": "2020-05-01", "bis": "2026-04-30"})
        # Grüne Nr. 2 (Hanusch) aus der Tabelle entfernen, als wäre die Zeile verklebt
        for t in seiten[3]:
            t["rows"] = [r for r in t["rows"] if not (r and r[0] == "2" and "Hanusch" in (r[1] or ""))]
        cfg["nachtrag"] = [{"ordnungszahl": 2, "nr": 2, "name": "Anna Hanusch", "seite": 4},
                           {"ordnungszahl": 1, "nr": 1, "name": "Kristina Frank", "seite": 3}]   # schon gelesen
        with tempfile.TemporaryDirectory() as d:
            tab, bericht = parse(seiten, cfg, Path(d))
        self.assertEqual([(b["sitze"], b["gelesen"]) for b in bericht], [(3, 3), (2, 2), (1, 1)])
        namen = [p["name"] for p in tab["person"]]
        self.assertEqual(namen.count("Kristina Frank"), 1)
        self.assertIn("Anna Hanusch", namen)
        self.assertTrue(any("unnötig" in h["zeile"] for h in tab["_hinweise"]))
