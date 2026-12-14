"""Allocate seeds or seedlings for distribution or planting."""

from datetime import date
from uuid import UUID

from psycopg import IsolationLevel, errors

from db import get_connection
from inventory import InsufficientStock, lock_lot


def record_allocation(
    lot_id: int, batch_id: int | None, quantity: int, distributed_on: date,
    request_id: UUID, actor: str, *, recipient: str = "", destination: str = "",
    purpose: str = "", notes: str = "", planting_location: str | None = None,
) -> int | None:
    if type(quantity) is not int or not 1 <= quantity <= 2**31 - 1:
        raise ValueError("Enter a positive whole seed or seedling count.")
    kind = "distribution"
    if planting_location is not None:
        planting_location = planting_location.strip()
        if not 1 <= len(planting_location) <= 200:
            raise ValueError("Enter a planting location of 1–200 characters.")
        kind = "planting"
    fields = (recipient.strip(), destination.strip(), purpose.strip(), notes.strip())
    if any(len(value) > limit for value, limit in zip(fields, (200, 200, 200, 1000))):
        raise ValueError("Limit recipient, destination and purpose to 200 characters, and notes to 1000.")
    try:
        with get_connection() as conn:
            conn.isolation_level = IsolationLevel.READ_COMMITTED
            if not lock_lot(conn, lot_id):
                return None
            prior = conn.execute(
                "SELECT id, lot_id, actor, kind FROM sandbox.distribution_history WHERE request_id = %s",
                (request_id,),
            ).fetchone()
            if prior:
                if prior["lot_id"] != lot_id or prior["actor"] != actor or prior["kind"] != kind:
                    raise ValueError("This form has already been used.")
                return prior["id"]
            withdrawal_id = None
            if batch_id is None:
                withdrawal_id = conn.execute(
                    """
                    INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason)
                    VALUES (%s, %s, 'WITHDRAWAL') RETURNING id
                    """,
                    (lot_id, -quantity),
                ).fetchone()["id"]
            else:
                available = conn.execute(
                    """
                    SELECT b.seedlings_surviving - COALESCE(SUM(d.seedling_count), 0) AS count
                    FROM sandbox.propagation_batches b
                    JOIN sandbox.inventory_events e ON e.id = b.withdrawal_id
                    LEFT JOIN sandbox.distributions d ON d.batch_id = b.id
                    WHERE b.id = %s AND e.lot_id = %s
                    GROUP BY b.id
                    """,
                    (batch_id, lot_id),
                ).fetchone()
                if available is None:
                    return None
                if available["count"] is None:
                    raise ValueError("Record the batch's surviving count before allocating seedlings.")
                if quantity > available["count"]:
                    raise InsufficientStock("There are not enough unallocated seedlings in this batch.")
            return conn.execute(
                """
                INSERT INTO sandbox.distributions
                    (request_id, distributed_on, withdrawal_id, batch_id, seedling_count,
                     recipient, destination, purpose, notes, actor, kind, planting_location)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (request_id, distributed_on, withdrawal_id, batch_id,
                 quantity if batch_id is not None else None,
                 *(value or None for value in fields), actor, kind, planting_location),
            ).fetchone()["id"]
    except errors.RaiseException as exc:
        if exc.diag.message_primary.startswith("Insufficient inventory in lot "):
            raise InsufficientStock("There are not enough seeds in this lot.") from exc
        raise
    except errors.UniqueViolation as exc:
        if exc.diag.constraint_name == "distributions_request_id_key":
            raise ValueError("This form has already been used.") from exc
        raise
