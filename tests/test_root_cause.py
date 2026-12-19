"""Tests for Phase 4: haversine distance, the seller/logistics delay split,
and the Pareto helper. SQL tests run inside a rolled-back transaction and are
skipped if the database isn't reachable."""

import importlib.util
import math
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def conn():
    try:
        from db import get_engine
        connection = get_engine().connect()
    except Exception as err:
        pytest.skip(f"database not available: {type(err).__name__}")
    trans = connection.begin()
    with connection.connection.cursor() as cur:  # load the CURRENT SQL files
        for name in ("03_kpis.sql", "04_root_cause.sql"):
            cur.execute((ROOT / "sql" / name).read_text(encoding="utf-8"))
    yield connection
    trans.rollback()
    connection.close()


def ask(conn, expr: str, **params):
    return conn.execute(text(f"SELECT {expr}"), params).scalar_one()


# ---------- haversine ---------------------------------------------------------
@pytest.mark.parametrize(
    ("a", "b", "expected_km", "tolerance"),
    [
        ((-23.55, -46.63), (-23.55, -46.63), 0.0, 1e-9),            # same point
        ((0.0, 0.0), (1.0, 0.0), math.pi / 180 * 6371, 1e-6),       # 1° latitude
        ((0.0, 0.0), (0.0, 90.0), math.pi / 2 * 6371, 1e-6),        # quarter equator
        ((-23.5505, -46.6333), (-22.9068, -43.1729), 357.0, 5.0),   # São Paulo-Rio
    ],
)
def test_haversine_km(conn, a, b, expected_km, tolerance):
    km = ask(conn, "haversine_km(:la1, :lo1, :la2, :lo2)",
             la1=a[0], lo1=a[1], la2=b[0], lo2=b[1])
    assert km == pytest.approx(expected_km, abs=tolerance)


def test_haversine_is_symmetric(conn):
    there = ask(conn, "haversine_km(-3.73, -38.52, -30.03, -51.23)")
    back = ask(conn, "haversine_km(-30.03, -51.23, -3.73, -38.52)")
    assert there == pytest.approx(back)


# ---------- delay split -------------------------------------------------------
@pytest.mark.parametrize(
    ("seller_delay", "carrier_overrun", "expected"),
    [
        (5, 2, "Seller (handed over late)"),       # seller late, contributed more
        (2, 5, "Logistics (carrier too slow)"),    # seller late, carrier worse
        (3, 3, "Seller (handed over late)"),       # tie goes to the late seller
        (-2, 6, "Logistics (carrier too slow)"),   # seller early, carrier late
        (0, 4, "Logistics (carrier too slow)"),    # seller exactly on deadline
    ],
)
def test_delay_main_cause(conn, seller_delay, carrier_overrun, expected):
    result = ask(conn, "delay_main_cause(CAST(:s AS numeric), CAST(:c AS numeric))",
                 s=seller_delay, c=carrier_overrun)
    assert result == expected


def test_delay_parts_add_up_to_lateness_on_real_data(conn):
    """seller_delay + carrier_overrun must equal delivered - estimated for every
    late order (allowing 0.02 days for rounding each part to 2 decimals)."""
    worst_gap = ask(conn, """
        MAX(ABS(r.seller_delay_days + r.carrier_overrun_days
                - EXTRACT(EPOCH FROM o.order_delivered_customer_date
                                     - o.order_estimated_delivery_date) / 86400))
        FROM v_order_root_cause r JOIN orders o USING (order_id)
        WHERE r.main_cause IS NOT NULL""")
    assert worst_gap is not None and float(worst_gap) <= 0.02


# ---------- Pareto helper -----------------------------------------------------
def load_root_cause_module():
    spec = importlib.util.spec_from_file_location("root_cause",
                                                  ROOT / "src" / "05_root_cause.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pareto_shares():
    rc = load_root_cause_module()
    sellers = pd.DataFrame({"seller_id": list("abcdefghij"),
                            "orders": [100, 50, 50, 10, 10, 10, 10, 10, 10, 40],
                            "late_orders": [30, 10, 5, 3, 2, 0, 0, 0, 0, 0]})
    pareto = rc.pareto_table(sellers)
    assert list(pareto.seller_id[:3]) == ["a", "b", "c"]   # most late orders first
    late_share, order_share = rc.share_at(pareto, 10)      # top 10% = seller "a"
    assert late_share == pytest.approx(60.0)               # 30 of 50 late orders
    assert order_share == pytest.approx(100 / 300 * 100)   # 100 of 300 orders
    assert pareto.cum_pct_late_orders.iloc[-1] == pytest.approx(100.0)
