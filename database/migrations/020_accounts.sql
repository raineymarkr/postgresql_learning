BEGIN;

CREATE TABLE sandbox.web_accounts (
    username text PRIMARY KEY CHECK (username <> '' AND username = btrim(username)),
    role text NOT NULL CHECK (role IN ('member', 'steward')),
    password_hash text NOT NULL CHECK (password_hash LIKE 'scrypt:%'),
    enabled boolean NOT NULL DEFAULT true,
    auth_version integer NOT NULL DEFAULT 1 CHECK (auth_version > 0)
);

CREATE TABLE sandbox.registration_invites (
    digest text PRIMARY KEY CHECK (digest ~ '^[a-f0-9]{64}$'),
    issued_by text NOT NULL REFERENCES sandbox.web_accounts(username),
    expires_at timestamptz NOT NULL,
    claimed_by text UNIQUE REFERENCES sandbox.web_accounts(username)
);

COMMIT;
