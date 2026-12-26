-- =============================================================================
-- Zippto Night Owl: The 12 Business Questions (DuckDB SQL)
-- =============================================================================
-- Every query runs directly against the modeled DuckDB database created by
-- sql/01_clean_and_model.sql.
-- =============================================================================

-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders_all_16_weeks
FROM fct_orders_delivered;

-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked.
SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS gmv_rank,
    city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv
FROM fct_orders_delivered
WHERE is_post_launch
GROUP BY city
ORDER BY gmv_rank;

-- Q3: Share of orders since launch that are night orders (%).
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_post_launch_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_order_share_pct
FROM fct_orders_delivered
WHERE is_post_launch;

-- Q4: Average order value (GMV) of night and day orders since launch.
SELECT
    daypart,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv
FROM fct_orders_delivered
WHERE is_post_launch
GROUP BY daypart
ORDER BY daypart DESC;

-- Q5: On-time % (delivered within promised minutes) for night and day orders since launch.
SELECT
    daypart,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 4) AS on_time_pct
FROM fct_orders_delivered
WHERE is_post_launch
GROUP BY daypart
ORDER BY daypart DESC;

-- Q6: Contribution margin per order for night and day orders since launch
--     (net revenue after discounts, minus rider, packaging and night store cost,
--     including store-nights with no orders).
WITH store_night_total AS (
    SELECT
        SUM(fixed_night_store_cost) AS total_night_store_cost,
        COUNT(*) AS total_store_nights,
        SUM(CASE WHEN night_orders_in_store_night = 0 THEN 1 ELSE 0 END) AS zero_order_store_nights
    FROM dim_store_nights
),
agg AS (
    SELECT
        daypart,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(discount) AS discount,
        SUM(delivery_fee) AS delivery_fee,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost
    FROM fct_orders_delivered
    WHERE is_post_launch
    GROUP BY daypart
)
SELECT
    a.daypart,
    a.orders,
    ROUND(a.net_revenue / a.orders, 2) AS net_revenue_per_order,
    ROUND(a.rider_cost / a.orders, 2) AS rider_cost_per_order,
    ROUND(a.packaging_cost / a.orders, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN a.daypart = 'Night' THEN s.total_night_store_cost / a.orders ELSE 0.0 END, 2) AS store_cost_per_order,
    ROUND(
        (a.net_revenue - a.rider_cost - a.packaging_cost
         - CASE WHEN a.daypart = 'Night' THEN s.total_night_store_cost ELSE 0.0 END) / a.orders,
        2
    ) AS contribution_margin_per_order,
    s.total_store_nights,
    s.zero_order_store_nights
FROM agg a
CROSS JOIN store_night_total s
ORDER BY a.daypart DESC;

-- Q7: Which city has the most negative contribution margin per night order?
WITH city_store_nights AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        SUM(fixed_night_store_cost) AS total_store_cost
    FROM dim_store_nights
    GROUP BY city
),
city_night AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost
    FROM fct_orders_delivered
    WHERE is_post_launch AND is_night
    GROUP BY city
)
SELECT
    c.city,
    c.night_orders,
    ROUND(c.net_revenue / c.night_orders, 2) AS net_rev_per_order,
    ROUND(c.rider_cost / c.night_orders, 2) AS rider_per_order,
    ROUND(c.packaging_cost / c.night_orders, 2) AS packaging_per_order,
    ROUND(s.total_store_cost / c.night_orders, 2) AS store_cost_per_order,
    ROUND((c.net_revenue - c.rider_cost - c.packaging_cost - s.total_store_cost) / c.night_orders, 2) AS cm_per_night_order,
    ROUND(c.net_revenue - c.rider_cost - c.packaging_cost - s.total_store_cost, 2) AS total_night_cm
FROM city_night c
JOIN city_store_nights s USING (city)
ORDER BY cm_per_night_order ASC;

-- Q8: Night repeat rate: of customers with >= 1 night order since launch, what % placed >= 2?
WITH per_customer AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM fct_orders_delivered
    WHERE is_post_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_repeat_rate_pct
FROM per_customer;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
SELECT
    daypart,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_refunded THEN 1 ELSE 0 END) AS refunded_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 4) AS refund_rate_gmv_pct,
    ROUND(100.0 * SUM(CASE WHEN is_refunded THEN 1.0 ELSE 0.0 END) / COUNT(*), 4) AS refund_rate_order_pct
FROM fct_orders_delivered
WHERE is_post_launch
GROUP BY daypart
ORDER BY daypart DESC;

-- Q10: How many duplicate order rows did you remove?
SELECT
    COUNT(*) AS total_raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed
FROM raw_orders;

-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT
    SUM(CASE WHEN RIGHT(created_at_raw, 1) = 'Z' THEN 1 ELSE 0 END) AS raw_rows_utc,
    COUNT(*) AS total_raw_rows,
    ROUND(100.0 * SUM(CASE WHEN RIGHT(created_at_raw, 1) = 'Z' THEN 1 ELSE 0 END) / COUNT(*), 4) AS pct_utc
FROM raw_orders;

-- Q12: Experiment — night orders per assigned user in free_delivery vs control since launch, and % lift.
WITH per_user AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COALESCE(n.night_orders, 0) AS night_orders
    FROM dim_experiment e
    LEFT JOIN (
        SELECT customer_id, COUNT(*) AS night_orders
        FROM fct_orders_delivered
        WHERE is_post_launch AND is_night
        GROUP BY customer_id
    ) n ON e.customer_id = n.customer_id
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS night_orders_per_user
    FROM per_user
    GROUP BY experiment_group
)
SELECT
    f.assigned_users AS free_delivery_users,
    f.total_night_orders AS free_delivery_orders,
    ROUND(f.night_orders_per_user, 6) AS free_delivery_orders_per_user,
    c.assigned_users AS control_users,
    c.total_night_orders AS control_orders,
    ROUND(c.night_orders_per_user, 6) AS control_orders_per_user,
    ROUND(100.0 * (f.night_orders_per_user - c.night_orders_per_user) / c.night_orders_per_user, 4) AS pct_lift
FROM grp f
CROSS JOIN grp c
WHERE f.experiment_group = 'free_delivery'
  AND c.experiment_group = 'control';
