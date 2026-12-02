"""Exportiert die Datenbank als JSON für die Website (site/).

Aufruf:  python -m pipeline.export_site
Ergebnis: site/src/data/{koerperschaften,unternehmen,personen,quellen}.json

Ein Unternehmen gehört zu einer Körperschaft, wenn diese es direkt oder über Töchter hält
oder wenn es in einer Quelle dieser Körperschaft vorkommt.
"""
from __future__ import annotations

import csv
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from .common import DATA, DB, ROOT

ZIEL = ROOT / "site" / "src" / "data"


def zeilen(db: sqlite3.Connection, sql: str, *args) -> list[dict]:
    cur = db.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def quelle_koerperschaft(data: Path = DATA) -> dict[str, str]:
    """quelle_id -> koerperschaft_id (aus data/koerperschaft/<quelle>.csv)."""
    out = {}
    for pfad in (data / "koerperschaft").glob("*.csv"):
        with pfad.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                out[pfad.stem] = r["id"]
    return out


# Begriffe: Mandatsträger (Stadtrat, Abgeordnete) sind strafrechtlich keine Amtsträger (§ 11 StGB, § 108e StGB);
# daher "Mandat" und "Amt" getrennt benannt.
KATEGORIEN = ("Amt: Stadtspitze/Senat", "Amt: Referate/Staatssekretariate", "Mandat: Stadtrat/Parlament",
              "ohne Mandat oder Amt")


def kategorie(funktionen: list[str]) -> str:
    """Politische Rolle einer Person zum Stichtag; die höchste zählt."""
    f = " ".join(funktionen)
    if any(x in f for x in ("Oberbürgermeister", "Bürgermeister", "Regierender", "Senator")):
        return KATEGORIEN[0]
    if any(x in f for x in ("Referent", "Staatssekret")):
        return KATEGORIEN[1]
    if any(x in f for x in ("Stadtrat", "Abgeordnetenhaus")):
        return KATEGORIEN[2]
    return KATEGORIEN[3]


KURZNAMEN = [  # Reihenfolge zählt: "Bündnis Kultur" vor "BÜNDNIS 90/DIE GRÜNEN"
    ("Kultur", "Bündnis Kultur"), ("Christlich-Soziale", "CSU"), ("Christlich Demokratische", "CDU"), ("CDU", "CDU"),
    ("GRÜNE", "Grüne"), ("Grüne", "Grüne"), ("Sozialdemokratische", "SPD"), ("SPD", "SPD"),
    ("FREIE WÄHLER", "Freie Wähler"), ("Alternative für Deutschland", "AfD"), ("AfD", "AfD"),
    ("Ökologisch", "ÖDP"), ("Freie Demokratische", "FDP"), ("FDP", "FDP"), ("inke", "Linke"), ("LINKE", "Linke"),
    ("Volt", "Volt"), ("Rosa Liste", "Rosa Liste"), ("München-Liste", "München-Liste"), ("Bayernpartei", "Bayernpartei"),
    ("Partei für Arbeit", "Die PARTEI"), ("BSW", "BSW"), ("fraktionslos", "fraktionslos"),
]
PARLAMENT = ("Stadtrat", "Abgeordnetenhaus")


def kurzname(fraktion: str | None) -> str:
    if not fraktion:
        return "ohne Angabe"
    for muster, kurz in KURZNAMEN:
        if muster in fraktion:
            return kurz
    return fraktion[:30]


def staatsanteil(kid: str, u_out: dict) -> dict[str, float | None]:
    """Durchgerechneter Anteil der Körperschaft je Unternehmen in Prozent (Produkt entlang der Ketten, Summe über Wege).

    Grundlage: Gesellschafter des jüngsten Berichtsjahrs. None = unbekannt: Es gibt einen Weg zur Körperschaft,
    aber unterwegs fehlt eine Anteilsangabe, und kein Weg mit bekannten Anteilen ergibt mehr als 0.
    """
    memo: dict[str, tuple[float, bool]] = {}

    def anteil(uid: str, pfad: frozenset) -> tuple[float, bool]:
        """(Anteil 0..1, ob ein Weg mit fehlender Angabe zur Körperschaft führt)"""
        if uid in memo:
            return memo[uid]
        summe, unbekannt = 0.0, False
        for e in u_out.get(uid, {}).get("eigentuemer", []):
            if e["typ"] == "koerperschaft" and e["id"] == kid:
                if e["anteil"] is None:
                    unbekannt = True
                else:
                    summe += e["anteil"] / 100
            elif e["typ"] == "unternehmen" and e["id"] not in pfad:
                oben, oben_unbekannt = anteil(e["id"], pfad | {e["id"]})
                if e["anteil"] is None:
                    unbekannt = unbekannt or oben > 0 or oben_unbekannt
                else:
                    summe += e["anteil"] / 100 * oben
                    unbekannt = unbekannt or oben_unbekannt
        memo[uid] = (min(summe, 1.0), unbekannt)
        return memo[uid]

    out = {}
    for uid in u_out:
        wert, unbekannt = anteil(uid, frozenset({uid}))
        out[uid] = None if (wert == 0 and unbekannt) else round(wert * 100, 2)
    return out


