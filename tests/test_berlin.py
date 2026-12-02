"""Tests für den Berliner Extraktor. Aufruf: python -m unittest"""
import unittest

from pipeline.extract.berlin_csv import ROLE_RE, person_aus, rechtsform, rolle_norm, zahl
from pipeline.common import slugify


class TestBerlin(unittest.TestCase):
    def test_person(self):
        self.assertEqual(person_aus("Fischer, Severin, Dr."), {"name": "Severin Fischer", "titel": "Dr."})
        self.assertEqual(person_aus("von Massenbach, Aletta"), {"name": "Aletta von Massenbach", "titel": None})
        self.assertIsNone(person_aus("N., N."))
        self.assertIsNone(person_aus("N.N."))

    def test_rolle(self):
        m = ROLE_RE.match("Giffey, Franziska 1. Stellv. Vorsitz")
        self.assertEqual(m["name"], "Giffey, Franziska")
        self.assertEqual(rolle_norm(m["rolle"]), "Stellv. Vorsitz")
        m = ROLE_RE.match("Amani, Djamila 2. Stellv. Vorsitzende")
        self.assertEqual(rolle_norm(m["rolle"]), "Stellv. Vorsitz")
        m = ROLE_RE.match("Hochreuter, Anna, Dr. Vorsitz")
        self.assertEqual((m["name"], rolle_norm(m["rolle"])), ("Hochreuter, Anna, Dr.", "Vorsitz"))

    def test_zahlen(self):
        self.assertEqual(zahl("1640,31"), 1640.31)
        self.assertEqual(zahl("50"), 50.0)
        self.assertIsNone(zahl(""))

    def test_rechtsform(self):
        self.assertEqual(rechtsform("BBB Infrastruktur GmbH & Co. KG"), "GmbH & Co. KG")
        self.assertEqual(rechtsform("Berliner Wasserbetriebe Anstalt des öffentlichen Rechts"), "AöR")
        self.assertEqual(rechtsform("degewo Aktiengesellschaft"), "AG")

    def test_slug(self):
        self.assertEqual(slugify("Berliner Bäder-Betriebe (BBB)"), "berliner-baeder-betriebe-bbb")


if __name__ == "__main__":
    unittest.main()
