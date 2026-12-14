"""Bootstrap a fresh local PostgreSQL cluster and run the write tests."""

import argparse
import ctypes
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time

import psycopg
from psycopg import errors

from intake_integration import check_intake
from web_integration import check_browser_intake


DATABASE_DIR = Path(__file__).resolve().parents[1]
TEST_DATABASE = "seedbank_test"
TEST_GUARD = DATABASE_DIR / "tests" / "require_test_database.sql"


def create_cluster_directory(parent: Path | None) -> Path:
    if os.name != "nt":
        return Path(tempfile.mkdtemp(prefix="seedbank-test-", dir=parent)).resolve()
    # Python's 0700 temp-directory ACL can deny access to initdb after it
    # drops privileges. Inherit the ACL of the user's private temp directory.
    parent = Path(tempfile.gettempdir()) if parent is None else parent
    directory = parent.resolve() / f"seedbank-test-{secrets.token_hex(12)}"
    directory.mkdir()
    return directory


def check_competing_withdrawals(connection_options: dict) -> None:
    insert = """
        INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason)
        VALUES (%s, %s, %s)
    """
    with psycopg.connect(**connection_options) as first, psycopg.connect(
        **connection_options
    ) as second:
        for conn in (first, second):
            conn.execute(TEST_GUARD.read_text(encoding="utf-8"))
            conn.execute("SET ROLE seedbank_test_app")
            conn.execute("SET statement_timeout = '10s'")
            conn.commit()
            conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        species_id = first.execute(
            "INSERT INTO sandbox.species (scientific_name) VALUES ('TEST_COMPETING') "
            "RETURNING id"
        ).fetchone()[0]
        lot_id = first.execute(
            "INSERT INTO sandbox.seed_lots (species_id) VALUES (%s) RETURNING id",
            (species_id,),
        ).fetchone()[0]
        first.execute(insert, (lot_id, 100, "COLLECTION"))
        first.commit()
        first.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        first.execute(insert, (lot_id, -70, "WITHDRAWAL"))
        second_pid = second.info.backend_pid
        with ThreadPoolExecutor(max_workers=1) as pool:
            competing = pool.submit(second.execute, insert, (lot_id, -70, "WITHDRAWAL"))
            try:
                deadline = time.monotonic() + 5
                while not first.execute(
                    "SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", (second_pid,)
                ).fetchone()[0]:
                    if competing.done() or time.monotonic() >= deadline:
                        raise AssertionError("Competing withdrawal did not wait for the lot lock")
                    time.sleep(0.02)
                first.commit()
                try:
                    competing.result(timeout=10)
                except errors.RaiseException as exc:
                    if not exc.diag.message_primary.startswith("Insufficient inventory"):
                        raise
                    second.rollback()
                else:
                    raise AssertionError("Competing withdrawal was accepted")
            finally:
                first.rollback()

        balance, withdrawals = first.execute(
            """
            SELECT sandbox.get_lot_balance(%s),
                   count(*) FILTER (WHERE reason = 'WITHDRAWAL')
            FROM sandbox.inventory_events WHERE lot_id = %s
            """,
            (lot_id, lot_id),
        ).fetchone()
        if (balance, withdrawals) != (30, 1):
            raise AssertionError(f"Expected 30 seeds and one withdrawal, got {balance}, {withdrawals}")
        print("PASS: competing withdrawal waited, then failed; balance is 30")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster-parent", type=Path, help="Directory for the new temporary cluster")
    parser.add_argument("--nginx-bin", type=Path, help="Test mounted Waitress behind an isolated Nginx process")
    parser.add_argument("--production-sql-rehearsal", action="store_true",
                        help="Rehearse production provisioning, installation, privileges and restore in this disposable cluster")
    parser.add_argument("--browser-rehearsal", metavar="CHANNEL",
                        help="Also run the Playwright mobile and print check (for example, msedge)")
    parser.add_argument("--backup-rehearsal", action="store_true",
                        help="Also dump the synthetic test database and verify a fresh restore")
    parser.add_argument("--preview", action="store_true",
                        help="Keep the browser app open locally with synthetic records")
    args = parser.parse_args()
    # Do not inherit connection defaults or use the backend's configured database.
    for key in list(os.environ):
        if key.upper().startswith("PG"):
            del os.environ[key]
    env = os.environ.copy()
    password = secrets.token_urlsafe(32)
    cluster_dir = create_cluster_directory(args.cluster_parent)
    data = cluster_dir / "data"
    print(f"Isolated test cluster: {cluster_dir}", flush=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    def run(*args: str, check: bool = True, **kwargs) -> subprocess.CompletedProcess:
        return subprocess.run(args, env=env, check=check, **kwargs)

    password_file = cluster_dir / "init-password"
    password_file.write_text(password + "\n", encoding="ascii")
    try:
        run(
            "initdb", "-D", str(data), "-U", "seedbank_test_owner",
            "--auth=scram-sha-256", "--pwfile", str(password_file), "--encoding=UTF8",
        )
    finally:
        password_file.unlink()

    options = dict(host="127.0.0.1", hostaddr="127.0.0.1", port=port,
                   user="seedbank_test_owner", password=password, connect_timeout=5)
    log = cluster_dir / "postgres.log"
    server = None
    # An elevated Windows shell must let PostgreSQL drop administrative
    # privileges before starting the backend.
    if os.name == "nt" and ctypes.windll.shell32.IsUserAnAdmin():
        run(
            "pg_ctl", "-D", str(data), "-l", str(log), "-o",
            f"-h 127.0.0.1 -p {port} -c unix_socket_directories=", "-t", "30", "-w", "start",
        )
    else:
        with log.open("w", encoding="utf-8") as output:
            server = subprocess.Popen(
                ("postgres", "-D", str(data), "-h", "127.0.0.1", "-p", str(port),
                 "-c", "unix_socket_directories="),
                env=env, stdout=output, stderr=subprocess.STDOUT,
            )
    try:
        deadline = time.monotonic() + 30
        while True:
            if (server is not None and server.poll() is not None) or time.monotonic() >= deadline:
                raise RuntimeError(f"Temporary PostgreSQL server did not start; see {log}")
            try:
                with psycopg.connect(dbname="postgres", **options) as conn:
                    directory = conn.execute("SHOW data_directory").fetchone()[0]
                if Path(directory).resolve() != data:
                    raise RuntimeError("Connected server is not the newly initialized cluster")
                break
            except psycopg.OperationalError:
                time.sleep(0.1)
        with psycopg.connect(dbname="postgres", autocommit=True, **options) as conn:
            conn.execute("CREATE ROLE seedbank_test_app NOLOGIN")
            conn.execute("CREATE ROLE seedbank_dev_app NOLOGIN")
            conn.execute("CREATE DATABASE seedbank_dev")
            conn.execute("CREATE DATABASE seedbank_test")
            conn.execute("COMMENT ON DATABASE seedbank_test IS 'DeOwning isolated test database'")
        for database in ("seedbank_dev", TEST_DATABASE):
            with psycopg.connect(dbname=database, **options) as conn:
                conn.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        env["PGPASSWORD"] = password

        def sql(database: str, script: Path, **kwargs) -> subprocess.CompletedProcess:
            return run(
                "psql", "-X", "-w", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1",
                "-p", str(port), "-U", "seedbank_test_owner", "-d", database,
                "-f", str(script), **kwargs,
            )

        if args.production_sql_rehearsal:
            from production_rehearsal import check_production

            check_production(options, cluster_dir)

        migrations = DATABASE_DIR / "migrations"
        with psycopg.connect(dbname="postgres", autocommit=True, **options) as conn:
            conn.execute("CREATE DATABASE seedbank_legacy_test")
        with psycopg.connect(dbname="seedbank_legacy_test", **options) as conn:
            conn.execute("CREATE EXTENSION postgis")
        for script in sorted(migrations.glob("*.sql")):
            if script.name.startswith("024"):
                break
            sql("seedbank_legacy_test", script)
        with psycopg.connect(dbname="seedbank_legacy_test", **options) as conn:
            conn.execute("INSERT INTO sandbox.species (scientific_name) VALUES ('Baseline preservation sentinel')")
            request_id = conn.execute("""
                INSERT INTO sandbox.divlab_requests (requester, title, description)
                VALUES ('requester', 'Legacy request', 'Preserve the original selection') RETURNING id
            """).fetchone()[0]
            legacy_offer = conn.execute("""
                INSERT INTO sandbox.divlab_offers (request_id, volunteer, willingness)
                VALUES (%s, 'volunteer', 'backup') RETURNING id
            """, (request_id,)).fetchone()[0]
            conn.execute("UPDATE sandbox.divlab_requests SET selected_offer_id = %s WHERE id = %s",
                         (legacy_offer, request_id))
        migrate_path = DATABASE_DIR / "migrate.sql"
        migration_command = ("psql", "-X", "-w", "-h", options["host"], "-p", str(port), "-U", options["user"],
                             "-d", "seedbank_legacy_test", "-f", str(migrate_path))
        rejected = run(*migration_command, "-v", "target_db=wrong_database", check=False, capture_output=True, text=True)
        assert rejected.returncode != 0 and "preflight failed" in rejected.stderr
        rejected = run(*migration_command, "-v", "target_db=seedbank_legacy_test", check=False, capture_output=True, text=True)
        assert rejected.returncode != 0 and "explicitly set adopt_023" in rejected.stderr
        run(*migration_command, "-v", "target_db=seedbank_legacy_test", "-v", "adopt_023=1")
        run(*migration_command, "-v", "target_db=seedbank_legacy_test")
        with psycopg.connect(dbname="seedbank_legacy_test", **options) as conn:
            assert conn.execute("SELECT count(*),max(version),count(*) FILTER (WHERE adopted) FROM sandbox.schema_migrations").fetchone() == (35, 34, 24)
            assert conn.execute("SELECT scientific_name FROM sandbox.species").fetchone() == ("Baseline preservation sentinel",)
            assert conn.execute("""
                SELECT r.selected_offer_id, o.participation, o.willingness
                FROM sandbox.divlab_requests r JOIN sandbox.divlab_offers o ON o.id = r.selected_offer_id
            """).fetchone() == (legacy_offer, "invited", "backup")
        print("PASS: versioned adoption on disposable 023 schema, isolated target guard and safe retry", flush=True)

        correction_migration = migrations / "011_correction_metadata.sql"
        for script in sorted(migrations.glob("*.sql")):
            if script < correction_migration:
                sql("seedbank_dev", script)
        sql("seedbank_dev", DATABASE_DIR / "seed.sql")
        with psycopg.connect(dbname="seedbank_dev", **options) as conn:
            event_id = conn.execute(
                """
                INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason)
                SELECT min(id), 7, 'CORRECTION' FROM sandbox.seed_lots
                RETURNING id
                """
            ).fetchone()[0]
        sql("seedbank_dev", correction_migration)
        sql("seedbank_dev", migrations / "012_propagation_batches.sql")
        sql("seedbank_dev", migrations / "013_distributions.sql")
        with psycopg.connect(dbname="seedbank_dev", **options) as conn:
            prior_distribution = conn.execute(
                """
                WITH withdrawal AS (
                    INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason)
                    SELECT min(id), -4, 'WITHDRAWAL' FROM sandbox.seed_lots RETURNING id
                )
                INSERT INTO sandbox.distributions (request_id, distributed_on, withdrawal_id, actor)
                SELECT gen_random_uuid(), DATE '2026-12-12', id, 'migration-test' FROM withdrawal
                RETURNING id
                """
            ).fetchone()[0]
        upgrade_script = DATABASE_DIR / "upgrade_dev.sql"
        sql("seedbank_dev", upgrade_script)
        sql("seedbank_dev", upgrade_script)
        refused = sql(TEST_DATABASE, upgrade_script, check=False, capture_output=True, text=True)
        if refused.returncode == 0 or "Development upgrade requires database seedbank_dev" not in refused.stderr:
            raise AssertionError("Development upgrade did not reject the test database")
        with psycopg.connect(dbname="seedbank_dev", **options) as conn:
            preserved = conn.execute(
                """
                SELECT quantity_change, reason, actor, explanation
                FROM sandbox.inventory_events WHERE id = %s
                """,
                (event_id,),
            ).fetchone()
            assert preserved == (7, "CORRECTION", None, None)
            assert conn.execute(
                "SELECT kind, quantity FROM sandbox.distribution_history WHERE id = %s",
                (prior_distribution,),
            ).fetchone() == ("distribution", 4)
        print("PASS: development upgrade preserved historical records, reran safely and rejected another database",
              flush=True)
        sql(TEST_DATABASE, DATABASE_DIR / "install.sql")
        sql(TEST_DATABASE, DATABASE_DIR / "permissions" / "test.sql")
        for runner in ("test.sql", "test_permissions.sql"):
            script = DATABASE_DIR / runner
            rejected = sql(
                "seedbank_dev", script, check=False, capture_output=True, text=True
            )
            if rejected.returncode == 0 or "Refusing to run write tests" not in rejected.stderr:
                raise AssertionError(f"{runner} did not reject the development database")
            print(f"PASS: {runner} rejected the development database", flush=True)
            sql(TEST_DATABASE, script)
        test_options = dict(dbname=TEST_DATABASE, **options)
        check_intake(test_options, env)
        demo_passwords = {name: secrets.token_urlsafe(24) for name in ("member", "neighbor", "steward")}
        check_browser_intake(test_options, demo_passwords)
        if args.nginx_bin:
            from mounted_integration import check_mounted
            check_mounted(args.nginx_bin.resolve(strict=True), test_options, cluster_dir, demo_passwords)
        check_competing_withdrawals(test_options)
        if args.backup_rehearsal:
            from backup_rehearsal import check_backup_restore

            check_backup_restore(test_options, env, cluster_dir)
        if args.browser_rehearsal or args.preview:
            from browser_rehearsal import rehearse_tracking_sheet

            if args.browser_rehearsal:
                rehearse_tracking_sheet(test_options, cluster_dir, args.browser_rehearsal, demo_passwords)
            if args.preview:
                try:
                    rehearse_tracking_sheet(test_options, cluster_dir, None, demo_passwords)
                except KeyboardInterrupt:
                    print("\nSample preview stopped.")
    finally:
        if server is None or server.poll() is None:
            run("pg_ctl", "-D", str(data), "-m", "fast", "-t", "20", "-w", "stop")
            if server is not None:
                server.wait(timeout=5)


if __name__ == "__main__":
    main()
