from db import get_connection
from pprint import pprint
from psycopg import errors

with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT *
            FROM sandbox.inventory
            ORDER BY total_seeds DESC;
        """)

        inventory = cur.fetchall()

#pprint(inventory)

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

# pprint(get_inventory())
# pprint(get_inventory(200))
# pprint(get_inventory(1000))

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
                """, (lot_id, quantity_change,reason, ))
    
                return cur.fetchone()

try:
    pprint(record_inventory_event(1, 25, "DONATION"))
except errors.RaiseException as e:
    print(e.sqlstate)
    print(e.diag.message_primary)
try:    
    pprint(record_inventory_event(1, -10, "WITHDRAWAL"))
except errors.RaiseException as e:
    print(e.sqlstate)
    print(e.diag.message_primary)
try:
    pprint(record_inventory_event(1, -100000, "WITHDRAWAL"))
except errors.RaiseException as e:
    print(e.sqlstate)
    print(e.diag.message_primary)