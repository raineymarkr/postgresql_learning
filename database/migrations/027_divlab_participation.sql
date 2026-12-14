-- Preserve legacy selection history; do not treat an old selection as consent.
ALTER TABLE sandbox.divlab_offers
    ADD COLUMN participation text NOT NULL DEFAULT 'offered'
        CHECK (participation IN ('offered', 'invited', 'accepted', 'declined', 'withdrawn', 'completed')),
    ADD COLUMN completion_note text,
    ADD COLUMN completed_at timestamptz,
    ADD CONSTRAINT divlab_completion_fields CHECK (
        (participation = 'completed') = (completed_at IS NOT NULL)
        AND (completion_note IS NULL OR (participation = 'completed' AND char_length(completion_note) <= 1000))
    );

UPDATE sandbox.divlab_offers o SET participation = 'invited'
FROM sandbox.divlab_requests r WHERE r.id = o.request_id AND r.selected_offer_id = o.id;
