import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

def get_connection():
    if os.environ.get("SEEDBANK_PRODUCTION") != "1":
        load_dotenv(Path(__file__).with_name(".env"))
    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        sslmode=os.environ.get("DB_SSLMODE", "prefer"),
        row_factory=dict_row,
        connect_timeout=5
    )
