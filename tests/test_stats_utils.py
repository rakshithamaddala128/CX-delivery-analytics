"""Tests for the Mann-Whitney effect-size helper."""

import itertools

import numpy as np
import pytest

from stats_utils import compare_groups, effect_size_label


def brute_force_cliffs_delta(a, b):
    """Definition of Cliff's delta: P(a > b) - P(a < b) over all pairs."""
    pairs = list(itertools.product(a, b))
    greater = sum(x > y for x, y in pairs)
    less = sum(x < y for x, y in pairs)
    return (greater - less) / len(pairs)


def test_group_a_always_higher_gives_plus_one():
    res = compare_groups([3, 4, 5], [1, 2])
    assert res.prob_a_higher == 1.0
    assert res.rank_biserial == 1.0
    assert res.size_label == "large"


def test_identical_groups_give_zero_effect():
    res = compare_groups([1, 3, 5, 5], [1, 3, 5, 5])
    assert res.rank_biserial == pytest.approx(0.0)
    assert res.size_label == "negligible"


def test_matches_definition_with_ties():
    rng = np.random.default_rng(42)
    a = rng.integers(1, 6, size=60)   # star ratings, lots of ties
    b = rng.integers(1, 4, size=45)
    res = compare_groups(a, b)
    assert res.rank_biserial == pytest.approx(brute_force_cliffs_delta(a, b))


@pytest.mark.parametrize(
    ("delta", "label"),
    [(0.1, "negligible"), (-0.2, "small"), (0.4, "medium"), (-0.6, "large")],
)
def test_effect_size_labels(delta, label):
    assert effect_size_label(delta) == label
