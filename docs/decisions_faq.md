# Design decisions and FAQ

The decisions behind the numbers, each with the line of code that makes it. Numbers are from the cleaned
data; see the report (`report/Zippto_Night_Owl_Report.pdf`) for the full tables.

## 1. Cleaning decisions

**Which cleaning decision mattered most?**
The order of the fixes: make the timestamp and city consistent first, *then* remove duplicates.
3,702 order_ids appear twice. Only 1,133 of those pairs are exact copies; the other 2,569 are the same order
written once in UTC and once in IST, or with a different city spelling. `SELECT DISTINCT` would have kept
those 2,569 as two orders each. After normalising, each pair is identical on every business field (a check in
`sql/02_data_quality.sql` returns 0), so keeping the first raw row is safe:
`sql/01_clean.sql:88` - `QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY raw_row) = 1`.

**Why does UTC matter so much here?**
The night window is 00:00-04:00 IST. An order at 02:00 IST is stored by the legacy POS as 20:30 UTC the
previous evening, so it looks like a day order. The legacy rows end in "Z"; I add 5 h 30 min
(`sql/01_clean.sql:56`, `+ INTERVAL 330 MINUTE`). Without it, 17,710 rows land in the wrong night/day bucket
and 3,483 "night orders" appear before night delivery existed. 102,224 raw rows (30%) are UTC.

**How were test orders found?**
A row is a test order if any sign is present: is_test flag, customer C_TEST_QA, or an id starting with T
(`sql/01_clean.sql:70-72`). On this data all signs, plus GMV = Rs 1, agree on every test row: 917 raw rows,
900 orders after de-duplication. No real order has GMV Rs 1.

**How were refunds handled?**
They are separate negative rows (status REFUNDED, id `<order>-R`) stamped with the refund time, not the
order time. I strip the "-R" to link each one to its order (`sql/01_clean.sql:98`) and count it at the
original order's time and city. If refunds were bucketed by their own time, the night refund rate would be
3.71% instead of 2.72%, because refunds happen later than the order.

**What about cancelled orders?**
8,661 cancelled orders stay in `orders_clean` (useful for cancellation analysis) but are excluded from every
delivered-order metric through the `delivered` view.

**Q11 asks for raw UTC rows. Why 102,224 and not fewer?**
The question says raw rows, so they are counted before de-duplication. After de-duplication it would be 100,886.

## 2. How margin was computed

**The formula (cost_sheet.json):**
net revenue = 22% x (GMV - discount) + delivery fee; contribution margin = net revenue - rider cost (by IST
hour) - Rs 7 packaging - night store cost.

**One average night order since launch:** GMV 475.08, discount 10.84, goods margin 102.13, delivery fee 11.58
(half the users pay 0, half pay 25), net revenue 113.71, rider -58.00 (vs 34.81 by day), packaging -7.00,
margin before store cost **48.71**, store cost -70.23, contribution margin **-21.52**. A day order: **+97.17**.

**How is the Rs 2,300 store cost spread?**
Per store-night: each night-enabled store's Rs 2,300 is divided by that store's orders that night
(`sql/03_unit_economics.sql:50`). The store-nights come from a calendar (`generate_series`, line 22) crossed
with the 16 night-enabled stores, not from the orders, so a night with zero orders would still be charged.
In this data all 896 store-nights (16 x 56) had orders. Total store cost Rs 2,060,800 is fully allocated; the
report build checks this.

**Why per store-night and not one average?**
The total is the same, but per store-night shows *where* the cost hurts: a store with 23 orders a night
carries Rs 100 per order, a store with 45 carries Rs 51.

**If a night order earns Rs 48.71 before store cost, isn't night delivery profitable?**
Only for the question "should an open store take one more order?" (yes). For "should the store be open at
night?", the Rs 2,300 is a real cost of that decision, and it is not covered: at Rs 48.71 a store needs 47
orders a night; with the Rs 25 fee (the control group earns about Rs 62 before store cost) it needs about 37.

**Break-even by city (orders per store-night):** Bengaluru 45, Mumbai 40, Gurugram 23, Hyderabad 23, against
about 37 needed with the fee. That is the basis of the recommendation.

