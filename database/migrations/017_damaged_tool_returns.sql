\set ON_ERROR_STOP on

BEGIN;

ALTER TABLE sandbox.tool_loans
    ADD COLUMN damage_note TEXT,
    ADD COLUMN reviewed_at TIMESTAMPTZ,
    ADD COLUMN reviewed_by TEXT,
    ADD COLUMN review_note TEXT,
    ADD CONSTRAINT damage_requires_return CHECK (
        damage_note IS NULL OR (
            returned_at IS NOT NULL AND damage_note ~ '[^[:space:]]' AND char_length(damage_note) <= 1000
        )
    ),
    ADD CONSTRAINT complete_damage_review CHECK (
        (reviewed_at IS NULL AND reviewed_by IS NULL AND review_note IS NULL)
        OR (reviewed_at IS NOT NULL AND damage_note IS NOT NULL AND reviewed_at >= returned_at
            AND reviewed_by IS NOT NULL AND reviewed_by ~ '[^[:space:]]' AND char_length(reviewed_by) <= 200
            AND review_note IS NOT NULL AND review_note ~ '[^[:space:]]' AND char_length(review_note) <= 1000)
    );

-- A loan and an unresolved damage report block checkout through the same
-- unique index. Returning damaged never makes the tool briefly available.
CREATE UNIQUE INDEX tool_loans_one_blocking_per_tool
    ON sandbox.tool_loans (tool_id)
    WHERE returned_at IS NULL OR (damage_note IS NOT NULL AND reviewed_at IS NULL);
DROP INDEX sandbox.tool_loans_one_active_per_tool;

CREATE OR REPLACE FUNCTION sandbox.protect_tool_loan_history() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.returned_at IS NULL AND NEW.returned_at IS NOT NULL AND NEW.reviewed_at IS NULL THEN
        RETURN NEW;
    END IF;
    IF OLD.damage_note IS NOT NULL AND OLD.reviewed_at IS NULL AND NEW.reviewed_at IS NOT NULL
       AND ROW(NEW.returned_at, NEW.returned_by, NEW.damage_note)
           IS NOT DISTINCT FROM ROW(OLD.returned_at, OLD.returned_by, OLD.damage_note) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'A tool loan can only be updated to record its first return or damage review';
END;
$$;

COMMIT;
