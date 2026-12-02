"""Tests für das ID-Register. Aufruf: python -m unittest"""
import tempfile
import unittest
from pathlib import Path

from pipeline.ids import Register


class TestIds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_stabil_ueber_laeufe(self):
        r = Register("unternehmen", self.ordner)
        a = r.id_fuer("Berliner Großmarkt GmbH")
        r.speichern()
        r2 = Register("unternehmen", self.ordner)
        self.assertEqual(r2.id_fuer("Berliner Großmarkt GmbH"), a)
        self.assertEqual(r2.neu, [])

    def test_schreibweisen(self):
        r = Register("unternehmen", self.ordner)
        a = r.id_fuer("Berliner Großmarkt GmbH")
        self.assertEqual(r.id_fuer("Berliner Grossmarkt GmbH"), a)
        self.assertNotEqual(r.id_fuer("Berliner Großmarkt GmbH & Co. KG"), a)

    def test_personen_je_koerperschaft(self):
        r = Register("person", self.ordner)
        a = r.id_fuer("Dr. Michael Schneider", "berlin")
        self.assertEqual(r.id_fuer("Michael Schneider", "berlin"), a)
        self.assertNotEqual(r.id_fuer("Michael Schneider", "muenchen"), a)

    def test_manuelle_zuordnung(self):
        (self.ordner / "person.csv").write_text(
            "id,koerperschaft,schluessel,name\n"
            "p-00000001,berlin,michael-schneider,Michael Schneider\n"
            "p-00000001,muenchen,michael-schneider,Michael Schneider\n", encoding="utf-8")
        r = Register("person", self.ordner)
        self.assertEqual(r.id_fuer("Michael Schneider", "muenchen"), "p-00000001")


if __name__ == "__main__":
    unittest.main()