def fragen(sitze: list[dict], mandate: list[dict], stand: str | None, u_out: dict, namen_p: dict,
           kid: str | None = None, top: int = 15) -> dict:
    """Antworten für die Seite "Fragen an die Daten" einer Körperschaft (ein Berichtsjahr, nur aktive Sitze).

    Kontrollsitz = Sitz in einem Gremium außer der Geschäftsführung, je Person und Unternehmen einmal gezählt.
    """
    def aktiv_am(m: dict) -> bool:
        return bool(stand) and (m["von"] or "") <= stand and (not m["bis"] or m["bis"] >= stand)

    funktionen, fraktion = defaultdict(set), {}
    for m in mandate:
        if aktiv_am(m):
            funktionen[m["person_id"]].add(m["funktion"])
            if m["funktion"] in PARLAMENT:
                fraktion[m["person_id"]] = kurzname(m["fraktion"])

    def kat(pid: str) -> str:
        return kategorie(sorted(funktionen[pid]))

    def name_u(uid: str) -> str:
        return u_out[uid]["name"] if uid in u_out else uid

    kontrolle: dict[tuple, dict] = {}
    gf: dict[tuple, dict] = {}
    for s in sitze:
        ziel = gf if s["gremium"] == "Geschäftsführung" else kontrolle
        alt = ziel.get((s["person_id"], s["unternehmen_id"]))
        if not alt or "Vorsitz" in (s["rolle"] or ""):
            ziel[(s["person_id"], s["unternehmen_id"])] = s

    # 1. Wer hat die meisten Posten?
    je_person = defaultdict(list)
    for (pid, uid), s in kontrolle.items():
        je_person[pid].append({"id": uid, "name": name_u(uid), "rolle": s["rolle"]})
    rang = sorted(je_person.items(), key=lambda kv: (-len(kv[1]), -sum("Vorsitz" in (x["rolle"] or "") for x in kv[1]),
                                                       namen_p.get(kv[0], "")))
    posten = [{"id": pid, "name": namen_p.get(pid, pid), "kat": kat(pid), "funktion": "; ".join(sorted(funktionen[pid])),
               "anzahl": len(us), "vorsitz": sum(1 for x in us if x["rolle"] == "Vorsitz"),
               "stellv": sum(1 for x in us if x["rolle"] == "Stellv. Vorsitz"),
               "unternehmen": sorted(us, key=lambda x: ("Vorsitz" not in (x["rolle"] or ""), x["name"]))}
              for pid, us in rang[:top]]
    mehrfach = sum(1 for us in je_person.values() if len(us) >= 3)

    # 2. Wie viel Kontrolle liegt bei Mandats- und Amtsträger:innen?
    anteile = staatsanteil(kid, u_out) if kid else {}
    gesamt = defaultdict(int)
    je_u = defaultdict(lambda: defaultdict(int))
    for (pid, uid) in kontrolle:
        k = kat(pid)
        gesamt[k] += 1
        je_u[uid][k] += 1
    groesste = sorted(je_u.items(), key=lambda kv: (-sum(kv[1].values()), name_u(kv[0])))[:top]
    politik = {"gesamt": {k: gesamt.get(k, 0) for k in KATEGORIEN}, "summe": sum(gesamt.values()),
               "unternehmen": [{"id": uid, "name": name_u(uid), "nach_kat": {k: v.get(k, 0) for k in KATEGORIEN},
                                "summe": sum(v.values()), "staatsanteil": anteile.get(uid)} for uid, v in groesste]}

    # 3. Welche Fraktion besetzt die meisten Kontrollsitze, gemessen an ihrer Stärke?
    mitglieder = defaultdict(set)
    for m in mandate:
        if aktiv_am(m) and m["funktion"] in PARLAMENT:
            mitglieder[kurzname(m["fraktion"])].add(m["person_id"])
    sitze_fr, personen_fr = defaultdict(int), defaultdict(set)
    for (pid, uid) in kontrolle:
        if pid in fraktion:
            sitze_fr[fraktion[pid]] += 1
            personen_fr[fraktion[pid]].add(pid)
    n_mitglieder, n_sitze = sum(len(v) for v in mitglieder.values()), sum(sitze_fr.values())
    fraktionen = sorted(({"fraktion": f, "mitglieder": len(ps), "anteil_parlament": len(ps) / n_mitglieder if n_mitglieder else 0,
                          "sitze": sitze_fr.get(f, 0), "anteil_sitze": sitze_fr.get(f, 0) / n_sitze if n_sitze else 0,
                          "personen_mit_sitz": len(personen_fr.get(f, ()))}
                         for f, ps in mitglieder.items()), key=lambda x: -x["mitglieder"])
    parlament = next((f for f in PARLAMENT if any(f in fs for fs in funktionen.values())), None)

    # 5. Welche Unternehmen werden von denselben Leuten kontrolliert? (alle Sitze inkl. Geschäftsführung)
    leute = defaultdict(set)
    for (pid, uid) in list(kontrolle) + list(gf):
        leute[uid].add(pid)
    paare = []
    uids = sorted(leute)
    for i, a in enumerate(uids):
        for b in uids[i + 1:]:
            gemeinsam = leute[a] & leute[b]
            if len(gemeinsam) >= 2:
                paare.append({"a": a, "a_name": name_u(a), "b": b, "b_name": name_u(b), "anzahl": len(gemeinsam),
                              "personen": sorted(namen_p.get(p, p) for p in gemeinsam)})
    paare.sort(key=lambda x: (-x["anzahl"], x["a_name"], x["b_name"]))

    return {"stand": stand, "posten": posten, "mehrfach": mehrfach, "personen_mit_kontrollsitz": len(je_person),
            "politik": politik, "fraktionen": fraktionen, "parlament": parlament, "paare": paare[:top],
            "paare_gesamt": len(paare)}


