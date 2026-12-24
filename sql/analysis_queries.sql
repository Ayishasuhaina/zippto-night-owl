-- =============================================================================
-- Zippto Night Owl: Official Business Analysis Queries (12 Questions)
-- =============================================================================
-- Definitions:
--   * Night = orders placed between 00:00 and 04:00 IST (ist_hour IN (0, 1, 2, 3))
--   * Day   = all other hours (ist_hour >= 4)
--   * Since launch = created_at_ist >= '2026-09-28 00:00:00' (Weeks 9-16, 56 days)
--   * Cleaned data = non-test, deduplicated on order_id, city standardized, IST timestamps
--   * Refunds = separate negative-GMV rows ('Oxxxxxxx-R') linked to delivered orders
--               via base_order_id = order_id
-- =============================================================================


-- -----------------------------------------------------------------------------
-- Q1: Total delivered orders after cleaning (all 16 weeks)
-- -----------------------------------------------------------------------------
-- @query: q1_total_delivered_orders
SELECT
    COUNT(DISTINCT order_id) AS total_delivered_orders
FROM orders_cleaned
WHERE status = 'DELIVERED'
  AND is_test = 0;


-- -----------------------------------------------------------------------------
-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked
-- -----------------------------------------------------------------------------
-- @query: q2_net_gmv_by_city_since_launch
WITH delivered_since_launch AS (
    SELECT
        o.order_id,
        o.city,
        o.gmv,
        COALESCE(r.refunded_gmv, 0.0) AS refunded_gmv
    FROM orders_cleaned o
    LEFT JOIN (
        SELECT
            base_order_id,
            SUM(gmv) AS refunded_gmv
        FROM refunds_cleaned
        GROUP BY base_order_id
    ) r
        ON o.order_id = r.base_order_id
    WHERE o.status = 'DELIVERED'
      AND o.is_test = 0
      AND o.is_since_launch = 1
)
SELECT
    city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refunded_gmv), 2) AS refunded_gmv,
    ROUND(SUM(gmv + refunded_gmv), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(gmv + refunded_gmv) DESC) AS city_rank
FROM delivered_since_launch
GROUP BY city
ORDER BY city_rank;


-- -----------------------------------------------------------------------------
-- Q3: Night share of orders since launch (%)
-- -----------------------------------------------------------------------------
-- @query: q3_night_order_share
SELECT
    COUNT(*) AS total_orders_since_launch,
    SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) AS night_orders,
    SUM(CASE WHEN is_night = 0 THEN 1 ELSE 0 END) AS day_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct
FROM orders_cleaned
WHERE status = 'DELIVERED'
  AND is_test = 0
  AND is_since_launch = 1;


-- -----------------------------------------------------------------------------
-- Q4: Average order value (GMV) of night orders and day orders since launch
-- -----------------------------------------------------------------------------
-- @query: q4_aov_night_vs_day
SELECT
    CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS day_part,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(gmv), 2) AS avg_order_value_gmv
FROM orders_cleaned
WHERE status = 'DELIVERED'
  AND is_test = 0
  AND is_since_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;


-- -----------------------------------------------------------------------------
-- Q5: On-time delivery % (delivered_minutes <= promised_minutes) since launch
-- -----------------------------------------------------------------------------
-- @query: q5_ontime_pct_night_vs_day
SELECT
    CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS day_part,
    COUNT(*) AS delivered_orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(
        100.0 * SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) / COUNT(*),
        2
    ) AS on_time_pct
FROM orders_cleaned
WHERE status = 'DELIVERED'
  AND is_test = 0
  AND is_since_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;


