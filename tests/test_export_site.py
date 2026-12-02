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