def baum(kid: str, kname: str, u_out: dict) -> dict:
    """Konzernbaum: jedes Unternehmen hängt am Gesellschafter mit dem größten Anteil (jüngstes Berichtsjahr)."""
    kinder: dict[str, list[str]] = defaultdict(list)
    for uid, u in u_out.items():
        if not u["eigentuemer"]:
            continue
        haupt = max(u["eigentuemer"], key=lambda e: ((e["anteil"] or 0), e["typ"] == "koerperschaft"))
        eltern = f"k:{haupt['id']}" if haupt["typ"] == "koerperschaft" else f"u:{haupt['id']}"
        kinder[eltern].append(uid)

    def knoten(uid: str, anteil, besucht: frozenset) -> dict:
        u = u_out[uid]
        haupt = max(u["eigentuemer"], key=lambda e: ((e["anteil"] or 0), e["typ"] == "koerperschaft"))
        weitere = [f"{e['name']} ({e['anteil']:g} %)" if e["anteil"] is not None else e["name"]
                   for e in u["eigentuemer"] if e is not haupt]
        kz = u["kennzahlen"][-1] if u["kennzahlen"] else {}
        out = {"id": uid, "name": u["name"], "anteil": anteil, "umsatz": kz.get("umsatz"),
               "weitere": weitere, "href": f"u/{uid}/"}
        unter = [c for c in kinder.get(f"u:{uid}", []) if c not in besucht]
        if unter:
            out["children"] = sorted((knoten(c, _anteil(u_out[c], uid), besucht | {c}) for c in unter),
                                     key=lambda n: (-(n["umsatz"] or 0), n["name"]))
        return out

    wurzel = [knoten(c, _anteil(u_out[c], kid), frozenset({c})) for c in kinder.get(f"k:{kid}", [])]
    return {"id": kid, "name": kname, "children": sorted(wurzel, key=lambda n: (-(n["umsatz"] or 0), n["name"]))}


def _anteil(u: dict, eltern_id: str):
    return next((e["anteil"] for e in u["eigentuemer"] if e["id"] == eltern_id), None)


