-- =============================================================================
-- 03_kpis.sql  –  Phase 2: delivery and satisfaction KPIs.
--
-- Layers (each builds on the one before):
--   1. Small SQL functions  – the core rules (on time? how many days?), defined
--                             ONCE and unit-tested in tests/test_kpi_sql.py.
--   2. v_order_delivery     – one row per delivered order with every measure.
--   3. kpi_* views          – the KPIs: overall, monthly trend, by state,
--                             seller ranking.
-- Definitions are documented in docs/KPI_DEFINITIONS.md.
-- =============================================================================

-- ---------- 1. Core rules as functions ---------------------------------------
-- IMMUTABLE: same input -> same output, so PostgreSQL can optimise calls.
-- STRICT: if any input is NULL the answer is NULL (unknown), not true/false.

-- On time = delivered ON OR BEFORE the estimated DATE.
-- We compare calendar dates, not timestamps: estimates are stored as midnight
-- (e.g. 2018-03-10 00:00), so a parcel arriving at 15:00 on 10 March is on
-- time even though 15:00 > 00:00.
CREATE OR REPLACE FUNCTION is_on_time(delivered_at TIMESTAMP, estimated_at TIMESTAMP)
RETURNS BOOLEAN LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT delivered_at::date <= estimated_at::date
$$;

-- Delivery days = time from purchase to delivery, in days with decimals
-- (36 hours = 1.5 days). EPOCH gives the gap in seconds; 86,400 s = 1 day.
CREATE OR REPLACE FUNCTION delivery_days(purchased_at TIMESTAMP, delivered_at TIMESTAMP)
RETURNS NUMERIC LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT ROUND((EXTRACT(EPOCH FROM delivered_at - purchased_at) / 86400)::numeric, 2)
$$;

-- Estimate error = estimated date minus actual delivery date, in whole days.
-- Positive = arrived early (estimate was padded); negative = arrived late.
CREATE OR REPLACE FUNCTION estimate_error_days(delivered_at TIMESTAMP, estimated_at TIMESTAMP)
RETURNS INTEGER LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT estimated_at::date - delivered_at::date
$$;

-- Days late = how many days after the estimated date it arrived; 0 if on time.
CREATE OR REPLACE FUNCTION days_late(delivered_at TIMESTAMP, estimated_at TIMESTAMP)
RETURNS INTEGER LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT GREATEST(delivered_at::date - estimated_at::date, 0)
$$;


-- ---------- 2. One row per delivered order -----------------------------------
DROP VIEW IF EXISTS v_order_delivery CASCADE;
CREATE VIEW v_order_delivery AS
WITH latest_review AS (
    -- Some orders have several reviews; keep the most recent one.
    -- DISTINCT ON keeps the FIRST row per order_id in the ORDER BY order.
    SELECT DISTINCT ON (order_id) order_id, review_score
    FROM order_reviews
    ORDER BY order_id, review_creation_date DESC, review_answer_timestamp DESC
)
SELECT
    o.order_id,
    c.customer_unique_id,
    c.customer_state,
    o.order_purchase_timestamp,
    DATE_TRUNC('month', o.order_purchase_timestamp)::date          AS purchase_month,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    is_on_time(o.order_delivered_customer_date, o.order_estimated_delivery_date)
                                                                   AS is_on_time,
    delivery_days(o.order_purchase_timestamp, o.order_delivered_customer_date)
                                                                   AS delivery_days,
    estimate_error_days(o.order_delivered_customer_date, o.order_estimated_delivery_date)
                                                                   AS estimate_error_days,
    days_late(o.order_delivered_customer_date, o.order_estimated_delivery_date)
                                                                   AS days_late,
    r.review_score,                                    -- NULL if never reviewed
    (r.review_score <= 2)                                          AS is_low_rating
FROM v_orders_delivered o
JOIN customers c USING (customer_id)
LEFT JOIN latest_review r USING (order_id);


-- ---------- 3. KPI views ------------------------------------------------------
-- AVG(boolean::int) = share of TRUE rows. AVG ignores NULLs, so review KPIs are
-- automatically "out of reviewed orders only".

-- 3a. Overall, whole period.
CREATE VIEW kpi_overall AS
SELECT
    COUNT(*)                                                   AS delivered_orders,
    ROUND(100 * AVG(is_on_time::int), 2)                       AS on_time_rate_pct,
    ROUND(AVG(delivery_days), 2)                               AS avg_delivery_days,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY delivery_days)::numeric, 2)
                                                               AS median_delivery_days,
    ROUND(AVG(estimate_error_days), 2)                         AS avg_estimate_error_days,
    ROUND(100 * AVG((estimate_error_days > 7)::int), 2)        AS early_over_7d_pct,
    COUNT(review_score)                                        AS reviewed_orders,
    ROUND(AVG(review_score), 3)                                AS avg_review_score,
    ROUND(100 * AVG(is_low_rating::int), 2)                    AS low_rating_pct
