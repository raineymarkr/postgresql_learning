"""Exercise the operator CLI against the isolated cluster with real logins."""

import json
from pathlib import Path
import subprocess
import sys

import psycopg
from psycopg import sql


CLI = Path(__file__).resolve().parents[2] / "backend" / "intake_cli.py"


def check_intake(connection_options: dict, env: dict) -> None:
    with psycopg.connect(**connection_options) as owner:
        for login in ("intake_steward", "intake_lot_only"):
            owner.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(login), sql.Literal(connection_options["password"])
                )
            )
        owner.execute("GRANT seedbank_test_app TO intake_steward")
        owner.execute("GRANT USAGE ON SCHEMA sandbox TO intake_lot_only")
        owner.execute("GRANT SELECT, INSERT ON sandbox.seed_lots TO intake_lot_only")
        owner.commit()

        cli_env = dict(
            env,
            DB_HOST=connection_options["host"],
            DB_PORT=str(connection_options["port"]),
            DB_NAME=connection_options["dbname"],
            DB_USER="intake_steward",
            DB_PASSWORD=connection_options["password"],
        )

        def invoke(*args: str, rejected: str | None = None, **settings: str) -> dict | None:
            result = subprocess.run(
                (sys.executable, str(CLI), *args),
                env=dict(cli_env, **settings),
                capture_output=True, text=True, timeout=15,
            )
            if rejected is not None:
                assert result.returncode != 0 and rejected in result.stderr, result.stderr
                return None
            assert result.returncode == 0, result.stderr
            return json.loads(result.stdout)

        name = "Intake test species"
        invoke("species", name, DB_PASSWORD="invalid", rejected="Could not connect")
        assert owner.execute("SELECT count(*) FROM sandbox.species").fetchone()[0] == 0
        species = invoke("species", f" {name} ", "--common-name", "Test plant")
        assert species["scientific_name"] == name
        invoke("species", name, rejected="already exists")
        species_id = str(species["id"])
        invoke("lot", "-1", rejected="positive integer")
        invoke("lot", "9223372036854775807", rejected="Species ID not found")
        for invalid in ("-1", "2147483648"):
            invoke("lot", species_id, "--opening-seeds", invalid, rejected="whole count")

        lot = invoke(
            "lot", species_id, "--opening-seeds", "120", "--collection-date", "2026-10-15",
            "--collection-location", "Test county",
        )
        assert lot["collection_date"] == "2026-10-15"
        assert lot["collection_location"] == "Test county"
        assert owner.execute(
            "SELECT quantity_change, reason FROM sandbox.inventory_events WHERE lot_id = %s",
            (lot["id"],),
        ).fetchall() == [(120, "OPENING_BALANCE")]

        unknown = invoke("lot", species_id)
        empty = invoke("lot", species_id, "--opening-seeds", "0")
        assert unknown["collection_date"] is None and unknown["collection_location"] is None
        assert owner.execute(
            "SELECT count(*) FROM sandbox.inventory_events WHERE lot_id IN (%s, %s)",
            (unknown["id"], empty["id"]),
        ).fetchone()[0] == 0

        invoke("species", "Denied species", DB_USER="intake_lot_only", rejected="permission")
        invoke(
            "lot", species_id, "--opening-seeds", "5", DB_USER="intake_lot_only",
            rejected="permission",
        )
        assert owner.execute(
            "SELECT count(*) FROM sandbox.seed_lots WHERE species_id = %s", (species_id,)
        ).fetchone()[0] == 3, "A denied opening event left an orphan lot"
    print("PASS: authenticated intake, input checks, opening ledger entry and rollback")
