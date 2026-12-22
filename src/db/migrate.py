#!/usr/bin/env python3
from pathlib import Path

from src.db.connection import get_conn


def migrate() -> None:
    try:
        sql = (Path(__file__).parent / "schema.sql").read_text()
    except FileNotFoundError:
        raise FileNotFoundError(
            f"schema.sql not found at {Path(__file__).parent / 'schema.sql'} — create it before running migrate"
        ) from None
    with get_conn() as conn:
        conn.execute(sql)
        conn.commit()


if __name__ == "__main__":
    migrate()
    print("Migration complete.")
