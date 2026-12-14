"""Append observations to a planting without changing inventory."""

from datetime import date
from uuid import UUID

from db import get_connection


def record_observation(
    lot_id: int, planting_id: int, observed_on: date, surviving: int | None,
    established: int | None, notes: str, request_id: UUID, actor: str,
) -> bool:
    for count in (surviving, established):
        if count is not None and not 0 <= count <= 2**31 - 1:
            raise ValueError("Enter nonnegative whole counts within the allowed range.")
    notes = notes.strip()
    if len(notes) > 1000:
        raise ValueError("Keep observation notes to 1000 characters or fewer.")
    if surviving is None and established is None and not notes:
        raise ValueError("Enter a count or field notes for this observation.")
    if surviving is not None and established is not None and established > surviving:
        raise ValueError("Established plants cannot exceed surviving plants at the same observation.")
    with get_connection() as conn:
        planting = conn.execute(
            """
            SELECT distributed_on, batch_id, quantity FROM sandbox.distribution_history
            WHERE id = %s AND lot_id = %s AND kind = 'planting'
            """,
            (planting_id, lot_id),
        ).fetchone()
        if planting is None:
            return False
        if observed_on < planting["distributed_on"]:
            raise ValueError("An observation cannot be dated before planting.")
        if planting["batch_id"] and any(
            count is not None and count > planting["quantity"] for count in (surviving, established)
        ):
            raise ValueError("Observation counts cannot exceed the number of seedlings planted.")
        conn.execute(
            """
            INSERT INTO sandbox.planting_observations
                (planting_id, request_id, observed_on, surviving, established, notes, actor)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (planting_id, request_id) DO NOTHING
            """,
            (planting_id, request_id, observed_on, surviving, established, notes or None, actor),
        )
        return True
