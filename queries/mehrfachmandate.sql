-- Wer sitzt in den meisten Kontroll- und Aufsichtsgremien? (nur Sitze, die zum Berichtsstand bestehen)
-- Aufruf: sqlite3 data/open_beteiligungen.db < queries/mehrfachmandate.sql
SELECT
    p.name,
    COUNT(DISTINCT g.unternehmen_id)                     AS gremien,
    SUM(g.rolle = 'Vorsitz')                             AS vorsitze,
    GROUP_CONCAT(u.name || CASE WHEN g.rolle = 'Vorsitz' THEN ' (Vorsitz)' ELSE '' END, '; ') AS unternehmen
FROM gremiensitz_aktuell g
JOIN person p      ON p.id = g.person_id
JOIN unternehmen u ON u.id = g.unternehmen_id
WHERE g.gremium <> 'Geschäftsführung'
GROUP BY p.id
HAVING gremien >= 3
ORDER BY gremien DESC, vorsitze DESC, p.name;
