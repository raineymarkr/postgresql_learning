"""Lot-level inventory reads and append-only corrections."""

from psycopg import IsolationLevel, errors

from db import get_connection


class InsufficientStock(ValueError):
    """The correction would take the balance below zero."""


def lock_lot(conn, lot_id: int) -> bool:
    """Serialize distribution and propagation outcome edits for a lot."""
    return conn.execute(
        "SELECT id FROM sandbox.seed_lots WHERE id = %s FOR UPDATE", (lot_id,)
    ).fetchone() is not None


def list_lots() -> list[dict]:
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT l.id, s.scientific_name, l.collection_date,
                   COALESCE(SUM(e.quantity_change), 0) AS balance
            FROM sandbox.seed_lots l
            JOIN sandbox.species s ON s.id = l.species_id
            LEFT JOIN sandbox.inventory_events e ON e.lot_id = l.id
            GROUP BY l.id, s.scientific_name
            ORDER BY s.scientific_name, l.id
            """
        ).fetchall()


def get_lot_history(lot_id: int, *, show_correction_details: bool) -> dict | None:
    with get_connection() as conn:
        conn.isolation_level = IsolationLevel.REPEATABLE_READ
        conn.read_only = True
        lot = conn.execute(
            """
            SELECT l.id, s.scientific_name,
                   CASE WHEN %(steward)s THEN l.tracking_garden_id END AS tracking_garden_id,
                   CASE WHEN %(steward)s THEN l.reported_ecotype END AS reported_ecotype,
                   CASE WHEN %(steward)s THEN l.tracking_notes END AS tracking_notes
            FROM sandbox.seed_lots l JOIN sandbox.species s ON s.id = l.species_id
            WHERE l.id = %(lot_id)s
            """,
            {"steward": show_correction_details, "lot_id": lot_id},
        ).fetchone()
        if lot is None:
            return None
        events = conn.execute(
            """
            SELECT e.quantity_change, e.reason, e.created_at,
                   CASE WHEN %(steward)s THEN e.actor END AS actor,
                   CASE WHEN %(steward)s THEN e.explanation END AS explanation,
                   d.kind AS allocation_kind, b.id AS batch_id, b.started_on, b.method, b.seedlings_produced,
                   b.seedlings_surviving, b.survived_to_planting,
                   CASE WHEN %(steward)s THEN b.growing_location END AS growing_location,
                   CASE WHEN %(steward)s THEN b.notes END AS batch_notes,
                   CASE WHEN %(steward)s THEN b.germination_notes END AS germination_notes
            FROM sandbox.inventory_events e
            LEFT JOIN sandbox.propagation_batches b ON b.withdrawal_id = e.id
            LEFT JOIN sandbox.distributions d ON d.withdrawal_id = e.id
            WHERE e.lot_id = %(lot_id)s
            ORDER BY e.created_at DESC, e.id DESC
            """,
            {"steward": show_correction_details, "lot_id": lot_id},
        ).fetchall()
        allocations = conn.execute(
            """
            SELECT id, kind, distributed_on, batch_id, quantity,
                   CASE WHEN %(steward)s THEN recipient END AS recipient,
                   CASE WHEN %(steward)s THEN destination END AS destination,
                   CASE WHEN %(steward)s THEN purpose END AS purpose,
                   CASE WHEN %(steward)s THEN notes END AS notes,
                   CASE WHEN %(steward)s THEN actor END AS actor,
                   CASE WHEN %(steward)s THEN planting_location END AS planting_location
            FROM sandbox.distribution_history WHERE lot_id = %(lot_id)s
            ORDER BY distributed_on DESC, id DESC
            """,
            {"steward": show_correction_details, "lot_id": lot_id},
        ).fetchall()
        plantings = {entry["id"]: dict(entry, observations=[]) for entry in allocations if entry["kind"] == "planting"}
        observations = conn.execute(
            """
            SELECT o.planting_id, o.observed_on, o.surviving, o.established,
                   CASE WHEN %(steward)s THEN o.notes END AS notes,
                   CASE WHEN %(steward)s THEN o.actor END AS actor
            FROM sandbox.planting_observations o
            JOIN sandbox.distribution_history h ON h.id = o.planting_id
            WHERE h.lot_id = %(lot_id)s
            ORDER BY o.observed_on DESC, o.id DESC
            """,
            {"steward": show_correction_details, "lot_id": lot_id},
        ).fetchall()
        for observation in observations:
            plantings[observation["planting_id"]]["observations"].append(observation)
        return dict(lot, events=events, plantings=list(plantings.values()),
                    distributions=[entry for entry in allocations if entry["kind"] == "distribution"],
                    balance=sum(event["quantity_change"] for event in events))


def record_correction(lot_id: int, change: int, actor: str, explanation: str) -> None:
    actor = actor.strip()
    explanation = explanation.strip()
    if type(change) is not int or change == 0 or not -(2**31) <= change < 2**31:
        raise ValueError("Enter a nonzero whole seed adjustment within the allowed range.")
    if not actor or len(actor) > 200:
        raise ValueError("A valid signed-in actor is required.")
    if not explanation or len(explanation) > 1000:
        raise ValueError("Enter an explanation of 1–1000 characters.")
    try:
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO sandbox.inventory_events (lot_id, quantity_change, reason, actor, explanation)
                VALUES (%s, %s, 'CORRECTION', %s, %s)
                """,
                (lot_id, change, actor, explanation),
            )
    except errors.RaiseException as exc:
        if exc.diag.message_primary.startswith("Insufficient inventory in lot "):
            raise InsufficientStock("That correction would take the balance below zero.") from exc
        raise
