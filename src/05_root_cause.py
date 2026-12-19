"""Phase 4: root causes of late delivery.

1. Builds the views in sql/04_root_cause.sql.
2. Saves the root-cause tables (seller vs logistics split, sellers, routes,
   categories, distance) and a Pareto analysis of sellers.
3. Fits a logistic regression of late (yes/no) on distance, seller's past
   late rate, category, customer state and month, and reports odds ratios.
4. Draws 4 charts.

Outputs: data/processed/rc_*.csv, reports/root_cause.md, reports/figures/04_*.png

Run:  .venv\\Scripts\\python src\\05_root_cause.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import statsmodels.formula.api as smf  # noqa: E402
from sqlalchemy import text  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import PROJECT_ROOT, get_engine  # noqa: E402
from stats_utils import compare_groups  # noqa: E402

SQL_FILE = PROJECT_ROOT / "sql" / "04_root_cause.sql"
OUT_DIR = PROJECT_ROOT / "data" / "processed"
FIG_DIR = PROJECT_ROOT / "reports" / "figures"
REPORT_PATH = PROJECT_ROOT / "reports" / "root_cause.md"

# Regression reference levels ("compared with ..."): the largest state, the
# largest category, and a normal month (95.8% on time, close to average).
BASE_STATE, BASE_CATEGORY, BASE_MONTH = "SP", "bed_bath_table", "2017-10"
TOP_CATEGORIES = 15  # the rest are grouped as "other"

BLUE, ORANGE = "#257de0", "#f47230"   # validated default categorical slots 1 and 2
TEXT, TEXT_2, GRID, NEUTRAL = "#191919", "#666666", "#e5e5e5", "#9c9c9c"
plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": TEXT_2,
    "xtick.color": TEXT_2, "ytick.color": TEXT_2, "axes.titlecolor": TEXT,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.spines.top": False,
    "axes.spines.right": False, "figure.dpi": 150,
})

VIEWS = {
    "rc_delay_split": ("Main cause of late orders (seller vs logistics)",
                       "late_orders DESC"),
    "rc_seller_concentration": ("Seller deciles by late rate (sellers with 30+ orders; "
                                "1 = worst 10%)", "decile"),
    "rc_routes": ("Worst routes (seller state -> customer state, 300+ orders), "
                  "top 15 by late orders", "late_orders DESC LIMIT 15"),
    "rc_by_state": ("Late rate by customer state", "late_rate_pct DESC"),
    "rc_by_category": ("Late rate by category (300+ orders)", "late_rate_pct DESC"),
    "rc_by_distance": ("Late rate by seller-to-customer distance", "band_start"),
}


def to_markdown(df: pd.DataFrame) -> str:
    header = "| " + " | ".join(map(str, df.columns)) + " |"
    divider = "|" + "---|" * len(df.columns)
    rows = ["| " + " | ".join(map(str, r)) + " |" for r in df.itertuples(index=False)]
    return "\n".join([header, divider, *rows])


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


def pareto_table(sellers: pd.DataFrame) -> pd.DataFrame:
    """Sellers sorted by number of late orders, with cumulative shares."""
    s = sellers.sort_values(["late_orders", "orders"], ascending=False).reset_index(drop=True)
    s["cum_pct_sellers"] = 100 * (np.arange(len(s)) + 1) / len(s)
    s["cum_pct_late_orders"] = 100 * s["late_orders"].cumsum() / s["late_orders"].sum()
    s["cum_pct_orders"] = 100 * s["orders"].cumsum() / s["orders"].sum()
    return s


def share_at(pareto: pd.DataFrame, pct_sellers: float) -> tuple[float, float]:
    """Cumulative % of late orders and of all orders held by the top X% of sellers."""
    row = pareto[pareto.cum_pct_sellers <= pct_sellers].iloc[-1]
    return float(row.cum_pct_late_orders), float(row.cum_pct_orders)


def fit_logit(df: pd.DataFrame):
    """Logistic regression of late (0/1) on the factors, holding others constant."""
    top = df["category"].value_counts().index[:TOP_CATEGORIES]
    df = df.assign(
        late=df["is_late"].astype(int),
        distance_500km=df["distance_km"].astype(float) / 500,        # per 500 km
        seller_prior_10pts=df["seller_prior_late_rate"].astype(float) * 10,  # per 10 pts
        category_grp=np.where(df["category"].isin(top), df["category"], "other"),
        month=pd.to_datetime(df["purchase_month"]).dt.strftime("%Y-%m"),
    )
    formula = (
        "late ~ distance_500km + seller_prior_10pts"
        f" + C(customer_state, Treatment('{BASE_STATE}'))"
        f" + C(category_grp, Treatment('{BASE_CATEGORY}'))"
        f" + C(month, Treatment('{BASE_MONTH}'))"
    )
    model = smf.logit(formula, data=df).fit(disp=0, maxiter=200)

    ci = model.conf_int()
    table = pd.DataFrame({
        "term": model.params.index,
        "odds_ratio": np.exp(model.params.values),
        "ci_low": np.exp(ci[0].values),
        "ci_high": np.exp(ci[1].values),
        "p_value": model.pvalues.values,
    })
    # Friendly names: "C(customer_state, Treatment('SP'))[T.RJ]" -> "state: RJ"
    table["term"] = (table["term"]
                     .str.replace(r"C\(customer_state.*\[T\.(.*)\]", r"state: \1", regex=True)
                     .str.replace(r"C\(category_grp.*\[T\.(.*)\]", r"category: \1", regex=True)
                     .str.replace(r"C\(month.*\[T\.(.*)\]", r"month: \1", regex=True))
    table = table[table.term != "Intercept"].reset_index(drop=True)

    pred = model.predict(df)
    auc = compare_groups(pred[df.late == 1], pred[df.late == 0]).prob_a_higher
    return model, table, auc, len(df)


def plain_words(row: pd.Series) -> str:
    """Odds ratio in words: 5.5 -> '5.5x the odds', 1.08 -> '8% higher odds'."""
    if row.odds_ratio >= 2:
        return f"{row.odds_ratio:.1f}x the odds of being late"
    change = (row.odds_ratio - 1) * 100
    direction = "higher" if change > 0 else "lower"
    return f"{abs(change):.0f}% {direction} odds of being late"


# ---------- charts -----------------------------------------------------------

def chart_delay_split(split: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 2.6))
    s = split.sort_values("pct_of_late_orders")
    bars = ax.barh(s["main_cause"], s["pct_of_late_orders"], 0.55, color=BLUE, zorder=3)
    for bar, (_, r) in zip(bars, s.iterrows(), strict=True):
        ax.annotate(f"{r.pct_of_late_orders:.1f}%  ({r.late_orders:,} orders)",
                    (bar.get_width(), bar.get_y() + bar.get_height() / 2),
                    xytext=(4, 0), textcoords="offset points", va="center",
                    fontsize=9, color=TEXT)
    ax.set_xlim(0, 125)
    ax.set_xticks(range(0, 101, 20))
    ax.set_xlabel("Share of late orders (%)")
    ax.set_title("Most late orders are a logistics problem")
    ax.xaxis.grid(True, color=GRID, zorder=0)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def chart_pareto(pareto: pd.DataFrame, path: Path) -> None:
    """Pareto curve on ONE axis: cumulative % of late orders vs % of sellers."""
    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    x = np.concatenate([[0], pareto.cum_pct_sellers])
    y = np.concatenate([[0], pareto.cum_pct_late_orders])
    ax.plot([0, 100], [0, 100], color=NEUTRAL, lw=1, ls="--", zorder=2)
    ax.annotate("if late orders were spread evenly", (62, 58), color=TEXT_2, fontsize=8.5,
                rotation=28)
    ax.plot(x, y, color=BLUE, lw=2, zorder=3)
    # Second curve, same axis and unit: the same sellers' share of ALL orders.
    # The gap between the curves is concentration beyond plain volume.
    y_orders = np.concatenate([[0], pareto.cum_pct_orders])
    ax.plot(x, y_orders, color=ORANGE, lw=2, zorder=3)
    # Hand-made legend in empty space (below the curves, right of the labels).
    ax.plot([62, 66], [42, 42], color=BLUE, lw=2)
    ax.annotate("late orders", (67.5, 40.8), color=TEXT, fontsize=9)
    ax.plot([62, 66], [35, 35], color=ORANGE, lw=2)
    ax.annotate("all orders", (67.5, 33.8), color=TEXT, fontsize=9)
    for pct in (10, 20):
        late_share, order_share = share_at(pareto, pct)
        ax.plot([pct], [late_share], "o", ms=7, color=BLUE, mec="white", mew=2, zorder=4)
        ax.annotate(f"top {pct}% of sellers: {late_share:.1f}% of late\n"
                    f"orders, {order_share:.1f}% of all orders",
                    (pct, late_share), xytext=(12, -40 if pct == 10 else -52),
                    textcoords="offset points", fontsize=8.5, color=TEXT)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 102)
    ax.set_xlabel("Sellers, ranked by number of late orders (cumulative %)")
    ax.set_ylabel("Cumulative share held by these sellers (%)")
    ax.set_title("Late orders sit with the biggest sellers - mostly a volume effect")
    ax.grid(True, color=GRID, zorder=0)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def chart_distance(dist: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 4.0))
    bars = ax.bar(dist["distance_band"], dist["late_rate_pct"], 0.6, color=BLUE, zorder=3)
    for bar, (_, r) in zip(bars, dist.iterrows(), strict=True):
        ax.annotate(f"{r.late_rate_pct:.1f}%", (bar.get_x() + bar.get_width() / 2,
                    bar.get_height()), xytext=(0, 3), textcoords="offset points",
                    ha="center", fontsize=9, color=TEXT)
    ax.set_xlabel("Straight-line distance from seller to customer")
    ax.set_ylabel("Late orders (%)")
    ax.set_title("Late rate almost triples from nearby to far-away customers")
    ax.yaxis.grid(True, color=GRID, zorder=0)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def chart_odds(table: pd.DataFrame, path: Path) -> None:
    """Forest plot of selected odds ratios with 95% confidence intervals."""
    fig, ax = plt.subplots(figsize=(7.5, 0.34 * len(table) + 1.4))
    t = table.iloc[::-1].reset_index(drop=True)
    y = np.arange(len(t))
    ax.axvline(1, color=NEUTRAL, lw=1, zorder=1)
    ax.hlines(y, t.ci_low, t.ci_high, color=BLUE, lw=2, zorder=2)
    ax.plot(t.odds_ratio, y, "o", ms=7, color=BLUE, mec="white", mew=2, zorder=3)
    for yi, (_, r) in zip(y, t.iterrows(), strict=True):
        ax.annotate(f"{r.odds_ratio:.2f}", (r.ci_high, yi), xytext=(5, 0),
                    textcoords="offset points", va="center", fontsize=8.5, color=TEXT)
    names = t.term.replace({"distance_500km": "distance (+500 km)",
                            "seller_prior_10pts": "seller's past late rate (+10 pts)"})
    ax.set_yticks(y, names)
    ax.set_xscale("log")
    ticks = [0.5, 1, 2, 3, 4, 6, 8]
    ax.set_xticks(ticks, [f"{v:g}" for v in ticks])
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xlabel("Odds ratio, other factors held constant (log scale; 1 = no effect)")
    ax.set_title("What changes the odds of a late order")
    ax.xaxis.grid(True, color=GRID, zorder=0, which="both")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    engine = get_engine()
    run_sql_file(engine)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    lines = ["# Phase 4 – Root causes of late delivery", "",
             "Generated by `src/05_root_cause.py` from `sql/04_root_cause.sql`.",
             "Scope: delivered single-seller orders (98.7% of delivered orders).", ""]
    tables = {}
    for view, (title, order_by) in VIEWS.items():
        full = pd.read_sql(text(f"SELECT * FROM {view}"), engine)
        full.to_csv(OUT_DIR / f"{view}.csv", index=False)
        shown = pd.read_sql(text(f"SELECT * FROM {view} ORDER BY {order_by}"), engine)
        tables[view] = shown
        print(f"\n== {title} ==\n{shown.to_string(index=False)}")
        lines += [f"## {title}", "", to_markdown(shown), ""]

    # ---- Pareto of sellers ---------------------------------------------------
    sellers = pd.read_sql(text("SELECT * FROM rc_seller_late"), engine)
    pareto = pareto_table(sellers)
    pareto.to_csv(OUT_DIR / "rc_seller_pareto.csv", index=False)
    n_sellers = len(pareto)
    zero_late = int((pareto.late_orders == 0).sum())
    pareto_rows = []
    for pct in (5, 10, 20):
        late_share, order_share = share_at(pareto, pct)
        pareto_rows.append((f"top {pct}%", round(n_sellers * pct / 100),
                            round(late_share, 2), round(order_share, 2)))
    pareto_df = pd.DataFrame(pareto_rows, columns=["sellers (by late orders)", "count",
                                                   "pct_of_late_orders", "pct_of_all_orders"])
    print(f"\n== Pareto ({n_sellers} sellers, {zero_late} with zero late orders) ==")
    print(pareto_df.to_string(index=False))
    lines += ["## Pareto: sellers ranked by number of late orders", "",
              f"{n_sellers:,} sellers; {zero_late:,} of them had no late orders.", "",
              to_markdown(pareto_df), ""]

    # Seller-caused share for the worst 10% (by rate, 30+ orders) vs the rest.
    worst = pd.read_sql(text("""
        WITH e AS (SELECT *, NTILE(10) OVER (ORDER BY late_rate_pct DESC, orders DESC) d
                   FROM rc_seller_late WHERE orders >= 30)
        SELECT CASE WHEN e.d = 1 THEN 'Worst 10% of sellers' ELSE 'Other sellers (30+ orders)'
               END AS seller_group,
               COUNT(*) FILTER (WHERE r.main_cause IS NOT NULL) AS late_orders_with_split,
               ROUND(100 * AVG((r.main_cause LIKE 'Seller%')::int)
                     FILTER (WHERE r.main_cause IS NOT NULL), 2) AS pct_seller_caused
        FROM e JOIN v_order_root_cause r USING (seller_id)
        GROUP BY 1 ORDER BY 1 DESC"""), engine)
    print(f"\n== Who caused the worst sellers' late orders? ==\n{worst.to_string(index=False)}")
    lines += ["## Cause of late orders: worst 10% of sellers vs the rest", "",
              to_markdown(worst), ""]

    # ---- Logistic regression ---------------------------------------------------
    data = pd.read_sql(text("""
        SELECT is_late, distance_km, seller_prior_late_rate, category, customer_state,
               purchase_month
        FROM v_order_root_cause
        WHERE distance_km IS NOT NULL AND purchase_month >= DATE '2017-01-01'"""), engine)
    model, odds, auc, n = fit_logit(data)
    odds.to_csv(OUT_DIR / "rc_logit_odds_ratios.csv", index=False)

    key = odds[odds.term.isin(["distance_500km", "seller_prior_10pts"])
               | (odds.term.str.startswith(("state:", "month:", "category:"))
                  & (odds.p_value < 0.05))].copy()
    # Keep the chart readable: both numeric factors + strongest significant others.
    chart_terms = pd.concat([
        key[~key.term.str.contains(":")],
        key[key.term.str.startswith("state:")].nlargest(6, "odds_ratio"),
        key[key.term.str.startswith("month:")].nlargest(3, "odds_ratio"),
        key[key.term.str.startswith("category:")].nlargest(3, "odds_ratio"),
    ])
    chart_terms["meaning"] = chart_terms.apply(plain_words, axis=1)
    shown = chart_terms[["term", "odds_ratio", "ci_low", "ci_high", "p_value", "meaning"]]
    shown = shown.round({"odds_ratio": 3, "ci_low": 3, "ci_high": 3})
    shown["p_value"] = shown["p_value"].map(lambda p: f"{p:.2g}")
    fit_md = [
        "## Logistic regression: late (yes/no)", "",
        f"Orders: {n:,} (single-seller, with distance, purchased 2017-01 onwards). "
        f"Reference levels: state {BASE_STATE}, category {BASE_CATEGORY}, "
        f"month {BASE_MONTH}. Categories outside the top {TOP_CATEGORIES} are 'other'.", "",
        f"Fit: McFadden pseudo R² = {model.prsquared:.3f}; "
        f"AUC = {auc:.3f} (0.5 = guessing, 1 = perfect).", "",
        "Selected odds ratios (all terms in data/processed/rc_logit_odds_ratios.csv):", "",
        to_markdown(shown), "",
    ]
    print("\n" + "\n".join(fit_md))
    lines += fit_md

    # ---- Charts -----------------------------------------------------------------
    chart_delay_split(tables["rc_delay_split"], FIG_DIR / "04_delay_split.png")
    chart_pareto(pareto, FIG_DIR / "04_pareto_sellers.png")
    chart_distance(tables["rc_by_distance"], FIG_DIR / "04_late_by_distance.png")
    chart_odds(chart_terms, FIG_DIR / "04_odds_ratios.png")
    lines += ["## Charts", ""] + [f"![](figures/04_{n}.png)\n" for n in
                                  ("delay_split", "pareto_sellers", "late_by_distance",
                                   "odds_ratios")]

    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved {REPORT_PATH.relative_to(PROJECT_ROOT)} and 4 charts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