FROM v_order_delivery;

-- 3b. Monthly trend with month-over-month (MoM) change.
-- Starts 2017-01: 2016 has too few orders for meaningful rates (DECISIONS.md #5).
CREATE VIEW kpi_monthly AS
WITH monthly AS (
    SELECT
        purchase_month,
        COUNT(*)                                               AS delivered_orders,
        ROUND(100 * AVG(is_on_time::int), 2)                   AS on_time_rate_pct,
        ROUND(AVG(delivery_days), 2)                           AS avg_delivery_days,
        ROUND(AVG(estimate_error_days), 2)                     AS avg_estimate_error_days,
        ROUND(100 * AVG((estimate_error_days > 7)::int), 2)    AS early_over_7d_pct,
        ROUND(AVG(review_score), 3)                            AS avg_review_score,
        ROUND(100 * AVG(is_low_rating::int), 2)                AS low_rating_pct
    FROM v_order_delivery
    WHERE purchase_month >= DATE '2017-01-01'
    GROUP BY purchase_month
)
SELECT
    *,
    -- LAG looks one row back (the previous month) in purchase_month order.
    -- The change is in percentage POINTS (92% -> 90% = -2 pts), not percent.
    on_time_rate_pct - LAG(on_time_rate_pct) OVER (ORDER BY purchase_month)
                                                               AS on_time_mom_pts,
    avg_review_score - LAG(avg_review_score) OVER (ORDER BY purchase_month)
                                                               AS review_mom_change
FROM monthly;

-- 3c. By customer state, ranked worst-first on on-time rate.
CREATE VIEW kpi_by_state AS
WITH state_kpis AS (
    SELECT
        customer_state,
        COUNT(*)                                               AS delivered_orders,
        ROUND(100 * AVG(is_on_time::int), 2)                   AS on_time_rate_pct,
        ROUND(AVG(delivery_days), 2)                           AS avg_delivery_days,
        ROUND(AVG(estimate_error_days), 2)                     AS avg_estimate_error_days,
        ROUND(100 * AVG((estimate_error_days > 7)::int), 2)    AS early_over_7d_pct,
        ROUND(AVG(review_score), 3)                            AS avg_review_score,
        ROUND(100 * AVG(is_low_rating::int), 2)                AS low_rating_pct
    FROM v_order_delivery
    GROUP BY customer_state
)
SELECT
    RANK() OVER (ORDER BY on_time_rate_pct ASC)                AS late_rank,  -- 1 = worst
    *,
    ROUND(100.0 * delivered_orders / SUM(delivered_orders) OVER (), 2)
                                                               AS share_of_orders_pct
FROM state_kpis;

-- 3d. Seller ranking (sellers with at least 30 delivered orders).
-- An order with items from two sellers counts once for each seller: both
-- shared in the same delivery outcome. Phase 4 splits blame more precisely.
CREATE VIEW kpi_seller_ranking AS
WITH seller_orders AS (
    SELECT DISTINCT oi.seller_id, d.order_id, d.is_on_time, d.delivery_days,
                    d.review_score
    FROM order_items oi
    JOIN v_order_delivery d USING (order_id)
),
seller_kpis AS (
    SELECT
        seller_id,
        COUNT(*)                                               AS delivered_orders,
        ROUND(100 * AVG(is_on_time::int), 2)                   AS on_time_rate_pct,
        ROUND(AVG(delivery_days), 2)                           AS avg_delivery_days,
        ROUND(AVG(review_score), 3)                            AS avg_review_score
    FROM seller_orders
    GROUP BY seller_id
    HAVING COUNT(*) >= 30
)
SELECT
    RANK() OVER (ORDER BY on_time_rate_pct ASC)                AS late_rank,  -- 1 = worst
    -- NTILE(10) splits sellers into 10 equal groups; decile 1 = worst 10%.
    NTILE(10) OVER (ORDER BY on_time_rate_pct ASC, delivered_orders DESC)
                                                               AS late_decile,
    s.*,
    se.seller_state
FROM seller_kpis s
JOIN sellers se USING (seller_id);


-- =============================================================================
-- 4. Phase 3 – impact of late delivery on satisfaction
--    Only orders WITH a review are used here (95,824 of 96,470).
-- =============================================================================

-- Group "days late" into the bins from the brief. Returns NULL for NULL input.
CREATE OR REPLACE FUNCTION days_late_bucket(days_late INTEGER)
RETURNS TEXT LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT CASE
        WHEN days_late <= 0  THEN 'On time'
        WHEN days_late <= 3  THEN '1-3 days late'
        WHEN days_late <= 7  THEN '4-7 days late'
        WHEN days_late <= 14 THEN '8-14 days late'
        ELSE                      '15+ days late'
    END
$$;

-- 4a. Late vs on-time: headline comparison.
CREATE VIEW impact_late_vs_on_time AS
SELECT
    CASE WHEN is_on_time THEN 'On time' ELSE 'Late' END        AS delivery,
    COUNT(*)                                                   AS reviewed_orders,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)         AS share_of_orders_pct,
    ROUND(AVG(review_score), 3)                                AS avg_review_score,
    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY review_score)  AS median_review_score,
    ROUND(100 * AVG((review_score = 1)::int), 2)               AS one_star_pct,
    ROUND(100 * AVG(is_low_rating::int), 2)                    AS low_rating_pct,
    ROUND(100 * AVG((review_score = 5)::int), 2)               AS five_star_pct
