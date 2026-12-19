-- =============================================================================
-- 04_root_cause.sql  –  Phase 4: why are orders late?
--
--   1. Functions: haversine distance, and "main cause" of a late order.
--   2. zip_geo: one average lat/lng per zip prefix.
--   3. v_order_root_cause: one row per delivered SINGLE-SELLER order with every
--      factor we analyse (98.7% of delivered orders; with two sellers we can't
--      say whose fault a delay was).
--   4. rc_* views: delay split, sellers, routes, categories, distance.
-- Built on v_order_delivery from 03_kpis.sql.
-- =============================================================================

-- ---------- 1. Functions -----------------------------------------------------

-- Haversine: straight-line ("as the crow flies") distance between two points
-- on a sphere, in km. Earth radius 6,371 km. LEAST(1, ...) guards against
-- tiny rounding errors pushing ASIN's input above 1.
CREATE OR REPLACE FUNCTION haversine_km(lat1 DOUBLE PRECISION, lng1 DOUBLE PRECISION,
                                        lat2 DOUBLE PRECISION, lng2 DOUBLE PRECISION)
RETURNS DOUBLE PRECISION LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT 2 * 6371.0 * ASIN(LEAST(1.0, SQRT(
          POWER(SIN(RADIANS(lat2 - lat1) / 2), 2)
        + COS(RADIANS(lat1)) * COS(RADIANS(lat2))
          * POWER(SIN(RADIANS(lng2 - lng1) / 2), 2))))
$$;

-- Delay split. For a late order, the lateness breaks down EXACTLY into two parts:
--   days late = seller_delay + carrier_overrun, where
--   seller_delay    = handed to carrier - seller's shipping deadline
--                     (positive = seller was late handing it over)
--   carrier_overrun = (carrier -> customer time) - (deadline -> estimate time)
--                     (positive = carrier took longer than the time left for it)
-- Main cause = whichever part contributed more; the seller only if they were
-- actually late (seller_delay > 0).
CREATE OR REPLACE FUNCTION delay_main_cause(seller_delay_days NUMERIC,
                                            carrier_overrun_days NUMERIC)
RETURNS TEXT LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT CASE
        WHEN seller_delay_days > 0 AND seller_delay_days >= carrier_overrun_days
            THEN 'Seller (handed over late)'
        ELSE 'Logistics (carrier too slow)'
    END
$$;


-- ---------- 2a. English category name for every product ----------------------
-- Used here and by the Power BI export (05_powerbi.sql), so it's defined once.
DROP VIEW IF EXISTS v_product_category CASCADE;
CREATE VIEW v_product_category AS
SELECT
    p.product_id,
    p.product_category_name                                    AS category_pt,
    COALESCE(t.product_category_name_english,
             CASE p.product_category_name     -- 2 names missing a translation
                 WHEN 'pc_gamer' THEN 'pc_gamer'
                 WHEN 'portateis_cozinha_e_preparadores_de_alimentos'
                     THEN 'portable_kitchen_food_preparers'
             END,
             'unknown')                                        AS category
FROM products p
LEFT JOIN category_translation t USING (product_category_name);


-- ---------- 2b. One location per zip prefix -----------------------------------
-- A table (not a view) because averaging 1M rows each time would be slow.
-- Points outside Brazil's bounding box are bad data (42 rows) and dropped.
DROP TABLE IF EXISTS zip_geo CASCADE;
CREATE TABLE zip_geo AS
SELECT geolocation_zip_code_prefix AS zip_prefix,
       AVG(geolocation_lat)        AS lat,
       AVG(geolocation_lng)        AS lng
FROM geolocation
WHERE geolocation_lat BETWEEN -33.75 AND 5.27
  AND geolocation_lng BETWEEN -73.99 AND -34.79
GROUP BY geolocation_zip_code_prefix;
ALTER TABLE zip_geo ADD PRIMARY KEY (zip_prefix);


