# AI judgment log (M7)

Running notes, written as things happen. Tools: Claude Code (Claude Opus 5.5) for
profiling queries, SQL drafting and code; every number was re-checked with an
independent query before it went into the report.

## 2026-12-21: day 1, profiling and cleaning

### Where AI was wrong #1: duplicate count
- **What it said:** the first profiling query, written by AI, used
  `count(*) OVER (PARTITION BY COLUMNS(*))` and reported **7,404 rows in exact-duplicate groups**,
  which suggested every duplicate was a byte-identical copy and `SELECT DISTINCT` would be enough.
- **How I caught it:** a later check gave 10,086 refund rows after `SELECT DISTINCT` but only
  10,005 distinct refund ids. If DISTINCT had removed every duplicate, those two numbers would match.
- **What was true:** I joined every duplicate pair on `order_id` and compared the columns one by one.
  Only **1,133** of the 3,702 pairs are byte-identical. The other **2,569** are the same order written
  once in UTC (`legacy_pos`) and once in IST (`app`), or with a different city spelling.
- **Fix:** normalise timestamps and city first, then keep one row per `order_id`.
  `02_data_quality.sql` now asserts that no pair still differs after normalising (the check returns 0).

### Where AI helped
- Fast profiling of all 15 columns. It surfaced the 13 city spellings, the two timestamp
  formats, the `-R` refund ids and the `C_TEST_QA` customer in a few minutes.
- Spotting that **refund rows carry the refund time, not the order time** (0 of 10,005 refunds share
  the original order's timestamp). If refunds were bucketed by their own time, the night/day
  refund rates would be wrong, so refunds are attributed through the original order.

### How I checked it
- Validation table `dq_checks`: 0 night orders before launch after the UTC fix (3,483 without it),
  0 order/store city mismatches, 0 orphan refunds, 0 refunds above the order's GMV.
- Night store-night grid: 16 night stores x 56 nights = 896 store-nights. This matches a direct count
  of distinct (store, night) pairs that have orders, so there are no empty store-nights in this data.

## 2026-12-21: experiment readout

### Where AI helped
- Drafted the statistics code: Welch tests, a delta-method CI for the relative lift, SEs clustered
  by customer for order-level AOV and margin, CUPED, and a user-week panel for the novelty trend.

### How I checked it
- Recomputed question 12 (night orders per assigned user) two ways, in SQL (`04_questions.sql`) and
  in Python (`experiment.py`). Both give 0.7467 vs 0.6501 (+14.9%).
- Did not stop at the pooled lift. The weekly split shows +37% in week 1 falling to 0% in week 8,
  and the panel trend test confirms the decline (p = 5e-14). The headline number alone would have
  overstated the long-run effect.
- Checked compliance in the raw data: every free-delivery night order has fee 0 and every control
  night order has fee 25. Checked spillover: night on-time % stays flat (79-82%) in both groups.

### A smaller AI bug
- The first regression-adjusted model crashed: the code had named the control-group DataFrame `C`,
  which hides patsy's `C()` categorical function inside the formula. It failed loudly rather than
  giving a wrong number. Fixed by renaming the variables to `trt` / `ctl`.
