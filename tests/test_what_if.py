"""Tests for the Phase 5 what-if arithmetic."""

import pandas as pd
import pytest

from what_if import (
    avoided_from_rate_change,
    late_orders_fixed_by_padding,
    orders_made_late_by_tightening,
    points_gained,
)


def test_rate_change_single_group():
    # 1,000 orders at 15% late -> 5% target: 100 late orders avoided.
    assert avoided_from_rate_change(1000, 15.0, 5.0) == pytest.approx(100)


def test_rate_change_never_negative_for_groups_already_better():
    avoided = avoided_from_rate_change(pd.Series([200, 100]), pd.Series([20.0, 3.0]), 5.0)
    assert list(avoided) == pytest.approx([30.0, 0.0])


def test_points_gained():
    assert points_gained(500, 100_000) == pytest.approx(0.5)


def test_padding_fixes_only_orders_within_the_pad():
    days_late = pd.Series([0, 0, 1, 2, 3, 4, 10])   # 0 = on time
    assert late_orders_fixed_by_padding(days_late, 3) == 3   # the 1, 2, 3
    assert late_orders_fixed_by_padding(days_late, 0) == 0


def test_tightening_flips_only_orders_that_arrived_within_the_cut():
    # estimate - delivery: -2 already late, 0 arrived on the day, 9 very early
    errors = pd.Series([-2, 0, 1, 2, 3, 9])
    assert orders_made_late_by_tightening(errors, 3) == 3   # the 0, 1, 2
    assert orders_made_late_by_tightening(errors, 0) == 0


def _history():
    # Route A: 60 orders taking 1..60 days; route B only 10 orders (too few).
    a = pd.DataFrame({"route": "A", "customer_state": "X",
                      "actual_days": range(1, 61), "promised_days": 30})
    b = pd.DataFrame({"route": "B", "customer_state": "X",
                      "actual_days": [5] * 10, "promised_days": 30})
    return pd.concat([a, b], ignore_index=True)


def test_route_promises_use_route_then_state_then_current():
    from what_if import apply_route_promises, fit_route_promises
    route_p, state_p = fit_route_promises(_history(), quantile=0.5, min_route_orders=50)
    assert "B" not in route_p.index                         # too few orders
    new_orders = pd.DataFrame({"route": ["A", "B", "C"], "customer_state": ["X", "X", "Z"],
                               "promised_days": [30, 30, 12]})
    new = apply_route_promises(new_orders, route_p, state_p)
    assert new.iloc[0] == 31     # route A median 30.5 -> rounded up
    assert new.iloc[1] == state_p["X"]                      # falls back to state
    assert new.iloc[2] == 12     # unknown route and state: keep today's promise


def test_budget_neutral_quantile_follows_the_current_promise():
    """Longer promises today -> a higher quantile is needed to keep the same average."""
    from what_if import budget_neutral_quantile
    hist = _history()
    q_short = budget_neutral_quantile(hist.assign(promised_days=45))
    q_long = budget_neutral_quantile(hist.assign(promised_days=58))
    assert 0.80 <= q_short < q_long <= 0.99
