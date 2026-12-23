# Data decisions log

Every number here comes from `src/02_data_quality.py` (see `reports/data_quality.md`)
or a follow-up query run on 2026-12-19.

## Phase 1 – scope and cleaning

| # | Finding | Decision | Why |
|---|---|---|---|
| 1 | 97.02% of orders (96,478 of 99,441) have status `delivered`; the rest are shipped, canceled, unavailable, invoiced, processing, created, approved | Analyse delivered orders only (`v_orders_delivered`) | Delivery KPIs (on time? how many days?) only exist for parcels that arrived. Including in-transit or canceled orders would mix "not yet known" with "late". |
| 2 | 8 orders say `delivered` but have no delivery date | Excluded (96,470 orders kept, 97.01%) | Can't measure delivery time without a date. |
| 3 | 0 orders delivered before purchase | Nothing to drop | Check kept in the view as a safeguard. |
| 4 | Inside scope: 165 orders handed to carrier *before* purchase, 23 delivered to customer *before* the carrier pickup, 1 with no carrier date | Keep for customer-facing KPIs; exclude from the Phase 4 seller-vs-logistics split | The customer dates look fine, but the carrier date is clearly wrong for these, so splitting their delay would be unreliable. |
| 5 | Purchases run 2016-09-15 to 2018-08-29, but 2016 has only 267 delivered orders (Sep 1, Oct 265, Nov 0, Dec 1) | Monthly trends start at 2017-01 | Months with 1 order produce meaningless rates. |
| 6 | 525 in-scope orders have more than one review; 646 have none | Phase 3 uses the latest review per order; orders without a review are left out of review KPIs only | One score per order avoids double counting. |
| 7 | 789 `review_id`s are linked to more than one order | Key on (review_id, order_id) | review_id alone is not unique in this dataset. |
| 8 | 610 products have no category; 2 categories (`pc_gamer`, `portateis_cozinha_e_preparadores_de_alimentos`) have no English name | Label missing as `unknown`; translate the 2 by hand in Phase 2 | Keeps every order in category analysis. |
| 9 | 261,831 exact duplicate geolocation rows; 157 customer and 7 seller zip prefixes have no geolocation | Average lat/lng per zip prefix (Phase 4); orders with an unknown zip are left out of distance analysis only | Duplicates don't change an average; missing zips can't be located. |
| 10 | 2,997 people (`customer_unique_id`) placed more than one order; `customer_id` is one per order | Use `customer_unique_id` for anything about people | Otherwise one repeat buyer counts as several customers. |

## Phase 3 – late delivery vs satisfaction

| # | Finding | Decision | Why |
|---|---|---|---|
| 11 | Review scores are ordinal (1–5) and heavily skewed (62% of on-time orders give 5) | Mann-Whitney U test + rank-biserial effect size, not a t-test | A t-test compares means and assumes equal gaps between scores; Mann-Whitney only uses order (rank). |
| 12 | p-value underflows to 0 (n = 95,824) | Report "< 1e-300" and lead with the **effect size** (0.638, large) | With this many orders almost any difference is "significant"; effect size says how big it is. |
| 13 | 74.44% of late-order reviews were written **before** the parcel arrived (avg 1.840 stars); late orders reviewed after arrival average 3.527 vs 4.291 for on-time | Report both numbers; don't claim all the damage is "lateness" alone | Much of the harm is the *waiting without the parcel*, which points to proactive delay messages and realistic estimates, not only faster shipping. |
| 14 | 15+ days late (1.723) scores slightly above 8–14 days late (1.671) | Describe as "drops steeply for the first week, then bottoms out" | Don't claim a strict "later = lower" pattern the data doesn't show. |

## Phase 4 – root causes

