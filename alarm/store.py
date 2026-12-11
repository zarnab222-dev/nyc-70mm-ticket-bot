from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

class Store:
    def __init__(self, dsn):
        self.dsn = dsn

    @contextmanager
    def connect(self):
        with psycopg.connect(self.dsn, connect_timeout=4,
                             options="-c lock_timeout=4000 -c statement_timeout=8000",
                             row_factory=dict_row) as db:
            yield db

    def migrate(self):
        with self.connect() as db:
            db.execute(Path(__file__).with_name("schema.sql").read_text())

    def read(self):
        with self.connect() as db:
            return db.execute("""
                SELECT checked_at, healthy, starts_at, buy_url FROM ticket_alarm WHERE slot
            """).fetchone()

    @contextmanager
    def hold(self):
        with self.connect() as db:
            row = db.execute("SELECT * FROM ticket_alarm WHERE slot FOR UPDATE").fetchone()
            if row is None:
                raise RuntimeError("Missing alarm slot; apply schema")
            yield db, row
