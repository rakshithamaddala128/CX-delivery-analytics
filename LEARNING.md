# Learning notes – what I did, why, and how to explain it

## The project in one paragraph

I took 99,441 orders from Olist, a Brazilian marketplace, loaded them into PostgreSQL, and
asked three questions: *Are we delivering on time? Does lateness hurt reviews? Why are
orders late?* On-time delivery looks good (93.2%), but late orders score 2.27 stars against
4.29, and 85% of lateness happens with the carrier, not the seller. One route, São Paulo → Rio,
holds 17.6% of all late orders. I recommended seller SLAs, a carrier review for Rio, and
smarter delivery estimates, projected at about +1.7 on-time points.

---

## Each phase, simply

**Phase 1 – Load and model.** I created one table per CSV with **primary keys** (a column
that identifies each row uniquely) and **foreign keys** (rules like "every order item must
point to a real order"). PostgreSQL checked those rules while loading, so broken links were
impossible. I then checked data quality: nulls, duplicates, odd dates and the status mix.
I kept only **delivered** orders (96,470, 97.0%), because "on time?" only has an answer once
the parcel has arrived.

**Phase 2 – KPIs in SQL.** I wrote the core rules once, as small SQL functions (on time,
delivery days, estimate error, days late), then built views for the overall, monthly and
per-state KPIs and a seller ranking. I checked every headline KPI by re-computing it in pandas.

**Phase 3 – Impact on satisfaction.** I compared review scores for late and on-time orders,
looked at the full 1–5 distribution and at scores by days late, and ran a Mann-Whitney U test
with an effect size. I also checked *when* reviews were written, and found that 74% of
late-order reviews came before the parcel had arrived.

**Phase 4 – Root causes.** I split each late order's delay exactly into "the seller handed it
over late" and "the carrier took longer than the time it had left". Then I looked at late rates
by seller, state, route, category and distance (haversine), built a Pareto curve, and fitted a
logistic regression to see which factors matter with the others held constant.

**Phase 5 – Recommendations.** For each action I counted how many late orders it would avoid
and turned that into on-time points, with the arithmetic and assumptions written out. I
combined the actions without double counting, and tested a new estimate rule on 2018 data it
had never seen.

**Phase 6 – Power BI.** I exported a star schema (one fact table of orders and four lookup
tables), checked it automatically, and wrote the DAX measures and a 3-page layout guide.

**Phase 7 – Write-up.** A story notebook reading from the database, this file, the README and
the resume results.

---

## Concepts, in 2–3 lines each

**Primary key / foreign key.** A primary key uniquely identifies a row (`order_id`). A foreign
key says a value must exist in another table (`order_items.order_id` must be in `orders`).
Together they stop orphan rows and duplicates from creeping in.

**CTE (Common Table Expression).** A named sub-query written with `WITH name AS (...)` at the
top of a query. It breaks a long query into readable steps, e.g. "first compute each month's
KPIs, then compare each month with the previous one".

**Window function.** A calculation across related rows that *doesn't collapse them* the way
`GROUP BY` does. I used `LAG()` for month-over-month change, `RANK()` and `NTILE(10)` to rank
sellers and states, `SUM() OVER ()` for shares of a total, and a running window
(`ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING`) for each seller's *past* late rate.

**`DISTINCT ON`.** A PostgreSQL feature that keeps the first row per group in a chosen order.
I used it to keep the latest review per order and the most expensive item per order.

**Haversine formula.** The straight-line distance between two latitude/longitude points on a
sphere (Earth radius 6,371 km). I averaged coordinates per zip code, then measured seller →
customer distance. A test checks it against known distances (São Paulo–Rio ≈ 357 km).

**Mann-Whitney U test.** Asks: "pick one order from each group at random; how often does group
A score higher?" It uses ranks, not averages, so it suits 1–5 star ratings, where the gap
between scores isn't necessarily equal. Here, an on-time order scores higher 81.9% of the time
(ties count half).

**p-value.** How surprising the result would be if there were really no difference. With
95,824 reviews, almost anything is "significant" (here p < 1e-300), so the p-value alone says
little about size.

**Effect size (rank-biserial r / Cliff's delta).** *How big* the difference is, from −1 to +1.
Mine is 0.638, which counts as "large" (above 0.474). This is the number to lead with.

**Correlation vs causation.** Late orders and low scores go together, but late orders also
differ in region and other ways. I can say "strongly associated", not "proven to cause".

**Logistic regression.** A model for a yes/no outcome (late or not). It estimates each factor's
effect *with the other factors held constant*, which a simple table can't do.

**Odds and odds ratio.** Odds = p / (1 − p): a 20% chance is odds of 0.25. An odds ratio of 3.0
for RJ means an RJ order's odds of being late are 3 times an SP order's, with distance, seller
history, category and month the same. Above 1 = more likely; below 1 = less likely.

**Reference (baseline) level.** Categories are compared with one chosen group: SP for state,
bed_bath_table for category, Oct 2017 for month.

**Data leakage.** Using information you wouldn't have at prediction time. I computed each
seller's late rate from their *earlier* orders only, so the model never sees the order it's
predicting.

**Shrinkage.** A seller with 1 late order out of 2 isn't really "50% late". I blended each
seller's history with the overall average as if they had 10 extra average orders, so small
samples are pulled toward the average.

**Pareto analysis.** Sort contributors from largest to smallest and plot the cumulative share
("80/20"). Lesson: the top 10% of sellers held 73.7% of late orders, but also 63.3% of all
orders, so I compared against volume.

**AUC.** The chance that the model ranks a random late order as riskier than a random on-time
order. 0.5 = guessing, 1 = perfect; mine is 0.747.

**What-if analysis.** "If X changed, how much would the KPI move?" Here: late orders avoided ÷
total orders × 100 = on-time points, always with the assumptions written down.

**Out-of-sample test.** Learn a rule on one period (2017), judge it on another (2018). It's the
honest way to check a rule, because a rule always looks good on the data it was built from.

**Star schema.** One central fact table (orders) linked to small dimension tables (date, state,
seller, category). Filters flow from the dimensions to the facts; BI tools are fast and the
measures stay simple.

**DAX measure.** A formula Power BI recalculates for whatever is filtered, e.g.
`On-Time Rate = DIVIDE(SUM(fact_orders[is_on_time]), COUNTROWS(fact_orders))`.

**Least-privilege database user.** The pipeline logs in as `olist_app`, which can only use its
own database, never as the all-powerful `postgres` user, and the password lives only in a
git-ignored `.env` file.

---

## 15 likely interview questions (with model answers)

**1. Walk me through the project.**
"I analysed 99,441 Olist orders in PostgreSQL to see how delivery affects satisfaction. On-time
delivery is 93.2%, but late orders average 2.27 stars vs 4.29, and 36.7% of 1-star reviews
follow a late delivery. 85% of late orders are carrier delays, and São Paulo → Rio alone holds
17.6% of them. I recommended seller SLAs, a Rio carrier review and better estimates, projected
at about +1.7 on-time points, and handed over a Power BI star schema."

**2. What data-quality issues did you find, and why analyse delivered orders only?**
"97.0% of orders were delivered; the rest were shipped, canceled and so on. Delivery KPIs only
exist for delivered parcels, so I kept 96,470 delivered orders and dropped 8 marked delivered
with no date. I also found 165 in-scope orders 'handed to the carrier before purchase', so I
excluded those from the seller/carrier split, plus 789 review IDs linked to several orders and
610 products without a category. Everything is logged in a decision file."

**3. How did you define 'on time'?**
"Delivered on or before the estimated date, comparing calendar dates. Estimates are stored at
midnight, so comparing timestamps would wrongly mark a parcel arriving at 3 pm on the promised
day as late. I wrote it once as a SQL function and tested edge cases like 11:59 pm on the day."

**4. Give an example of a CTE and a window function you used.**
"For the monthly trend, a CTE computes each month's KPIs, then `LAG()` pulls the previous month
so I get month-over-month change in percentage points. For sellers I used `NTILE(10)` to find
the worst 10% by late rate, and a running window to compute each seller's past late rate."

**5. Why Mann-Whitney instead of a t-test, and what did it show?**
"Star ratings are ordered categories and very skewed (62% of on-time orders give 5 stars), so a
rank-based test fits better than comparing means. An on-time order scores higher 81.9% of the
time; the effect size is 0.638, which is large. The p-value is below 1e-300, but with 95,824
reviews the effect size is the meaningful number."

**6. Does late delivery *cause* bad reviews?**
"I can't prove it with observational data, but three things point that way: the size of the gap
(2.27 vs 4.29), the dose–response pattern (4.29 on time, 3.29 for 1–3 days late, 2.10 for 4–7
days), and timing: 74% of late-order reviews are written before the parcel arrives, averaging
1.84 stars. Even after arrival, late orders score 3.53 vs 4.29. An A/B test would settle it."

**7. How did you split delay between seller and carrier?**
"For a late order, lateness equals the seller's delay past the shipping deadline plus the
carrier's overrun beyond the time left for it. That's an exact identity, and a test checks it
on every real late order. The bigger part is the main cause, and the seller only counts if they
actually missed the deadline. Result: 85% logistics, 15% seller."

**8. What did the Pareto analysis show?**
"At first it looked dramatic: the top 10% of sellers by late orders held 73.7% of late orders.
But they also handle 63.3% of all orders, so it's mostly size. I compared by late *rate*
instead: the worst 10% of sellers with 30+ orders handle 5.1% of orders but 12.7% of late
orders, and 31.5% of their late orders are their own fault, against 10% for other sellers."

**9. Explain your logistic regression and one odds ratio.**
"I modelled late (yes/no) on distance, seller past late rate, category, state and month, on
94,460 orders. Seller past late rate has an odds ratio of 1.87 per +10 points: a seller 10
points worse has 87% higher odds of a late order, everything else equal. RJ's odds ratio is
3.0 vs SP. AUC is 0.747: good enough to rank risk factors, not to predict individual orders."

**10. Late rate rises with distance (4.5% to 12.1%), so why is distance weak in the model?**
"Distance and destination state overlap heavily: far-away customers are mostly in the
north-east. Once state is in the model, distance only adds 8% higher odds per 500 km. The
lesson is that *where* the customer is matters more than raw kilometres; Rio is a good example,
at 2.5 times the late rate of comparable routes at the same distance."

**11. How did you avoid data leakage?**
"The seller's past late rate uses only orders the seller received *before* the current one,
via a window ending at the previous row. I also shrank it toward the average with 10
pseudo-orders, so a new seller with 1 late order out of 2 doesn't look 50% late."

**12. How did you calculate the projected impact without double counting?**
"Each action's what-if is late orders avoided ÷ 95,195 × 100. For example, Rio: 8,021 orders ×
(14.25% − 5.43%) = 708 orders, +0.74 points. Some orders are touched by several actions, so for
each late order I took the remaining chance it's still late after all actions and summed. The
combined result is +1.72 points, not the simple sum of +1.93."

**13. You changed your padding rule after seeing the result. Isn't that cherry-picking?**
"I changed it in the opposite direction. Padding by the median delay (8 days) gave +1.50 points
but would raise promises from 28.7 to 36.7 days, too high a business cost, so I chose about 10%
of the promise (3 days, +0.61 points). The change made my headline number *smaller*, and both
options are in the report and the decision log."

**14. How did you validate the route-based estimate idea?**
"Out of sample. I learned each route's promise on 2017 orders as the 94th percentile of
delivery time, choosing 94% on 2017 data alone so the average promise matched today's. On
51,983 orders from 2018 it raised on-time from 92.17% to 93.72%; the often-late states went from
85.3% to 91.7%. The average promise rose from 23.4 to 24.5 days, which I report as is."

**15. How do you know your numbers are right?**
"Three layers. Database constraints stopped bad keys during loading. 52 pytest tests cover the
core rules, including an exact check of the delay split on real data. And I re-computed the
headline KPIs and the Phase 3 and 4 numbers independently in pandas from the raw CSVs; they
matched exactly. Once, the cross-check disagreed, and the bug turned out to be in the check,
not the pipeline."
