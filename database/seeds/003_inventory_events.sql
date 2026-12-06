INSERT INTO sandbox.inventory_events
    (lot_id, quantity_change, reason)
SELECT
    l.id,
    v.quantity,
    'COLLECTION'::sandbox.inventory_reason
FROM (
    VALUES
        ('Asclepias tuberosa', 'Mobile County', 250),
        ('Asclepias tuberosa', 'Baldwin County', 400),
        ('Rudbeckia hirta', 'Mobile County', 150),
        ('Monarda punctata', 'Mobile County', 200)
) AS v(scientific_name, collection_location, quantity)
JOIN sandbox.species AS s
    ON s.scientific_name = v.scientific_name
JOIN sandbox.seed_lots AS l
    ON l.species_id = s.id
    AND l.collection_location = v.collection_location;