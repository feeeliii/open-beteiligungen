import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.common import SCHEMA
from pipeline.export_site import exportieren


class TestExport(unittest.TestCase):
    def test_kette_und_aktiv(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            db = sqlite3.connect(d / "t.db")
            db.executescript(SCHEMA.read_text(encoding="utf-8"))
            db.executescript("""
            insert into koerperschaft(id,ags,name,typ) values('muenchen','09162000','LHM','Stadt');
            insert into quelle(id,titel,herausgeber,url,stand) values('q','t','h','u','2025-06-30');
            insert into unternehmen(id,name) values('u1','SWM'),('u2','Tochter'),('u3','Enkel');
            insert into person(id,name) values('p1','Anna'),('p2','Bernd'),('p3','Nur Mandat');
            insert into beteiligung(id,eigentuemer_koerperschaft_id,unternehmen_id,anteil_prozent,berichtsjahr,quelle_id)
              values('b1','muenchen','u1',100,2025,'q');
            insert into beteiligung(id,eigentuemer_unternehmen_id,unternehmen_id,anteil_prozent,berichtsjahr,quelle_id)
              values('b2','u1','u2',90,2025,'q'),('b3','u2','u3',50,2025,'q');
            insert into gremiensitz(id,person_id,unternehmen_id,gremium,rolle,bis,berichtsjahr,quelle_id) values
              ('s1','p1','u1','Aufsichtsrat','Vorsitz',null,2025,'q'),('s2','p2','u1','Aufsichtsrat','Mitglied','2024-07-23',2025,'q');
            insert into ratsmandat(id,person_id,koerperschaft_id,funktion,quelle_id) values('r1','p1','muenchen','Stadtrat','q'),
              ('r2','p3','muenchen','Stadtrat','q');
            """)
            db.commit()
            n = exportieren(d / "t.db", d / "out", {"q": "muenchen"})
            u = {x["id"]: x for x in json.loads((d / "out" / "unternehmen.json").read_text(encoding="utf-8"))}
            self.assertEqual(u["u3"]["koerperschaften"], ["muenchen"])          # über zwei Stufen
            self.assertEqual([t["id"] for t in u["u1"]["toechter"]], ["u2"])
            sitze = {s["name"]: s["aktiv"] for s in u["u1"]["gremien"]["2025"]}
            self.assertEqual(sitze, {"Anna": True, "Bernd": False})
            p = {x["id"]: x for x in json.loads((d / "out" / "personen.json").read_text(encoding="utf-8"))}
            self.assertEqual(p["p1"]["mandate"][0]["funktion"], "Stadtrat")
            self.assertNotIn("p3", p)
            k = json.loads((d / "out" / "koerperschaften.json").read_text(encoding="utf-8"))[0]
            self.assertEqual((k["unternehmen"], k["personen"], k["jahre"]), (3, 2, [2025]))


class TestAnteiligeKennzahlen(unittest.TestCase):
    def test_markierung(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            db = sqlite3.connect(d / "t.db")
            db.executescript(SCHEMA.read_text(encoding="utf-8"))
            db.executescript("""
            insert into koerperschaft(id,ags,name,typ) values('berlin','11000000','Land Berlin','Stadtstaat');
            insert into quelle(id,titel,herausgeber,url,stand,kennzahlen_anteilig) values('q','t','h','u','2026-09-30',1);
            insert into unternehmen(id,name) values('fbb','FBB'),('bvg','BVG');
            insert into beteiligung(id,eigentuemer_koerperschaft_id,unternehmen_id,anteil_prozent,berichtsjahr,quelle_id)
              values('b1','berlin','fbb',37,2026,'q'),('b2','berlin','bvg',100,2026,'q');
            insert into kennzahl(id,unternehmen_id,jahr,umsatz,quelle_id) values('k1','fbb',2025,246.61e6,'q'),('k2','bvg',2025,1e9,'q');
            """)
            db.commit()
            exportieren(d / "t.db", d / "out", {"q": "berlin"})
            u = {x["id"]: x for x in json.loads((d / "out" / "unternehmen.json").read_text(encoding="utf-8"))}
            self.assertEqual(u["fbb"]["kennzahlen"][0]["anteilig"], 37)
            self.assertNotIn("anteilig", u["bvg"]["kennzahlen"][0])          # 100 %: anteilig = gesamt


class TestNetzUndBaum(unittest.TestCase):
    def test_fragen(self):
        from pipeline.export_site import fragen, kurzname
        S = lambda p, u, g, r="Mitglied": {"person_id": p, "unternehmen_id": u, "gremium": g, "rolle": r}
        sitze = [S("a", "u1", "Aufsichtsrat", "Vorsitz"), S("a", "u2", "Aufsichtsrat"), S("a", "u3", "Aufsichtsrat"),
                 S("b", "u1", "Aufsichtsrat"), S("b", "u2", "Aufsichtsrat"),
                 S("g", "u1", "Geschäftsführung", "Geschäftsführung"), S("g", "u2", "Aufsichtsrat"), S("g", "u4", "Aufsichtsrat"),
                 S("h", "u2", "Geschäftsführung", "Geschäftsführung"), S("h", "u1", "Aufsichtsrat")]
        mandate = [{"person_id": "a", "funktion": "Stadtrat", "fraktion": "Christlich-Soziale Union in Bayern e.V.", "von": None, "bis": None},
                   {"person_id": "b", "funktion": "Stadtrat", "fraktion": "BÜNDNIS 90/DIE GRÜNEN", "von": None, "bis": None},
                   {"person_id": "c", "funktion": "Stadtrat", "fraktion": "BÜNDNIS 90/DIE GRÜNEN", "von": None, "bis": None},
                   {"person_id": "a", "funktion": "Bürgermeisterin", "fraktion": None, "von": None, "bis": None}]
        e = lambda i: [{"typ": "unternehmen", "id": i, "name": i, "anteil": 100, "jahr": 2025}]
        u_out = {"u1": {"name": "SWM", "eigentuemer": []}, "u2": {"name": "Tochter", "eigentuemer": e("u1")},
                 "u3": {"name": "Andere", "eigentuemer": []}, "u4": {"name": "Fremd", "eigentuemer": []}}
        f = fragen(sitze, mandate, "2025-06-30", u_out, {"a": "Anna", "b": "Bernd", "g": "Gina", "h": "Hans"})
        self.assertEqual((f["posten"][0]["name"], f["posten"][0]["anzahl"], f["posten"][0]["vorsitz"]), ("Anna", 3, 1))
        self.assertEqual(f["posten"][0]["kat"], "Amt: Stadtspitze/Senat")
        self.assertEqual(f["politik"]["summe"], 8)                         # 3+2+2+1, Geschäftsführung zählt nicht
        fr = {x["fraktion"]: x for x in f["fraktionen"]}
        self.assertEqual((fr["Grüne"]["mitglieder"], fr["Grüne"]["sitze"], fr["CSU"]["sitze"]), (2, 2, 3))
        self.assertAlmostEqual(fr["CSU"]["anteil_sitze"], 0.6)
        paar = f["paare"][0]
        self.assertEqual((paar["a_name"], paar["b_name"], paar["anzahl"]), ("SWM", "Tochter", 4))
        self.assertEqual([kurzname(x) for x in ("Bündnis Kultur", "DieLinke", "Volt Deutschland", None)],
                         ["Bündnis Kultur", "Linke", "Volt", "ohne Angabe"])

    def test_staatsanteil(self):
        from pipeline.export_site import staatsanteil
        e = lambda typ, i, a: {"typ": typ, "id": i, "name": i, "anteil": a, "jahr": 2025}
        u_out = {
            "swm": {"eigentuemer": [e("koerperschaft", "m", 100)]},
            "t": {"eigentuemer": [e("unternehmen", "swm", 90), e("unternehmen", "fremd", 10)]},
            "jv": {"eigentuemer": [e("unternehmen", "t", 50), e("koerperschaft", "m", 25), e("unternehmen", "x", 25)]},
            "kreis": {"eigentuemer": [e("unternehmen", "kreis2", 50)]}, "kreis2": {"eigentuemer": [e("unternehmen", "kreis", 50)]},
        }
        a = staatsanteil("m", u_out)
        self.assertEqual((a["swm"], a["t"], a["jv"]), (100.0, 90.0, 70.0))   # 0,5*0,9 + 0,25
        self.assertEqual(a["kreis"], 0.0)                                     # Kreisbeteiligung ohne Endlosschleife
        u_out["zoo"] = {"eigentuemer": [e("koerperschaft", "m", None)]}
        u_out["klein"] = {"eigentuemer": [e("koerperschaft", "m", 0.04)]}
        a = staatsanteil("m", u_out)
        self.assertIsNone(a["zoo"])                                           # Anteil fehlt: unbekannt, nicht 0
        self.assertEqual(a["klein"], 0.04)

    def test_baum_haupteigentuemer(self):
        from pipeline.export_site import baum
        e = lambda typ, i, n, a: {"typ": typ, "id": i, "name": n, "anteil": a, "jahr": 2025}
        u_out = {
            "u1": {"name": "SWM", "eigentuemer": [e("koerperschaft", "m", "LHM", 100)], "kennzahlen": []},
            "u2": {"name": "Tochter", "eigentuemer": [e("unternehmen", "u1", "SWM", 90), e("unternehmen", "x", "Fremd", 10)],
                   "kennzahlen": [{"umsatz": 5}]},
            "u3": {"name": "JV", "eigentuemer": [e("unternehmen", "u1", "SWM", 40), e("unternehmen", "u2", "Tochter", 60)],
                   "kennzahlen": []},
        }
        b = baum("m", "LHM", u_out)
        swm = b["children"][0]
        self.assertEqual(swm["name"], "SWM")
        tochter = swm["children"][0]
        self.assertEqual((tochter["name"], tochter["anteil"]), ("Tochter", 90))
        self.assertEqual(tochter["children"][0]["name"], "JV")              # hängt am größeren Anteil (60 %)
        self.assertEqual(tochter["children"][0]["weitere"], ["SWM (40 %)"])
