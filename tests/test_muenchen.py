"""Tests für den Münchner PDF-Extraktor mit echten Textseiten aus dem Bericht 2025.

Seiten 414–418 und 573–574 sind der Text, den pdfplumber aus dem Bericht liest.
Die Kopfseite 413 der Stadtwerke ist nachgebaut (Aufbau wie Seite 573), weil sie nicht vorlag.
"""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.extract.muenchen_pdf import kennzahlen, parse, person_zeile

FIX = Path(__file__).parent / "fixtures" / "muenchen" / "seiten.json"

# Konzernblatt vor dem Datenblatt der Stadtwerke (S. 408 ff.). Liegen die echten Seiten im Fixture
# (python -m tests.fixture_seiten muenchen 408-413), werden die verwendet; sonst dieser Nachbau.
# Die Konzernzahlen sind absichtlich anders als die der GmbH: Sie dürfen nicht bei der GmbH landen.
KONZERN_NACHBAU = ["""Stadtwerke München
Stadtwerke München GmbH - Konzern
Rechtsform: GmbH
Betreuungsreferat: Referat für Arbeit und Wirtschaft
Firmensitz: Emmy-Noether-Straße 2
80992 München
Kapitalanteil LHM: 100,00 %
Stand der Firmendaten: 30.06.2025
Gesellschafter
Kapitalanteil
Landeshauptstadt München 485.000 Tsd. € 100,00 %
Beschäftigte
2021 2022 2023 2024 2025
Durchschnittliches Vollzeitäquivalent 9.000,00 9.100,00 9.200,00 9.999,00
408""", """Stadtwerke München GmbH - Konzern
Bilanzdaten (in Tsd. €)
2021 2022 2023 2024 2025
Summe Aktiva 1,00 2,00 3,00 4,00
409"""]

CFG = {
    "koerperschaft": {"id": "muenchen", "ags": "09162000", "name": "Landeshauptstadt München", "typ": "Stadt"},
    "quelle": {"id": "test", "titel": "Test", "herausgeber": "Test", "url": "https://example.org/x.pdf",
               "stand": "", "lizenz": "", "berichtsjahr_organe": 2025, "jahr_wirtschaftsdaten": 2024},
}


