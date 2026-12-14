\set ON_ERROR_STOP on

BEGIN;

CREATE TABLE sandbox.skill_share_entries (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner TEXT NOT NULL CHECK (char_length(owner) BETWEEN 1 AND 200),
    skill TEXT NOT NULL CHECK (skill ~ '[^[:space:]]' AND char_length(skill) <= 120),
    description TEXT CHECK (char_length(description) <= 1000),
    listed BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE UNIQUE INDEX skill_share_owner_name_key
    ON sandbox.skill_share_entries (owner, lower(skill));

COMMIT;
