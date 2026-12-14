"""Restore a synthetic PostgreSQL archive into a fresh rehearsal database."""

from pathlib import Path
import subprocess

import psycopg
from psycopg import errors, sql


RESTORE_DB = "seedbank_restore_check"
DATABASE_DIR = Path(__file__).resolve().parents[1]


def _snapshot(conn) -> dict:
    """Compare records, view results and identity state without printing data."""
    relations = conn.execute(
        """
        SELECT relname, relkind FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'sandbox' AND relkind IN ('r', 'v', 'S')
        ORDER BY relname
        """
    ).fetchall()
    snapshot = {}
    for name, kind in relations:
        relation = sql.Identifier("sandbox", name)
        if kind == "S":
            query = sql.SQL("SELECT last_value, is_called FROM {}").format(relation)
        else:
            query = sql.SQL(
                "SELECT COALESCE(jsonb_agg(record ORDER BY record), '[]'::jsonb) "
                "FROM (SELECT to_jsonb(record) AS record FROM {} record) records"
            ).format(relation)
        snapshot[name] = (kind, conn.execute(query).fetchone())
    return snapshot


def check_backup_restore(options: dict, env: dict, cluster_dir: Path) -> None:
    """Only the isolated runner creates the source marker and owns this cluster."""
    with psycopg.connect(**options) as source:
        source.execute("SET TRANSACTION READ ONLY")
        directory = source.execute("SHOW data_directory").fetchone()[0]
        if Path(directory).resolve() != cluster_dir / "data":
            raise RuntimeError("Refusing to run backup rehearsal outside the new cluster")
        source.execute((DATABASE_DIR / "tests/require_test_database.sql").read_text(encoding="utf-8"))
        expected = _snapshot(source)
        postgis_version = source.execute("SELECT postgis_full_version()").fetchone()

    archive = cluster_dir / "seedbank-synthetic.dump"
    connection_args = ("-h", options["host"], "-p", str(options["port"]), "-U", options["user"])
    subprocess.run(
        ("pg_dump", *connection_args, "-w", "-Fc", "--file", str(archive), options["dbname"]),
        env=env, check=True,
    )

    admin_options = dict(options, dbname="postgres")
    with psycopg.connect(**admin_options, autocommit=True) as admin:
        # Deliberately no DROP, --clean or --create. If the name exists, fail.
        admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(RESTORE_DB)))

    subprocess.run(
        ("pg_restore", *connection_args, "-w", "--exit-on-error", "--single-transaction",
         "--no-owner", "--no-acl", "-d", RESTORE_DB, str(archive)),
        env=env, check=True,
    )
    subprocess.run(
        ("psql", *connection_args, "-X", "-w", "-v", "ON_ERROR_STOP=1", "-d", RESTORE_DB,
         "-f", str(DATABASE_DIR / "permissions/test.sql")),
        env=env, check=True,
    )

    target = dict(options, dbname=RESTORE_DB)
    with psycopg.connect(**target) as restored:
        restored.execute("SET TRANSACTION READ ONLY")
        if _snapshot(restored) != expected:
            raise AssertionError("Restored records, views or identity state differ from the source")
        if restored.execute("SELECT postgis_full_version()").fetchone() != postgis_version:
            raise AssertionError("Restored PostGIS is not usable or its version changed")

    # Authenticate as the non-owner login used by the application, not as the restore owner.
    with psycopg.connect(**dict(target, user="intake_steward")) as runtime:
        lot_id, balance = runtime.execute(
            "SELECT id, sandbox.get_lot_balance(id) FROM sandbox.seed_lots ORDER BY id LIMIT 1"
        ).fetchone()
        with runtime.transaction():
            runtime.execute(
                """
                INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason)
                VALUES (%s, 1, 'DONATION')
                """,
                (lot_id,),
            )
            if runtime.execute("SELECT sandbox.get_lot_balance(%s)", (lot_id,)).fetchone()[0] != balance + 1:
                raise AssertionError("Restored ledger did not calculate the new balance")
        try:
            with runtime.transaction():
                runtime.execute("UPDATE sandbox.inventory_events SET quantity_change = 1 WHERE lot_id = %s",
                                (lot_id,))
        except errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("Restored runtime role can update the append-only ledger")
        runtime.rollback()
    print("PASS: synthetic backup restored; records, views, identity state, PostGIS and runtime grants verified")