class TestMuenchen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seiten = json.loads(FIX.read_text(encoding="utf-8"))
        konzern = [seiten[str(n)] for n in range(408, 414)] if "408" in seiten else KONZERN_NACHBAU
        cls.pages = konzern + [seiten[str(n)] for n in range(414, 419)] + [seiten["573"], seiten["574"]]
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tab, cls.bericht = parse(cls.pages, CFG, Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def firma(self, name):
        return next(u for u in self.tab["unternehmen"] if u["name"] == name)

    def test_datenblaetter(self):
        self.assertEqual([b["unternehmen"] for b in self.bericht], ["Stadtwerke München GmbH", "Gasversorgung Germering GmbH"])
        # Konzernblatt wird übersprungen; die Seitenangabe nennt Konzernkopf und GmbH-Seiten
        self.assertRegex(self.bericht[0]["seite"], r"^1, \d+–\d+$")

    def test_personen_swm(self):
        swm = self.firma("Stadtwerke München GmbH")["id"]
        sitze = [s for s in self.tab["gremiensitz"] if s["unternehmen_id"] == swm]
        gf = [s for s in sitze if s["gremium"] == "Geschäftsführung"]
        ar = [s for s in sitze if s["gremium"] == "Aufsichtsrat"]
        self.assertEqual(len(gf), 5)
        self.assertEqual(len(ar), 16)
        namen = {p["id"]: p for p in self.tab["person"]}
        vorsitz = [namen[s["person_id"]]["name"] for s in ar if s["rolle"] == "Vorsitz"]
        self.assertEqual(vorsitz, ["Dieter Reiter"])
        theiss = next(p for p in self.tab["person"] if p["name"] == "Hans Theiss")
        self.assertEqual(theiss["titel"], "Prof. Dr.")

    def test_beteiligungen(self):
        swm = self.firma("Stadtwerke München GmbH")["id"]
        germ = self.firma("Gasversorgung Germering GmbH")["id"]
        b = {(x["unternehmen_id"], x["eigentuemer_koerperschaft_id"] or x["eigentuemer_unternehmen_id"]): x["anteil_prozent"]
             for x in self.tab["beteiligung"]}
        self.assertEqual(b[(swm, "muenchen")], 100.0)
        self.assertEqual(b[(germ, swm)], 90.0)
        self.assertIn("Stadt Germering (10 %)", self.bericht[1]["externe_gesellschafter"])

    def test_kennzahlen(self):
        k = {x["unternehmen_id"]: x for x in self.tab["kennzahl"]}
        swm = k[self.firma("Stadtwerke München GmbH")["id"]]
        self.assertEqual(swm["umsatz"], 5_929_421_000)
        self.assertEqual(swm["beschaeftigte"], 5258)
        self.assertEqual(swm["bilanzsumme"], 10_987_560_000)
        self.assertEqual(swm["eigenkapital"], 6_999_385_000)
        self.assertEqual(swm["zuschuss"], -100_000_000)
        self.assertEqual(swm["verguetung_gf"], 1_963_000)
        germ = k[self.firma("Gasversorgung Germering GmbH")["id"]]
        self.assertEqual(germ["jahresergebnis"], 697_000)

    def test_person_zeile(self):
        p = person_zeile("Dr. Christian Scharpf (ab 01.03.2025) Mitglied")
        self.assertEqual((p["name"], p["titel"], p["von"]), ("Christian Scharpf", "Dr.", "2025-03-01"))
        p = person_zeile("Benno Angermaier stellvertretende(r) Vorsitzende(r)")
        self.assertEqual((p["name"], p["rolle"]), ("Benno Angermaier", "stellvertretende(r) Vorsitzende(r)"))
        p = person_zeile("Matthias Mees Geschäftsführer/-in")
        self.assertEqual(p["name"], "Matthias Mees")

    def test_kennzahl_fehlender_wert(self):
        z = ["2021 2022 2023 2024 2025", "Erlöse / Gebühren / Entgelte - - 10 20"]
        self.assertEqual(kennzahlen(z, 2024)["umsatz"], 20_000)


if __name__ == "__main__":
    unittest.main()


# Nachgebaute Datenblätter für Sonderfälle aus dem echten Bericht
SONDERFAELLE = [
    """Energie
Beispiel Windpark Nordsee GmbH & Co.
KG
Rechtsform: GmbH & Co. KG
Kapitalanteil LHM: 0,00 %
Gesellschafter
Kapitalanteil
Stadtwerke München GmbH 1.000 Tsd. € 100,00 %
Geschäftsführung
Funktion
Beispiel Netz Verwaltung GmbH Geschäftsführung
900""",
    """Freizeit
Beispiel Tierpark AG
Rechtsform: AG
Kapitalanteil LHM: 100,00 %
Gesellschafter
Kapitalanteil
Landeshauptstadt München 500 Tsd. € 100,00 %
Vorstand
Funktion
Rasem Baban Vorstand
Aufsichtsrat
Funktion
Erika Muster Vorsitzende
Max Beispiel Mitglied
Die genannten Vertreter wurden vom Stadtrat entsandt.
901""",
    """Messe
Beispiel Messe Service GmbH
Rechtsform: GmbH
Kapitalanteil LHM: 0,00 %
Gesellschafter
Kapitalanteil
Stadtwerke München GmbH 25 Tsd. € 100,00 %
Geschäftsführung
Funktion
Anna Leitung Geschäftsführerin
Aufsichtsrat
Funktion
Nicht besetzt (keine gesetzliche Notwendigkeit)
902""",
    """Finanzen
Beispiel Sparkasse
Rechtsform: Anstalt des öffentlichen Rechts
Kapitalanteil LHM: 100,00 %
Gesellschafter
Kapitalanteil
Landeshauptstadt München alleinige Trägerin
903""",
]


class TestSonderfaelle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tab, cls.bericht = parse(KONZERN_NACHBAU + SONDERFAELLE, CFG, Path(cls.tmp.name))
        cls.b = {b["unternehmen"]: b for b in cls.bericht}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_zweizeiliger_name(self):
        self.assertIn("Beispiel Windpark Nordsee GmbH & Co. KG", self.b)

    def test_komplementaer(self):
        b = self.b["Beispiel Windpark Nordsee GmbH & Co. KG"]
        self.assertEqual(b["gefuehrt_durch"], "Beispiel Netz Verwaltung GmbH")
        self.assertEqual(b["geschaeftsfuehrung"], 0)
        self.assertEqual(b["hinweise"], "")

    def test_vorstand_und_erklaertext(self):
        b = self.b["Beispiel Tierpark AG"]
        self.assertEqual(b["geschaeftsfuehrung"], 1)
        self.assertEqual(b["gremium"], 2)
        self.assertEqual(b["hinweise"], "")

    def test_nicht_besetzt(self):
        b = self.b["Beispiel Messe Service GmbH"]
        self.assertEqual(b["nicht_besetzt"], "Aufsichtsrat")
        self.assertEqual(b["geschaeftsfuehrung"], 1)

    def test_alleinige_traegerin(self):
        uid = next(u["id"] for u in self.tab["unternehmen"] if u["name"] == "Beispiel Sparkasse")
        bet = [x for x in self.tab["beteiligung"] if x["unternehmen_id"] == uid]
        self.assertEqual(len(bet), 1)
        self.assertEqual(bet[0]["eigentuemer_koerperschaft_id"], "muenchen")
        self.assertEqual(float(bet[0]["anteil_prozent"]), 100.0)
