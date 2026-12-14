-- Applied by migrate.sql, in the same transaction as the baseline records.
CREATE TABLE sandbox.schema_migrations (
    version integer PRIMARY KEY CHECK (version >= 0),
    adopted boolean NOT NULL DEFAULT false,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
