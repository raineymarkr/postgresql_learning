-- A follow-up always points to an earlier request. No backfill for existing work.
ALTER TABLE sandbox.divlab_requests
    ADD COLUMN parent_request_id bigint REFERENCES sandbox.divlab_requests(id),
    ADD CONSTRAINT divlab_earlier_parent CHECK (parent_request_id < id);

CREATE INDEX divlab_followups_by_parent ON sandbox.divlab_requests(parent_request_id, id)
    WHERE parent_request_id IS NOT NULL;
