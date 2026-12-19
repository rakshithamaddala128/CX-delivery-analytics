-- =============================================================================
-- 05_powerbi.sql  –  Phase 6: star schema for the Power BI dashboard.
--
--   fact_orders         one row per DELIVERED order (96,470): delivery + review
--   dim_date            one row per calendar day (continuous, for time intelligence)
--   dim_customer_state  one row per Brazilian state (name, region, map point)
--   dim_seller          one row per seller (location, segment from Phase 4)
--   dim_category        one row per English category name
--
-- Flags are 1/0 integers so DAX can SUM/AVERAGE them. Missing values stay NULL
-- (blank in Power BI), e.g. review_score for orders without a review.
-- Exported to data/powerbi/*.csv by src/07_export_powerbi.py.
-- =============================================================================

DROP VIEW IF EXISTS pbi_fact_orders, pbi_dim_date, pbi_dim_customer_state,
                    pbi_dim_seller, pbi_dim_category CASCADE;

-- ---------- Fact: one row per delivered order --------------------------------
CREATE VIEW pbi_fact_orders AS
WITH items AS (
    SELECT order_id,
           COUNT(*)                  AS n_items,
           COUNT(DISTINCT seller_id) AS n_sellers,
           SUM(price)                AS items_value,
           SUM(freight_value)        AS freight_value
    FROM order_items
    GROUP BY order_id
),
main_item AS (
    -- An order's seller and category = those of its most expensive item, so
    -- every order links to exactly one seller and one category.
    SELECT DISTINCT ON (oi.order_id) oi.order_id, oi.seller_id, pc.category
    FROM order_items oi
    JOIN v_product_category pc USING (product_id)
    ORDER BY oi.order_id, oi.price DESC, oi.order_item_id
)
SELECT
    d.order_id,
    d.order_purchase_timestamp::date                           AS purchase_date,
    d.customer_state,
    m.seller_id,
    m.category,
    d.is_on_time::int                                          AS is_on_time,
    (NOT d.is_on_time)::int                                    AS is_late,
    d.delivery_days,
    d.order_estimated_delivery_date::date - d.order_purchase_timestamp::date
                                                               AS promised_days,
    d.estimate_error_days,
    d.days_late,
    days_late_bucket(d.days_late)                              AS days_late_bin,
    CASE WHEN d.days_late = 0 THEN 1 WHEN d.days_late <= 3 THEN 2
         WHEN d.days_late <= 7 THEN 3 WHEN d.days_late <= 14 THEN 4 ELSE 5 END
                                                               AS days_late_bin_order,
    d.review_score,                                            -- blank if no review
    d.is_low_rating::int                                       AS is_low_rating,
    (d.review_score IS NOT NULL)::int                          AS has_review,
    i.n_items,
    (i.n_sellers > 1)::int                                     AS is_multi_seller,
    i.items_value,
    i.freight_value,
    ROUND(haversine_km(gs.lat, gs.lng, gc.lat, gc.lng)::numeric, 1)
                                                               AS distance_km,
    -- Same bands as rc_by_distance (Phase 4); blank if a zip has no location.
    CASE WHEN gs.lat IS NULL OR gc.lat IS NULL THEN NULL
         WHEN haversine_km(gs.lat, gs.lng, gc.lat, gc.lng) < 100  THEN '0-99 km'
         WHEN haversine_km(gs.lat, gs.lng, gc.lat, gc.lng) < 300  THEN '100-299 km'
         WHEN haversine_km(gs.lat, gs.lng, gc.lat, gc.lng) < 600  THEN '300-599 km'
         WHEN haversine_km(gs.lat, gs.lng, gc.lat, gc.lng) < 1000 THEN '600-999 km'
         WHEN haversine_km(gs.lat, gs.lng, gc.lat, gc.lng) < 2000 THEN '1,000-1,999 km'
         ELSE '2,000+ km' END                                  AS distance_band,
    s.seller_state || ' -> ' || d.customer_state               AS route,
    r.main_cause,                          -- blank if on time or multi-seller
    r.seller_delay_days,
    r.carrier_overrun_days
FROM v_order_delivery d
JOIN orders o             USING (order_id)
JOIN customers c          ON c.customer_id = o.customer_id
JOIN items i              USING (order_id)
JOIN main_item m          USING (order_id)
JOIN sellers s            ON s.seller_id = m.seller_id
LEFT JOIN zip_geo gs      ON gs.zip_prefix = s.seller_zip_code_prefix
LEFT JOIN zip_geo gc      ON gc.zip_prefix = c.customer_zip_code_prefix
LEFT JOIN v_order_root_cause r USING (order_id);

-- ---------- Date dimension: every day from first to last purchase ------------
CREATE VIEW pbi_dim_date AS
SELECT
    day::date                                                  AS date,
    EXTRACT(YEAR FROM day)::int                                AS year,
    EXTRACT(QUARTER FROM day)::int                             AS quarter,
    EXTRACT(MONTH FROM day)::int                               AS month_number,
    TO_CHAR(day, 'Mon')                                        AS month_name,
    TO_CHAR(day, 'YYYY-MM')                                    AS year_month,
    DATE_TRUNC('month', day)::date                             AS month_start,
    EXTRACT(ISODOW FROM day)::int                              AS day_of_week,  -- 1 = Mon
    TO_CHAR(day, 'Dy')                                         AS day_name,
    (EXTRACT(ISODOW FROM day) >= 6)::int                       AS is_weekend
FROM GENERATE_SERIES(
    (SELECT MIN(order_purchase_timestamp)::date FROM v_order_delivery),
    (SELECT MAX(order_purchase_timestamp)::date FROM v_order_delivery),
    INTERVAL '1 day') AS day;

-- ---------- Customer state dimension -----------------------------------------
CREATE VIEW pbi_dim_customer_state AS
WITH names (customer_state, state_name, region) AS (
    VALUES ('AC', 'Acre', 'North'),            ('AL', 'Alagoas', 'Northeast'),
           ('AP', 'Amapá', 'North'),           ('AM', 'Amazonas', 'North'),
           ('BA', 'Bahia', 'Northeast'),       ('CE', 'Ceará', 'Northeast'),
           ('DF', 'Distrito Federal', 'Central-West'),
           ('ES', 'Espírito Santo', 'Southeast'),
           ('GO', 'Goiás', 'Central-West'),    ('MA', 'Maranhão', 'Northeast'),
           ('MT', 'Mato Grosso', 'Central-West'),
           ('MS', 'Mato Grosso do Sul', 'Central-West'),
           ('MG', 'Minas Gerais', 'Southeast'), ('PA', 'Pará', 'North'),
           ('PB', 'Paraíba', 'Northeast'),     ('PR', 'Paraná', 'South'),
           ('PE', 'Pernambuco', 'Northeast'),  ('PI', 'Piauí', 'Northeast'),
           ('RJ', 'Rio de Janeiro', 'Southeast'),
           ('RN', 'Rio Grande do Norte', 'Northeast'),
           ('RS', 'Rio Grande do Sul', 'South'), ('RO', 'Rondônia', 'North'),
           ('RR', 'Roraima', 'North'),         ('SC', 'Santa Catarina', 'South'),
           ('SP', 'São Paulo', 'Southeast'),   ('SE', 'Sergipe', 'Northeast'),
           ('TO', 'Tocantins', 'North')
),
centre AS (
    -- Map point = average location of the state's customers' zip codes.
    SELECT c.customer_state, AVG(g.lat) AS latitude, AVG(g.lng) AS longitude
    FROM customers c JOIN zip_geo g ON g.zip_prefix = c.customer_zip_code_prefix
    GROUP BY c.customer_state
)
SELECT
    n.customer_state,
    n.state_name,
    n.state_name || ', Brazil'                                 AS map_location,
    n.region,
    ROUND(ce.latitude::numeric, 4)                             AS latitude,
    ROUND(ce.longitude::numeric, 4)                            AS longitude,
    -- Phase 5 action 3 list: late rate 10%+ with 200+ orders.
    COALESCE((st.late_rate_pct >= 10 AND st.orders >= 200)::int, 0)
                                                               AS is_often_late_state
FROM names n
LEFT JOIN centre ce     USING (customer_state)
LEFT JOIN rc_by_state st USING (customer_state);

-- ---------- Seller dimension -------------------------------------------------
CREATE VIEW pbi_dim_seller AS
WITH ranked AS (
    SELECT seller_id,
           NTILE(10) OVER (ORDER BY late_rate_pct DESC, orders DESC) AS late_decile
    FROM rc_seller_late
    WHERE orders >= 30
)
SELECT
    s.seller_id,
    s.seller_city,
    s.seller_state,
    s.seller_zip_code_prefix                                   AS seller_zip_prefix,
    r.late_decile,                                   -- 1 = worst 10%; blank if < 30 orders
    CASE WHEN r.late_decile = 1 THEN 'Worst 10% (30+ orders)'
         WHEN r.late_decile IS NOT NULL THEN 'Other (30+ orders)'
         ELSE 'Under 30 orders' END                            AS seller_segment
FROM sellers s
LEFT JOIN ranked r USING (seller_id);

-- ---------- Category dimension -----------------------------------------------
CREATE VIEW pbi_dim_category AS
SELECT
    category,
    MIN(category_pt)                                           AS category_pt,
    COUNT(*)                                                   AS products
FROM v_product_category
GROUP BY category;