| # | Finding | Decision | Why |
|---|---|---|---|
| 15 | 1,275 delivered orders (1.3%) have items from more than one seller | Root-cause analysis uses single-seller orders (95,195) | With two sellers we can't tell whose handover caused a delay. |
| 16 | Late = seller delay + carrier overrun, exactly (tested on every late order) | Main cause = the bigger part; "seller" only if the seller actually missed the shipping deadline. Deadline = latest `shipping_limit_date` in the order | A clean, testable split that never blames a seller who shipped on time. |
| 17 | 42 geolocation points lie outside Brazil | Dropped before averaging lat/lng per zip prefix | Bad coordinates would distort distances. |
| 18 | Top 10% of sellers by late-order count hold 73.69% of late orders but also 63.29% of all orders | Report concentration *against volume*; for "worst sellers" use late **rate** (30+ orders): worst 10% = 62 sellers, 5.13% of orders, 12.65% of late orders | A plain Pareto mostly shows who is big, not who is bad. |
| 19 | Seller's past late rate could leak the outcome | Computed only from the seller's *earlier* orders, shrunk toward the average with 10 pseudo-orders | The model must not see the order it predicts; shrinkage stops "1 late out of 2 = 50%". |
| 20 | Distance's odds ratio is small (1.08 per 500 km) once state is in the model, although late rate rises 4.50% → 12.09% across distance bands | Explain as: distance matters, but mostly through *where* the customer is (state) | State and distance overlap strongly; the model splits their shared effect. |
| 21 | Regression baselines | State SP, category bed_bath_table, month 2017-10; top 15 categories, rest "other"; orders from 2017-01 | Largest groups and a normal month make odds ratios easy to read. |

## Phase 5 – recommendations

| # | Finding | Decision | Why |
|---|---|---|---|
| 22 | First padding rule ("pad by the median delay" = 8 days) would raise promises in 11 states from 28.7 to 36.7 days | Changed to ~10% of the current promise (3 days); the 8-day row stays in the report | A business-cost judgement, made openly; the change *lowers* the projected gain (+1.50 → +0.61 pts), so it isn't result-shopping. |
| 23 | A flat cut in early-arriving states fails (1/2/3 days → 730/1,620/2,603 orders made late) | Replaced "tighten estimates" with route-based estimates | The buffer is misallocated, not simply too large. |
| 24 | Route-based rule needs a strictness level | Chosen on 2017 data only (keep 2017 average promise equal: 94%), tested on 2018 | Avoids tuning on the test set. On 2018: on-time 92.17% → 93.72%, promise 23.4 → 24.5 days; reported as is. |
| 25 | Actions overlap (e.g. a worst seller shipping SP → RJ) | Combined impact = expected value per late order (padding fixes → 0; seller and route reductions multiply) | Prevents double counting. |
| 26 | Review gain depends on lateness *causing* low scores | Shown only for actions 1–2, labelled an upper bound (+0.025 stars) | Phase 3 shows association, not proof of cause. |

## Phase 6 – Power BI handoff

| # | Finding | Decision | Why |
|---|---|---|---|
| 27 | Dashboard should match the headline KPIs | fact_orders = all 96,470 delivered orders (not only single-seller) | Cards then equal Phase 2 numbers exactly; root-cause columns are blank for multi-seller orders. |
| 28 | Fact needs exactly one seller and category per order | Use the most expensive item's seller/category (same rule as Phase 4) | Keeps the star schema many-to-one. |
| 29 | Power BI's classic Map/Filled map visuals are scheduled for deprecation (Microsoft docs, Dec 2026) | Guide uses Azure Maps; dim_customer_state carries lat/long as a fallback | Avoids building on a visual that's being retired. |
| 30 | Whole-number columns with blanks exported as 4.0 | Export as nullable integers; add sort-order columns for bins | Correct types and label order on import. |
| 31 | Dashboard had to be built without Power BI Desktop on this machine | Generate a Power BI Project (TMDL + PBIR) from `scripts/build_powerbi_project.py`; shell from Microsoft's CLI `scaffold`; validate with its `validate` | Reproducible, reviewable in git; must still be opened once in Desktop to confirm rendering. |
| 32 | Power Query needs an absolute CSV folder path | `DataFolder` parameter with a placeholder value in git | Keeps the Windows user name out of the public repo; one setting to change after opening. |
| 33 | Azure Maps needs a work/school Power BI sign-in; personal accounts can't sign in | Page 2 uses a bar chart of all 27 states ranked by late rate instead of a map | Works for everyone who opens the file; ranks states more precisely than bubble sizes. |
