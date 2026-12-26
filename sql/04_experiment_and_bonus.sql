-- =============================================================================
-- Zippto Night Owl: M4 Experiment Readout & Bonus Day-Halo Base (DuckDB SQL)
-- =============================================================================

-- 1. User-level panel combining pre-launch (W1-W8), post-launch night (W9-W16),
--    and post-launch day (W9-W16) for all 42,000 assigned users.
CREATE OR REPLACE TABLE agg_user_experiment AS
WITH pre AS (
    SELECT
        customer_id,
        COUNT(*) AS pre_day_orders,
        SUM(gmv) AS pre_day_gmv,
        SUM(contribution_margin) AS pre_day_cm
    FROM fct_orders_delivered
    WHERE NOT is_post_launch
    GROUP BY customer_id
),
post_night AS (
    SELECT
        customer_id,
        COUNT(*) AS post_night_orders,
        SUM(gmv) AS post_night_gmv,
        SUM(discount) AS post_night_discount,
        SUM(delivery_fee) AS post_night_fee,
        SUM(net_revenue) AS post_night_net_rev,
        SUM(rider_cost) AS post_night_rider_cost,
        SUM(packaging_cost) AS post_night_pkg_cost,
        SUM(night_store_cost) AS post_night_store_cost,
        SUM(variable_cm) AS post_night_var_cm,
        SUM(contribution_margin) AS post_night_cm,
        SUM(refund_gmv) AS post_night_refund_gmv
    FROM fct_orders_delivered
    WHERE is_post_launch AND is_night
    GROUP BY customer_id
),
post_day AS (
    SELECT
        customer_id,
        COUNT(*) AS post_day_orders,
        SUM(gmv) AS post_day_gmv,
        SUM(contribution_margin) AS post_day_cm
    FROM fct_orders_delivered
    WHERE is_post_launch AND NOT is_night
    GROUP BY customer_id
)
SELECT
    e.customer_id,
    e.experiment_group,
    e.assigned_at,
    c.city,
    c.signup_date,
    DATE_DIFF('day', c.signup_date, DATE '2026-09-28') AS tenure_days_at_launch,
    COALESCE(p.pre_day_orders, 0) AS pre_day_orders,
    COALESCE(p.pre_day_gmv, 0.0) AS pre_day_gmv,
    COALESCE(p.pre_day_cm, 0.0) AS pre_day_cm,
    COALESCE(pn.post_night_orders, 0) AS post_night_orders,
    (COALESCE(pn.post_night_orders, 0) >= 1) AS converted_night,
    (COALESCE(pn.post_night_orders, 0) >= 2) AS repeat_night,
    COALESCE(pn.post_night_gmv, 0.0) AS post_night_gmv,
    COALESCE(pn.post_night_discount, 0.0) AS post_night_discount,
    COALESCE(pn.post_night_fee, 0.0) AS post_night_fee,
    COALESCE(pn.post_night_net_rev, 0.0) AS post_night_net_rev,
    COALESCE(pn.post_night_rider_cost, 0.0) AS post_night_rider_cost,
    COALESCE(pn.post_night_pkg_cost, 0.0) AS post_night_pkg_cost,
    COALESCE(pn.post_night_store_cost, 0.0) AS post_night_store_cost,
    COALESCE(pn.post_night_var_cm, 0.0) AS post_night_var_cm,
    COALESCE(pn.post_night_cm, 0.0) AS post_night_cm,
    COALESCE(pn.post_night_refund_gmv, 0.0) AS post_night_refund_gmv,
    COALESCE(pd.post_day_orders, 0) AS post_day_orders,
    COALESCE(pd.post_day_gmv, 0.0) AS post_day_gmv,
    COALESCE(pd.post_day_cm, 0.0) AS post_day_cm,
    COALESCE(pn.post_night_cm, 0.0) + COALESCE(pd.post_day_cm, 0.0) AS post_total_cm,
    COALESCE(pn.post_night_orders, 0) + COALESCE(pd.post_day_orders, 0) AS post_total_orders
FROM dim_experiment e
JOIN dim_customers c USING (customer_id)
LEFT JOIN pre p USING (customer_id)
LEFT JOIN post_night pn USING (customer_id)
LEFT JOIN post_day pd USING (customer_id);

-- 2. Weekly experiment metrics (novelty effect check, W9-W16)
SELECT
    w.week_num,
    e.experiment_group,
    COUNT(DISTINCT e.customer_id) AS assigned_users,
    COUNT(o.order_id) AS night_orders,
    COUNT(DISTINCT o.customer_id) AS active_night_users,
    ROUND(1.0 * COUNT(o.order_id) / COUNT(DISTINCT e.customer_id), 6) AS orders_per_user,
    ROUND(100.0 * COUNT(DISTINCT o.customer_id) / COUNT(DISTINCT e.customer_id), 4) AS conversion_pct,
    ROUND(AVG(o.gmv), 2) AS aov_gmv,
    ROUND(AVG(o.contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(o.contribution_margin) / COUNT(DISTINCT e.customer_id), 4) AS cm_per_user
FROM (SELECT UNNEST(range(9, 17)) AS week_num) w
CROSS JOIN dim_experiment e
LEFT JOIN fct_orders_delivered o
    ON e.customer_id = o.customer_id
   AND o.week_num = w.week_num
   AND o.is_night
GROUP BY w.week_num, e.experiment_group
ORDER BY w.week_num, e.experiment_group;

-- 3. Pre-launch vs post-launch day orders by night-adopter status (Bonus 1: Day Halo DiD)
SELECT
    (post_night_orders >= 1) AS is_night_user,
    experiment_group,
    COUNT(*) AS users,
    ROUND(AVG(pre_day_orders), 4) AS avg_pre_day_orders,
    ROUND(AVG(post_day_orders), 4) AS avg_post_day_orders,
    ROUND(AVG(post_day_orders - pre_day_orders), 4) AS avg_day_order_change,
    ROUND(AVG(pre_day_gmv), 2) AS avg_pre_day_gmv,
    ROUND(AVG(post_day_gmv), 2) AS avg_post_day_gmv,
    ROUND(AVG(post_day_cm - pre_day_cm), 2) AS avg_day_cm_change
FROM agg_user_experiment
GROUP BY 1, 2
ORDER BY 1 DESC, 2;