**Refunds are not in the base margin. Does that change anything?**
No. If refunds cost the 22% goods margin, night is -24.36; if they are a full cash loss, -34.44. Night stays
negative and day stays strongly positive.

## 3. Could the experiment result be wrong?

**Short answer:** the +14.9% lift is real but temporary, and the margin loss is real. The number to plan with
is the week-8 lift (about 0), not the 8-week average.

**Design:** 42,000 customers randomised to free night delivery (fee 0) or control (fee 25). Intention to
treat: every assigned customer counts, ordering or not, so the comparison stays randomised. Margin is
compared before store cost, because the store cost is shared by both groups.

| Risk | What I checked |
|:--|:--|
| Groups not really random | Sample ratio 21,098 / 20,902, p = 0.34. City mix p = 0.49. Pre-launch orders and GMV match. Two small imbalances (tenure, active before launch) have standardised differences of 0.03 at most; adjusting for them gives the same +14.9%. |
| Average hides a fading effect | **Yes.** +37% in week 1, +27%, +12%, +14%, +10%, +13%, +7%, 0% in week 8. A group x week regression with SEs clustered by user puts the decline at -0.0034 orders per user per week, p < 0.001 (`src/experiment.py:207`). |
| Groups affect each other (shared riders, stores) | Night on-time % by group stays within 2.5 points every week with no pattern, so free orders did not slow control deliveries. |
| Too many metrics | Frequency and margin effects have p < 0.001 and survive a Bonferroni correction across 8 metrics. Conversion (p = 0.38) and AOV (p = 0.71) are reported as not significant. |
| A few heavy users drive it | CUPED (uses each user's pre-launch orders to remove noise) and regression adjustment both give +14.9%. Order-level metrics use SEs clustered by customer, because orders from the same customer are not independent (`src/experiment.py:88`). |
| A different denominator | Only users active since launch: +14.8%. |
| The 8 weeks are not typical | Real limit: festive season, and the holidays are next. Re-check later. |
| Margin assumptions wrong | 22% goods margin is assumed for every basket. Night is negative under every assumption tested. |

**Where did the extra orders come from?** Conversion barely moved (+0.35 points, not significant), so free
delivery made existing night customers order more often rather than bringing in new ones.

**What would change my mind?** If the lift had stayed near +15% through week 8, the trade-off between extra
orders and the lost Rs 25 would need a longer look. It did not.

## 4. Other questions

**Why DuckDB?** The whole dataset fits on a laptop, the cleaning is plain SQL anyone can read, and the same
file feeds the dashboard.

**The forecast model?** The control group never had a novelty effect, so its recent level is the steady
state; the free group is control x (1 + lift), with the lift decaying at the rate fitted on weeks 9-16.
Backtest error 2.1% vs 2.4% for "same as last week". The models are close, so the message matters more than
the model: demand is flat at about 3,471 a week.

**Do night users order more during the day?** No. Difference-in-differences: -0.0066 day orders per user per
week (p = 0.09). From the randomised fee: +0.34 day orders per extra night order, with a 95% interval
(-0.28 to +0.95) that includes 0.

**Is the "Ask the data" chat safe?** Gemini sees only the question and the table descriptions, never order
data. The SQL it writes must be one SELECT statement with no file or system commands (`app/ask_data.py:77`),
runs in an in-memory DuckDB with external access off (line 72), stops after 10 seconds and returns at most
500 rows (lines 96-99). Every answer shows its SQL. Tested 10 of 10 on the official questions, and a request
to delete data was refused.

**What would you do with more time?** Margin by product category (night baskets may have a different
margin), a test of a lower night fee (for example Rs 15), shorter night hours (00:00-02:00) for the paused
cities, and a re-run after the holidays.

**Where was AI wrong?** Its first profiling query said every duplicate was an exact copy (7,404 rows in
exact-duplicate groups). The refund count after `SELECT DISTINCT` (10,086 rows vs 10,005 refund ids) did not
add up, which showed it was wrong: only 1,133 of 3,702 pairs are exact copies. Details in `docs/ai_log.md`.
