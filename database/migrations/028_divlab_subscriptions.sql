-- Requires category vocabulary (026), participation (027), and notification inbox (021/023).
CREATE TABLE sandbox.divlab_category_subscriptions (
    username text REFERENCES sandbox.web_accounts(username),
    category text REFERENCES sandbox.divlab_categories(name),
    PRIMARY KEY (username, category)
);
CREATE INDEX divlab_subscribers_by_category ON sandbox.divlab_category_subscriptions (category, username);

ALTER TABLE sandbox.notification_preferences
    ADD COLUMN divlab_updates boolean NOT NULL DEFAULT false,
    ADD COLUMN divlab_reports boolean NOT NULL DEFAULT false;

ALTER TABLE sandbox.member_notifications
    ADD COLUMN divlab_request_id bigint REFERENCES sandbox.divlab_requests(id),
    ADD COLUMN explanation text,
    DROP CONSTRAINT member_notifications_kind_check,
    ADD CONSTRAINT member_notifications_kind_check CHECK (
        kind IN ('message', 'divlab', 'divlab_category', 'divlab_update', 'divlab_report')
    ),
    ADD CONSTRAINT member_notifications_target CHECK (
        CASE WHEN kind IN ('divlab_category', 'divlab_update', 'divlab_report')
             THEN divlab_request_id IS NOT NULL AND explanation IS NOT NULL
             ELSE divlab_request_id IS NULL AND explanation IS NULL END
    );
CREATE UNIQUE INDEX divlab_notification_once
    ON sandbox.member_notifications (recipient, divlab_request_id, kind)
    WHERE divlab_request_id IS NOT NULL;
