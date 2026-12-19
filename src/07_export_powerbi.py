"""Phase 6: export the star schema for Power BI.

1. Builds the views in sql/05_powerbi.sql.
2. Writes one CSV per table to data/powerbi/ (UTF-8 with BOM so accents in
   state names import correctly; dot as decimal separator).
3. Re-computes the headline KPIs FROM THE CSVs and saves them as check values,
   so you can confirm your DAX measures give the same numbers.

Run:  .venv\\Scripts\\python src\\07_export_powerbi.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import PROJECT_ROOT, get_engine  # noqa: E402

SQL_FILE = PROJECT_ROOT / "sql" / "05_powerbi.sql"
OUT_DIR = PROJECT_ROOT / "data" / "powerbi"
CHECK_PATH = PROJECT_ROOT / "reports" / "powerbi_check_values.md"

TABLES = {  # CSV name -> view (fixed strings, no user input)
    "fact_orders": "pbi_fact_orders",
    "dim_date": "pbi_dim_date",
    "dim_customer_state": "pbi_dim_customer_state",
    "dim_seller": "pbi_dim_seller",
    "dim_category": "pbi_dim_category",
}
INTEGER_WITH_BLANKS = {"review_score", "is_low_rating", "late_decile"}
DISTANCE_BAND_ORDER = ["0-99 km", "100-299 km", "300-599 km", "600-999 km",
                       "1,000-1,999 km", "2,000+ km"]
# (fact column, dimension, dimension key) – every fact key must exist in its dim.
RELATIONSHIPS = [
    ("purchase_date", "dim_date", "date"),
    ("customer_state", "dim_customer_state", "customer_state"),
    ("seller_id", "dim_seller", "seller_id"),
    ("category", "dim_category", "category"),
]


def run_sql_file(engine) -> None:
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            cur.execute(SQL_FILE.read_text(encoding="utf-8"))
        raw.commit()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()


def check_model(tables: dict[str, pd.DataFrame]) -> list[str]:
    """Return a list of problems (empty = the star schema is sound)."""
    problems = []
    fact = tables["fact_orders"]
    if fact.order_id.duplicated().any():
        problems.append("fact_orders has duplicate order_id values")
    for col, dim, key in RELATIONSHIPS:
        d = tables[dim]
        if d[key].duplicated().any():
            problems.append(f"{dim}.{key} is not unique")
        missing = set(fact[col].dropna().astype(str)) - set(d[key].astype(str))
        if missing:
            problems.append(f"{len(missing)} fact_orders.{col} values missing from {dim}")
        if fact[col].isna().any():
            problems.append(f"fact_orders.{col} has blanks")
    return problems


def check_values(fact: pd.DataFrame) -> pd.DataFrame:
    """Headline KPIs computed directly from the exported fact table."""
    rj = fact[fact.customer_state == "RJ"]
    reviewed = fact.review_score.notna().sum()
    with_cause = fact.main_cause.notna().sum()
    logistics = fact.main_cause.str.startswith("Logistics").sum()
    rows = [
        ("Delivered Orders", f"{len(fact):,}"),
        ("Late Orders", f"{int(fact.is_late.sum()):,}"),
        ("On-Time Rate", f"{100 * fact.is_on_time.mean():.2f}%"),
        ("Avg Delivery Days", f"{fact.delivery_days.mean():.2f}"),
        ("Reviewed Orders", f"{int(fact.review_score.notna().sum()):,}"),
        ("Avg Review Score", f"{fact.review_score.mean():.3f}"),
        ("Low-Rating Rate", f"{100 * fact.is_low_rating.sum() / reviewed:.2f}%"),
        ("Early 7+ Days Rate", f"{100 * (fact.estimate_error_days > 7).mean():.2f}%"),
        ("On-Time Rate, customer state RJ", f"{100 * rj.is_on_time.mean():.2f}%"),
        ("Logistics-Caused % (of late orders with a cause)",
         f"{100 * logistics / with_cause:.2f}%"),
    ]
    return pd.DataFrame(rows, columns=["Measure (no filters)", "Expected value"])


def main() -> int:
    engine = get_engine()
    run_sql_file(engine)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    tables = {}
    for name, view in TABLES.items():
        df = pd.read_sql(text(f"SELECT * FROM {view}"), engine)
        # Whole numbers with blanks come back as floats (4.0); "Int64" keeps
        # them as integers with blanks, so Power BI types them correctly.
        for col in INTEGER_WITH_BLANKS.intersection(df.columns):
            df[col] = df[col].astype("Int64")
        if "distance_band" in df.columns:   # sort column so bands appear in order
            order = {band: i + 1 for i, band in enumerate(DISTANCE_BAND_ORDER)}
            pos = df.columns.get_loc("distance_band") + 1
            df.insert(pos, "distance_band_order", df["distance_band"].map(order).astype("Int64"))
        df.to_csv(OUT_DIR / f"{name}.csv", index=False, encoding="utf-8-sig")
        tables[name] = df
        print(f"  {name:<20} {len(df):>7,} rows x {df.shape[1]} columns")

    problems = check_model(tables)
    if problems:
        print("Model problems:\n  " + "\n  ".join(problems))
        return 1
    print("Star schema check passed: unique keys, every fact key found in its dimension.")

    checks = check_values(tables["fact_orders"])
    header = "| " + " | ".join(checks.columns) + " |\n|---|---|\n"
    body = "\n".join(f"| {a} | {b} |" for a, b in checks.itertuples(index=False))
    CHECK_PATH.write_text(
        "# Power BI check values\n\nGenerated by `src/07_export_powerbi.py` from "
        "`data/powerbi/fact_orders.csv`. With no filters applied, your DAX measures "
        "should show exactly these numbers.\n\n" + header + body + "\n", encoding="utf-8")
    print(checks.to_string(index=False))
    print(f"Saved {CHECK_PATH.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
