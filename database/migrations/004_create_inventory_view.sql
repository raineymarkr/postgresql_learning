\set ON_ERROR_STOP on

CREATE OR REPLACE VIEW sandbox.inventory AS
SELECT
    s.id AS species_id,
    s.scientific_name,
    s.common_name,
    COALESCE(SUM(e.quantity_change), 0) AS total_seeds,
    COUNT(DISTINCT l.id) AS total_lots
FROM sandbox.species AS s
LEFT JOIN sandbox.seed_lots AS l
    ON s.id = l.species_id
LEFT JOIN sandbox.inventory_events AS e
    ON l.id = e.lot_id
GROUP BY s.id;

\echo View inventory_view Created