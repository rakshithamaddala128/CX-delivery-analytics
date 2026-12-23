# Results for my resume

Each bullet is filled with real values from the pipeline, with where each number comes from.
Re-run `python run_all.py` and the source files regenerate with the same numbers.

---

## Bullet 1 – holds as written

> **Late orders averaged 2.27 stars vs 4.29 for on-time orders, and 36.7% of 1-star reviews
> followed a late delivery.**

| Number | Value | Source |
|---|---|---|
| Late orders' average score | 2.271 | view `impact_late_vs_on_time` (`sql/03_kpis.sql` §4a) → `reports/late_impact.md` |
| On-time orders' average score | 4.290 | same |
| Share of 1-star reviews after a late delivery | 36.69% (of 9,353 one-star reviews) | view `impact_low_scores_late_share` (§4c) → `reports/late_impact.md` |
| Scope | 95,824 delivered orders with a review | `kpi_overall.reviewed_orders` |

Also cross-checked independently in pandas from the raw CSVs (exact match).

Optional add-on, if there's room: *"…a large effect (Mann-Whitney rank-biserial r = 0.64)"*
(`src/04_late_impact.py`).

---

## Bullet 2 – the template doesn't hold as worded; honest rewording below

Template: *"Traced [X]% of late orders to [X]% of sellers and [specific routes or regions]."*

**Why not as written:** the obvious version, "73.7% of late orders came from 10% of sellers", is
true but misleading. Those same sellers handle 63.3% of *all* orders, so it mostly reflects their
size. The fair seller comparison (by late *rate*) is real but modest: the worst 10% of sellers
handle 5.1% of orders and 12.7% of late orders. The bigger story is carriers and one route.

**Suggested bullet:**

> **Traced 85% of late orders to carrier delays rather than sellers, and 17.6% to a single route
> (São Paulo → Rio de Janeiro) running at 2.6× the late rate of comparable routes.**

| Number | Value | Source |
|---|---|---|
| Late orders mainly caused by the carrier | 85.0% (5,540 of 6,518) | view `rc_delay_split` (`sql/04_root_cause.sql` §4a) → `reports/root_cause.md` |
| SP → RJ share of late orders | 17.59% (1,147 of 6,521) | view `rc_routes` (§4e); share computed against all late single-seller orders |
| SP → RJ late rate | 14.25% | `rc_routes` / `reports/recommendations.md` §2 |
| Comparable routes (SP sellers, 300–599 km, other states) | 5.43% → ratio 14.25 / 5.43 = 2.6× | `src/06_what_if.py`, `reports/recommendations.md` §2 |
| Scope | 95,195 delivered single-seller orders | `v_order_root_cause` |

**Alternative wording, if you want sellers in it:**

> Showed the worst 10% of sellers caused 2.5× their share of late orders (12.7% of late orders
> from 5.1% of orders), and 85% of all lateness came from carrier delays.

Source: view `rc_seller_concentration`, decile 1 (12.65% / 5.13% = 2.5×), and `rc_delay_split`.

---

## Bullet 3 – holds, if worded as a projection

Template: *"Recommended [actions], projected to lift the on-time rate by [X] points."*

> **Recommended seller SLAs, a São Paulo → Rio carrier review and targeted delivery-estimate
> buffers, projected to lift the on-time rate by 1.7 points (93.2% → 94.9%).**

| Number | Value | Source |
|---|---|---|
| Combined projected gain, actions 1–3 (no double counting) | +1.72 points; 1,634 late orders avoided | `data/processed/what_if_summary.csv`, `reports/recommendations.md` "Combined impact" |
| On-time rate before → after | 93.15% → 94.87% | same (single-seller delivered orders) |
| Individual actions | SLA +0.58, SP → RJ +0.74, +3-day buffer in 11 states +0.61 | same |

**Strong optional add-on:** *"…and validated a route-based delivery-estimate rule on unseen
2018 orders (on-time 92.2% → 93.7%)."* Source: `data/processed/what_if_route_estimates.csv`,
`reports/recommendations.md` §4.

**Say "projected", never "improved".** These are what-if estimates on historical data, not
results that happened. In an interview, explain the assumptions (`reports/recommendations.md`).

---

## Tools / scope bullet

> **Built a reproducible PostgreSQL + Python pipeline (1.55M rows across 9 tables, 58 automated
> tests) with SQL KPIs (CTEs, window functions), statistical testing, logistic regression and a
> 3-page Power BI dashboard (star schema, 12 DAX measures).**

| Number | Value | Source |
|---|---|---|
| Rows loaded | 1,550,922 (99,441 + 3,095 + 71 + 32,951 + 1,000,163 + 99,441 + 112,650 + 103,886 + 99,224) | `reports/data_quality.md` "Row counts" |
| Tests | 58 passing | `pytest` |
| Dashboard | 3 pages, 12 DAX measures; cards match the check values in Power BI Desktop | `powerbi/`, `reports/powerbi_check_values.md` |

---

## Before you use these

- The Power BI dashboard exists and was checked in Power BI Desktop. Be ready to say how it was
  made: generated as a Power BI Project (TMDL + PBIR) by a Python script, validated with
  Microsoft's CLI, then opened and checked in Desktop. Open it once yourself so you can demo it.
- The database really is PostgreSQL (18.7), so "PostgreSQL" on your resume is accurate.
- Keep the dataset credit: Olist, Brazilian E-Commerce Public Dataset (Kaggle), CC BY-NC-SA 4.0.
