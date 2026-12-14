ALTER TABLE sandbox.project_members
    ADD COLUMN notify_updates boolean NOT NULL DEFAULT false,
    ADD COLUMN notify_replies boolean NOT NULL DEFAULT false;

ALTER TABLE sandbox.member_notifications
    ADD COLUMN project_id bigint,
    ADD COLUMN project_post_id bigint,
    ADD CONSTRAINT member_notifications_project_post
        FOREIGN KEY (project_id, project_post_id) REFERENCES sandbox.project_posts(project_id, id),
    DROP CONSTRAINT member_notifications_kind_check,
    ADD CONSTRAINT member_notifications_kind_check CHECK (
        kind IN ('message', 'divlab', 'divlab_category', 'divlab_update', 'divlab_report',
                 'project_update', 'project_reply')
    ),
    DROP CONSTRAINT member_notifications_target,
    ADD CONSTRAINT member_notifications_target CHECK (
        CASE
            WHEN kind IN ('divlab_category', 'divlab_update', 'divlab_report')
            THEN divlab_request_id IS NOT NULL AND explanation IS NOT NULL
                 AND project_id IS NULL AND project_post_id IS NULL
            WHEN kind IN ('project_update', 'project_reply')
            THEN project_id IS NOT NULL AND project_post_id IS NOT NULL
                 AND divlab_request_id IS NULL AND explanation IS NOT NULL
            ELSE divlab_request_id IS NULL AND explanation IS NULL
                 AND project_id IS NULL AND project_post_id IS NULL
        END
    );

CREATE UNIQUE INDEX project_notification_once
    ON sandbox.member_notifications (recipient, project_post_id) WHERE project_post_id IS NOT NULL;
CREATE INDEX project_notifications_by_membership
    ON sandbox.member_notifications (project_id, recipient) WHERE project_id IS NOT NULL AND dismissed_at IS NULL;
