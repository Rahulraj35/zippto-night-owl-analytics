-- =============================================================================
-- Zippto Night Owl: Cleaning, Normalization & Analytical Modeling (DuckDB SQL)
-- =============================================================================
-- Parameters expected via DuckDB execution / Python substitution:
--   {RAW_DIR}  = path to extracted raw CSV/JSON directory
--   Gross margin on goods = 0.22
--   Packaging cost/order  = 7.0 INR
--   Night store cost      = 2300.0 INR per night-enabled store per night (00-04 IST)
--   Launch cutoff         = 2026-09-28 00:00:00 IST (start of Week 9)
-- =============================================================================

-- 1. Load raw dimensions & cost sheets
CREATE OR REPLACE TABLE dim_customers AS
SELECT
    customer_id,
    city,
    CAST(signup_date AS DATE) AS signup_date
FROM read_csv_auto('{RAW_DIR}/customers.csv');

CREATE OR REPLACE TABLE dim_stores AS
SELECT
    store_id,
    city,
    CAST(night_enabled AS BOOLEAN) AS night_enabled
FROM read_csv_auto('{RAW_DIR}/stores.csv');

CREATE OR REPLACE TABLE dim_riders AS
SELECT
    rider_id,
    city
FROM read_csv_auto('{RAW_DIR}/riders.csv');

CREATE OR REPLACE TABLE dim_experiment AS
SELECT
    customer_id,
    experiment_group,
    CAST(assigned_at AS DATE) AS assigned_at
FROM read_csv_auto('{RAW_DIR}/experiment_assignment.csv');

CREATE OR REPLACE TABLE dim_rider_cost AS
SELECT
    CAST(hour AS INTEGER) AS hour_ist,
    CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order
FROM read_csv_auto('{RAW_DIR}/cost_rider_by_hour.csv');

-- 2. Raw orders staging table (keep original raw string fields for M1 & Q11)
CREATE OR REPLACE TABLE raw_orders AS
SELECT
    CAST(order_id AS VARCHAR)          AS order_id,
    CAST(customer_id AS VARCHAR)       AS customer_id,
    CAST(store_id AS VARCHAR)          AS store_id,
    CAST(rider_id AS VARCHAR)          AS rider_id,
    CAST(city AS VARCHAR)              AS city_raw,
    CAST(created_at AS VARCHAR)        AS created_at_raw,
    CAST(source_system AS VARCHAR)     AS source_system,
    CAST(status AS VARCHAR)            AS status,
    CAST(gmv AS DOUBLE)                AS gmv,
    CAST(discount AS DOUBLE)           AS discount,
    CAST(delivery_fee AS DOUBLE)       AS delivery_fee,
    NULLIF(TRIM(CAST(promo_code AS VARCHAR)), '') AS promo_code,
    CAST(promised_minutes AS INTEGER)  AS promised_minutes,
    CAST(delivered_minutes AS DOUBLE)  AS delivered_minutes,
    CAST(is_test AS BOOLEAN)           AS is_test
FROM read_csv('{RAW_DIR}/orders.csv', header=true, all_varchar=true);

-- 3. Normalize timestamps (UTC -> IST) & city spellings, then deduplicate on order_id.
--    Note: 100% of legacy_pos rows end in 'Z' (UTC) and 100% of app rows are naive IST.
--    Adding 5h30m converts UTC cleanly to naive IST (India has no daylight saving time).
--    When an order_id appears in both app and legacy_pos, prefer app (source_priority = 1).
CREATE OR REPLACE TABLE stg_orders_normalized AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    city_raw,
    CASE LOWER(TRIM(city_raw))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
        ELSE TRIM(city_raw)
    END AS city,
    created_at_raw,
    source_system,
    (RIGHT(created_at_raw, 1) = 'Z' OR source_system = 'legacy_pos') AS is_utc_raw,
    CASE
        WHEN RIGHT(created_at_raw, 1) = 'Z'
            THEN CAST(STRPTIME(REPLACE(REPLACE(created_at_raw, 'T', ' '), 'Z', ''), '%Y-%m-%d %H:%M:%S') AS TIMESTAMP)
                 + INTERVAL 5 HOUR + INTERVAL 30 MINUTE
        ELSE CAST(STRPTIME(created_at_raw, '%Y-%m-%d %H:%M:%S') AS TIMESTAMP)
    END AS created_at_ist,
    status,
    gmv,
    discount,
    delivery_fee,
    promo_code,
    promised_minutes,
    delivered_minutes,
    is_test,
    ROW_NUMBER() OVER (
        PARTITION BY order_id
        ORDER BY
            CASE WHEN source_system = 'app' THEN 1 ELSE 2 END,
            CASE WHEN city_raw IN ('Bengaluru', 'Mumbai', 'Gurugram', 'Hyderabad') THEN 1 ELSE 2 END,
            created_at_raw
    ) AS rn
