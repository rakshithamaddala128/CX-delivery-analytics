# Power BI guide – Customer Experience & Delivery dashboard

This guide takes you from the exported CSVs to a 3-page dashboard in Power BI Desktop.
It takes about 1–2 hours the first time.

**Files** (created by `python run_all.py`, in `data/powerbi/`; not in git because `data/` is
ignored, so re-run the pipeline on a fresh clone):

| File | Rows | One row per | Key |
|---|---|---|---|
| `fact_orders.csv` | 96,470 | delivered order | `order_id` |
| `dim_date.csv` | 714 | calendar day (15 Sep 2016 – 29 Aug 2018, no gaps) | `date` |
| `dim_customer_state.csv` | 27 | Brazilian state | `customer_state` |
| `dim_seller.csv` | 3,095 | seller | `seller_id` |
| `dim_category.csv` | 74 | product category (English) | `category` |

**Scope note:** the dashboard covers **all 96,470 delivered orders**. The Phase 4/5 reports
use single-seller orders only (98.7%), so a few numbers differ slightly. For example,
SP → RJ has 8,154 orders here and 8,048 in `reports/root_cause.md`. That's expected, not an error.
An order with several sellers is linked to the seller and category of its most expensive item.

---

## 1. Import the data

1. Open Power BI Desktop → **Home → Get data → Text/CSV**. Pick `fact_orders.csv` → **Transform Data**.
2. Repeat for the other four files (or use **New Source → Text/CSV** inside Power Query).
3. In **Power Query**, check the column types (the icon left of each column name):

| Table | Column(s) | Set type to |
|---|---|---|
| fact_orders | `order_id`, `seller_id`, `customer_state`, `category`, `route`, `days_late_bin`, `distance_band`, `main_cause` | Text |
| fact_orders | `purchase_date` | Date |
| fact_orders | `delivery_days`, `items_value`, `freight_value`, `distance_km`, `seller_delay_days`, `carrier_overrun_days` | Decimal number |
| fact_orders | all other columns (flags, days, `review_score`, `*_order`) | Whole number |
| dim_date | `date`, `month_start` | Date |
| dim_seller | `seller_zip_prefix` | **Text** (otherwise "01037" becomes 1037) |
| dim_customer_state | `latitude`, `longitude` | Decimal number |

4. **Blank text cells:** in `fact_orders`, select `main_cause` and `distance_band` →
   **Transform → Replace Values** → leave *Value To Find* empty, *Replace With* = `null`.
   (CSV blanks can arrive as empty text; this makes them real blanks.)
5. If numbers like `12.56` import as `1256`, your PC uses a comma decimal separator:
   in Power Query, right-click the column → **Change Type → Using Locale… → Decimal number,
   English (United States)**.
6. **Close & Apply.**

## 2. Build the model (Model view)

Create these four relationships (drag the fact column onto the dimension column). All are
**Many-to-one (\*:1)**, **Cross filter direction: Single**, from fact to dimension:

| From (many) | To (one) |
|---|---|
| `fact_orders[purchase_date]` | `dim_date[date]` |
| `fact_orders[customer_state]` | `dim_customer_state[customer_state]` |
| `fact_orders[seller_id]` | `dim_seller[seller_id]` |
| `fact_orders[category]` | `dim_category[category]` |

Power BI may auto-create some of them; check each one and delete any extra ones it guessed.

Then:
- **Mark the date table:** select `dim_date` → **Table tools → Mark as date table** → column `date`.
  This makes month-over-month DAX work.
- **Sort labels in the right order** (select the column → **Column tools → Sort by column**):
  `dim_date[month_name]` by `month_number`; `fact_orders[days_late_bin]` by `days_late_bin_order`;
  `fact_orders[distance_band]` by `distance_band_order`.
- **Tidy up:** hide the fact's key columns (`purchase_date`, `customer_state`, `seller_id`,
  `category`) so report builders use the dimension columns instead, and hide the `*_order` columns.

**Why a star schema?** One central table of events (orders) with small lookup tables around it.
Filters flow from the lookups to the facts, measures stay simple, and Power BI stays fast.

## 3. DAX measures

