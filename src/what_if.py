"""Small, tested what-if calculations for Phase 5.

Every projection is simple arithmetic so it can be checked by hand:
    late orders avoided  ->  on-time points gained = avoided / total orders x 100
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def avoided_from_rate_change(orders, current_rate_pct, target_rate_pct):
    """Late orders avoided if a group's late rate fell to a target rate.

    avoided = orders x (current rate - target rate). Groups already at or
    below the target avoid nothing (we never assume they get worse or better).
    Works on single numbers or on pandas Series (one row per seller).
    """
    gap = np.maximum(np.asarray(current_rate_pct, dtype=float) - target_rate_pct, 0)
    return np.asarray(orders, dtype=float) * gap / 100


def points_gained(avoided_late_orders: float, total_orders: int) -> float:
    """On-time rate gain in percentage points."""
    return 100 * avoided_late_orders / total_orders


def late_orders_fixed_by_padding(days_late: pd.Series, pad_days: int) -> int:
    """Late orders that become on time if the estimate is N days later.

    An order 1..N days late would have arrived on or before the new date.
    """
    return int(((days_late > 0) & (days_late <= pad_days)).sum())


def orders_made_late_by_tightening(estimate_error_days: pd.Series, cut_days: int) -> int:
    """Currently on-time orders that become late if the estimate is N days earlier.

    estimate_error_days = estimate - delivery (>= 0 means on time). After a cut
    of N days the error becomes (error - N), which is late when negative, so
    the orders with 0 <= error < N flip to late.
    """
    return int(((estimate_error_days >= 0) & (estimate_error_days < cut_days)).sum())


# ---------- Route-based delivery estimates (action 4) -------------------------

def fit_route_promises(train: pd.DataFrame, quantile: float, min_route_orders: int = 50):
    """Learn a promise (in days) per route and per customer state from history.

    promise = the `quantile` of actual delivery days, rounded UP to whole days.
    E.g. quantile 0.93 -> "93% of past orders on this route arrived within N days".
    Routes with too few past orders fall back to the customer state's value.
    `train` needs columns: route, customer_state, actual_days.
    """
    by_route = train.groupby("route").actual_days.agg(["size", lambda s: s.quantile(quantile)])
    by_route.columns = ["n", "promise"]
    route_promise = np.ceil(by_route.loc[by_route.n >= min_route_orders, "promise"])
    state_promise = np.ceil(train.groupby("customer_state").actual_days.quantile(quantile))
    return route_promise, state_promise


def apply_route_promises(df: pd.DataFrame, route_promise, state_promise) -> pd.Series:
    """New promise per order: route value, else state value, else today's promise."""
    new = df["route"].map(route_promise)
    new = new.fillna(df["customer_state"].map(state_promise))
    return new.fillna(df["promised_days"])


def budget_neutral_quantile(train: pd.DataFrame, grid=None) -> float:
    """Pick the quantile whose new promises, ON THE TRAINING DATA, average the
    same number of days as today's promises. Chosen without looking at test data."""
    grid = np.round(np.arange(0.80, 0.995, 0.01), 2) if grid is None else grid
    target = train["promised_days"].mean()
    gaps = []
    for q in grid:
        rp, sp = fit_route_promises(train, q)
        gaps.append(abs(apply_route_promises(train, rp, sp).mean() - target))
    return float(grid[int(np.argmin(gaps))])
