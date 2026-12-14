"""Build the steward's paper-equivalent tracking sheet from lifecycle records."""

import csv
from io import StringIO

from psycopg import IsolationLevel

from db import get_connection


COLUMNS = (
    ("garden_name", "Garden"),
    ("scientific_name", "Scientific plant name"),
    ("common_name", "Common plant name"),
    ("collection_date", "Date collected"),
    ("reported_ecotype", "Reported ecotype"),
    ("started_on", "Date started"),
    ("survival", "Survived to planting"),
    ("destinations", "Planting and distribution destinations"),
    ("row_notes", "Row notes"),
    ("lot_id", "Lot ID"),
    ("batch_id", "Batch ID"),
)
SURVIVAL_LABELS = {True: "Yes", False: "No", None: "Unknown"}
MEMBER_COLUMNS = tuple(
    (key, "Planting and distribution activity" if key == "destinations" else label)
    for key, label in COLUMNS
    if key not in {"garden_name", "reported_ecotype", "row_notes"}
)


def _optional_text(value: str, limit: int, label: str) -> str | None:
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"{label} must be at most {limit} characters.")
    return value or None


def save_garden(name: str, sheet_notes: str) -> None:
    name = _optional_text(name, 200, "Garden name")
    if not name:
        raise ValueError("Enter a garden name.")
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO sandbox.tracking_gardens (name, sheet_notes) VALUES (%s, %s)
            ON CONFLICT (name) DO UPDATE SET sheet_notes = EXCLUDED.sheet_notes
            """,
            (name, _optional_text(sheet_notes, 2000, "Sheet notes")),
        )


def update_lot_tracking(lot_id: int, garden_id: int | None, ecotype: str, notes: str) -> bool:
    with get_connection() as conn:
        result = conn.execute(
            """
            UPDATE sandbox.seed_lots
            SET tracking_garden_id = %s, reported_ecotype = %s, tracking_notes = %s
            WHERE id = %s
            """,
            (garden_id, _optional_text(ecotype, 200, "Reported ecotype"),
             _optional_text(notes, 1000, "Lot tracking notes"), lot_id),
        )
        return result.rowcount == 1


def list_gardens() -> list[dict]:
    with get_connection() as conn:
        return conn.execute(
            "SELECT id, name, sheet_notes FROM sandbox.tracking_gardens ORDER BY name"
        ).fetchall()


def _destination(allocation: dict, *, include_private: bool) -> str:
    date_label = allocation["distributed_on"].isoformat()
    quantity = allocation["quantity"]
    unit = "seedling" if allocation["batch_id"] else "seed"
    if quantity != 1:
        unit += "s"
    if not include_private:
        detail = "Planted" if allocation["kind"] == "planting" else "Distributed"
    elif allocation["kind"] == "planting":
        detail = f"Planted at {allocation['planting_location']}"
    else:
        destination = ", ".join(filter(None, (allocation["recipient"], allocation["destination"])))
        detail = f"Distributed to {destination}" if destination else "Distributed (no destination recorded)"
    return f"{date_label}: {detail} ({quantity} {unit})"


def read_tracking_sheet(
    garden: str, query: str, survival: str, order: str, *, include_private: bool,
) -> tuple[list[dict], list[dict]]:
    with get_connection() as conn:
        conn.isolation_level = IsolationLevel.REPEATABLE_READ
        conn.read_only = True
        gardens = conn.execute(
            "SELECT id, name, sheet_notes FROM sandbox.tracking_gardens ORDER BY name"
        ).fetchall() if include_private else []
        lots = conn.execute(
            """
            SELECT l.id AS lot_id, l.collection_date, s.scientific_name, s.common_name,
                   CASE WHEN %(private)s THEN l.tracking_garden_id END AS tracking_garden_id,
                   CASE WHEN %(private)s THEN l.reported_ecotype END AS reported_ecotype,
                   CASE WHEN %(private)s THEN l.tracking_notes END AS tracking_notes,
                   CASE WHEN %(private)s THEN g.name END AS garden_name,
                   CASE WHEN %(private)s THEN g.sheet_notes END AS sheet_notes
            FROM sandbox.seed_lots l
            JOIN sandbox.species s ON s.id = l.species_id
            LEFT JOIN sandbox.tracking_gardens g ON g.id = l.tracking_garden_id
            """,
            {"private": include_private},
        ).fetchall()
        batches = conn.execute(
            """
            SELECT e.lot_id, b.id AS batch_id, b.started_on, b.survived_to_planting,
                   CASE WHEN %(private)s THEN b.notes END AS notes,
                   CASE WHEN %(private)s THEN b.germination_notes END AS germination_notes
            FROM sandbox.propagation_batches b JOIN sandbox.inventory_events e ON e.id = b.withdrawal_id
            ORDER BY b.started_on, b.id
            """,
            {"private": include_private},
        ).fetchall()
        allocations = conn.execute(
            """
            SELECT lot_id, batch_id, kind, distributed_on, quantity,
                   CASE WHEN %(private)s THEN recipient END AS recipient,
                   CASE WHEN %(private)s THEN destination END AS destination,
                   CASE WHEN %(private)s THEN planting_location END AS planting_location,
                   CASE WHEN %(private)s THEN notes END AS notes
            FROM sandbox.distribution_history ORDER BY distributed_on, id
            """,
            {"private": include_private},
        ).fetchall()
    batches_by_lot = {}
    for batch in batches:
        batches_by_lot.setdefault(batch["lot_id"], []).append(batch)
    allocations_by_source = {}
    for allocation in allocations:
        key = (allocation["lot_id"], allocation["batch_id"])
        allocations_by_source.setdefault(key, []).append(allocation)
    rows = []
    for lot in lots:
        if include_private and garden and garden != str(lot["tracking_garden_id"] or "unassigned"):
            continue
        source_batches = batches_by_lot.get(lot["lot_id"], [])
        if not source_batches or (lot["lot_id"], None) in allocations_by_source:
            source_batches = [*source_batches, {}]
        for batch in source_batches:
            outcomes = allocations_by_source.get((lot["lot_id"], batch.get("batch_id")), [])
            survival_label = SURVIVAL_LABELS[batch.get("survived_to_planting")]
            if survival and survival != survival_label.lower():
                continue
            notes = [
                ("Lot", lot["tracking_notes"]), ("Batch", batch.get("notes")),
                ("Germination", batch.get("germination_notes")),
                *((entry["kind"].capitalize(), entry["notes"]) for entry in outcomes),
            ]
            row = dict(
                lot, batch_id=batch.get("batch_id"), started_on=batch.get("started_on"),
                survival=survival_label, destinations="\n".join(
                    _destination(entry, include_private=include_private) for entry in outcomes
                ),
                row_notes="\n".join(f"{label}: {note}" for label, note in notes if note),
            )
            if query and query.casefold() not in " ".join(
                str(row[key]) for key, _ in (COLUMNS if include_private else MEMBER_COLUMNS)
                if row[key] is not None
            ).casefold():
                continue
            rows.append(row)
    rows.sort(key=lambda row: (row["scientific_name"].casefold(), row["lot_id"], row["batch_id"] or 0))
    if order == "started":
        rows.sort(key=lambda row: (row["started_on"] is not None, row["started_on"]), reverse=True)
    elif order == "collected":
        rows.sort(key=lambda row: (row["collection_date"] is not None, row["collection_date"]), reverse=True)
    return rows, gardens


def sheet_csv(rows: list[dict]) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output)
    columns = (*COLUMNS, ("sheet_notes", "Garden sheet notes"))
    writer.writerow(label for _, label in columns)
    for row in rows:
        cells = []
        for key, _ in columns:
            value = row[key]
            cell = "" if value is None else str(value)
            # Spreadsheet apps may interpret text as a formula even in quoted CSV fields.
            if cell.startswith(("\t", "\r", "\n")) or cell.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
                cell = "'" + cell
            cells.append(cell)
        writer.writerow(cells)
    return output.getvalue()
