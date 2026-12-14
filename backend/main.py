from db import get_connection

def get_inventory(minimum_seeds: int = 0) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * 
                FROM sandbox.inventory 
                WHERE total_seeds >= %s
                ORDER BY total_seeds DESC;
            """, (minimum_seeds, ))

            return cur.fetchall()

def record_inventory_event(
    lot_id: int,
    quantity_change: int,
    reason: str
) -> dict:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO sandbox.inventory_events
                (lot_id, quantity_change, reason)
                VALUES (%s, %s, %s)
                RETURNING *
            """, (lot_id, quantity_change, reason))

            return cur.fetchone()
