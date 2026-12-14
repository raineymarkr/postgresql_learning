CREATE TABLE sandbox.projects (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner text NOT NULL REFERENCES sandbox.web_accounts(username),
    title text NOT NULL CHECK (char_length(btrim(title)) BETWEEN 1 AND 100),
    description text NOT NULL CHECK (char_length(btrim(description)) BETWEEN 1 AND 1000),
    archived_at timestamptz
);

CREATE TABLE sandbox.project_members (
    project_id bigint REFERENCES sandbox.projects(id),
    username text REFERENCES sandbox.web_accounts(username),
    PRIMARY KEY (project_id, username)
);
CREATE INDEX project_members_by_user ON sandbox.project_members (username, project_id);

CREATE TABLE sandbox.project_posts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id bigint NOT NULL REFERENCES sandbox.projects(id),
    author text NOT NULL REFERENCES sandbox.web_accounts(username),
    parent_id bigint,
    body text NOT NULL CHECK (char_length(body) <= 2000),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    redacted_at timestamptz,
    UNIQUE (project_id, id),
    FOREIGN KEY (project_id, parent_id) REFERENCES sandbox.project_posts(project_id, id),
    CHECK (parent_id < id),
    CHECK ((redacted_at IS NULL AND char_length(btrim(body)) > 0)
        OR (redacted_at IS NOT NULL AND body = ''))
);
CREATE INDEX project_posts_by_project ON sandbox.project_posts(project_id, parent_id, id);

CREATE TABLE sandbox.project_requests (
    project_id bigint REFERENCES sandbox.projects(id),
    request_id bigint REFERENCES sandbox.divlab_requests(id),
    PRIMARY KEY (project_id, request_id)
);