-- -----------------------------------------------------------------------------
-- Q6: Contribution margin per order (Night vs Day since launch)
--     Includes fixed night store operating cost (INR 2,300 per night-enabled
--     store per night across all 56 nights, including store-nights with 0 orders).
-- -----------------------------------------------------------------------------
-- @query: q6_contribution_margin_night_vs_day
WITH order_economics AS (
    SELECT
        o.is_night,
        0.22 * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
        c.rider_cost_per_order,
        7.0 AS packaging_cost
    FROM orders_cleaned o
    JOIN cost_rider_by_hour c
        ON o.ist_hour = c.hour
    WHERE o.status = 'DELIVERED'
      AND o.is_test = 0
      AND o.is_since_launch = 1
),
night_store_fixed_cost AS (
    SELECT
        (SELECT COUNT(*) FROM stores WHERE night_enabled = 1)
        * (SELECT COUNT(DISTINCT ist_date) FROM orders_cleaned WHERE status = 'DELIVERED' AND is_test = 0 AND is_since_launch = 1)
        * 2300.0 AS total_night_store_cost
)
SELECT
    CASE WHEN e.is_night = 1 THEN 'Night' ELSE 'Day' END AS day_part,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(e.net_revenue), 2) AS total_net_revenue,
    ROUND(SUM(e.rider_cost_per_order), 2) AS total_rider_cost,
    ROUND(SUM(e.packaging_cost), 2) AS total_packaging_cost,
    ROUND(CASE WHEN e.is_night = 1 THEN f.total_night_store_cost ELSE 0.0 END, 2) AS total_night_store_cost,
    ROUND(
        (
            SUM(e.net_revenue - e.rider_cost_per_order - e.packaging_cost)
            - CASE WHEN e.is_night = 1 THEN f.total_night_store_cost ELSE 0.0 END
        ) / COUNT(*),
        2
    ) AS contribution_margin_per_order
FROM order_economics e
CROSS JOIN night_store_fixed_cost f
GROUP BY e.is_night
ORDER BY e.is_night DESC;


-- -----------------------------------------------------------------------------
-- Q7: City with the most negative contribution margin per night order
-- -----------------------------------------------------------------------------
-- @query: q7_city_night_contribution_margin
WITH launch_days AS (
    SELECT COUNT(DISTINCT ist_date) AS n_nights
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND is_test = 0
      AND is_since_launch = 1
),
city_store_nights AS (
    SELECT
        s.city,
        COUNT(*) * ld.n_nights * 2300.0 AS city_night_store_cost
    FROM stores s
    CROSS JOIN launch_days ld
    WHERE s.night_enabled = 1
    GROUP BY s.city
),
city_night_orders AS (
    SELECT
        o.city,
        COUNT(*) AS night_orders,
        SUM(0.22 * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue,
        SUM(c.rider_cost_per_order) AS rider_cost,
        SUM(7.0) AS packaging_cost
    FROM orders_cleaned o
    JOIN cost_rider_by_hour c
        ON o.ist_hour = c.hour
    WHERE o.status = 'DELIVERED'
      AND o.is_test = 0
      AND o.is_since_launch = 1
      AND o.is_night = 1
    GROUP BY o.city
)
SELECT
    o.city,
    o.night_orders,
    ROUND(o.net_revenue, 2) AS net_revenue,
    ROUND(o.rider_cost, 2) AS rider_cost,
    ROUND(o.packaging_cost, 2) AS packaging_cost,
    ROUND(csn.city_night_store_cost, 2) AS night_store_cost,
    ROUND(
        (o.net_revenue - o.rider_cost - o.packaging_cost - csn.city_night_store_cost) / o.night_orders,
        2
    ) AS contribution_margin_per_night_order
FROM city_night_orders o
JOIN city_store_nights csn
    ON o.city = csn.city
ORDER BY contribution_margin_per_night_order ASC;


-- -----------------------------------------------------------------------------
-- Q8: Night repeat customer rate (% with >= 2 night orders since launch)
-- -----------------------------------------------------------------------------
-- @query: q8_night_repeat_rate
WITH night_customer_orders AS (
    SELECT
        customer_id,
        COUNT(DISTINCT order_id) AS night_order_count
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND is_test = 0
      AND is_since_launch = 1
      AND is_night = 1
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_order_count >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(
        100.0 * SUM(CASE WHEN night_order_count >= 2 THEN 1 ELSE 0 END) / COUNT(*),
        2
    ) AS night_repeat_rate_pct
FROM night_customer_orders;


-- -----------------------------------------------------------------------------
-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch
-- -----------------------------------------------------------------------------
-- @query: q9_refund_rate_night_vs_day
WITH delivered_with_refunds AS (
    SELECT
        o.is_night,
        o.gmv AS delivered_gmv,
        COALESCE(ABS(r.refunded_gmv), 0.0) AS refunded_gmv_abs
    FROM orders_cleaned o
    LEFT JOIN (
        SELECT
            base_order_id,
            SUM(gmv) AS refunded_gmv
        FROM refunds_cleaned
        GROUP BY base_order_id
    ) r
        ON o.order_id = r.base_order_id
    WHERE o.status = 'DELIVERED'
      AND o.is_test = 0
      AND o.is_since_launch = 1
)
SELECT
    CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS day_part,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(delivered_gmv), 2) AS gross_gmv,
    ROUND(SUM(refunded_gmv_abs), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refunded_gmv_abs) / SUM(delivered_gmv), 2) AS refund_rate_pct
