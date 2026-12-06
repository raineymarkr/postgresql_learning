\set ON_ERROR_STOP on

CREATE INDEX idx_seed_lots_species_id
ON sandbox.seed_lots(species_id);

CREATE INDEX idx_inventory_events_lot_id
ON sandbox.inventory_events(lot_id);

\echo Index Created For seed_lots.species_id And inventory_events.lot_id