def exportieren(db_pfad: Path = DB, ziel: Path = ZIEL, q2k: dict[str, str] | None = None) -> dict[str, int]:
    db = sqlite3.connect(db_pfad)
    q2k = quelle_koerperschaft() if q2k is None else q2k
    ziel.mkdir(parents=True, exist_ok=True)

    koerperschaften = {k["id"]: k for k in zeilen(db, "select * from koerperschaft")}
    quellen = {q["id"]: dict(q, koerperschaft_id=q2k.get(q["id"])) for q in zeilen(db, "select * from quelle")}
    unternehmen = {u["id"]: u for u in zeilen(db, "select * from unternehmen")}
    personen = {p["id"]: p for p in zeilen(db, "select * from person")}

    # Zuordnung Unternehmen -> Körperschaften: Beteiligungsketten von oben nach unten
    kinder = defaultdict(set)
    direkt = defaultdict(set)
    for b in zeilen(db, "select * from beteiligung"):
        if b["eigentuemer_koerperschaft_id"]:
            direkt[b["eigentuemer_koerperschaft_id"]].add(b["unternehmen_id"])
        elif b["eigentuemer_unternehmen_id"]:
            kinder[b["eigentuemer_unternehmen_id"]].add(b["unternehmen_id"])
    zu_k = defaultdict(set)
    for k, start in direkt.items():
        stapel = list(start)
        while stapel:
            u = stapel.pop()
            if k in zu_k[u]:
                continue
            zu_k[u].add(k)
            stapel.extend(kinder[u])
    for t in ("gremiensitz", "kennzahl", "beteiligung"):
        for r in zeilen(db, f"select unternehmen_id, quelle_id from {t}"):
            if q2k.get(r["quelle_id"]):
                zu_k[r["unternehmen_id"]].add(q2k[r["quelle_id"]])

    # Gremiensitze (mit "aktiv" laut Sicht gremiensitz_aktuell)
    aktiv = {r["id"] for r in zeilen(db, "select id from gremiensitz_aktuell")}
    sitze = zeilen(db, "select * from gremiensitz order by berichtsjahr desc, gremium, rolle")
    mandate = zeilen(db, "select * from ratsmandat order by von")
    beteiligungen = zeilen(db, "select * from beteiligung order by berichtsjahr desc")
    kennzahlen = zeilen(db, "select * from kennzahl order by jahr")

    u_out = {}
    for uid, u in unternehmen.items():
        u_out[uid] = dict(u, koerperschaften=sorted(zu_k[uid]), eigentuemer=[], toechter=[], gremien={}, kennzahlen=[],
                          quellen=set())
    for b in beteiligungen:
        uid, owner_u, owner_k = b["unternehmen_id"], b["eigentuemer_unternehmen_id"], b["eigentuemer_koerperschaft_id"]
        eintrag = {"anteil": b["anteil_prozent"], "jahr": b["berichtsjahr"], "quelle": b["quelle_id"], "seite": b["seite"]}
        if uid in u_out:
            if owner_k:
                u_out[uid]["eigentuemer"].append(dict(eintrag, typ="koerperschaft", id=owner_k,
                                                      name=koerperschaften.get(owner_k, {}).get("name", owner_k)))
            elif owner_u in unternehmen:
                u_out[uid]["eigentuemer"].append(dict(eintrag, typ="unternehmen", id=owner_u, name=unternehmen[owner_u]["name"]))
            u_out[uid]["quellen"].add(b["quelle_id"])
        if owner_u in u_out and uid in unternehmen:
            u_out[owner_u]["toechter"].append(dict(eintrag, id=uid, name=unternehmen[uid]["name"]))
    for s in sitze:
        if s["unternehmen_id"] not in u_out or s["person_id"] not in personen:
            continue
        jahr = str(s["berichtsjahr"])
        u_out[s["unternehmen_id"]]["gremien"].setdefault(jahr, []).append({
            "person": s["person_id"], "name": personen[s["person_id"]]["name"], "gremium": s["gremium"],
            "rolle": s["rolle"], "von": s["von"], "bis": s["bis"], "aktiv": s["id"] in aktiv,
            "quelle": s["quelle_id"], "seite": s["seite"]})
        u_out[s["unternehmen_id"]]["quellen"].add(s["quelle_id"])
    # Anteil der Körperschaft je (Unternehmen, Quelle): für Kennzahlen, die eine Quelle nur anteilig angibt
    anteil_in_quelle = {(b["unternehmen_id"], b["quelle_id"]): b["anteil_prozent"]
                        for b in beteiligungen if b["eigentuemer_koerperschaft_id"]}
    for kz in kennzahlen:
        if kz["unternehmen_id"] in u_out:
            eintrag = {k: v for k, v in kz.items() if k not in ("id", "unternehmen_id")}
            if quellen.get(kz["quelle_id"], {}).get("kennzahlen_anteilig"):
                a = anteil_in_quelle.get((kz["unternehmen_id"], kz["quelle_id"]))
                if a is not None and a < 100:
                    eintrag["anteilig"] = a
            u_out[kz["unternehmen_id"]]["kennzahlen"].append(eintrag)
            u_out[kz["unternehmen_id"]]["quellen"].add(kz["quelle_id"])
    for u in u_out.values():
        u["quellen"] = sorted(u["quellen"])
        # Eigentümer nur aus dem jüngsten Jahr anzeigen, Töchter ebenso (ältere bleiben in der Zeitreihe der Daten)
        for feld in ("eigentuemer", "toechter"):
            if u[feld]:
                j = max(e["jahr"] or 0 for e in u[feld])
                gesehen, liste = set(), []
                for e in u[feld]:
                    if (e["jahr"] or 0) == j and e["id"] not in gesehen:
                        gesehen.add(e["id"])
                        liste.append(e)
                u[feld] = sorted(liste, key=lambda e: -(e["anteil"] or 0))

    # Antworten für die Fragen-Seite (jüngstes Berichtsjahr, nur aktive Sitze) und Konzernbäume je Körperschaft
    stand_q = {qid: q["stand"] for qid, q in quellen.items()}
    namen_p = {pid: p["name"] for pid, p in personen.items()}
    antworten, baeume = {}, {}
    for kid, k in koerperschaften.items():
        uids = {uid for uid, u in u_out.items() if kid in u["koerperschaften"]}
        ss = [s for s in sitze if s["unternehmen_id"] in uids and s["id"] in aktiv]
        if not ss:
            continue
        baeume[kid] = baum(kid, k["name"], u_out)
        jahr = max(s["berichtsjahr"] for s in ss)
        ss = [s for s in ss if s["berichtsjahr"] == jahr]
        stand = max((stand_q.get(s["quelle_id"]) or "" for s in ss), default="") or None
        antworten[kid] = dict(fragen(ss, [m for m in mandate if m["koerperschaft_id"] == kid], stand, u_out, namen_p,
                                     kid=kid), jahr=jahr)

    p_out = {}
    for pid, p in personen.items():
        p_out[pid] = dict(p, sitze=[], mandate=[])
    for s in sitze:
        if s["person_id"] in p_out and s["unternehmen_id"] in unternehmen:
            p_out[s["person_id"]]["sitze"].append({
                "unternehmen": s["unternehmen_id"], "name": unternehmen[s["unternehmen_id"]]["name"],
                "gremium": s["gremium"], "rolle": s["rolle"], "jahr": s["berichtsjahr"], "von": s["von"], "bis": s["bis"],
                "aktiv": s["id"] in aktiv, "quelle": s["quelle_id"], "seite": s["seite"]})
    for m in mandate:
        if m["person_id"] in p_out:
            p_out[m["person_id"]]["mandate"].append({k: m[k] for k in ("funktion", "fraktion", "von", "bis", "koerperschaft_id", "quelle_id")})
    # Personen ohne Gremiensitz (nur Mandat) werden nicht exportiert: Die Seite ist über Gremien.
    p_out = {pid: p for pid, p in p_out.items() if p["sitze"]}

    k_out = []
    for kid, k in koerperschaften.items():
        uids = [uid for uid, u in u_out.items() if kid in u["koerperschaften"]]
        pids = {s["person"] for uid in uids for js in u_out[uid]["gremien"].values() for s in js}
        jahre = sorted({int(j) for uid in uids for j in u_out[uid]["gremien"]})
        k_out.append(dict(k, unternehmen=len(uids), personen=len(pids), jahre=jahre,
                          quellen=sorted(q for q, kk in q2k.items() if kk == kid and q in quellen)))

    dateien = {"koerperschaften": k_out, "unternehmen": list(u_out.values()), "personen": list(p_out.values()),
               "quellen": list(quellen.values()), "fragen": antworten, "baeume": baeume}
    for name, inhalt in dateien.items():
        (ziel / f"{name}.json").write_text(json.dumps(inhalt, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {name: len(inhalt) for name, inhalt in dateien.items()}


def main() -> None:
    n = exportieren()
    print("Exportiert nach site/src/data/:", ", ".join(f"{k} {v}" for k, v in n.items()))


if __name__ == "__main__":
    main()