-- ---------- 3. One row per single-seller delivered order ---------------------
CREATE VIEW v_order_root_cause AS
WITH order_items_agg AS (
    SELECT order_id,
           MIN(seller_id)              AS seller_id,       -- only one per order here
           MAX(shipping_limit_date)    AS shipping_limit,  -- latest deadline
           COUNT(DISTINCT seller_id)   AS n_sellers
    FROM order_items
    GROUP BY order_id
),
main_item AS (
    -- The order's category = category of its most expensive item.
    SELECT DISTINCT ON (oi.order_id) oi.order_id, oi.seller_id, pc.category
    FROM order_items oi
    JOIN v_product_category pc USING (product_id)
    ORDER BY oi.order_id, oi.price DESC, oi.order_item_id
),
base AS (
    SELECT
        d.order_id,
        d.purchase_month,
        d.order_purchase_timestamp,
        NOT d.is_on_time                                       AS is_late,
        d.days_late,
        d.delivery_days,
        d.customer_state,
        a.seller_id,
        s.seller_state,
        m.category,
        ROUND(haversine_km(gs.lat, gs.lng, gc.lat, gc.lng)::numeric, 1)
                                                               AS distance_km,
        -- Delay split inputs, in days with decimals.
        ROUND((EXTRACT(EPOCH FROM o.order_delivered_carrier_date - a.shipping_limit)
               / 86400)::numeric, 2)                           AS seller_delay_days,
        ROUND((EXTRACT(EPOCH FROM
                 (o.order_delivered_customer_date - o.order_delivered_carrier_date)
               - (o.order_estimated_delivery_date - a.shipping_limit)) / 86400)::numeric, 2)
                                                               AS carrier_overrun_days,
        -- The split is only trustworthy when the carrier date makes sense
        -- (DECISIONS.md #4).
        (o.order_delivered_carrier_date IS NOT NULL
         AND o.order_delivered_carrier_date >= o.order_purchase_timestamp
         AND o.order_delivered_customer_date >= o.order_delivered_carrier_date)
                                                               AS split_valid
    FROM v_order_delivery d
    JOIN orders o            USING (order_id)
    JOIN order_items_agg a   USING (order_id)
    JOIN main_item m         USING (order_id)
    JOIN sellers s           ON s.seller_id = a.seller_id
    JOIN customers c         ON c.customer_id = o.customer_id
    LEFT JOIN zip_geo gs     ON gs.zip_prefix = s.seller_zip_code_prefix
    LEFT JOIN zip_geo gc     ON gc.zip_prefix = c.customer_zip_code_prefix
    WHERE a.n_sellers = 1
),
with_history AS (
    -- Seller's late rate on their EARLIER orders only (purchase time order),
    -- so the model never "sees" the order it is predicting.
    SELECT b.*,
           COUNT(*) OVER w                                     AS seller_prior_orders,
           COALESCE(SUM(b.is_late::int) OVER w, 0)             AS seller_prior_late
    FROM base b
    WINDOW w AS (PARTITION BY seller_id ORDER BY order_purchase_timestamp, order_id
                 ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
)
SELECT h.*,
       CASE WHEN h.is_late AND h.split_valid
            THEN delay_main_cause(h.seller_delay_days, h.carrier_overrun_days)
       END                                                     AS main_cause,
       -- Shrinkage: a seller with 1 late order out of 2 isn't really "50% late".
       -- We blend their history with the overall late rate, as if every seller
       -- started with 10 "average" orders. The more history, the less blending.
       (h.seller_prior_late + 10 * g.overall_late_rate)
           / (h.seller_prior_orders + 10)                      AS seller_prior_late_rate
FROM with_history h
CROSS JOIN (SELECT AVG(is_late::int)::numeric AS overall_late_rate FROM base) g;


-- ---------- 4. Root-cause views ----------------------------------------------

-- 4a. What mainly caused each late order: seller or logistics?
CREATE VIEW rc_delay_split AS
SELECT
    main_cause,
    COUNT(*)                                                   AS late_orders,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)         AS pct_of_late_orders,
    ROUND(AVG(days_late), 2)                                   AS avg_days_late,
    ROUND(AVG(seller_delay_days), 2)                           AS avg_seller_delay_days,
    ROUND(AVG(carrier_overrun_days), 2)                        AS avg_carrier_overrun_days
FROM v_order_root_cause
WHERE main_cause IS NOT NULL
GROUP BY main_cause;

-- 4b. Every seller's volume and late orders (used for Pareto + concentration).
CREATE VIEW rc_seller_late AS
SELECT
    seller_id,
    MIN(seller_state)                                          AS seller_state,
    COUNT(*)                                                   AS orders,
    SUM(is_late::int)                                          AS late_orders,
    ROUND(100 * AVG(is_late::int), 2)                          AS late_rate_pct,
    ROUND(100 * AVG((main_cause LIKE 'Seller%')::int)
          FILTER (WHERE main_cause IS NOT NULL), 2)            AS pct_late_seller_caused
FROM v_order_root_cause
GROUP BY seller_id;

-- 4c. Concentration: the worst 10% of sellers (by late rate, among sellers
--     with 30+ orders) – what share of ALL late orders and of all orders are theirs?
CREATE VIEW rc_seller_concentration AS
WITH eligible AS (
    SELECT *, NTILE(10) OVER (ORDER BY late_rate_pct DESC, orders DESC) AS decile
    FROM rc_seller_late
    WHERE orders >= 30
),
totals AS (
    SELECT SUM(orders) AS all_orders, SUM(late_orders) AS all_late FROM rc_seller_late
)
SELECT
    e.decile,                                                   -- 1 = worst 10%
    COUNT(*)                                                    AS sellers,
    MIN(e.late_rate_pct)                                        AS min_late_rate_pct,
    MAX(e.late_rate_pct)                                        AS max_late_rate_pct,
    SUM(e.orders)                                               AS orders,
    SUM(e.late_orders)                                          AS late_orders,
    ROUND(100.0 * SUM(e.late_orders) / SUM(e.orders), 2)        AS group_late_rate_pct,
    ROUND(100.0 * SUM(e.orders) / MIN(t.all_orders), 2)         AS pct_of_all_orders,
    ROUND(100.0 * SUM(e.late_orders) / MIN(t.all_late), 2)      AS pct_of_all_late_orders
FROM eligible e CROSS JOIN totals t
GROUP BY e.decile;

-- 4d. Late rate by customer state, with the cause mix of its late orders.
CREATE VIEW rc_by_state AS
SELECT
    customer_state,
    COUNT(*)                                                   AS orders,
    SUM(is_late::int)                                          AS late_orders,
    ROUND(100 * AVG(is_late::int), 2)                          AS late_rate_pct,
    ROUND(AVG(distance_km), 0)                                 AS avg_distance_km,
    ROUND(100 * AVG((main_cause LIKE 'Logistics%')::int)
          FILTER (WHERE main_cause IS NOT NULL), 2)            AS pct_late_logistics
FROM v_order_root_cause
GROUP BY customer_state;

-- 4e. Routes (seller state -> customer state) with 300+ orders.
CREATE VIEW rc_routes AS
SELECT
    seller_state || ' -> ' || customer_state                   AS route,
    COUNT(*)                                                   AS orders,
    SUM(is_late::int)                                          AS late_orders,
    ROUND(100 * AVG(is_late::int), 2)                          AS late_rate_pct,
    ROUND(AVG(distance_km), 0)                                 AS avg_distance_km
FROM v_order_root_cause
GROUP BY seller_state, customer_state
HAVING COUNT(*) >= 300;

-- 4f. Late rate by product category (categories with 300+ orders).
CREATE VIEW rc_by_category AS
SELECT
    category,
    COUNT(*)                                                   AS orders,
    SUM(is_late::int)                                          AS late_orders,
    ROUND(100 * AVG(is_late::int), 2)                          AS late_rate_pct
FROM v_order_root_cause
GROUP BY category
HAVING COUNT(*) >= 300;

-- 4g. Late rate by seller-to-customer distance.
CREATE VIEW rc_by_distance AS
SELECT
    CASE
        WHEN distance_km < 100  THEN '0-99 km'
        WHEN distance_km < 300  THEN '100-299 km'
        WHEN distance_km < 600  THEN '300-599 km'
        WHEN distance_km < 1000 THEN '600-999 km'
        WHEN distance_km < 2000 THEN '1,000-1,999 km'
        ELSE '2,000+ km'
    END                                                        AS distance_band,
    MIN(distance_km)                                           AS band_start,  -- for sorting
    COUNT(*)                                                   AS orders,
    SUM(is_late::int)                                          AS late_orders,
    ROUND(100 * AVG(is_late::int), 2)                          AS late_rate_pct,
    ROUND(AVG(delivery_days), 2)                               AS avg_delivery_days
FROM v_order_root_cause
WHERE distance_km IS NOT NULL
GROUP BY 1;
