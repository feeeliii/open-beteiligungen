-- Wer ist zwischen zwei Berichtsjahren in ein Gremium gekommen oder ausgeschieden?
-- Vergleicht je Unternehmen die Besetzung (ohne Geschäftsführung) von Jahr zu Jahr.
WITH sitz AS (
    SELECT DISTINCT g.unternehmen_id, g.person_id, g.berichtsjahr
    FROM gremiensitz_aktuell g
    WHERE g.gremium <> 'Geschäftsführung'
),
jahre AS (
    SELECT unternehmen_id, berichtsjahr AS jahr,
           LAG(berichtsjahr) OVER (PARTITION BY unternehmen_id ORDER BY berichtsjahr) AS vorjahr
    FROM (SELECT DISTINCT unternehmen_id, berichtsjahr FROM sitz)
)
SELECT u.name AS unternehmen, j.jahr, 'neu' AS wechsel, p.name AS person
FROM jahre j
JOIN sitz s ON s.unternehmen_id = j.unternehmen_id AND s.berichtsjahr = j.jahr
JOIN unternehmen u ON u.id = j.unternehmen_id
JOIN person p ON p.id = s.person_id
WHERE j.vorjahr IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM sitz v WHERE v.unternehmen_id = j.unternehmen_id
                  AND v.berichtsjahr = j.vorjahr AND v.person_id = s.person_id)
UNION ALL
SELECT u.name, j.jahr, 'ausgeschieden', p.name
FROM jahre j
JOIN sitz s ON s.unternehmen_id = j.unternehmen_id AND s.berichtsjahr = j.vorjahr
JOIN unternehmen u ON u.id = j.unternehmen_id
JOIN person p ON p.id = s.person_id
WHERE NOT EXISTS (SELECT 1 FROM sitz v WHERE v.unternehmen_id = j.unternehmen_id
                  AND v.berichtsjahr = j.jahr AND v.person_id = s.person_id)
ORDER BY 1, 2, 3, 4;
