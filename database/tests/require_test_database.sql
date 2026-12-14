-- A name alone is not sufficient: the isolated bootstrap also marks the database.
DO $$
BEGIN
    IF current_database() <> 'seedbank_test'
       OR shobj_description(
           (SELECT oid FROM pg_database WHERE datname = current_database()),
           'pg_database'
       ) IS DISTINCT FROM 'DeOwning isolated test database' THEN
        RAISE EXCEPTION 'Refusing to run write tests outside the isolated seedbank_test database';
    END IF;
END;
$$;
