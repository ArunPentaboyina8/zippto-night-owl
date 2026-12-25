-- =====================================================================
-- 01_clean.sql : raw CSVs -> cleaned analysis tables (DuckDB SQL)
-- Run from the repo root:  python src/run_pipeline.py
-- Every cleaning step keeps the raw columns next to the fixed ones so the
-- data-quality report (02_data_quality.sql) can count what changed.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 0. Load raw files. Everything as text first so nothing is silently
--    coerced (e.g. two timestamp formats in one column).
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE raw_orders AS
SELECT row_number() OVER () AS raw_row, *
FROM read_csv('data/raw/orders.csv', all_varchar = true);

CREATE OR REPLACE TABLE stores      AS SELECT * FROM read_csv('data/raw/stores.csv');
CREATE OR REPLACE TABLE riders      AS SELECT * FROM read_csv('data/raw/riders.csv');
CREATE OR REPLACE TABLE customers   AS SELECT * FROM read_csv('data/raw/customers.csv');
CREATE OR REPLACE TABLE assignment  AS SELECT * FROM read_csv('data/raw/experiment_assignment.csv');
CREATE OR REPLACE TABLE rider_cost  AS SELECT * FROM read_csv('data/raw/cost_rider_by_hour.csv');
CREATE OR REPLACE TABLE cost_sheet  AS SELECT * FROM read_json('data/raw/cost_sheet.json');

-- ---------------------------------------------------------------------
-- 1. City spellings: 13 raw spellings -> 4 cities.
--    Lower-case + trim first (fixes 'mumbai', 'bengaluru '), then map
--    the aliases (Bombay, Bangalore, BLR, Gurgaon, Hyd).
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE city_map AS
SELECT * FROM (VALUES
    ('mumbai', 'Mumbai'), ('bombay', 'Mumbai'),
    ('bengaluru', 'Bengaluru'), ('bangalore', 'Bengaluru'), ('blr', 'Bengaluru'),
    ('gurugram', 'Gurugram'), ('gurgaon', 'Gurugram'),
    ('hyderabad', 'Hyderabad'), ('hyd', 'Hyderabad')
) AS t(city_key, city_clean);

-- ---------------------------------------------------------------------
-- 2. Standardise every raw row:
--    * timestamps: legacy_pos rows are UTC ('...T..Z'); app rows are IST.
--      UTC + 5h30m = IST. This matters for the 00:00-04:00 night window:
--      e.g. 20:00Z is really 01:30 IST (a night order).
--    * types: numbers to DOUBLE/INT, is_test to BOOLEAN.
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE orders_std AS
SELECT
    r.raw_row,
    r.order_id,
    r.customer_id,
    r.store_id,
    r.rider_id,
    r.city                                   AS city_raw,
    m.city_clean                             AS city,
    r.source_system,
    r.created_at                             AS created_at_raw,
    r.created_at LIKE '%Z'                   AS ts_was_utc,
    CASE WHEN r.created_at LIKE '%Z'
         THEN strptime(r.created_at, '%Y-%m-%dT%H:%M:%SZ') + INTERVAL 330 MINUTE
         ELSE strptime(r.created_at, '%Y-%m-%d %H:%M:%S')
    END                                      AS created_at_ist,
    r.status,
    CAST(r.gmv AS DOUBLE)                    AS gmv,
    CAST(r.discount AS DOUBLE)               AS discount,
    CAST(r.delivery_fee AS DOUBLE)           AS delivery_fee,
    NULLIF(r.promo_code, '')                 AS promo_code,
    CAST(r.promised_minutes AS INTEGER)      AS promised_minutes,
    CAST(r.delivered_minutes AS DOUBLE)      AS delivered_minutes,
    CAST(r.is_test AS BOOLEAN)               AS is_test_flag,
    -- Test orders: flag OR the QA customer OR a 'T' order id. In this data
    -- all three agree (and GMV = Rs 1) on every test row: 917 raw rows,
    -- 900 orders after de-duplication. We take the union to be safe.
    (CAST(r.is_test AS BOOLEAN)
       OR r.customer_id = 'C_TEST_QA'
       OR r.order_id LIKE 'T%')              AS is_test
FROM raw_orders r
LEFT JOIN city_map m ON m.city_key = lower(trim(r.city));

-- ---------------------------------------------------------------------
-- 3. Duplicates: one row per order_id.
--    3,702 order_ids appear twice. Only 1,133 pairs are byte-identical;
--    the other 2,569 are the SAME order written once in UTC and once in
--    IST, or with a different city spelling. After step 2 every pair is
--    identical on all business fields (checked in 02_data_quality.sql),
--    so we keep the first raw row of each order_id.
--    A plain SELECT DISTINCT on raw rows would miss 2,569 of them.
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE orders_dedup AS
SELECT *
FROM orders_std
QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY raw_row) = 1;

-- ---------------------------------------------------------------------
-- 4. Refunds are separate negative rows (status REFUNDED, id '<order>-R').
--    Their created_at is the refund time, not the order time, so we link
--    each refund to its original order and use the ORIGINAL order's time,
--    city and band. refund_amount is stored as a positive number.
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE refunds AS
SELECT
    replace(order_id, '-R', '')  AS order_id,
    order_id                     AS refund_row_id,
    created_at_ist               AS refunded_at_ist,
    -gmv                         AS refund_amount
FROM orders_dedup
WHERE status = 'REFUNDED' AND NOT is_test;

-- ---------------------------------------------------------------------
-- 5. Clean orders: no test orders, no refund rows. Derived fields:
--    hour (IST), night flag (00:00-04:00), since-launch flag (>= 28 Sep
--    2026 00:00 IST), hour band, week number (week 1 starts Mon 3 Aug).
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE orders_clean AS
SELECT
    o.order_id, o.customer_id, o.store_id, o.rider_id, o.city,
    o.created_at_ist,
    CAST(o.created_at_ist AS DATE)                         AS order_date,
    hour(o.created_at_ist)                                 AS hour_ist,
    hour(o.created_at_ist) < 4                             AS is_night,
    o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'    AS since_launch,
    CASE WHEN hour(o.created_at_ist) < 4  THEN '1 Night (00-04)'
         WHEN hour(o.created_at_ist) < 12 THEN '2 Morning (04-12)'
         WHEN hour(o.created_at_ist) < 17 THEN '3 Afternoon (12-17)'
         WHEN hour(o.created_at_ist) < 22 THEN '4 Evening (17-22)'
         ELSE '5 Late evening (22-24)' END                 AS hour_band,
    CAST(floor(date_diff('day', DATE '2026-08-03', CAST(o.created_at_ist AS DATE)) / 7) AS INTEGER) + 1
                                                           AS week,
    o.status, o.source_system, o.ts_was_utc,
    o.gmv, o.discount, o.delivery_fee, o.promo_code,
    o.promised_minutes, o.delivered_minutes,
    o.delivered_minutes <= o.promised_minutes              AS on_time,
    COALESCE(rf.refund_amount, 0)                          AS refund_amount,
    a.experiment_group,
    s.night_enabled
FROM orders_dedup o
LEFT JOIN (SELECT order_id, SUM(refund_amount) AS refund_amount
           FROM refunds GROUP BY order_id) rf USING (order_id)
LEFT JOIN assignment a USING (customer_id)
LEFT JOIN stores s USING (store_id)
WHERE NOT o.is_test
  AND o.status <> 'REFUNDED';

-- Delivered orders = the base for all 12 questions.
CREATE OR REPLACE VIEW delivered AS
SELECT * FROM orders_clean WHERE status = 'DELIVERED';
