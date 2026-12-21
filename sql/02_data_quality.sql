-- =====================================================================
-- 02_data_quality.sql : every data issue, rows affected, fix, and
-- row counts before/after. Builds table dq_log + dq_checks.
-- =====================================================================

CREATE OR REPLACE TABLE dq_log AS
WITH
raw_n      AS (SELECT count(*) n FROM raw_orders),
dup_n      AS (SELECT count(*) - count(DISTINCT order_id) n FROM orders_std),
dedup_n    AS (SELECT count(*) n FROM orders_dedup),
test_n     AS (SELECT count(*) n FROM orders_dedup WHERE is_test),
after_test AS (SELECT count(*) n FROM orders_dedup WHERE NOT is_test),
refund_n   AS (SELECT count(*) n FROM orders_dedup WHERE NOT is_test AND status = 'REFUNDED'),
clean_n    AS (SELECT count(*) n FROM orders_clean),
cancel_n   AS (SELECT count(*) n FROM orders_clean WHERE status = 'CANCELLED'),
deliv_n    AS (SELECT count(*) n FROM orders_clean WHERE status = 'DELIVERED'),
city_n     AS (SELECT count(*) n FROM orders_std WHERE city_raw <> city),
utc_n      AS (SELECT count(*) n FROM orders_std WHERE ts_was_utc),
night_shift AS (  -- rows whose night/day label flips if UTC is NOT converted
    SELECT count(*) n FROM orders_std
    WHERE ts_was_utc
      AND (hour(created_at_ist) < 4) <> (hour(created_at_ist - INTERVAL 330 MINUTE) < 4))
SELECT * FROM (VALUES
 (1, 'Duplicate order rows',
     'Same order_id appears twice (3,702 ids). Only some pairs are byte-identical; the rest differ only in timestamp format (UTC vs IST) or city spelling.',
     (SELECT n FROM dup_n),
     'Normalise timestamps + city first, then keep 1 row per order_id (first raw row).',
     (SELECT n FROM raw_n), (SELECT n FROM dedup_n)),
 (2, 'City spellings',
     '13 spellings for 4 cities (Bombay, mumbai, Bangalore, BLR, bengaluru<space>, Gurgaon, gurugram, Hyd, hyderabad).',
     (SELECT n FROM city_n),
     'lower(trim()) + alias map to Mumbai / Bengaluru / Gurugram / Hyderabad. Verified against stores.csv city: 0 mismatches.',
     (SELECT n FROM raw_n), (SELECT n FROM raw_n)),
 (3, 'UTC and IST timestamps mixed',
     'All legacy_pos rows are UTC (ISO with Z); app rows are IST. Counted on raw rows.',
     (SELECT n FROM utc_n),
     'Add 5h30m to UTC rows. Without this fix, ' || (SELECT n FROM night_shift) || ' rows land in the wrong night/day bucket.',
     (SELECT n FROM raw_n), (SELECT n FROM raw_n)),
 (4, 'Test orders',
     'is_test = True, customer C_TEST_QA, order id starting T, GMV = 1.00 (all four agree). Counted after de-duplication.',
     (SELECT n FROM test_n),
     'Removed.',
     (SELECT n FROM dedup_n), (SELECT n FROM after_test)),
 (5, 'Refunds as negative rows',
     'Status REFUNDED, id <order>-R, negative GMV, created_at = refund time. Not orders.',
     (SELECT n FROM refund_n),
     'Moved to a refunds table, linked to the original order by order_id; refund amount attributed to the original order''s time/city.',
     (SELECT n FROM after_test), (SELECT n FROM clean_n)),
 (6, 'Cancelled orders',
     'Status CANCELLED, no delivered_minutes.',
     (SELECT n FROM cancel_n),
     'Kept in orders_clean for cancellation analysis; excluded from all delivered-order metrics.',
     (SELECT n FROM clean_n), (SELECT n FROM deliv_n))
) AS t(step, issue, detail, rows_affected, fix, rows_before, rows_after);

