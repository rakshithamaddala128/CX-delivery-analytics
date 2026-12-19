"""Tests for the KPI rules in sql/03_kpis.sql (on-time flag, delivery days ...).

These run the real SQL functions inside PostgreSQL, so the tested logic is
exactly the logic the KPIs use. Each test runs inside a transaction that is
rolled back, so nothing is changed in the database.
Skipped (not failed) if the database isn't reachable, e.g. on a fresh clone.
"""

from pathlib import Path

import pytest
from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def conn():
    try:
        from db import get_engine
        engine = get_engine()
        connection = engine.connect()
    except Exception as err:  # no .env or server down -> skip, don't fail
        pytest.skip(f"database not available: {type(err).__name__}")
    trans = connection.begin()
    # Load the CURRENT version of the functions from the SQL file.
    sql_text = (ROOT / "sql" / "03_kpis.sql").read_text(encoding="utf-8")
    with connection.connection.cursor() as cur:  # raw psycopg2 cursor, no params
        cur.execute(sql_text)
    yield connection
    trans.rollback()
    connection.close()


def ask(conn, expr: str, **params):
    return conn.execute(text(f"SELECT {expr}"), params).scalar_one()


# ---------- on-time flag ------------------------------------------------------
@pytest.mark.parametrize(
    ("delivered", "estimated", "expected"),
    [
        ("2018-03-08 10:00", "2018-03-10 00:00", True),   # 2 days early
        ("2018-03-10 23:59", "2018-03-10 00:00", True),   # same day, late hour: on time
        ("2018-03-11 00:01", "2018-03-10 00:00", False),  # next day: late
        ("2018-04-01 09:00", "2018-03-10 00:00", False),  # weeks late
    ],
)
def test_is_on_time(conn, delivered, estimated, expected):
    result = ask(conn, "is_on_time(CAST(:d AS timestamp), CAST(:e AS timestamp))",
                 d=delivered, e=estimated)
    assert result is expected


def test_is_on_time_unknown_when_not_delivered(conn):
    assert ask(conn, "is_on_time(NULL, TIMESTAMP '2018-03-10')") is None


# ---------- delivery days -----------------------------------------------------
@pytest.mark.parametrize(
    ("purchased", "delivered", "expected"),
    [
        ("2018-03-01 12:00", "2018-03-03 12:00", 2.0),    # exactly 2 days
        ("2018-03-01 00:00", "2018-03-02 12:00", 1.5),    # 36 hours
        ("2018-02-27 08:00", "2018-03-01 08:00", 2.0),    # across month end
    ],
)
def test_delivery_days(conn, purchased, delivered, expected):
    result = ask(conn, "delivery_days(CAST(:p AS timestamp), CAST(:d AS timestamp))",
                 p=purchased, d=delivered)
    assert float(result) == expected


# ---------- estimate error and days late -------------------------------------
@pytest.mark.parametrize(
    ("delivered", "estimated", "error", "late"),
    [
        ("2018-03-03 15:00", "2018-03-10 00:00", 7, 0),   # 7 days early
        ("2018-03-10 18:00", "2018-03-10 00:00", 0, 0),   # on the day
        ("2018-03-12 09:00", "2018-03-10 00:00", -2, 2),  # 2 days late
    ],
)
def test_estimate_error_and_days_late(conn, delivered, estimated, error, late):
    params = {"d": delivered, "e": estimated}
    args = "CAST(:d AS timestamp), CAST(:e AS timestamp)"
    assert ask(conn, f"estimate_error_days({args})", **params) == error
    assert ask(conn, f"days_late({args})", **params) == late


# ---------- days-late bins (Phase 3) -----------------------------------------
@pytest.mark.parametrize(
    ("days", "label"),
    [(0, "On time"), (1, "1-3 days late"), (3, "1-3 days late"), (4, "4-7 days late"),
     (7, "4-7 days late"), (8, "8-14 days late"), (14, "8-14 days late"),
     (15, "15+ days late"), (120, "15+ days late")],
)
def test_days_late_bucket_boundaries(conn, days, label):
    assert ask(conn, "days_late_bucket(CAST(:n AS integer))", n=days) == label
