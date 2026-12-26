-- =============================================================================
-- Zippto Night Owl: M2 Unit Economics Deep Dive (DuckDB SQL)
-- =============================================================================

-- 1. Margin build-up by hour band (post-launch)
SELECT
    hour_band,
    COUNT(*) AS orders,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS order_share_pct,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(gmv - discount), 2) AS avg_discounted_gmv,
    ROUND(AVG(goods_gross_profit), 2) AS avg_goods_gp_22pct,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(rider_cost), 2) AS avg_rider_cost,
    ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
    ROUND(AVG(night_store_cost), 2) AS avg_store_cost,
    ROUND(AVG(variable_cm), 2) AS avg_variable_cm,
    ROUND(AVG(contribution_margin), 2) AS avg_contribution_margin,
    ROUND(AVG(cm_refund_gm_adj), 2) AS avg_cm_refund_22pct_adj,
    ROUND(AVG(cm_refund_full_adj), 2) AS avg_cm_refund_100pct_adj,
    ROUND(SUM(contribution_margin), 2) AS total_cm,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM fct_orders_delivered
WHERE is_post_launch
GROUP BY hour_band
ORDER BY CASE hour_band
    WHEN 'Night (00–04)' THEN 1
    WHEN 'Morning (06–12)' THEN 2
    WHEN 'Afternoon (12–17)' THEN 3
    WHEN 'Evening Peak (17–22)' THEN 4
    WHEN 'Late Evening (22–24)' THEN 5
END;

-- 2. Margin build-up by city x daypart (post-launch)
SELECT
    city,
    daypart,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(goods_gross_profit), 2) AS avg_goods_gp,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(rider_cost), 2) AS avg_rider_cost,
    ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
    ROUND(AVG(night_store_cost), 2) AS avg_store_cost,
    ROUND(AVG(variable_cm), 2) AS avg_variable_cm,
    ROUND(AVG(contribution_margin), 2) AS avg_cm,
    ROUND(AVG(cm_refund_gm_adj), 2) AS avg_cm_refund_22pct_adj,
    ROUND(SUM(contribution_margin), 2) AS total_cm,
    ROUND(SUM(gmv), 2) AS total_gmv,
    ROUND(SUM(net_gmv), 2) AS total_net_gmv,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM fct_orders_delivered
WHERE is_post_launch
GROUP BY city, daypart
ORDER BY city, daypart DESC;

-- 3. Margin build-up by city x hour band (post-launch)
SELECT
    city,
    hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(rider_cost), 2) AS avg_rider_cost,
    ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
    ROUND(AVG(night_store_cost), 2) AS avg_store_cost,
    ROUND(AVG(contribution_margin), 2) AS avg_cm,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_delivered
WHERE is_post_launch
GROUP BY city, hour_band
ORDER BY city, CASE hour_band
    WHEN 'Night (00–04)' THEN 1
    WHEN 'Morning (06–12)' THEN 2
    WHEN 'Afternoon (12–17)' THEN 3
    WHEN 'Evening Peak (17–22)' THEN 4
    WHEN 'Late Evening (22–24)' THEN 5
END;

-- 4. Hourly economics (00-03 and 06-23 IST, post-launch)
SELECT
    hour_ist,
    daypart,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(rider_cost), 2) AS avg_rider_cost,
    ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
    ROUND(AVG(night_store_cost), 2) AS avg_store_cost,
    ROUND(AVG(contribution_margin), 2) AS avg_cm,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_delivered
WHERE is_post_launch
GROUP BY hour_ist, daypart
ORDER BY hour_ist;

-- 5. Breakeven analysis inputs by city (night orders per store-night needed)
SELECT
    city,
    COUNT(*) AS night_orders,
    ROUND(COUNT(*) / (4.0 * 56.0), 2) AS actual_orders_per_store_night,
    ROUND(AVG(variable_cm), 2) AS avg_variable_cm_per_order,
    CASE
        WHEN AVG(variable_cm) > 0 THEN ROUND(2300.0 / AVG(variable_cm), 1)
        ELSE NULL
    END AS breakeven_orders_per_store_night,
    ROUND(AVG(gmv), 2) AS actual_aov,
    ROUND(AVG(discount), 2) AS actual_discount,
    ROUND(AVG(delivery_fee), 2) AS actual_delivery_fee
FROM fct_orders_delivered
WHERE is_post_launch AND is_night
GROUP BY city
ORDER BY avg_variable_cm_per_order DESC;

-- 6. Store-level night profitability (all 16 night-enabled stores)
SELECT
    s.city,
    s.store_id,
    COUNT(o.order_id) AS night_orders,
    ROUND(COUNT(o.order_id) / 56.0, 2) AS orders_per_night,
    ROUND(AVG(o.gmv), 2) AS aov_gmv,
    ROUND(AVG(o.variable_cm), 2) AS avg_variable_cm,
    ROUND(AVG(o.contribution_margin), 2) AS avg_cm,
    ROUND(SUM(o.contribution_margin), 2) AS total_cm,
    ROUND(100.0 * AVG(CASE WHEN o.is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * SUM(o.refund_gmv) / SUM(o.gmv), 2) AS refund_rate_pct
FROM dim_stores s
LEFT JOIN fct_orders_delivered o
    ON s.store_id = o.store_id AND o.is_post_launch AND o.is_night
WHERE s.night_enabled
GROUP BY s.city, s.store_id
ORDER BY avg_cm ASC;
