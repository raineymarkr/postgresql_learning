INSERT INTO sandbox.seed_lots
    (species_id, collection_date, collection_location)
SELECT
    s.id,
    v.collection_date,
    v.collection_location
FROM (
    VALUES
        ('Asclepias tuberosa', '2026-10-15'::DATE, 'Mobile County'),
        ('Asclepias tuberosa', '2026-11-03'::DATE, 'Baldwin County'),
        ('Rudbeckia hirta', '2026-09-20'::DATE, 'Mobile County'),
        ('Monarda punctata', '2026-10-20'::DATE, 'Mobile County')
) AS v(scientific_name, collection_date, collection_location)
JOIN sandbox.species AS s
    ON s.scientific_name = v.scientific_name;