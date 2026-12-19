"""Small, tested statistics helpers used by the analysis scripts."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.stats import mannwhitneyu


@dataclass
class MannWhitneyResult:
    n_a: int
    n_b: int
    u: float               # U statistic for group A
    p_value: float
    prob_a_higher: float   # P(random A > random B), ties count half
    rank_biserial: float   # effect size from -1 to +1 (= Cliff's delta)
    size_label: str        # negligible / small / medium / large


def effect_size_label(delta: float) -> str:
    """Romano et al. (2006) thresholds for Cliff's delta, widely used."""
    d = abs(delta)
    if d < 0.147:
        return "negligible"
    if d < 0.33:
        return "small"
    if d < 0.474:
        return "medium"
    return "large"


def compare_groups(a, b) -> MannWhitneyResult:
    """Mann-Whitney U test (two-sided) of group A vs group B, with effect size.

    Mann-Whitney asks: if you pick one order from each group at random, is one
    group's score usually higher? It uses ranks, not averages, so it suits
    1-5 star ratings, where "5 minus 4" isn't necessarily the same gap as
    "2 minus 1".

    prob_a_higher = U / (n_a * n_b): the share of all (A, B) pairs where A's
    score is higher, counting ties as half. 0.5 means no difference.
    rank_biserial = 2 * prob_a_higher - 1, from -1 (B always higher) to +1
    (A always higher).
    """
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    u, p = mannwhitneyu(a, b, alternative="two-sided")
    prob = float(u) / (len(a) * len(b))
    delta = 2 * prob - 1
    return MannWhitneyResult(len(a), len(b), float(u), float(p), prob, delta,
                             effect_size_label(delta))
