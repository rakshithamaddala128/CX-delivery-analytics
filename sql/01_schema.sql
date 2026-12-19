-- =============================================================================
-- 01_schema.sql  –  Tables for the 9 Olist CSV files, with primary/foreign keys.
--
-- Run by src/01_load_to_db.py. The whole database is REBUILT from data/raw on
-- every run (raw CSVs are the source of truth), so we drop and recreate tables.
-- This only touches the project's own "olist" database.
--
-- Column order in each table = column order in its CSV (COPY relies on that).
-- Zip-code prefixes are TEXT, not numbers: they are labels, not quantities.
-- =============================================================================

-- CASCADE also drops the KPI views built on top of this one (03_kpis.sql
-- recreates them).
DROP VIEW  IF EXISTS v_orders_delivered CASCADE;
DROP TABLE IF EXISTS order_reviews, order_payments, order_items, orders,
                     products, sellers, customers, geolocation,
                     category_translation CASCADE;

-- ---------- Lookup / dimension tables (parents: loaded first) ----------------

CREATE TABLE customers (
    customer_id              TEXT PRIMARY KEY,   -- one per ORDER (Olist quirk)
    customer_unique_id       TEXT NOT NULL,      -- the real person
    customer_zip_code_prefix TEXT NOT NULL,
    customer_city            TEXT NOT NULL,
    customer_state           CHAR(2) NOT NULL
);

CREATE TABLE sellers (
    seller_id              TEXT PRIMARY KEY,
    seller_zip_code_prefix TEXT NOT NULL,
    seller_city            TEXT NOT NULL,
    seller_state           CHAR(2) NOT NULL
);

-- Portuguese -> English category names.
CREATE TABLE category_translation (
    product_category_name         TEXT PRIMARY KEY,
    product_category_name_english TEXT NOT NULL
);

-- No foreign key to category_translation on purpose: a few categories in the
-- products file have no translation. The data-quality script counts them.
CREATE TABLE products (
    product_id                 TEXT PRIMARY KEY,
    product_category_name      TEXT,
    product_name_lenght        INT,      -- misspelling kept from the source file
    product_description_lenght INT,
    product_photos_qty         INT,
    product_weight_g           INT,
    product_length_cm          INT,
    product_height_cm          INT,
    product_width_cm           INT
);

-- Many rows per zip prefix and no natural key, so we add a surrogate id.
-- No foreign key from customers/sellers: not every zip prefix appears here.
CREATE TABLE geolocation (
    geolocation_zip_code_prefix TEXT NOT NULL,
    geolocation_lat             DOUBLE PRECISION NOT NULL,
    geolocation_lng             DOUBLE PRECISION NOT NULL,
    geolocation_city            TEXT NOT NULL,
    geolocation_state           CHAR(2) NOT NULL,
    geolocation_id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY
);
CREATE INDEX ix_geolocation_zip ON geolocation (geolocation_zip_code_prefix);

-- ---------- Fact tables ------------------------------------------------------

CREATE TABLE orders (
    order_id                      TEXT PRIMARY KEY,
    customer_id                   TEXT NOT NULL REFERENCES customers (customer_id),
    order_status                  TEXT NOT NULL,
    order_purchase_timestamp      TIMESTAMP NOT NULL,
    order_approved_at             TIMESTAMP,
    order_delivered_carrier_date  TIMESTAMP,   -- seller handed parcel to carrier
    order_delivered_customer_date TIMESTAMP,   -- customer received it
    order_estimated_delivery_date TIMESTAMP    -- date promised at checkout
);
CREATE INDEX ix_orders_customer ON orders (customer_id);

-- One row per item in an order (order_item_id = 1, 2, 3 ...).
CREATE TABLE order_items (
    order_id            TEXT NOT NULL REFERENCES orders (order_id),
    order_item_id       SMALLINT NOT NULL,
    product_id          TEXT NOT NULL REFERENCES products (product_id),
    seller_id           TEXT NOT NULL REFERENCES sellers (seller_id),
    shipping_limit_date TIMESTAMP NOT NULL,   -- deadline for seller to hand over
    price               NUMERIC(10, 2) NOT NULL,
    freight_value       NUMERIC(10, 2) NOT NULL,
    PRIMARY KEY (order_id, order_item_id)
);
CREATE INDEX ix_items_seller  ON order_items (seller_id);
CREATE INDEX ix_items_product ON order_items (product_id);

CREATE TABLE order_payments (
    order_id             TEXT NOT NULL REFERENCES orders (order_id),
    payment_sequential   SMALLINT NOT NULL,
    payment_type         TEXT NOT NULL,
    payment_installments SMALLINT NOT NULL,
    payment_value        NUMERIC(10, 2) NOT NULL,
    PRIMARY KEY (order_id, payment_sequential)
);

-- review_id alone is NOT unique in this dataset (the same review can be linked
-- to several orders), so the key is the pair. The DQ script reports this.
CREATE TABLE order_reviews (
    review_id               TEXT NOT NULL,
    order_id                TEXT NOT NULL REFERENCES orders (order_id),
    review_score            SMALLINT NOT NULL CHECK (review_score BETWEEN 1 AND 5),
    review_comment_title    TEXT,
    review_comment_message  TEXT,
    review_creation_date    TIMESTAMP NOT NULL,
    review_answer_timestamp TIMESTAMP NOT NULL,
    PRIMARY KEY (review_id, order_id)
);
CREATE INDEX ix_reviews_order ON order_reviews (order_id);

-- ---------- Analysis scope ---------------------------------------------------
-- We analyse DELIVERED orders only: delivery KPIs (on time? how many days?)
-- only make sense for parcels that actually reached the customer. We also drop
-- the few rows with a missing delivery date or impossible dates.
CREATE VIEW v_orders_delivered AS
SELECT *
FROM orders
WHERE order_status = 'delivered'
  AND order_delivered_customer_date IS NOT NULL
  AND order_estimated_delivery_date IS NOT NULL
  AND order_delivered_customer_date >= order_purchase_timestamp;
