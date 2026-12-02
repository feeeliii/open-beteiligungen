import tempfile
import unittest
from pathlib import Path

from pipeline.extract.manuell_aemter import parse
from pipeline.ids import Register

CFG = {"koerperschaft": {"id": "muenchen", "ags": "09162000", "name": "LHM", "typ": "Stadt"}, "quelle": {"id": "t"}}


class TestManuellAemter(unittest.TestCase):
    def test_zwei_aemter_eine_person(self):
        with tempfile.TemporaryDirectory() as d:
            reg = Register("person", Path(d))
            pid = reg.id_fuer("Erika Musterfrau", "muenchen")   # schon aus einem Aufsichtsrat bekannt
            reg.speichern()
            zeilen = [
                {"name": "Erika Musterfrau", "funktion": "Bürgermeisterin", "amt": "2. Bürgermeisterin",
                 "partei": "X", "von": "", "bis": "2026-04-30", "beleg": "https://example.org/a"},
                {"name": "Dr. Erika Musterfrau", "funktion": "Oberbürgermeisterin", "amt": "",
                 "partei": "X", "von": "2026-05-01", "bis": "", "beleg": "https://example.org/b"},
            ]
            tab = parse(zeilen, CFG, Path(d))
            self.assertEqual(len(tab["person"]), 1)
            self.assertEqual({m["person_id"] for m in tab["ratsmandat"]}, {pid})
            self.assertEqual(sorted(m["funktion"] for m in tab["ratsmandat"]),
                             ["Bürgermeisterin: 2. Bürgermeisterin", "Oberbürgermeisterin"])
            self.assertEqual(len({m["id"] for m in tab["ratsmandat"]}), 2)

    def test_beleg_pflicht(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit):
            parse([{"name": "A B", "funktion": "Referent", "beleg": ""}], CFG, Path(d))
