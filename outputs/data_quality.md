# Data quality log

|   step | issue                        | detail                                                                                                                                               |   rows_affected | fix                                                                                                                             |   rows_before |   rows_after |
|-------:|:-----------------------------|:-----------------------------------------------------------------------------------------------------------------------------------------------------|----------------:|:--------------------------------------------------------------------------------------------------------------------------------|--------------:|-------------:|
|      1 | Duplicate order rows         | Same order_id appears twice (3,702 ids). Only some pairs are byte-identical; the rest differ only in timestamp format (UTC vs IST) or city spelling. |            3702 | Normalise timestamps + city first, then keep 1 row per order_id (first raw row).                                                |        340249 |       336547 |
|      2 | City spellings               | 13 spellings for 4 cities (Bombay, mumbai, Bangalore, BLR, bengaluru<space>, Gurgaon, gurugram, Hyd, hyderabad).                                     |          102359 | lower(trim()) + alias map to Mumbai / Bengaluru / Gurugram / Hyderabad. Verified against stores.csv city: 0 mismatches.         |        340249 |       340249 |
|      3 | UTC and IST timestamps mixed | All legacy_pos rows are UTC (ISO with Z); app rows are IST. Counted on raw rows.                                                                     |          102224 | Add 5h30m to UTC rows. Without this fix, 17710 rows land in the wrong night/day bucket.                                         |        340249 |       340249 |
|      4 | Test orders                  | is_test = True, customer C_TEST_QA, order id starting T, GMV = 1.00 (all four agree). Counted after de-duplication.                                  |             900 | Removed.                                                                                                                        |        336547 |       335647 |
|      5 | Refunds as negative rows     | Status REFUNDED, id <order>-R, negative GMV, created_at = refund time. Not orders.                                                                   |           10005 | Moved to a refunds table, linked to the original order by order_id; refund amount attributed to the original order's time/city. |        335647 |       325642 |
|      6 | Cancelled orders             | Status CANCELLED, no delivered_minutes.                                                                                                              |            8661 | Kept in orders_clean for cancellation analysis; excluded from all delivered-order metrics.                                      |        325642 |       316981 |

## Validation checks

| check_name                                                                                 |   value |
|:-------------------------------------------------------------------------------------------|--------:|
| Duplicate pairs that still differ after normalising time + city (expect 0)                 |       0 |
| Byte-identical duplicate rows (what SELECT DISTINCT would catch)                           |    1133 |
| Rows with unmapped city (expect 0)                                                         |       0 |
| Order city <> store city (expect 0)                                                        |       0 |
| Night orders before launch AFTER UTC fix (expect 0)                                        |       0 |
| Night orders before launch if UTC were NOT fixed (shows why it matters)                    |    3483 |
| Night orders from stores that are not night-enabled (expect 0)                             |       0 |
| Refunds with no matching original order (expect 0)                                         |       0 |
| Refunds linked to a non-delivered order (expect 0)                                         |       0 |
| Orders refunded more than their GMV (expect 0)                                             |       0 |
| Delivered orders with no experiment group (expect 0)                                       |       0 |
| Delivered orders with discount > GMV (expect 0)                                            |       0 |
| Rider city <> order city (expect 0)                                                        |       0 |
| Orders with unknown store / rider / customer id (expect 0)                                 |       0 |
| Orders placed before the customer signed up (expect 0)                                     |       0 |
| Promo discount not = 15% of GMV capped at Rs 75 (expect 0)                                 |       0 |
| Delivery fee breaks the rule: day 15, night 25 control / 0 free (expect 0)                 |       0 |
| Promised minutes break the rule: night 15, day 10 (expect 0)                               |       0 |
| Refund timestamp earlier than its order (expect 0)                                         |       0 |
| Hidden duplicates: same customer, store, GMV and time under different order ids (expect 0) |       0 |
