\set ON_ERROR_STOP on

BEGIN;

CREATE TABLE sandbox.tools (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tag TEXT NOT NULL UNIQUE CHECK (tag ~ '^[A-Z0-9][A-Z0-9-]{0,29}$'),
    name TEXT NOT NULL CHECK (name ~ '[^[:space:]]' AND char_length(name) <= 120),
    storage_location TEXT NOT NULL CHECK (
        storage_location ~ '[^[:space:]]' AND char_length(storage_location) <= 200
    ),
    instructions TEXT CHECK (char_length(instructions) <= 2000)
);

CREATE TABLE sandbox.tool_loans (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tool_id BIGINT NOT NULL REFERENCES sandbox.tools (id),
    borrowed_by TEXT NOT NULL CHECK (borrowed_by ~ '[^[:space:]]' AND char_length(borrowed_by) <= 200),
    checked_out_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    returned_at TIMESTAMPTZ,
    returned_by TEXT CHECK (returned_by ~ '[^[:space:]]' AND char_length(returned_by) <= 200),
    CHECK ((returned_at IS NULL) = (returned_by IS NULL)),
    CHECK (returned_at >= checked_out_at)
);

-- The unique index arbitrates checkouts even when two requests arrive together.
CREATE UNIQUE INDEX tool_loans_one_active_per_tool
    ON sandbox.tool_loans (tool_id) WHERE returned_at IS NULL;

CREATE FUNCTION sandbox.protect_tool_loan_history() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.returned_at IS NOT NULL OR NEW.returned_at IS NULL THEN
        RAISE EXCEPTION 'A tool loan can only be updated to record its first return';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER protect_tool_loan_history
    BEFORE UPDATE ON sandbox.tool_loans
    FOR EACH ROW EXECUTE FUNCTION sandbox.protect_tool_loan_history();

COMMIT;
