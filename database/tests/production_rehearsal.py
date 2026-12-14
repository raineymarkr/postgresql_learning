"""Run production provisioning, effective grants and restoration in a disposable cluster."""

import os
from pathlib import Path
import re
import secrets
import subprocess

import psycopg
from psycopg import errors

from backup_rehearsal import _snapshot


SQL = Path(__file__).resolve().parents[1]
PROD = "seedbank_prod"
OWNER = "seedbank_prod_owner"
RUNTIME = "seedbank_prod_app"
RECOVERY = "seedbank_prod_recovery"


def check_production(admin_options, cluster_dir):
    with psycopg.connect(dbname="postgres", **admin_options) as admin:
        directory = admin.execute("SHOW data_directory").fetchone()[0]
        if Path(directory).resolve() != cluster_dir / "data" or admin_options["port"] == 5432:
            raise RuntimeError("Refusing to run production SQL outside the disposable test cluster")
    passwords = {role: secrets.token_urlsafe(24) for role in (OWNER, RUNTIME)}
    passwords[admin_options["user"]] = admin_options["password"]
    variables = ("-v", f"target_db={PROD}", "-v", f"owner_role={OWNER}", "-v", f"app_role={RUNTIME}")

    def command(program, role, db, *args, secret_env=None):
        result = subprocess.run(
            (program, "-w", "-h", admin_options["host"], "-p", str(admin_options["port"]),
             "-U", role, "-d", db, *args),
            env=dict(os.environ, PGPASSWORD=passwords[role], **(secret_env or {})), capture_output=True,
            text=True, timeout=30,
        )
        return result

    def connect(role, database):
        return psycopg.connect(**dict(admin_options, dbname=database, user=role, password=passwords[role]))

    admin_role = admin_options["user"]
    with connect(admin_role, "postgres") as admin:
        verifiers = {
            name: admin.pgconn.encrypt_password(passwords[role].encode(), role.encode(), b"scram-sha-256").decode()
            for name, role in (("DEOWNING_OWNER_SCRAM", OWNER), ("DEOWNING_APP_SCRAM", RUNTIME))
        }
    provision = command("psql", admin_role, "postgres", "-X", *variables, "-v", "use_scram_verifiers=1",
                        "-f", str(SQL / "provision_production.sql"), secret_env=verifiers)
    assert provision.returncode == 0, provision.stderr
    duplicate = command("psql", admin_role, "postgres", "-X", *variables,
                        "-f", str(SQL / "provision_production.sql"))
    assert duplicate.returncode != 0 and "already exists" in duplicate.stderr
    with connect(admin_role, PROD) as admin:
        admin.execute("CREATE EXTENSION postgis")
    install = command("psql", OWNER, PROD, "-X", *variables, "-f", str(SQL / "install_production.sql"))
    assert install.returncode == 0, install.stderr
    duplicate = command("psql", OWNER, PROD, "-X", *variables, "-f", str(SQL / "install_production.sql"))
    assert duplicate.returncode != 0 and "Expected a fresh dedicated database" in duplicate.stderr
    with connect(OWNER, PROD) as owner:
        assert owner.execute("SELECT count(*) FROM sandbox.web_accounts").fetchone() == (0,)
        assert owner.execute("SELECT count(*) FROM sandbox.species").fetchone() == (0,)
    with connect(admin_role, PROD) as admin:
        admin.execute("INSERT INTO public.spatial_ref_sys (srid, auth_name, auth_srid) VALUES (910001, 'TEST', 1)")
    with connect(RUNTIME, PROD) as app:
        species = app.execute(
            "INSERT INTO sandbox.species (scientific_name) VALUES ('PRODUCTION_REHEARSAL') RETURNING id"
        ).fetchone()[0]
        lot_id = app.execute("INSERT INTO sandbox.seed_lots (species_id) VALUES (%s) RETURNING id",
                             (species,)).fetchone()[0]
        app.execute("INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason) VALUES (%s, 20, 'DONATION')",
                    (lot_id,))

    def verify_runtime(database):
        audit = command("psql", RUNTIME, database, "-X", "-f", str(SQL / "permissions/audit_runtime.sql"))
        assert audit.returncode == 0, audit.stderr
        forbidden = (
            "UPDATE sandbox.inventory_events SET quantity_change = 1",
            "DELETE FROM sandbox.inventory_events",
            "TRUNCATE sandbox.inventory_events",
            "ALTER TABLE sandbox.inventory_events DISABLE TRIGGER ALL",
            "SET session_replication_role = replica",
            "CREATE SCHEMA forbidden",
            "CREATE TABLE public.forbidden (id int)",
            "CREATE TEMP TABLE forbidden (id int)",
            "SELECT nextval('sandbox.inventory_events_id_seq')",
            "SET ROLE seedbank_prod_owner",
        )
        with connect(RUNTIME, database) as app:
            for statement in forbidden:
                try:
                    with app.transaction():
                        app.execute(statement)
                except errors.InsufficientPrivilege:
                    pass
                else:
                    raise AssertionError(f"Unexpected runtime permission: {statement}")
            for quantity, reason, expected in ((-21, "WITHDRAWAL", errors.RaiseException),
                                                (1, "WITHDRAWAL", errors.CheckViolation)):
                try:
                    with app.transaction():
                        app.execute(
                            "INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason) VALUES (%s, %s, %s)",
                            (lot_id, quantity, reason),
                        )
                except expected:
                    pass
                else:
                    raise AssertionError("Invalid inventory event bypassed ledger validation")
            assert app.execute("SELECT sandbox.get_lot_balance(%s)", (lot_id,)).fetchone() == (20,)

    verify_runtime(PROD)
    with connect(OWNER, PROD) as owner:
        expected = _snapshot(owner)
        version = owner.execute("SELECT postgis_full_version()").fetchone()
    archive = cluster_dir / "production-synthetic.dump"
    dump = command("pg_dump", OWNER, PROD, "-Fc", "-f", str(archive))
    assert dump.returncode == 0, dump.stderr
    with connect(admin_role, "postgres") as admin:
        admin.autocommit = True
        admin.execute("CREATE DATABASE seedbank_prod_recovery OWNER seedbank_prod_owner TEMPLATE template0")
    with connect(OWNER, RECOVERY) as owner:
        try:
            with owner.transaction():
                owner.execute("CREATE EXTENSION postgis")
        except errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("Ordinary restore owner unexpectedly installed PostGIS")
    with connect(admin_role, RECOVERY) as admin:
        admin.execute("CREATE EXTENSION postgis")
    with connect(OWNER, RECOVERY) as owner:
        owner.execute("CREATE SCHEMA sandbox")
    toc = subprocess.run(("pg_restore", "--list", str(archive)), check=True, capture_output=True, text=True)
    srid_entries = [line for line in toc.stdout.splitlines()
                    if re.match(r"^\d+;.*\bTABLE DATA public spatial_ref_sys\b", line)]
    assert len(srid_entries) == 1
    srid_list = cluster_dir / "postgis-data.list"
    srid_list.write_text(srid_entries[0] + "\n", encoding="ascii")
    flags = ("--exit-on-error", "--single-transaction", "--no-owner", "--no-acl")
    restore_srid = command("pg_restore", admin_role, RECOVERY, *flags, "--use-list", str(srid_list), str(archive))
    assert restore_srid.returncode == 0, restore_srid.stderr
    restore = command("pg_restore", OWNER, RECOVERY, *flags, "--schema=sandbox", str(archive))
    assert restore.returncode == 0, restore.stderr
    grants = command("psql", OWNER, RECOVERY, "-X", "-v", f"app_role={RUNTIME}",
                     "-f", str(SQL / "permissions/production.sql"))
    assert grants.returncode == 0, grants.stderr
    with connect(OWNER, RECOVERY) as owner:
        assert _snapshot(owner) == expected
        assert owner.execute("SELECT postgis_full_version()").fetchone() == version
        assert owner.execute("SELECT auth_name FROM public.spatial_ref_sys WHERE srid = 910001").fetchone() == ("TEST",)
        assert owner.execute("SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'sandbox'").fetchone() == (OWNER,)
    verify_runtime(RECOVERY)
    print("PASS: production provisioning, owner install, effective ACLs, ledger protections and owner restore with PostGIS")
