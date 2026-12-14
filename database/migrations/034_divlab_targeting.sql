CREATE TABLE sandbox.divlab_topics (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('skill', 'area')),
    name text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 60)
);
CREATE UNIQUE INDEX divlab_topic_name ON sandbox.divlab_topics(kind, lower(name));

INSERT INTO sandbox.divlab_topics (kind, name) VALUES
    ('skill', 'Food handling'), ('skill', 'Gardening'), ('skill', 'Tool repair'),
    ('skill', 'Transportation'), ('skill', 'Teaching'), ('skill', 'Ecological restoration'),
    ('area', 'Mobile County'), ('area', 'Baldwin County'), ('area', 'Remote or online');

CREATE TABLE sandbox.divlab_topic_subscriptions (
    username text REFERENCES sandbox.web_accounts(username),
    topic_id integer REFERENCES sandbox.divlab_topics(id),
    PRIMARY KEY (username, topic_id)
);
CREATE INDEX divlab_topic_subscribers ON sandbox.divlab_topic_subscriptions(topic_id, username);
CREATE TABLE sandbox.divlab_request_topics (
    request_id bigint REFERENCES sandbox.divlab_requests(id),
    topic_id integer REFERENCES sandbox.divlab_topics(id),
    PRIMARY KEY (request_id, topic_id)
);