FROM raw_orders;

-- Deduplicated orders across ALL statuses (including test rows for transparent audit)
CREATE OR REPLACE TABLE stg_orders_dedup AS
SELECT * EXCLUDE (rn)
FROM stg_orders_normalized
WHERE rn = 1;

-- Real (non-test) deduplicated orders
CREATE OR REPLACE TABLE stg_orders_real AS
SELECT *
FROM stg_orders_dedup
WHERE is_test = FALSE;

-- 4. Clean refund lookup table (deduplicated, non-test, linked by base order_id)
CREATE OR REPLACE TABLE fct_refunds AS
SELECT
    REGEXP_REPLACE(order_id, '-R$', '') AS base_order_id,
    order_id                            AS refund_order_id,
    created_at_ist                      AS refund_created_at_ist,
    ABS(gmv)                            AS refund_gmv,
    gmv                                 AS refund_gmv_signed,
    is_utc_raw                          AS refund_is_utc_raw
FROM stg_orders_real
WHERE status = 'REFUNDED';

-- 5. Complete post-launch store-night spine (16 night-enabled stores x 56 nights = 896 store-nights)
--    Explicitly guarantees zero-order store-nights are included in fixed night store cost allocation.
CREATE OR REPLACE TABLE dim_store_nights AS
WITH post_dates AS (
    SELECT CAST(d AS DATE) AS order_date_ist
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
night_order_counts AS (
    SELECT
        store_id,
        CAST(created_at_ist AS DATE) AS order_date_ist,
        COUNT(*) AS night_orders_in_store_night
    FROM stg_orders_real
    WHERE status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND EXTRACT(HOUR FROM created_at_ist) < 4
    GROUP BY 1, 2
)
SELECT
    s.store_id,
    s.city,
    d.order_date_ist,
    COALESCE(n.night_orders_in_store_night, 0) AS night_orders_in_store_night,
    2300.0 AS fixed_night_store_cost,
    CASE
        WHEN COALESCE(n.night_orders_in_store_night, 0) > 0
            THEN 2300.0 / n.night_orders_in_store_night
        ELSE NULL
    END AS night_store_cost_per_order
FROM dim_stores s
CROSS JOIN post_dates d
LEFT JOIN night_order_counts n
    ON s.store_id = n.store_id
   AND d.order_date_ist = n.order_date_ist
WHERE s.night_enabled = TRUE;

-- 6. Final analytical fact table: cleaned, delivered, non-test orders with unit economics
CREATE OR REPLACE TABLE fct_orders_delivered AS
WITH base AS (
    SELECT
        o.order_id,
        o.customer_id,
        o.store_id,
        o.rider_id,
        o.city,
        o.city_raw,
        o.source_system,
        o.is_utc_raw,
        o.created_at_raw,
        o.created_at_ist,
        CAST(o.created_at_ist AS DATE) AS order_date_ist,
        CAST(EXTRACT(HOUR FROM o.created_at_ist) AS INTEGER) AS hour_ist,
        CAST(EXTRACT(ISODOW FROM o.created_at_ist) AS INTEGER) AS iso_dow,
        STRFTIME(o.created_at_ist, '%a') AS day_name,
        CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', CAST(o.created_at_ist AS DATE)) / 7) + 1 AS INTEGER) AS week_num,
        (o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS is_post_launch,
        (EXTRACT(HOUR FROM o.created_at_ist) >= 0 AND EXTRACT(HOUR FROM o.created_at_ist) < 4) AS is_night,
        CASE
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 4  THEN 'Night'
            ELSE 'Day'
        END AS daypart,
        CASE
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 4  THEN 'Night (00–04)'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 12 THEN 'Morning (06–12)'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 17 THEN 'Afternoon (12–17)'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) < 22 THEN 'Evening Peak (17–22)'
            ELSE 'Late Evening (22–24)'
        END AS hour_band,
        o.gmv,
        o.discount,
        o.delivery_fee,
        COALESCE(o.promo_code, 'None') AS promo_code,
        o.promised_minutes,
        o.delivered_minutes,
        (o.delivered_minutes <= o.promised_minutes) AS is_on_time,
        COALESCE(r.refund_gmv, 0.0) AS refund_gmv,
        (r.base_order_id IS NOT NULL) AS is_refunded,
        r.refund_created_at_ist,
        e.experiment_group,
        c.signup_date,
        s.night_enabled,
        rc.rider_cost_per_order AS rider_cost,
        7.0 AS packaging_cost,
        CASE
            WHEN o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
             AND EXTRACT(HOUR FROM o.created_at_ist) < 4
                THEN COALESCE(sn.night_store_cost_per_order, 0.0)
            ELSE 0.0
        END AS night_store_cost
    FROM stg_orders_real o
    LEFT JOIN fct_refunds r
        ON o.order_id = r.base_order_id
    LEFT JOIN dim_experiment e
        ON o.customer_id = e.customer_id
    LEFT JOIN dim_customers c
        ON o.customer_id = c.customer_id
    LEFT JOIN dim_stores s
        ON o.store_id = s.store_id
    LEFT JOIN dim_rider_cost rc
        ON CAST(EXTRACT(HOUR FROM o.created_at_ist) AS INTEGER) = rc.hour_ist
    LEFT JOIN dim_store_nights sn
        ON o.store_id = sn.store_id
       AND CAST(o.created_at_ist AS DATE) = sn.order_date_ist
    WHERE o.status = 'DELIVERED'
)
SELECT
    *,
    (gmv - refund_gmv) AS net_gmv,
    (gmv - discount) AS discounted_gmv,
    0.22 * (gmv - discount) AS goods_gross_profit,
    0.22 * (gmv - discount) + delivery_fee AS net_revenue,
    (0.22 * (gmv - discount) + delivery_fee) - rider_cost - packaging_cost - night_store_cost AS contribution_margin,
    -- Sensitivity: deducting gross margin lost on refunded goods (22% of refund GMV)
    (0.22 * (gmv - discount - refund_gmv) + delivery_fee) - rider_cost - packaging_cost - night_store_cost AS cm_refund_gm_adj,
    -- Strict sensitivity: assuming zero merchandise recovery on refunds (100% of refund GMV written off)
    (0.22 * (gmv - discount) + delivery_fee - refund_gmv) - rider_cost - packaging_cost - night_store_cost AS cm_refund_full_adj,
    -- Variable contribution margin (before fixed night store overhead)
    (0.22 * (gmv - discount) + delivery_fee) - rider_cost - packaging_cost AS variable_cm
FROM base;

-- 7. Cancelled non-test orders table (for cancellation rate diagnostics)
CREATE OR REPLACE TABLE fct_orders_cancelled AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.city,
    o.created_at_ist,
    CAST(o.created_at_ist AS DATE) AS order_date_ist,
    CAST(EXTRACT(HOUR FROM o.created_at_ist) AS INTEGER) AS hour_ist,
    CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', CAST(o.created_at_ist AS DATE)) / 7) + 1 AS INTEGER) AS week_num,
    (o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS is_post_launch,
    (EXTRACT(HOUR FROM o.created_at_ist) < 4) AS is_night,
    e.experiment_group,
    o.gmv
FROM stg_orders_real o
LEFT JOIN dim_experiment e
    ON o.customer_id = e.customer_id
WHERE o.status = 'CANCELLED';
