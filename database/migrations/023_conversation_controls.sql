BEGIN;

CREATE TABLE sandbox.conversation_controls (
    owner text REFERENCES sandbox.web_accounts(username),
    peer text REFERENCES sandbox.web_accounts(username),
    muted boolean NOT NULL DEFAULT false,
    blocked boolean NOT NULL DEFAULT false,
    PRIMARY KEY (owner, peer),
    CHECK (owner <> peer)
);

ALTER TABLE sandbox.member_notifications ADD COLUMN dismissed_at timestamptz;

CREATE TABLE sandbox.message_reports (
    message_id bigint PRIMARY KEY REFERENCES sandbox.direct_messages(id),
    reporter text NOT NULL REFERENCES sandbox.web_accounts(username),
    reason text NOT NULL CHECK (char_length(btrim(reason)) BETWEEN 1 AND 500),
    reported_at timestamptz NOT NULL DEFAULT now(),
    resolved_by text REFERENCES sandbox.web_accounts(username),
    resolved_at timestamptz,
    CHECK ((resolved_by IS NULL) = (resolved_at IS NULL))
);

COMMIT;
