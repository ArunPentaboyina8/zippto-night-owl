-- =====================================================================
-- 03_unit_economics.sql : contribution margin build-up per order.
--
--   GMV
--   - discount                         = GMV after discount
--   x 22% gross margin on goods        = goods margin
--   + delivery fee                     = NET REVENUE      (cost_sheet.json)
--   - rider cost (by IST hour)         (cost_rider_by_hour.csv)
--   - packaging (Rs 7)
--   - night store cost                 = CONTRIBUTION MARGIN
--
-- Night store cost = Rs 2,300 per night-enabled store per night
-- (00:00-04:00 IST) for EVERY night since launch, spread over that
-- store-night's orders. A store-night with zero orders still costs Rs 2,300,
-- so aggregates add that unallocated cost back (see store_nights).
-- =====================================================================

-- Every (night-enabled store x night since launch) pair, with its orders.
CREATE OR REPLACE TABLE store_nights AS
WITH nights AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28',
                         (SELECT max(order_date) FROM orders_clean),
                         INTERVAL 1 DAY) g(d)
),
grid AS (
    SELECT s.store_id, s.city, n.night_date
    FROM stores s CROSS JOIN nights n
    WHERE s.night_enabled
)
SELECT g.*,
       (SELECT night_store_cost_per_store_per_night_inr FROM cost_sheet) AS store_cost,
       count(d.order_id) AS night_orders
FROM grid g
LEFT JOIN delivered d
       ON d.store_id = g.store_id AND d.order_date = g.night_date AND d.is_night
GROUP BY ALL;

-- Order-level margin (delivered orders only).
CREATE OR REPLACE TABLE order_margin AS
SELECT
    d.*,
    d.gmv - d.discount                                         AS gmv_after_discount,
    cs.gross_margin_on_goods * (d.gmv - d.discount)            AS goods_margin,
    cs.gross_margin_on_goods * (d.gmv - d.discount) + d.delivery_fee
                                                               AS net_revenue,
    rc.rider_cost_per_order                                    AS rider_cost,
    cs.packaging_cost_per_order                                AS packaging_cost,
    CASE WHEN d.is_night AND d.since_launch
         THEN sn.store_cost / sn.night_orders ELSE 0 END       AS store_cost_alloc,
    cs.gross_margin_on_goods * (d.gmv - d.discount) + d.delivery_fee
      - rc.rider_cost_per_order - cs.packaging_cost_per_order  AS cm_before_store,
    cs.gross_margin_on_goods * (d.gmv - d.discount) + d.delivery_fee
      - rc.rider_cost_per_order - cs.packaging_cost_per_order
      - CASE WHEN d.is_night AND d.since_launch
             THEN sn.store_cost / sn.night_orders ELSE 0 END   AS contribution_margin
FROM delivered d
CROSS JOIN cost_sheet cs
JOIN rider_cost rc ON rc.hour = d.hour_ist
LEFT JOIN store_nights sn
       ON sn.store_id = d.store_id AND sn.night_date = d.order_date;

-- Store cost of store-nights that had NO orders (cannot sit on any order).
CREATE OR REPLACE VIEW unallocated_store_cost AS
SELECT city, sum(store_cost) AS cost, count(*) AS empty_store_nights
FROM store_nights WHERE night_orders = 0 GROUP BY city;

-- Margin waterfall per order, since launch, by band (night/day) and city.
CREATE OR REPLACE TABLE margin_by_city_band AS
SELECT
    city,
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END             AS band,
    count(*)                                                   AS orders,
    avg(gmv)                                                   AS gmv,
    avg(discount)                                              AS discount,
    avg(goods_margin)                                          AS goods_margin,
    avg(delivery_fee)                                          AS delivery_fee,
    avg(net_revenue)                                           AS net_revenue,
    avg(rider_cost)                                            AS rider_cost,
    avg(packaging_cost)                                        AS packaging,
    (sum(store_cost_alloc)
      + CASE WHEN is_night THEN coalesce(max(u.cost), 0) ELSE 0 END) / count(*)
                                                               AS store_cost,
    (sum(contribution_margin)
      - CASE WHEN is_night THEN coalesce(max(u.cost), 0) ELSE 0 END) / count(*)
                                                               AS cm_per_order
FROM order_margin m
LEFT JOIN unallocated_store_cost u USING (city)
WHERE since_launch
GROUP BY city, is_night
ORDER BY band, city;

-- Same build-up by hour band (all cities), since launch.
CREATE OR REPLACE TABLE margin_by_hour_band AS
SELECT
    hour_band,
    count(*)                       AS orders,
    avg(gmv)                       AS gmv,
    avg(discount)                  AS discount,
    avg(net_revenue)               AS net_revenue,
    avg(rider_cost)                AS rider_cost,
    avg(packaging_cost)            AS packaging,
    (sum(store_cost_alloc) + CASE WHEN hour_band LIKE '1%'
        THEN (SELECT coalesce(sum(cost),0) FROM unallocated_store_cost) ELSE 0 END) / count(*)
                                   AS store_cost,
    (sum(contribution_margin) - CASE WHEN hour_band LIKE '1%'
        THEN (SELECT coalesce(sum(cost),0) FROM unallocated_store_cost) ELSE 0 END) / count(*)
                                   AS cm_per_order,
    sum(contribution_margin)       AS total_cm
FROM order_margin
WHERE since_launch
GROUP BY hour_band
ORDER BY hour_band;
