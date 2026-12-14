\set ON_ERROR_STOP on

BEGIN;

\if :{?deowning_production_acl}
SELECT current_database() AS production_acl_db \gset
REVOKE CONNECT, TEMPORARY ON DATABASE :"production_acl_db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"production_acl_db" TO :"app_role";
REVOKE CREATE ON SCHEMA public FROM PUBLIC, :"app_role";
REVOKE ALL ON SCHEMA sandbox FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA sandbox FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA sandbox FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA sandbox FROM PUBLIC;
\endif

GRANT USAGE ON SCHEMA sandbox
TO :"app_role";

GRANT SELECT ON
    sandbox.species,
    sandbox.seed_lots,
    sandbox.inventory_events,
    sandbox.inventory
TO :"app_role";

GRANT INSERT ON
    sandbox.species,
    sandbox.seed_lots
TO :"app_role";

GRANT INSERT (lot_id, quantity_change, reason, actor, explanation)
ON sandbox.inventory_events
TO :"app_role";

GRANT UPDATE (common_name, family, notes)
ON sandbox.species
TO :"app_role";

GRANT UPDATE (collection_date, collection_location, tracking_garden_id, reported_ecotype, tracking_notes)
ON sandbox.seed_lots
TO :"app_role";

GRANT EXECUTE ON FUNCTION
    sandbox.get_lot_balance(BIGINT)
TO :"app_role";

GRANT SELECT ON sandbox.propagation_batches TO :"app_role";
GRANT INSERT (withdrawal_id, started_on, method, growing_location, notes)
ON sandbox.propagation_batches TO :"app_role";
GRANT UPDATE (seedlings_produced, seedlings_surviving, survived_to_planting, germination_notes)
ON sandbox.propagation_batches TO :"app_role";

GRANT SELECT ON sandbox.distributions, sandbox.distribution_history TO :"app_role";
GRANT INSERT (request_id, distributed_on, withdrawal_id, batch_id, seedling_count,
              recipient, destination, purpose, notes, actor, kind, planting_location)
ON sandbox.distributions TO :"app_role";
GRANT SELECT ON sandbox.planting_observations TO :"app_role";
GRANT INSERT (planting_id, request_id, observed_on, surviving, established, notes, actor)
ON sandbox.planting_observations TO :"app_role";
GRANT SELECT ON sandbox.tracking_gardens TO :"app_role";
GRANT INSERT (name, sheet_notes), UPDATE (sheet_notes)
ON sandbox.tracking_gardens TO :"app_role";
GRANT SELECT ON sandbox.tools, sandbox.tool_loans TO :"app_role";
GRANT INSERT (tag, name, storage_location, instructions) ON sandbox.tools TO :"app_role";
GRANT INSERT (tool_id, borrowed_by),
      UPDATE (returned_at, returned_by, damage_note, reviewed_at, reviewed_by, review_note)
ON sandbox.tool_loans TO :"app_role";

GRANT SELECT ON sandbox.divlab_requests, sandbox.divlab_offers TO :"app_role";
REVOKE UPDATE (selected_offer_id) ON sandbox.divlab_requests FROM :"app_role";
GRANT INSERT (requester, title, description, area, closes_on, expires_at, desired_at,
              urgency, participant_limit, exchange_details, parent_request_id),
      UPDATE (participant_limit, closed_at, report_back)
ON sandbox.divlab_requests TO :"app_role";
GRANT INSERT (request_id, volunteer, willingness), UPDATE (willingness, participation, completion_note, completed_at)
ON sandbox.divlab_offers TO :"app_role";
GRANT SELECT, INSERT ON sandbox.divlab_categories, sandbox.divlab_request_categories TO :"app_role";
GRANT SELECT ON sandbox.skill_share_entries TO :"app_role";
GRANT INSERT (owner, skill, description), UPDATE (description, listed)
ON sandbox.skill_share_entries TO :"app_role";

GRANT SELECT, INSERT, UPDATE (role, enabled, password_hash, auth_version, avatar_png)
ON sandbox.web_accounts TO :"app_role";
GRANT SELECT, INSERT, UPDATE (claimed_by) ON sandbox.registration_invites TO :"app_role";

GRANT SELECT, INSERT, UPDATE (digest, issued_by, auth_version, expires_at, used_at)
ON sandbox.password_recovery TO :"app_role";
GRANT SELECT, INSERT (sender, recipient, body), UPDATE (read_at) ON sandbox.direct_messages TO :"app_role";
GRANT SELECT, INSERT, DELETE ON sandbox.divlab_category_subscriptions TO :"app_role";
GRANT SELECT, INSERT ON sandbox.divlab_topics, sandbox.divlab_request_topics TO :"app_role";
GRANT SELECT, INSERT, DELETE ON sandbox.divlab_topic_subscriptions TO :"app_role";
GRANT SELECT, INSERT, UPDATE (messages, divlab, divlab_updates, divlab_reports) ON sandbox.notification_preferences TO :"app_role";
GRANT SELECT, INSERT (recipient, sender, kind, divlab_request_id, explanation, project_id, project_post_id),
    UPDATE (read_at, dismissed_at)
ON sandbox.member_notifications TO :"app_role";

GRANT SELECT, INSERT, UPDATE (muted, blocked) ON sandbox.conversation_controls TO :"app_role";
GRANT SELECT, INSERT (message_id, reporter, reason), UPDATE (resolved_by, resolved_at)
ON sandbox.message_reports TO :"app_role";

GRANT SELECT, INSERT, UPDATE (display_name, biography, interests, mutual_aid, operating_area,
    travel_miles, availability_days, available, public_fields) ON sandbox.member_profiles TO :"app_role";

GRANT SELECT, INSERT, UPDATE (audience, body, updated_at, redacted_at)
ON sandbox.divlab_report_contributions TO :"app_role";
GRANT SELECT, INSERT (owner, title, description), UPDATE (archived_at) ON sandbox.projects TO :"app_role";
GRANT SELECT, INSERT (project_id, username), DELETE, UPDATE (notify_updates, notify_replies)
ON sandbox.project_members TO :"app_role";
GRANT SELECT, INSERT (project_id, author, parent_id, body), UPDATE (body, redacted_at)
ON sandbox.project_posts TO :"app_role";
GRANT SELECT, INSERT ON sandbox.project_requests TO :"app_role";
GRANT SELECT, INSERT, DELETE ON sandbox.project_seed_lots, sandbox.project_tools TO :"app_role";

COMMIT;

\echo Application permissions configured.
