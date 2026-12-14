"""Operator entry point for trusted, local seed bank intake."""

import argparse
from datetime import date
import json

from psycopg import OperationalError, errors

from intake import create_seed_lot, create_species


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    species = commands.add_parser("species", help="Register a species")
    species.add_argument("scientific_name")
    species.add_argument("--common-name")
    species.add_argument("--family")
    species.add_argument("--notes")
    lot = commands.add_parser("lot", help="Register a lot for an existing species ID")
    lot.add_argument("species_id", type=int)
    lot.add_argument("--collection-date", type=date.fromisoformat, metavar="YYYY-MM-DD")
    lot.add_argument("--collection-location", help="Coarse, non-sensitive source label")
    lot.add_argument("--opening-seeds", type=int, help="Opening count in individual seeds")
    args = vars(parser.parse_args())
    command = args.pop("command")
    try:
        record = create_species(**args) if command == "species" else create_seed_lot(**args)
    except (ValueError, KeyError) as exc:
        parser.error(f"Missing database setting: {exc}" if isinstance(exc, KeyError) else str(exc))
    except errors.UniqueViolation:
        parser.error("A species with that scientific name already exists.")
    except errors.ForeignKeyViolation:
        parser.error("Species ID not found.")
    except errors.InsufficientPrivilege:
        parser.error("This PostgreSQL login does not have permission to complete intake.")
    except OperationalError:
        parser.error("Could not connect or complete the operation; check the database before retrying.")
    print(json.dumps(record, default=str))


if __name__ == "__main__":
    main()
