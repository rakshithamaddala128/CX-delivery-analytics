-- =============================================================================
-- 02_load.sql  –  Bulk-load each raw CSV with PostgreSQL's COPY command.
--
-- src/01_load_to_db.py reads this file. Each "-- file:" line names the CSV that
-- is streamed into the COPY statement below it. Parents are loaded before
-- children so the foreign keys can be checked as rows arrive.
--
-- HEADER MATCH (PostgreSQL 15+) makes COPY fail if the CSV header does not
-- match the column list, so a changed file can't load into the wrong columns.
-- =============================================================================

-- file: olist_customers_dataset.csv
COPY customers (customer_id, customer_unique_id, customer_zip_code_prefix,
                customer_city, customer_state)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);

-- file: olist_sellers_dataset.csv
COPY sellers (seller_id, seller_zip_code_prefix, seller_city, seller_state)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);

-- file: product_category_name_translation.csv
COPY category_translation (product_category_name, product_category_name_english)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);

-- file: olist_products_dataset.csv
COPY products (product_id, product_category_name, product_name_lenght,
               product_description_lenght, product_photos_qty, product_weight_g,
               product_length_cm, product_height_cm, product_width_cm)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);

-- file: olist_geolocation_dataset.csv
COPY geolocation (geolocation_zip_code_prefix, geolocation_lat, geolocation_lng,
                  geolocation_city, geolocation_state)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);

-- file: olist_orders_dataset.csv
COPY orders (order_id, customer_id, order_status, order_purchase_timestamp,
             order_approved_at, order_delivered_carrier_date,
             order_delivered_customer_date, order_estimated_delivery_date)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);

-- file: olist_order_items_dataset.csv
COPY order_items (order_id, order_item_id, product_id, seller_id,
                  shipping_limit_date, price, freight_value)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);

-- file: olist_order_payments_dataset.csv
COPY order_payments (order_id, payment_sequential, payment_type,
                     payment_installments, payment_value)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);

-- file: olist_order_reviews_dataset.csv
COPY order_reviews (review_id, order_id, review_score, review_comment_title,
                    review_comment_message, review_creation_date,
                    review_answer_timestamp)
FROM STDIN WITH (FORMAT csv, HEADER MATCH);
