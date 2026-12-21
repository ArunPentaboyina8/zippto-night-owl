# Answer table: the 12 business questions

All numbers come from `sql/04_questions.sql` run on the cleaned data (`python src/run_pipeline.py`).

## Q1. Delivered orders after cleaning (all 16 weeks)

**Answer**

|   delivered_orders |
|-------------------:|
|             316981 |

<details><summary>Query</summary>

```sql
SELECT count(*) AS delivered_orders
FROM delivered;
```
</details>

## Q2. Net GMV (GMV minus refunds) by city since launch, ranked

**Answer**

|   rank | city      |           gmv |    refunds |       net_gmv |
|-------:|:----------|--------------:|-----------:|--------------:|
|      1 | Bengaluru | 32,768,928.70 | 645,156.96 | 32,123,771.74 |
|      2 | Mumbai    | 29,750,190.00 | 586,162.51 | 29,164,027.49 |
|      3 | Gurugram  | 17,351,666.92 | 334,294.26 | 17,017,372.66 |
|      4 | Hyderabad | 17,133,019.82 | 317,167.30 | 16,815,852.52 |

<details><summary>Query</summary>

```sql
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
```
</details>

## Q3. Share of orders since launch that are night orders (%)

**Answer**

|   night_orders |   all_orders |   night_share_pct |
|---------------:|-------------:|------------------:|
|      29,343.00 |   173,726.00 |             16.89 |

<details><summary>Query</summary>

```sql
SELECT
    count(*) FILTER (WHERE is_night)                               AS night_orders,
    count(*)                                                       AS all_orders,
    round(100.0 * count(*) FILTER (WHERE is_night) / count(*), 2)  AS night_share_pct
FROM delivered
WHERE since_launch;
```
</details>

## Q4. Average order value (GMV) of night and day orders since launch

**Answer**

| band   |   orders |   aov_gmv |
|:-------|---------:|----------:|
| Night  |    29343 |    475.08 |
| Day    |   144383 |    575.30 |

<details><summary>Query</summary>

```sql
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS band,
    count(*)                                       AS orders,
    round(avg(gmv), 2)                             AS aov_gmv
FROM delivered
WHERE since_launch
GROUP BY band
ORDER BY band DESC;
```
</details>

## Q5. On-time % (delivered within promised minutes), night vs day, since launch

**Answer**

| band   |   orders |   on_time_pct |
|:-------|---------:|--------------:|
| Night  |    29343 |         80.31 |
| Day    |   144383 |         66.58 |

<details><summary>Query</summary>

```sql
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END   AS band,
    count(*)                                         AS orders,
    round(100.0 * avg(CAST(on_time AS INTEGER)), 2)  AS on_time_pct
FROM delivered
WHERE since_launch
GROUP BY band
ORDER BY band DESC;
```
</details>

## Q6. Contribution margin per order, night vs day, since launch (incl. store-nights with no orders)

**Answer**

| band   |   orders |   net_revenue_per_order |   rider_cost_per_order |   packaging_per_order |   store_cost_per_order |   cm_per_order |
|:-------|---------:|------------------------:|-----------------------:|----------------------:|-----------------------:|---------------:|
| Night  |    29343 |                  113.71 |                  58.00 |                  7.00 |                  70.23 |         -21.52 |
| Day    |   144383 |                  138.99 |                  34.81 |                  7.00 |                   0.00 |          97.17 |

<details><summary>Query</summary>

```sql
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
```
</details>

## Q7. City with the most negative contribution margin per night order (since launch)

**Answer**

| city      |   night_orders |   cm_per_night_order |
|:----------|---------------:|---------------------:|
| Hyderabad |           5061 |               -52.14 |
| Gurugram  |           5239 |               -50.65 |
| Mumbai    |           8973 |                -9.41 |
| Bengaluru |          10070 |                -1.77 |

<details><summary>Query</summary>

```sql
SELECT city, orders AS night_orders, round(cm_per_order, 2) AS cm_per_night_order
FROM margin_by_city_band
WHERE band = 'Night'
ORDER BY cm_per_order ASC;
```
</details>

## Q8. Night repeat rate: of customers with a night order since launch, % with 2+ night orders

**Answer**

|   night_customers |   repeat_customers |   night_repeat_rate_pct |
|------------------:|-------------------:|------------------------:|
|          8,968.00 |           7,687.00 |                   85.72 |

<details><summary>Query</summary>

```sql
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
```
</details>

## Q9. Refund rate (refunded GMV as % of GMV), night vs day, since launch

**Answer**

| band   |           gmv |   refunded_gmv |   refund_rate_pct |
|:-------|--------------:|---------------:|------------------:|
| Night  | 13,940,154.26 |     378,998.28 |              2.72 |
| Day    | 83,063,651.18 |   1,503,782.75 |              1.81 |

<details><summary>Query</summary>

```sql
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END             AS band,
    round(sum(gmv), 2)                                         AS gmv,
    round(sum(refund_amount), 2)                               AS refunded_gmv,
    round(100.0 * sum(refund_amount) / sum(gmv), 2)            AS refund_rate_pct
FROM delivered
WHERE since_launch
GROUP BY band
ORDER BY band DESC;
```
</details>

## Q10. Duplicate order rows removed

**Answer**

|   raw_rows |   unique_order_ids |   duplicate_rows_removed |
|-----------:|-------------------:|-------------------------:|
|     340249 |             336547 |                     3702 |

<details><summary>Query</summary>

```sql
SELECT
    count(*)                              AS raw_rows,
    count(DISTINCT order_id)              AS unique_order_ids,
    count(*) - count(DISTINCT order_id)   AS duplicate_rows_removed
FROM orders_std;
```
</details>

## Q11. Raw rows with timestamps in UTC

**Answer**

|   utc_rows |   raw_rows |   utc_pct |
|-----------:|-----------:|----------:|
| 102,224.00 | 340,249.00 |     30.04 |

<details><summary>Query</summary>

```sql
SELECT
    count(*) FILTER (WHERE ts_was_utc)    AS utc_rows,
    count(*)                              AS raw_rows,
    round(100.0 * count(*) FILTER (WHERE ts_was_utc) / count(*), 2) AS utc_pct
FROM orders_std;
```
</details>

## Q12. Experiment: night orders per assigned user, free delivery vs control, since launch, % lift

**Answer**

| experiment_group   |   assigned_users |   night_orders |   night_orders_per_user |   lift_vs_control_pct |
|:-------------------|-----------------:|---------------:|------------------------:|----------------------:|
| free_delivery      |            21098 |          15754 |                    0.75 |                 14.85 |
| control            |            20902 |          13589 |                    0.65 |                  0.00 |

<details><summary>Query</summary>

```sql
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
```
</details>
