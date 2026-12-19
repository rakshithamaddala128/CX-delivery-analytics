"""Phase 1, step 2: data-quality checks on the loaded tables.

Prints a report and saves it to reports/data_quality.md. It only READS data.

Checks: row counts, nulls per column, duplicate keys, orders missing delivery
dates, impossible dates, order status mix, untranslated categories, zip
prefixes with no geolocation, and how many orders our analysis scope keeps.

Run:  .venv\\Scripts\\python src\\02_data_quality.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import PROJECT_ROOT, get_engine  # noqa: E402

REPORT_PATH = PROJECT_ROOT / "reports" / "data_quality.md"
TABLES = ["customers", "sellers", "category_translation", "products", "geolocation",
          "orders", "order_items", "order_payments", "order_reviews"]

# Each check is a fixed SQL query (no user input), so no injection risk.
CHECKS: dict[str, str] = {
    "Order status mix": """
        SELECT order_status, COUNT(*) AS orders,
               ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct
        FROM orders GROUP BY order_status ORDER BY orders DESC""",

    "Orders missing a customer delivery date, by status": """
        SELECT order_status, COUNT(*) AS orders_missing_delivery_date
        FROM orders WHERE order_delivered_customer_date IS NULL
        GROUP BY order_status ORDER BY 2 DESC""",

    "Impossible or suspicious date orders": """
        SELECT 'delivered to customer before purchase' AS problem, COUNT(*) AS orders
          FROM orders WHERE order_delivered_customer_date < order_purchase_timestamp
        UNION ALL
        SELECT 'handed to carrier before purchase', COUNT(*)
          FROM orders WHERE order_delivered_carrier_date < order_purchase_timestamp
        UNION ALL
        SELECT 'delivered to customer before handed to carrier', COUNT(*)
          FROM orders WHERE order_delivered_customer_date < order_delivered_carrier_date
        UNION ALL
        SELECT 'approved before purchase', COUNT(*)
          FROM orders WHERE order_approved_at < order_purchase_timestamp
        UNION ALL
        SELECT 'status delivered but no delivery date', COUNT(*)
          FROM orders WHERE order_status = 'delivered'
                        AND order_delivered_customer_date IS NULL""",

    "Duplicate keys (beyond the primary keys, which the database enforces)": """
        SELECT 'review_id linked to more than one order' AS check_name,
               COUNT(*) AS count
          FROM (SELECT review_id FROM order_reviews
                GROUP BY review_id HAVING COUNT(*) > 1) d
        UNION ALL
        SELECT 'orders with more than one review', COUNT(*)
          FROM (SELECT order_id FROM order_reviews
                GROUP BY order_id HAVING COUNT(*) > 1) d
        UNION ALL
        SELECT 'orders with no review', COUNT(*)
          FROM orders o
          WHERE NOT EXISTS (SELECT 1 FROM order_reviews r WHERE r.order_id = o.order_id)
        UNION ALL
        SELECT 'people (customer_unique_id) with more than one order', COUNT(*)
          FROM (SELECT customer_unique_id FROM customers
                GROUP BY customer_unique_id HAVING COUNT(*) > 1) d
        UNION ALL
        SELECT 'exact duplicate geolocation rows (extra copies)',
               (SELECT COUNT(*) FROM geolocation)
             - (SELECT COUNT(*) FROM (SELECT DISTINCT geolocation_zip_code_prefix,
                    geolocation_lat, geolocation_lng, geolocation_city,
                    geolocation_state FROM geolocation) d)""",

    "Reference gaps": """
        SELECT 'products with no category' AS check_name, COUNT(*) AS count
          FROM products WHERE product_category_name IS NULL
        UNION ALL
        SELECT 'categories with no English translation', COUNT(DISTINCT p.product_category_name)
          FROM products p
          LEFT JOIN category_translation t USING (product_category_name)
          WHERE p.product_category_name IS NOT NULL AND t.product_category_name IS NULL
        UNION ALL
        SELECT 'customer zip prefixes not in geolocation', COUNT(DISTINCT customer_zip_code_prefix)
          FROM customers c
          WHERE NOT EXISTS (SELECT 1 FROM geolocation g
                            WHERE g.geolocation_zip_code_prefix = c.customer_zip_code_prefix)
        UNION ALL
        SELECT 'seller zip prefixes not in geolocation', COUNT(DISTINCT seller_zip_code_prefix)
          FROM sellers s
          WHERE NOT EXISTS (SELECT 1 FROM geolocation g
                            WHERE g.geolocation_zip_code_prefix = s.seller_zip_code_prefix)""",

    "Analysis scope (delivered orders kept for analysis)": """
        SELECT (SELECT COUNT(*) FROM orders) AS all_orders,
               (SELECT COUNT(*) FROM orders WHERE order_status = 'delivered')
                   AS status_delivered,
               (SELECT COUNT(*) FROM v_orders_delivered) AS kept_for_analysis,
               ROUND(100.0 * (SELECT COUNT(*) FROM v_orders_delivered)
                     / (SELECT COUNT(*) FROM orders), 2) AS pct_kept,
               (SELECT MIN(order_purchase_timestamp)::date FROM v_orders_delivered)
                   AS first_purchase,
               (SELECT MAX(order_purchase_timestamp)::date FROM v_orders_delivered)
                   AS last_purchase""",
}


def to_markdown(df: pd.DataFrame) -> str:
    """Minimal DataFrame -> markdown table (avoids an extra dependency)."""
    header = "| " + " | ".join(map(str, df.columns)) + " |"
    divider = "|" + "---|" * len(df.columns)
    rows = ["| " + " | ".join(map(str, row)) + " |" for row in df.itertuples(index=False)]
    return "\n".join([header, divider, *rows])


def row_counts(engine: Engine) -> pd.DataFrame:
    with engine.connect() as conn:
        counts = [(t, conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one())
                  for t in TABLES]  # table names come from the fixed list above
    return pd.DataFrame(counts, columns=["table", "rows"])


def null_counts(engine: Engine) -> pd.DataFrame:
    """Nulls per column, for columns that have any. Column names come from the
    database catalogue and are quoted, never typed in by a user."""
    quote = engine.dialect.identifier_preparer.quote
    cols = pd.read_sql(text("""
        SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = ANY(:tables)
        ORDER BY table_name, ordinal_position"""), engine, params={"tables": TABLES})
    results = []
    with engine.connect() as conn:
        for table, group in cols.groupby("table_name", sort=False):
            exprs = ", ".join(f"COUNT(*) - COUNT({quote(c)})" for c in group.column_name)
            total, *nulls = conn.execute(
                text(f"SELECT COUNT(*), {exprs} FROM {quote(table)}")).one()
            for col, n in zip(group.column_name, nulls, strict=True):
                if n:
                    results.append((table, col, n, round(100 * n / total, 2)))
    return pd.DataFrame(results, columns=["table", "column", "nulls", "pct"])


def main() -> int:
    engine = get_engine()
    sections = [("Row counts", row_counts(engine)),
                ("Null values (columns with at least one null)", null_counts(engine))]
    sections += [(title, pd.read_sql(text(sql), engine)) for title, sql in CHECKS.items()]

    lines = ["# Data-quality report", "",
             "Generated by `src/02_data_quality.py` from the loaded database.", ""]
    for title, df in sections:
        print(f"\n== {title} ==\n{df.to_string(index=False)}")
        lines += [f"## {title}", "", to_markdown(df), ""]

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSaved report to {REPORT_PATH.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
