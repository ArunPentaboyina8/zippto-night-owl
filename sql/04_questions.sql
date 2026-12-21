-- =====================================================================
-- 04_questions.sql : the 12 business questions.
-- Each block starts with "-- @Qn <title>"; src/run_pipeline.py runs each
-- block and writes the query + result into outputs/answers.md.
-- Base: cleaned DELIVERED orders (view "delivered"). Night = 00:00-04:00
-- IST. Since launch = on/after 2026-09-28 00:00 IST.
-- =====================================================================

-- @Q1 Delivered orders after cleaning (all 16 weeks)
SELECT count(*) AS delivered_orders
FROM delivered;

-- @Q2 Net GMV (GMV minus refunds) by city since launch, ranked
SELECT
    rank() OVER (ORDER BY sum(gmv) - sum(refund_amount) DESC) AS rank,
    city,
    round(sum(gmv), 2)                        AS gmv,
    round(sum(refund_amount), 2)              AS refunds,
    round(sum(gmv) - sum(refund_amount), 2)   AS net_gmv
FROM delivered
WHERE since_launch
GROUP BY city
ORDER BY rank;

-- @Q3 Share of orders since launch that are night orders (%)
SELECT
    count(*) FILTER (WHERE is_night)                               AS night_orders,
    count(*)                                                       AS all_orders,
    round(100.0 * count(*) FILTER (WHERE is_night) / count(*), 2)  AS night_share_pct
FROM delivered
WHERE since_launch;

-- @Q4 Average order value (GMV) of night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS band,
    count(*)                                       AS orders,
    round(avg(gmv), 2)                             AS aov_gmv
FROM delivered
WHERE since_launch
GROUP BY band
ORDER BY band DESC;

-- @Q5 On-time % (delivered within promised minutes), night vs day, since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END   AS band,
    count(*)                                         AS orders,
    round(100.0 * avg(CAST(on_time AS INTEGER)), 2)  AS on_time_pct
FROM delivered
WHERE since_launch
GROUP BY band
ORDER BY band DESC;

-- @Q6 Contribution margin per order, night vs day, since launch (incl. store-nights with no orders)
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END            AS band,
    count(*)                                                  AS orders,
    round(avg(net_revenue), 2)                                AS net_revenue_per_order,
    round(avg(rider_cost), 2)                                 AS rider_cost_per_order,
    round(avg(packaging_cost), 2)                             AS packaging_per_order,
    round((sum(store_cost_alloc)
           + CASE WHEN is_night THEN (SELECT coalesce(sum(cost),0) FROM unallocated_store_cost) ELSE 0 END)
          / count(*), 2)                                      AS store_cost_per_order,
    round((sum(contribution_margin)
           - CASE WHEN is_night THEN (SELECT coalesce(sum(cost),0) FROM unallocated_store_cost) ELSE 0 END)
          / count(*), 2)                                      AS cm_per_order
FROM order_margin
WHERE since_launch
GROUP BY is_night
ORDER BY band DESC;

-- @Q7 City with the most negative contribution margin per night order (since launch)
SELECT city, orders AS night_orders, round(cm_per_order, 2) AS cm_per_night_order
FROM margin_by_city_band
WHERE band = 'Night'
ORDER BY cm_per_order ASC;

-- @Q8 Night repeat rate: of customers with a night order since launch, % with 2+ night orders
WITH c AS (
    SELECT customer_id, count(*) AS night_orders
    FROM delivered
    WHERE since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    count(*)                                                        AS night_customers,
    count(*) FILTER (WHERE night_orders >= 2)                       AS repeat_customers,
    round(100.0 * count(*) FILTER (WHERE night_orders >= 2) / count(*), 2) AS night_repeat_rate_pct
FROM c;

-- @Q9 Refund rate (refunded GMV as % of GMV), night vs day, since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END             AS band,
    round(sum(gmv), 2)                                         AS gmv,
    round(sum(refund_amount), 2)                               AS refunded_gmv,
    round(100.0 * sum(refund_amount) / sum(gmv), 2)            AS refund_rate_pct
FROM delivered
WHERE since_launch
GROUP BY band
ORDER BY band DESC;

-- @Q10 Duplicate order rows removed
SELECT
    count(*)                              AS raw_rows,
    count(DISTINCT order_id)              AS unique_order_ids,
    count(*) - count(DISTINCT order_id)   AS duplicate_rows_removed
FROM orders_std;

-- @Q11 Raw rows with timestamps in UTC
SELECT
    count(*) FILTER (WHERE ts_was_utc)    AS utc_rows,
    count(*)                              AS raw_rows,
    round(100.0 * count(*) FILTER (WHERE ts_was_utc) / count(*), 2) AS utc_pct
FROM orders_std;

-- @Q12 Experiment: night orders per assigned user, free delivery vs control, since launch, % lift
WITH users AS (
    SELECT experiment_group, count(*) AS assigned_users
    FROM assignment GROUP BY experiment_group
),
night AS (
    SELECT experiment_group, count(*) AS night_orders
    FROM delivered
    WHERE since_launch AND is_night
    GROUP BY experiment_group
),
r AS (
    SELECT u.experiment_group, u.assigned_users, n.night_orders,
           n.night_orders / u.assigned_users AS night_orders_per_user
    FROM users u JOIN night n USING (experiment_group)
)
SELECT experiment_group, assigned_users, night_orders,
       round(night_orders_per_user, 4) AS night_orders_per_user,
       round(100.0 * (night_orders_per_user
             / (SELECT night_orders_per_user FROM r WHERE experiment_group = 'control') - 1), 2)
                                       AS lift_vs_control_pct
FROM r
ORDER BY experiment_group DESC;