FROM v_order_delivery
WHERE review_score IS NOT NULL
GROUP BY is_on_time;

-- 4b. Full score distribution (1..5) within each group, as % of that group.
CREATE VIEW impact_score_distribution AS
SELECT
    CASE WHEN is_on_time THEN 'On time' ELSE 'Late' END        AS delivery,
    review_score,
    COUNT(*)                                                   AS orders,
    -- PARTITION BY = percentage within each delivery group, not of the total.
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY is_on_time), 2)
                                                               AS pct_of_group
FROM v_order_delivery
WHERE review_score IS NOT NULL
GROUP BY is_on_time, review_score;

-- 4c. Of all 1-star (and all 1-2 star) reviews, what share followed a late
--     delivery? Compared with the late share of ALL reviewed orders.
CREATE VIEW impact_low_scores_late_share AS
SELECT
    'All reviewed orders' AS review_group,
    COUNT(*) AS reviews,
    ROUND(100 * AVG((NOT is_on_time)::int), 2) AS pct_after_late_delivery
FROM v_order_delivery WHERE review_score IS NOT NULL
UNION ALL
SELECT '1-star reviews', COUNT(*), ROUND(100 * AVG((NOT is_on_time)::int), 2)
FROM v_order_delivery WHERE review_score = 1
UNION ALL
SELECT '1-2 star reviews', COUNT(*), ROUND(100 * AVG((NOT is_on_time)::int), 2)
FROM v_order_delivery WHERE review_score <= 2;

-- 4d. Score by how late the order was.
CREATE VIEW impact_by_days_late AS
SELECT
    days_late_bucket(days_late)                                AS days_late_bin,
    MIN(days_late)                                             AS bin_start,  -- for sorting
    COUNT(*)                                                   AS reviewed_orders,
    ROUND(AVG(review_score), 3)                                AS avg_review_score,
    ROUND(100 * AVG((review_score = 1)::int), 2)               AS one_star_pct,
    ROUND(100 * AVG(is_low_rating::int), 2)                    AS low_rating_pct
FROM v_order_delivery
WHERE review_score IS NOT NULL
GROUP BY days_late_bucket(days_late);

-- 4e. Was the review written BEFORE the parcel arrived? Olist sends the survey
--     around the estimated date, so for late orders the customer is often
--     rating a parcel that hasn't come yet. Splitting by this tells us how much
--     of the damage is "still waiting" vs "arrived late".
CREATE VIEW impact_review_timing AS
WITH latest_review AS (
    SELECT DISTINCT ON (order_id) order_id, review_creation_date
    FROM order_reviews
    ORDER BY order_id, review_creation_date DESC, review_answer_timestamp DESC
)
SELECT
    CASE WHEN d.is_on_time THEN 'On time' ELSE 'Late' END      AS delivery,
    CASE WHEN r.review_creation_date::date < d.order_delivered_customer_date::date
         THEN 'Before delivery' ELSE 'On/after delivery' END   AS review_written,
    COUNT(*)                                                   AS reviews,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY d.is_on_time), 2)
                                                               AS pct_of_group,
    ROUND(AVG(d.review_score), 3)                              AS avg_review_score,
    ROUND(100 * AVG((d.review_score = 1)::int), 2)             AS one_star_pct
FROM v_order_delivery d
JOIN latest_review r USING (order_id)
WHERE d.review_score IS NOT NULL
GROUP BY d.is_on_time, 2;
