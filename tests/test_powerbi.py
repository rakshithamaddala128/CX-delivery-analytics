"""Tests for the Power BI export's star-schema checks (no database needed)."""

import importlib.util
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


def load_export_module():
    spec = importlib.util.spec_from_file_location("export_powerbi",
                                                  ROOT / "src" / "07_export_powerbi.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def good_tables():
    return {
        "fact_orders": pd.DataFrame({
            "order_id": ["o1", "o2"], "purchase_date": ["2018-01-01", "2018-01-02"],
            "customer_state": ["SP", "RJ"], "seller_id": ["s1", "s1"],
            "category": ["toys", "toys"]}),
        "dim_date": pd.DataFrame({"date": ["2018-01-01", "2018-01-02"]}),
        "dim_customer_state": pd.DataFrame({"customer_state": ["SP", "RJ", "MG"]}),
        "dim_seller": pd.DataFrame({"seller_id": ["s1", "s2"]}),
        "dim_category": pd.DataFrame({"category": ["toys"]}),
    }


def test_sound_model_has_no_problems():
    assert load_export_module().check_model(good_tables()) == []


def test_detects_duplicate_orders_missing_keys_and_non_unique_dims():
    export = load_export_module()
    t = good_tables()
    t["fact_orders"].loc[1, "order_id"] = "o1"                 # duplicate fact row
    t["fact_orders"].loc[1, "customer_state"] = "BA"           # not in dimension
    t["dim_seller"] = pd.DataFrame({"seller_id": ["s1", "s1"]})  # duplicate key
    problems = export.check_model(t)
    assert any("duplicate order_id" in p for p in problems)
    assert any("customer_state values missing" in p for p in problems)
    assert any("dim_seller.seller_id is not unique" in p for p in problems)