Create an empty table for measures: **Home → Enter data** → name it `_Measures` → Load.
Then select it and use **Home → New measure** for each of these:

```DAX
Delivered Orders = COUNTROWS ( fact_orders )

Late Orders = SUM ( fact_orders[is_late] )

On-Time Rate = DIVIDE ( SUM ( fact_orders[is_on_time] ), [Delivered Orders] )

Late Rate = DIVIDE ( [Late Orders], [Delivered Orders] )

Avg Delivery Days = AVERAGE ( fact_orders[delivery_days] )

Reviewed Orders = SUM ( fact_orders[has_review] )

Avg Review Score = AVERAGE ( fact_orders[review_score] )

Low-Rating Rate = DIVIDE ( SUM ( fact_orders[is_low_rating] ), [Reviewed Orders] )

Early 7+ Days Rate =
DIVIDE (
    CALCULATE ( [Delivered Orders], fact_orders[estimate_error_days] > 7 ),
    [Delivered Orders]
)

On-Time Rate MoM (pts) =
VAR CurrentRate  = [On-Time Rate]
VAR PreviousRate = CALCULATE ( [On-Time Rate], DATEADD ( dim_date[date], -1, MONTH ) )
RETURN
    IF ( NOT ISBLANK ( PreviousRate ), ( CurrentRate - PreviousRate ) * 100 )

Share of Late Orders = DIVIDE ( [Late Orders], CALCULATE ( [Late Orders], ALLSELECTED () ) )

Logistics-Caused % =
VAR WithCause = CALCULATE ( [Delivered Orders], fact_orders[main_cause] <> BLANK () )
VAR Logistics = CALCULATE ( [Delivered Orders],
                            fact_orders[main_cause] = "Logistics (carrier too slow)" )
RETURN
    DIVIDE ( Logistics, WithCause )
```

**Formatting** (select the measure → **Measure tools**): show `On-Time Rate`, `Late Rate`,
`Low-Rating Rate`, `Early 7+ Days Rate`, `Share of Late Orders` and `Logistics-Caused %` as
**Percentage** with 1–2 decimals; `Avg Review Score` and `Avg Delivery Days` with 2 decimals;
the order counts as whole numbers with a thousands separator.

**What the DAX means, in short:**
- `DIVIDE(a, b)` is a safe division: it returns blank instead of an error when `b` is 0.
- Review measures use `has_review` / `review_score`, so orders without a review are left out
  automatically. `AVERAGE` ignores blanks.
- `CALCULATE(measure, filter)` re-computes a measure with an extra filter.
- `DATEADD(..., -1, MONTH)` shifts the date filter one month back; that's why `dim_date` must be
  marked as a date table with no missing days.
- `ALLSELECTED()` removes the visual's own grouping but keeps slicers, so "share" means
  "share of what's currently selected".

### Check your numbers

With **no filters**, put each measure in a card. They must match
`reports/powerbi_check_values.md`:

| Measure | Expected |
|---|---|
| Delivered Orders | 96,470 |
| Late Orders | 6,534 |
| On-Time Rate | 93.23% |
| Avg Delivery Days | 12.56 |
| Reviewed Orders | 95,824 |
| Avg Review Score | 4.156 |
| Low-Rating Rate | 12.81% |
| Early 7+ Days Rate | 73.91% |
| On-Time Rate with customer state = RJ | 87.89% |
| Logistics-Caused % | 85.00% |

If one is off, the usual causes are: a column typed as text, a missing relationship, or blank
text cells not replaced with `null` (step 1.4).

## 4. Report layout (3 pages)

General rules: one idea per page, a short title that states the takeaway, slicers in one row at
the top, the same slicers synced across pages (**View → Sync slicers**), and **never two
measures with different scales on one chart** (no dual axis). Use two charts instead.

Put these slicers at the top of every page: **date range** (`dim_date[date]`, style *Between*)
and **region** (`dim_customer_state[region]`).

### Page 1 – KPI overview: "Are we keeping our delivery promise?"

