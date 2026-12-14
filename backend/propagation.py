"""Start propagation batches and record their current outcomes."""

from datetime import date

from db import get_connection
from inventory import InsufficientStock, lock_lot
from psycopg import IsolationLevel, errors


def _optional_text(value: str, maximum: int, label: str) -> str | None:
    value = value.strip()
    if len(value) > maximum:
        raise ValueError(f"{label} must be at most {maximum} characters.")
    return value or None


def start_batch(
    lot_id: int, started_on: date, seed_count: int, method: str, growing_location: str, notes: str,
) -> int:
    if type(seed_count) is not int or not 1 <= seed_count <= 2**31 - 1:
        raise ValueError("Enter a positive whole seed count.")
    method = _optional_text(method, 200, "Method")
    growing_location = _optional_text(growing_location, 200, "Growing location")
    notes = _optional_text(notes, 1000, "Batch notes")
    try:
        with get_connection() as conn:
            event = conn.execute(
                """
                INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason)
                VALUES (%s, %s, 'WITHDRAWAL') RETURNING id
                """,
                (lot_id, -seed_count),
            ).fetchone()
            batch = conn.execute(
                """
                INSERT INTO sandbox.propagation_batches
                    (withdrawal_id, started_on, method, growing_location, notes)
                VALUES (%s, %s, %s, %s, %s) RETURNING id
                """,
                (event["id"], started_on, method, growing_location, notes),
            ).fetchone()
            return batch["id"]
    except errors.RaiseException as exc:
        if exc.diag.message_primary.startswith("Insufficient inventory in lot "):
            raise InsufficientStock("There are not enough seeds in this lot to start the batch.") from exc
        raise


def record_outcome(
    lot_id: int, batch_id: int, produced: int | None, surviving: int | None,
    survived_to_planting: bool | None, germination_notes: str,
) -> bool:
    for count in (produced, surviving):
        if count is not None and (type(count) is not int or not 0 <= count <= 2**31 - 1):
            raise ValueError("Seedling counts must be nonnegative whole numbers.")
    if produced is not None and surviving is not None and surviving > produced:
        raise ValueError("Surviving seedlings cannot exceed seedlings produced.")
    notes = _optional_text(germination_notes, 1000, "Germination notes")
    with get_connection() as conn:
        conn.isolation_level = IsolationLevel.READ_COMMITTED
        if not lock_lot(conn, lot_id):
            return False
        distributed = conn.execute(
            """
            SELECT COALESCE(SUM(d.seedling_count), 0) AS count
            FROM sandbox.distributions d
            JOIN sandbox.propagation_batches b ON b.id = d.batch_id
            JOIN sandbox.inventory_events e ON e.id = b.withdrawal_id
            WHERE b.id = %s AND e.lot_id = %s
            """,
            (batch_id, lot_id),
        ).fetchone()["count"]
        if distributed and (surviving is None or surviving < distributed):
            raise ValueError("Surviving count must include seedlings already distributed or planted.")
        result = conn.execute(
            """
            UPDATE sandbox.propagation_batches b
            SET seedlings_produced = %s, seedlings_surviving = %s,
                survived_to_planting = %s, germination_notes = %s
            FROM sandbox.inventory_events e
            WHERE b.id = %s AND b.withdrawal_id = e.id AND e.lot_id = %s
            """,
            (produced, surviving, survived_to_planting, notes, batch_id, lot_id),
        )
        return result.rowcount == 1