-- Sanity checks: each should return 0 (or TRUE) for the cleaning to be valid.
CREATE OR REPLACE TABLE dq_checks AS
SELECT * FROM (VALUES
 ('Duplicate pairs that still differ after normalising time + city (expect 0)',
   (SELECT count(*) FROM orders_std a JOIN orders_std b
      ON a.order_id = b.order_id AND a.raw_row < b.raw_row
    WHERE (a.created_at_ist, a.city, a.status, a.gmv, a.discount, a.delivery_fee,
           coalesce(a.promo_code,''), a.promised_minutes, coalesce(a.delivered_minutes,-1),
           a.customer_id, a.store_id, a.rider_id, a.is_test)
       IS DISTINCT FROM
          (b.created_at_ist, b.city, b.status, b.gmv, b.discount, b.delivery_fee,
           coalesce(b.promo_code,''), b.promised_minutes, coalesce(b.delivered_minutes,-1),
           b.customer_id, b.store_id, b.rider_id, b.is_test))),
 ('Byte-identical duplicate rows (what SELECT DISTINCT would catch)',
   (SELECT count(*) FROM raw_orders) - (SELECT count(*) FROM (SELECT DISTINCT * EXCLUDE (raw_row) FROM raw_orders))),
 ('Rows with unmapped city (expect 0)',
   (SELECT count(*) FROM orders_std WHERE city IS NULL)),
 ('Order city <> store city (expect 0)',
   (SELECT count(*) FROM orders_std o JOIN stores s USING (store_id) WHERE o.city <> s.city)),
 ('Night orders before launch AFTER UTC fix (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE is_night AND NOT since_launch)),
 ('Night orders before launch if UTC were NOT fixed (shows why it matters)',
   (SELECT count(*) FROM orders_std WHERE NOT is_test AND status = 'DELIVERED'
      AND hour(strptime(replace(replace(created_at_raw,'T',' '),'Z',''), '%Y-%m-%d %H:%M:%S')) < 4
      AND strptime(replace(replace(created_at_raw,'T',' '),'Z',''), '%Y-%m-%d %H:%M:%S') < TIMESTAMP '2026-09-28')),
 ('Night orders from stores that are not night-enabled (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE is_night AND NOT night_enabled)),
 ('Refunds with no matching original order (expect 0)',
   (SELECT count(*) FROM refunds r LEFT JOIN orders_clean o USING (order_id) WHERE o.order_id IS NULL)),
 ('Refunds linked to a non-delivered order (expect 0)',
   (SELECT count(*) FROM refunds r JOIN orders_clean o USING (order_id) WHERE o.status <> 'DELIVERED')),
 ('Orders refunded more than their GMV (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE refund_amount > gmv + 0.005)),
 ('Delivered orders with no experiment group (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE experiment_group IS NULL)),
 ('Delivered orders with discount > GMV (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE status = 'DELIVERED' AND discount > gmv)),
 ('Rider city <> order city (expect 0)',
   (SELECT count(*) FROM orders_clean o JOIN riders r USING (rider_id) WHERE r.city <> o.city)),
 ('Orders with unknown store / rider / customer id (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE store_id NOT IN (SELECT store_id FROM stores)
       OR rider_id NOT IN (SELECT rider_id FROM riders)
       OR customer_id NOT IN (SELECT customer_id FROM customers))),
 ('Orders placed before the customer signed up (expect 0)',
   (SELECT count(*) FROM orders_clean o JOIN customers c USING (customer_id) WHERE o.order_date < c.signup_date)),
 ('Promo discount not = 15% of GMV capped at Rs 75 (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE status = 'DELIVERED' AND promo_code IS NOT NULL
      AND abs(discount - least(round(0.15 * gmv, 2), 75)) > 0.02)),
 ('Delivery fee breaks the rule: day 15, night 25 control / 0 free (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE status = 'DELIVERED' AND NOT (
      (NOT is_night AND delivery_fee = 15)
      OR (is_night AND experiment_group = 'control' AND delivery_fee = 25)
      OR (is_night AND experiment_group = 'free_delivery' AND delivery_fee = 0)))),
 ('Promised minutes break the rule: night 15, day 10 (expect 0)',
   (SELECT count(*) FROM orders_clean WHERE status = 'DELIVERED'
      AND promised_minutes <> CASE WHEN is_night THEN 15 ELSE 10 END)),
 ('Refund timestamp earlier than its order (expect 0)',
   (SELECT count(*) FROM refunds r JOIN orders_clean o USING (order_id) WHERE r.refunded_at_ist < o.created_at_ist)),
 ('Hidden duplicates: same customer, store, GMV and time under different order ids (expect 0)',
   (SELECT count(*) FROM (SELECT customer_id, store_id, gmv, created_at_ist FROM orders_clean
                          GROUP BY ALL HAVING count(*) > 1)))
) AS t(check_name, value);
