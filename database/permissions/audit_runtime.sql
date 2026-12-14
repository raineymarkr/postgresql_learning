\set ON_ERROR_STOP on

-- Run as the actual runtime login, not as an administrator using SET ROLE.
BEGIN READ ONLY;
DO $$
BEGIN
    IF current_user <> session_user OR NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = current_user AND rolcanlogin
          AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
          AND NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member = pg_roles.oid)
    ) THEN
        RAISE EXCEPTION 'Runtime must be an unprivileged login without role memberships';
    END IF;

    IF NOT has_database_privilege(current_database(), 'CONNECT')
       OR has_database_privilege(current_database(), 'CREATE,TEMPORARY')
       OR NOT has_schema_privilege('sandbox', 'USAGE')
       OR EXISTS (SELECT 1 FROM pg_namespace WHERE has_schema_privilege(oid, 'CREATE'))
       OR EXISTS (
           SELECT 1 FROM pg_namespace n JOIN pg_class c ON c.relnamespace = n.oid
           WHERE n.nspname = 'sandbox' AND (
               pg_get_userbyid(c.relowner) = current_user
                   OR CASE WHEN c.relkind IN ('r', 'p', 'v', 'm', 'f') THEN
                       has_table_privilege(c.oid, 'TRUNCATE,TRIGGER,MAINTAIN')
                       OR (c.relname NOT IN ('divlab_category_subscriptions', 'divlab_topic_subscriptions',
                            'project_members', 'project_seed_lots', 'project_tools')
                           AND has_table_privilege(c.oid, 'DELETE'))
                       ELSE false END
           )
       )
       OR EXISTS (
           SELECT 1 FROM pg_namespace n JOIN pg_proc p ON p.pronamespace = n.oid
           WHERE n.nspname = 'sandbox' AND pg_get_userbyid(p.proowner) = current_user
       ) THEN
        RAISE EXCEPTION 'Unexpected runtime creation, ownership or destructive table privileges';
    END IF;

    IF to_regclass('sandbox.schema_migrations') IS NOT NULL THEN
        IF has_table_privilege('sandbox.schema_migrations', 'SELECT,INSERT,UPDATE,DELETE')
           OR has_column_privilege('sandbox.divlab_requests', 'selected_offer_id', 'UPDATE')
           OR has_column_privilege('sandbox.divlab_requests', 'parent_request_id', 'UPDATE')
           OR has_column_privilege('sandbox.project_members', 'username', 'UPDATE') THEN
            RAISE EXCEPTION 'Unexpected runtime privilege on migration history or historical references';
        END IF;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'sandbox'
          AND CASE WHEN c.relkind = 'S'
                   THEN has_sequence_privilege(c.oid, 'SELECT,USAGE,UPDATE') ELSE false END
    ) OR NOT has_function_privilege('sandbox.get_lot_balance(bigint)', 'EXECUTE')
      OR EXISTS (
          SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
          WHERE n.nspname = 'sandbox' AND p.oid <> 'sandbox.get_lot_balance(bigint)'::regprocedure
            AND has_function_privilege(p.oid, 'EXECUTE')
      ) THEN
        RAISE EXCEPTION 'Unexpected effective sandbox sequence or function privileges';
    END IF;

    IF NOT has_table_privilege('sandbox.inventory_events', 'SELECT')
       OR NOT has_column_privilege('sandbox.inventory_events', 'quantity_change', 'INSERT')
       OR has_column_privilege('sandbox.inventory_events', 'id', 'INSERT')
       OR has_any_column_privilege('sandbox.inventory_events', 'UPDATE')
       OR has_table_privilege('sandbox.inventory_events', 'DELETE,TRUNCATE,TRIGGER,MAINTAIN')
       OR has_parameter_privilege('session_replication_role', 'SET')
       OR (SELECT count(*) FROM pg_trigger
           WHERE tgrelid = 'sandbox.inventory_events'::regclass AND NOT tgisinternal
             AND tgname IN ('check_inventory_balance', 'immutable_inventory_ledger')
             AND tgenabled IN ('O', 'A')) <> 2 THEN
        RAISE EXCEPTION 'Unexpected ledger privileges or disabled ledger protections';
    END IF;
END
$$;
COMMIT;
\echo Effective runtime privilege audit passed.
