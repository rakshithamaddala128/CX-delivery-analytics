"""Tests for Phase 1 helpers that don't need a database."""

import importlib.util
from pathlib import Path

import pytest

from db import ConfigError, read_db_settings

ROOT = Path(__file__).resolve().parent.parent
GOOD_ENV = {"PGHOST": "localhost", "PGPORT": "5432", "PGDATABASE": "olist",
            "PGUSER": "olist_app", "PGPASSWORD": "s3cret-value"}


def load_loader_module():
    """src/01_load_to_db.py starts with a digit, so import it by path."""
    spec = importlib.util.spec_from_file_location("load_to_db", ROOT / "src" / "01_load_to_db.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_settings_ok():
    assert read_db_settings(GOOD_ENV)["PGDATABASE"] == "olist"


def test_missing_setting_names_variable_but_not_values():
    env = {**GOOD_ENV, "PGUSER": ""}
    del env["PGHOST"]
    with pytest.raises(ConfigError) as err:
        read_db_settings(env)
    message = str(err.value)
    assert "PGHOST" in message and "PGUSER" in message
    assert "s3cret-value" not in message  # never leak the password


def test_bad_port_rejected():
    with pytest.raises(ConfigError):
        read_db_settings({**GOOD_ENV, "PGPORT": "abc"})


def test_load_file_maps_all_nine_csvs_to_copy_statements():
    loader = load_loader_module()
    plan = loader.parse_load_file((ROOT / "sql" / "02_load.sql").read_text(encoding="utf-8"))
    names = [name for name, _ in plan]
    assert len(plan) == 9 and len(set(names)) == 9
    assert all(sql.upper().startswith("COPY") for _, sql in plan)
    # Parents must load before children (foreign keys).
    assert names.index("olist_orders_dataset.csv") < names.index("olist_order_items_dataset.csv")
    assert names.index("olist_customers_dataset.csv") < names.index("olist_orders_dataset.csv")