| Visual | Fields | Notes |
|---|---|---|
| 6 **Cards** (one row) | `Delivered Orders`, `On-Time Rate`, `Avg Delivery Days`, `Avg Review Score`, `Low-Rating Rate`, `Early 7+ Days Rate` | The headline numbers |
| **Line chart** | X: `dim_date[month_start]`; Y: `On-Time Rate` | Visual filter: `month_start` ≥ 1 Jan 2017 (2016 has too few orders). Add `On-Time Rate MoM (pts)` to the tooltip |
| **Line chart** (separate) | X: `dim_date[month_start]`; Y: `Avg Review Score` | Same filter. Place it under the first line chart so the dips line up |
| **Clustered column chart** | X: `fact_orders[days_late_bin]`; Y: `Avg Review Score` | Shows scores falling from 4.29 (on time) to about 1.7 (8+ days late) |
| **Text box** | — | e.g. "Late orders average 2.27 stars vs 4.29 on time. The worst months (Nov 2017, Feb–Mar 2018) are also the worst-rated." |

### Page 2 – Where: state map with drill-down to seller

| Visual | Fields | Notes |
|---|---|---|
| **Azure Maps** visual | Location: `dim_customer_state[map_location]` (or Latitude: `latitude`, Longitude: `longitude`); Size: `Late Orders`; Tooltips: `On-Time Rate`, `Delivered Orders` | Bubble colour: **Format → Bubbles → Colour → fx** → gradient on `On-Time Rate` (light = good, dark = bad, one colour). Clicking a state filters the rest of the page |
| **Matrix** with drill-down | Rows: `dim_customer_state[state_name]` then `dim_seller[seller_id]`; Values: `Delivered Orders`, `Late Orders`, `On-Time Rate`, `Avg Review Score` | Use the **⬇ drill-down** arrows to open a state and see its sellers. Conditional formatting (background colour) on `On-Time Rate`. Sort by `Late Orders` descending |
| **Bar chart** | Y: `dim_customer_state[region]`; X: `On-Time Rate` | Northeast is lowest (87.28%) |
| **Text box** | — | e.g. "RJ is the 2nd-biggest market but only 87.89% on time; the Northeast states are late most often." |

**If the map is blank or disabled:** Microsoft is replacing the older Map/Filled map visuals with
Azure Maps. Use the Azure Maps visual. If it's still disabled, check **File → Options and settings
→ Options → Security** for the map setting; on a work account, your Power BI admin may need to
enable map visuals in the admin portal. The latitude/longitude columns work even when place names
aren't recognised.

### Page 3 – Why: root causes

| Visual | Fields | Notes |
|---|---|---|
| **Card** | `Logistics-Caused %` | "85% of late orders are mainly a carrier delay" |
| **Bar chart** | Y: `fact_orders[main_cause]`; X: `Late Orders` | Visual filter: `main_cause` is not blank |
| **Column chart** | X: `fact_orders[distance_band]`; Y: `Late Rate` | Visual filter: `distance_band` is not blank. Rises from about 4.5% to 12% |
| **Bar chart – top routes** | Y: `fact_orders[route]`; X: `Late Orders`; Tooltip: `Late Rate`, `Delivered Orders` | Visual filter on `route`: **Top N = 10 by Late Orders**. SP → RJ stands out: 1,152 late orders, 17.63% of all late orders |
| **Table** | `dim_seller[seller_segment]`, `Delivered Orders`, `Late Orders`, `Late Rate`, `Share of Late Orders` | Worst 10% of sellers: 5.17% of orders, 12.64% of late orders, 16.57% late rate |
| **Text box** | — | Link to the recommendations: seller SLA, SP → RJ carrier review, estimate changes |

## 5. Finishing touches

- **Theme:** one main colour for "good/neutral" bars and one accent for "late". Keep red/green
  out of normal bars; colour-blind readers can't tell them apart.
- **Titles state the takeaway** ("Most late orders are a carrier problem"), not just the field names.
- **Tooltips** on every chart: add `Delivered Orders` so viewers see the sample size.
- Save as `cx_delivery_dashboard.pbix`. The `.pbix` holds a copy of the data. The Olist data's
  licence is non-commercial (CC BY-NC-SA 4.0), so share screenshots or a PDF export in your
  portfolio rather than the raw data, and credit "Olist, Brazilian E-Commerce Public Dataset (Kaggle)".
