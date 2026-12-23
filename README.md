# Customer Experience & Delivery Analytics (Olist, Brazil)

[![CI](https://github.com/rakshithamaddala128/CX-delivery-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/rakshithamaddala128/CX-delivery-analytics/actions/workflows/ci.yml)

How does delivery performance drive customer satisfaction on a Brazilian e-commerce
marketplace, what causes late deliveries, and what should operations do about it?

**Stack:** PostgreSQL 18 · SQL (CTEs, window functions) · Python (pandas, SciPy, statsmodels,
matplotlib) · pytest · Power BI (star schema, DAX, 3-page dashboard)

## Key findings

On 96,470 delivered orders (Sep 2016 – Aug 2018):

1. **Late delivery badly hurts reviews.** Late orders average **2.27 stars vs 4.29** for on-time
   orders, and **36.7% of all 1-star reviews follow a late delivery** (late orders are only 6.7%
   of reviewed orders). Mann-Whitney U test: rank-biserial effect size **0.64 (large)**.
2. **Most of the damage happens while customers wait.** 74% of late-order reviews are written
   *before* the parcel arrives (1.84 stars); late orders reviewed after arrival score 3.53.
3. **Estimates are padded but misallocated.** 93.2% of orders arrive on time, yet 73.9% arrive more
   than a week early, while the north-east (e.g. Alagoas 78.6% on time) misses often.
4. **Lateness is mainly a carrier problem: 85% of late orders** are mainly a carrier delay; 15%
   are mainly a seller handing the parcel over late.
5. **One route stands out:** São Paulo → Rio de Janeiro holds **17.6% of all late orders**,
   late 14.3% of the time vs 5.4% for comparable São Paulo routes.
6. **Seller history predicts lateness:** each +10 points of a seller's past late rate means
   **1.87× the odds** of a late order (logistic regression, other factors held constant).
   The worst 10% of sellers (by late rate) handle 5.1% of orders but 12.7% of late orders.

| | |
|---|---|
| ![](reports/figures/03_score_by_days_late.png) | ![](reports/figures/04_delay_split.png) |
| ![](reports/figures/04_late_by_distance.png) | ![](reports/figures/04_odds_ratios.png) |

## Power BI dashboard

A 3-page dashboard ([powerbi/](powerbi/), opened and checked in Power BI Desktop; every card
matches the verified numbers). How to open it: [POWERBI_GUIDE.md](POWERBI_GUIDE.md).

![Overview page](reports/figures/06_dashboard_overview.png)
![Where page](reports/figures/06_dashboard_where.png)
![Why page](reports/figures/06_dashboard_why.png)

## Recommendations (projected impact)

| Action | Projected on-time gain |
|---|---|
| 1. Seller SLA for the worst 10% of sellers (reach the median late rate) | +0.58 pts |
| 2. Carrier review for São Paulo → Rio (reach the benchmark route) | +0.74 pts |
| 3. +3 days on estimates in the 11 most-missed states, plus delay alerts | +0.61 pts |
| **Actions 1–3 combined (no double counting)** | **+1.72 pts (93.15% → 94.87%)** |
| 4. Route-based delivery estimates, tested on unseen 2018 orders | on-time 92.17% → 93.72% |

Single-seller orders (98.7% of delivered orders). Projections are what-if arithmetic with stated
assumptions, not forecasts; each action should be piloted first. Details and arithmetic:
[reports/recommendations.md](reports/recommendations.md).

## Approach

| Phase | What | Output |
|---|---|---|
| 1. Load & model | 9 CSVs → PostgreSQL with primary/foreign keys; data-quality checks; scope = delivered orders | `sql/01_schema.sql`, `sql/02_load.sql`, [reports/data_quality.md](reports/data_quality.md) |
| 2. KPIs in SQL | On-time rate, delivery days, estimate accuracy, review score, low-rating rate; monthly and by state | `sql/03_kpis.sql`, [docs/KPI_DEFINITIONS.md](docs/KPI_DEFINITIONS.md) |
| 3. Impact on satisfaction | Late vs on-time scores, days-late bins, Mann-Whitney U + effect size | [reports/late_impact.md](reports/late_impact.md) |
| 4. Root causes | Seller-vs-carrier delay split, routes, haversine distance, Pareto, logistic regression | `sql/04_root_cause.sql`, [reports/root_cause.md](reports/root_cause.md) |
| 5. Recommendations | What-if projections with arithmetic and assumptions; out-of-sample test | [reports/recommendations.md](reports/recommendations.md) |
| 6. Power BI dashboard | Star schema CSVs + ready-made Power BI Project (3 pages, 12 DAX measures) | `sql/05_powerbi.sql`, [powerbi/](powerbi/), [POWERBI_GUIDE.md](POWERBI_GUIDE.md) |
| 7. Write-up | Story notebook, learning notes, resume results | [notebooks/analysis.ipynb](notebooks/analysis.ipynb), [LEARNING.md](LEARNING.md), [RESULTS_FOR_RESUME.md](RESULTS_FOR_RESUME.md) |

Every judgement call (scope, exclusions, rule changes) is logged with its reason in
[docs/DECISIONS.md](docs/DECISIONS.md).

## How the numbers were checked

- **52 pytest tests**: the on-time flag, delivery days, the haversine function, the seller/carrier
  delay split (including that the two parts add up exactly on every real late order), the
  effect-size formula, the what-if arithmetic and the Power BI star schema.
- Headline KPIs, Phase 3 and Phase 4 figures were **re-computed independently in pandas** from the
  raw CSVs, and matched exactly.
- The route-based estimate rule was learned on 2017 and **tested on 2018 orders it never saw**.

## Limitations

- **Correlation, not proof of cause.** Late orders differ in other ways, such as region. The
  regression controls for several factors, but not all of them.
- **Orders never delivered are excluded** (about 1–2% a month). If many were lost parcels, the
  true on-time rate is slightly lower.
- **Projections assume targets are reached.** Changing estimates affects sales in ways this
  data can't show; A/B test first.
- **2016 is sparse,** so monthly trends start in 2017.
- **Root-cause analysis uses single-seller orders,** because with two sellers the blame for a
  delay is unclear.

## How to run

**Needs:** Windows/macOS/Linux, Python 3.12, PostgreSQL 15+ (uses `COPY ... HEADER MATCH`).

```bash
# 1. Python environment
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

# 2. Data: download "Brazilian E-Commerce Public Dataset by Olist" from Kaggle
#    and unzip the 9 CSVs into data/raw/

# 3. Database: creates a limited user + database and writes .env
#    (asks for the postgres password; never stored)
python scripts/setup_local_db.py

# 4. Run everything (about 4 minutes): load, checks, KPIs, analysis, what-if, Power BI export
python run_all.py

# 5. Tests and lint
pytest
ruff check .

# 6. Optional: re-run the story notebook
jupyter nbconvert --to notebook --execute --inplace notebooks/analysis.ipynb
```

**Secret scanning:** install gitleaks (`winget install --id Gitleaks.Gitleaks`) and the hook
`cp scripts/pre-commit-gitleaks.sh .git/hooks/pre-commit`; every commit is then scanned.

**CI:** every push runs [.github/workflows/ci.yml](.github/workflows/ci.yml): ruff, the tests
that don't need a database (database tests skip there), pip-audit and a gitleaks scan of the
full history.

**Environment variables** (in `.env`, git-ignored; see `.env.example`): `PGHOST`, `PGPORT`,
`PGDATABASE`, `PGUSER`, `PGPASSWORD`. The pipeline connects as a least-privilege user
(`olist_app`), never as the `postgres` superuser, and never prints the password.

## Project structure

```
sql/        01_schema · 02_load · 03_kpis · 04_root_cause · 05_powerbi
src/        01_load_to_db · 02_data_quality · 03_kpis · 04_late_impact · 05_root_cause ·
            06_what_if · 07_export_powerbi  (+ db.py, stats_utils.py, what_if.py helpers)
tests/      pytest tests
notebooks/  analysis.ipynb – the story, reading results from the database
reports/    generated reports and figures
docs/       KPI definitions, decision log, production-readiness checklist
data/       raw/ processed/ powerbi/  (git-ignored)
powerbi/    CX_Delivery.pbip: Power BI Project (TMDL model + PBIR report), built by
            scripts/build_powerbi_project.py; open it in Power BI Desktop (see POWERBI_GUIDE.md)
```

## Data & licence

Olist, *Brazilian E-Commerce Public Dataset*, Kaggle, licensed **CC BY-NC-SA 4.0**
(non-commercial; attribution required; share-alike). The raw data is not included in this
repository. This is a non-commercial portfolio project.
