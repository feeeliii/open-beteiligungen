-- Welche Gremiensitze haben Politiker:innen inne, die zum Berichtsstand ein Mandat oder Amt haben?
-- Grundlage: gleiche Personen-ID in gremiensitz und ratsmandat (über das Register je Körperschaft).
SELECT
    k.name                                   AS koerperschaft,
    g.berichtsjahr,
    r.funktion,
    r.fraktion,
    p.name                                   AS person,
    u.name                                   AS unternehmen,
    g.gremium,
    g.rolle
FROM gremiensitz_aktuell g
JOIN quelle q        ON q.id = g.quelle_id
JOIN person p        ON p.id = g.person_id
JOIN unternehmen u   ON u.id = g.unternehmen_id
JOIN ratsmandat r    ON r.person_id = g.person_id
                    AND (r.von IS NULL OR r.von <= q.stand)
                    AND (r.bis IS NULL OR r.bis >= q.stand)
JOIN koerperschaft k ON k.id = r.koerperschaft_id
ORDER BY k.name, g.berichtsjahr DESC, r.funktion, r.fraktion, p.name, u.name;
