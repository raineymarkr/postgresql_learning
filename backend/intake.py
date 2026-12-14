"""Species and count-based seed lot intake."""

from datetime import date

from db import get_connection


def list_species() -> list[dict]:
    with get_connection() as conn:
        return conn.execute(
            "SELECT id, scientific_name, common_name FROM sandbox.species ORDER BY scientific_name"
        ).fetchall()


def create_species(
    scientific_name: str,
    *,
    common_name: str | None = None,
    family: str | None = None,
    notes: str | None = None,
) -> dict:
    scientific_name = scientific_name.strip()
    if not scientific_name:
        raise ValueError("Scientific name is required.")
    with get_connection() as conn:
        return conn.execute(
            """
            INSERT INTO sandbox.species (scientific_name, common_name, family, notes)
            VALUES (%s, %s, %s, %s)
            RETURNING id, scientific_name, common_name, family, notes
            """,
            (scientific_name, common_name, family, notes),
        ).fetchone()


def create_seed_lot(
    species_id: int,
    *,
    collection_date: date | None = None,
    collection_location: str | None = None,
    opening_seeds: int | None = None,
) -> dict:
    if type(species_id) is not int or not 1 <= species_id <= 2**63 - 1:
        raise ValueError("Species ID must be a positive integer within the database range.")
    if opening_seeds is not None and (
        type(opening_seeds) is not int or not 0 <= opening_seeds <= 2**31 - 1
    ):
        raise ValueError("Opening seeds must be a whole count from 0 to 2147483647.")

    with get_connection() as conn:
        lot = conn.execute(
            """
            INSERT INTO sandbox.seed_lots (species_id, collection_date, collection_location)
            VALUES (%s, %s, %s)
            RETURNING id, species_id, collection_date, collection_location
            """,
            (species_id, collection_date, collection_location),
        ).fetchone()
        # Zero cannot be a ledger delta; omitted and zero counts both create no event.
        if opening_seeds:
            conn.execute(
                """
                INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason)
                VALUES (%s, %s, 'OPENING_BALANCE')
                """,
                (lot["id"], opening_seeds),
            )
        return lot
