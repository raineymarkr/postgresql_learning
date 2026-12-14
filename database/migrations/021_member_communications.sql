BEGIN;

CREATE TABLE sandbox.password_recovery (
    username text PRIMARY KEY REFERENCES sandbox.web_accounts(username),
    digest text NOT NULL UNIQUE CHECK (digest ~ '^[a-f0-9]{64}$'),
    issued_by text NOT NULL REFERENCES sandbox.web_accounts(username),
    auth_version integer NOT NULL CHECK (auth_version > 0),
    expires_at timestamptz NOT NULL,
    used_at timestamptz
);

CREATE TABLE sandbox.direct_messages (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sender text NOT NULL REFERENCES sandbox.web_accounts(username),
    recipient text NOT NULL REFERENCES sandbox.web_accounts(username),
    body text NOT NULL CHECK (char_length(btrim(body)) BETWEEN 1 AND 2000),
    sent_at timestamptz NOT NULL DEFAULT now(),
    CHECK (sender <> recipient)
);
CREATE INDEX direct_messages_sent ON sandbox.direct_messages(sender, recipient, id DESC);
CREATE INDEX direct_messages_received ON sandbox.direct_messages(recipient, sender, id DESC);

CREATE TABLE sandbox.notification_preferences (
    username text PRIMARY KEY REFERENCES sandbox.web_accounts(username),
    messages boolean NOT NULL DEFAULT true,
    divlab boolean NOT NULL DEFAULT true
);

CREATE TABLE sandbox.member_notifications (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recipient text NOT NULL REFERENCES sandbox.web_accounts(username),
    sender text REFERENCES sandbox.web_accounts(username),
    kind text NOT NULL CHECK (kind IN ('message', 'divlab')),
    created_at timestamptz NOT NULL DEFAULT now(),
    read_at timestamptz,
    CHECK ((kind = 'message') = (sender IS NOT NULL))
);
CREATE INDEX member_notifications_recipient ON sandbox.member_notifications(recipient, id DESC);
CREATE INDEX member_notifications_unread ON sandbox.member_notifications(recipient) WHERE read_at IS NULL;

COMMIT;
