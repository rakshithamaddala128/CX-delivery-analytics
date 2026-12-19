# KPI definitions

All KPIs are computed in PostgreSQL (`sql/03_kpis.sql`) on **delivered orders**
(`v_orders_delivered`: status `delivered`, has delivery and estimate dates, dates
make sense: 96,470 orders). The core rules are SQL functions with unit tests in
`tests/test_kpi_sql.py`, and the headline values were independently re-computed
from the raw CSVs in pandas (exact match).

| KPI | Formula | Filter | Why it matters |
|---|---|---|---|
| **On-time delivery rate** | orders with `delivered date ≤ estimated date` ÷ delivered orders × 100. Dates compared as calendar days (estimates are stored at midnight). | Delivered orders | The promise we make at checkout. Breaking it is the most direct driver of complaints. |
| **Average delivery days** | mean of (delivered timestamp − purchase timestamp) in days, with decimals (36 h = 1.5). Median shown too, because a few very slow orders pull the mean up. | Delivered orders | How long customers actually wait, whatever was promised. |
| **Delivery-estimate accuracy** | mean of (estimated date − delivered date) in whole days. Positive = arrived early. | Delivered orders | Tells us whether estimates are realistic. Large positive values mean the promise is padded. |
| **Over-padded rate** | orders that arrived **more than 7 days early** ÷ delivered orders × 100 | Delivered orders | Padding looks safe, but a long promised wait can cost sales at checkout and hides real speed. |
| **Average review score** | mean of the latest review score (1–5) per order | Delivered orders **with** a review (95,824) | The customer's own verdict on the experience. |
| **Low-rating rate** | orders with latest score 1 or 2 ÷ reviewed orders × 100 | Delivered orders with a review | Unhappy customers are the ones who churn and complain. A rate is easier to act on than a small change in an average. |

## Breakdowns

| View | What it shows | Technique |
|---|---|---|
| `kpi_overall` | One row: every KPI for the whole period | Aggregates; `PERCENTILE_CONT` for the median |
| `kpi_monthly` | Every KPI by purchase month, from 2017-01 (2016 is too sparse) | CTE + `LAG()` window function for month-over-month change, in percentage points |
| `kpi_by_state` | Every KPI by customer state, ranked worst on-time first, plus each state's share of orders | CTE + `RANK()` and `SUM() OVER ()` window functions |
| `kpi_seller_ranking` | Sellers with 30+ delivered orders, ranked worst on-time first, with deciles (1 = worst 10%) | CTE + `RANK()` and `NTILE(10)` |

## Notes and limitations

- **Month = purchase month**, because that's when the promise was made.
- **An order shipped by two sellers counts for both** in the seller ranking (this
  affects few orders). Phase 4 splits delay into seller vs carrier more precisely.
- **Still-open orders are excluded.** About 1–2% of each month's orders were never
  marked delivered (shipped, invoiced, etc.). If many of those are lost parcels, the
  true on-time rate is slightly lower than shown. This applies evenly across
  months, so trends are still comparable.