FROM delivered_with_refunds
GROUP BY is_night
ORDER BY is_night DESC;


-- -----------------------------------------------------------------------------
-- Q10: Number of duplicate order rows removed
-- -----------------------------------------------------------------------------
-- @query: q10_duplicates_removed
SELECT
    COUNT(*) AS total_raw_rows,
    COUNT(DISTINCT order_id) AS unique_raw_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS total_raw_duplicate_rows,
    SUM(CASE WHEN is_test = 'False' THEN 1 ELSE 0 END)
        - COUNT(DISTINCT CASE WHEN is_test = 'False' THEN order_id END) AS non_test_duplicate_rows_removed
FROM orders_raw;


-- -----------------------------------------------------------------------------
-- Q11: Number of raw rows with timestamps stamped in UTC
-- -----------------------------------------------------------------------------
-- @query: q11_raw_utc_rows
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN source_system = 'legacy_pos' OR created_at LIKE '%Z' THEN 1 ELSE 0 END) AS raw_utc_rows,
    SUM(CASE WHEN source_system = 'app' AND created_at NOT LIKE '%Z' THEN 1 ELSE 0 END) AS raw_ist_rows
FROM orders_raw;


-- -----------------------------------------------------------------------------
-- Q12: Experiment — night orders per assigned user & % lift
-- -----------------------------------------------------------------------------
-- @query: q12_experiment_night_orders_lift
WITH group_metrics AS (
    SELECT
        e.experiment_group,
        COUNT(DISTINCT e.customer_id) AS assigned_users,
        COUNT(o.order_id) AS night_delivered_orders,
        1.0 * COUNT(o.order_id) / COUNT(DISTINCT e.customer_id) AS night_orders_per_user
    FROM experiment_assignment e
    LEFT JOIN orders_cleaned o
        ON e.customer_id = o.customer_id
       AND o.status = 'DELIVERED'
       AND o.is_test = 0
       AND o.is_since_launch = 1
       AND o.is_night = 1
    GROUP BY e.experiment_group
)
SELECT
    g.experiment_group,
    g.assigned_users,
    g.night_delivered_orders,
    ROUND(g.night_orders_per_user, 6) AS night_orders_per_user,
    ROUND(
        100.0 * (g.night_orders_per_user - c.night_orders_per_user) / c.night_orders_per_user,
        2
    ) AS pct_lift_vs_control
FROM group_metrics g
CROSS JOIN (
    SELECT night_orders_per_user
    FROM group_metrics
    WHERE experiment_group = 'control'
) c
ORDER BY g.experiment_group DESC;
