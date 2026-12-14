CREATE TABLE sandbox.project_seed_lots (
    project_id bigint REFERENCES sandbox.projects(id),
    lot_id bigint REFERENCES sandbox.seed_lots(id),
    PRIMARY KEY (project_id, lot_id)
);

CREATE TABLE sandbox.project_tools (
    project_id bigint REFERENCES sandbox.projects(id),
    tool_id bigint REFERENCES sandbox.tools(id),
    PRIMARY KEY (project_id, tool_id)
);
