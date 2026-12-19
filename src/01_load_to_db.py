"""Phase 1, step 1: create the tables and load the 9 raw Olist CSVs.

What it does
1. Checks all 9 CSVs are in data/raw/.
2. Runs sql/01_schema.sql (drops and recreates the tables).
3. Runs each COPY in sql/02_load.sql, streaming the matching CSV into it.
Everything happens in ONE transaction: if any file fails, nothing is kept.

Run:  .venv\\Scripts\\python src\\01_load_to_db.py
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import PROJECT_ROOT, ConfigError, get_engine  # noqa: E402

RAW_DIR = PROJECT_ROOT / "data" / "raw"
SQL_DIR = PROJECT_ROOT / "sql"


def parse_load_file(text: str) -> list[tuple[str, str]]:
    """Split 02_load.sql into (csv_file_name, copy_statement) pairs.

    Each block starts with a line '-- file: <name>.csv'; the SQL below it,
    up to the next block, is the COPY statement for that file.
    """
    blocks = re.split(r"^-- file:\s*(\S+)\s*$", text, flags=re.MULTILINE)
    # re.split with a capture group gives [preamble, name1, sql1, name2, sql2, ...]
    pairs = []
    for name, sql in zip(blocks[1::2], blocks[2::2], strict=True):
        statement = sql.strip().rstrip(";")
        if not statement.upper().startswith("COPY"):
            raise ValueError(f"Block for {name} is not a COPY statement")
        pairs.append((name, statement))
    return pairs


def main() -> int:
    load_plan = parse_load_file((SQL_DIR / "02_load.sql").read_text(encoding="utf-8"))

    missing = [name for name, _ in load_plan if not (RAW_DIR / name).is_file()]
    if missing:
        print("These CSV files are missing from data/raw/:")
        for name in missing:
            print(f"  - {name}")
        print("Download the Olist dataset from Kaggle and unzip it into data/raw/.")
        return 1

    try:
        engine = get_engine()
    except ConfigError as err:
        print(f"Config error: {err}")
        return 1

    # raw_connection() gives the underlying psycopg2 connection, which has
    # copy_expert() for fast bulk loading.
    conn = engine.raw_connection()
    try:
        with conn.cursor() as cur:
            cur.execute((SQL_DIR / "01_schema.sql").read_text(encoding="utf-8"))
            print("Schema created.")

            for name, copy_sql in load_plan:
                start = time.perf_counter()
                # utf-8-sig strips the invisible "byte order mark" some CSV
                # exports put at the start, which would break HEADER MATCH.
                with open(RAW_DIR / name, encoding="utf-8-sig", newline="") as f:
                    cur.copy_expert(copy_sql, f)
                print(f"  loaded {cur.rowcount:>9,} rows  {name}  "
                      f"({time.perf_counter() - start:.1f}s)")

            cur.execute("ANALYZE")  # refresh planner statistics after bulk load
        conn.commit()
        print("All files loaded and committed.")
        return 0
    except Exception:
        conn.rollback()
        print("Load failed; rolled back, nothing was saved.")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
