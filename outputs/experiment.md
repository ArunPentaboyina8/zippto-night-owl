# Experiment readout: free night delivery vs control

Intention-to-treat on all 42,000 assigned users, since launch (28 Sep to 22 Nov 2026, weeks 9-16). Margin = contribution **before** night store cost (store cost is fixed and identical for both groups). 95% confidence intervals.

## 1. Randomisation checks

**Sample ratio:** free_delivery 21,098 vs control 20,902 (50.23% / 49.77%). Chi-square vs 50/50: p = 0.339 -> no sample-ratio mismatch.

**Pre-launch balance** (weeks 1-8, before anyone was treated):

| covariate                    |   free_delivery |   control |     smd |   p_value |
|:-----------------------------|----------------:|----------:|--------:|----------:|
| Tenure at launch (days)      |        253.6172 |  256.5688 | -0.0255 |    0.0088 |
| Pre-launch orders per user   |          3.4076 |    3.4141 | -0.0021 |    0.8257 |
| Pre-launch GMV per user (Rs) |       1961.7794 | 1972.9106 | -0.0061 |    0.5337 |
| Active before launch (share) |          0.8682 |    0.8577 |  0.0306 |    0.0017 |


City mix: chi-square p = 0.492.

| city      |   control |   free_delivery |   free_share |
|:----------|----------:|----------------:|-------------:|
| Bengaluru |  7119.000 |        7255.000 |        0.505 |
| Gurugram  |  3798.000 |        3729.000 |        0.495 |
| Hyderabad |  3731.000 |        3727.000 |        0.500 |
| Mumbai    |  6254.000 |        6387.000 |        0.505 |


## 2. Effect of free delivery (since launch)

Margin rows use contribution before night store cost. Conversion row is in percentage points.

| metric                                                                        |    treat |   control |     diff |   ci_low |   ci_high |   p_value |   lift_pct |   lift_ci_low |   lift_ci_high |
|:------------------------------------------------------------------------------|---------:|----------:|---------:|---------:|----------:|----------:|-----------:|--------------:|---------------:|
| Night conversion (% users with 1+ night order)                                |  21.5281 |   21.1750 |   0.3531 |  -0.4307 |    1.1369 |    0.3773 |     1.6675 |      nan      |       nan      |
| Night orders per assigned user (frequency)                                    |   0.7467 |    0.6501 |   0.0966 |   0.0670 |    0.1262 |    0.0000 |    14.8550 |       10.0884 |        19.8280 |
| Night orders per night customer (among converters)*                           |   3.4685 |    3.0703 |   0.3982 |   0.3291 |    0.4673 |    0.0000 |    12.9712 |       10.6029 |        15.3901 |
| Night AOV, Rs (order level, clustered SE)                                     | 475.5359 |  474.5427 |   0.9932 |  -4.2067 |    6.1932 |    0.7081 |     0.2093 |       -0.8865 |         1.3051 |
| Night margin per order before store cost, Rs (clustered SE)                   |  37.2584 |   61.9853 | -24.7269 | -25.8681 |  -23.5857 |    0.0000 |   -39.8916 |      -41.7327 |       -38.0505 |
| Night margin per assigned user, Rs                                            |  27.8211 |   40.2984 | -12.4774 | -14.1554 |  -10.7994 |    0.0000 |   -30.9625 |      -34.2806 |       -27.4768 |
| Day orders per assigned user (cannibalisation / halo)                         |   3.4539 |    3.4213 |   0.0326 |  -0.0260 |    0.0912 |    0.2752 |     0.9537 |       -0.7526 |         2.6894 |
| Total margin per assigned user (night + day), Rs                              | 364.3706 |  371.8357 |  -7.4650 | -13.7719 |   -1.1581 |    0.0204 |    -2.0076 |       -3.6726 |        -0.3138 |
| Night orders per user, CUPED-adjusted for pre-launch orders                   |   0.7467 |    0.6501 |   0.0966 |   0.0670 |    0.1262 |    0.0000 |    14.8595 |       10.0928 |        19.8326 |
| Night orders per user, regression-adjusted (pre orders, active, tenure, city) |   0.7471 |    0.6501 |   0.0969 |   0.0673 |    0.1266 |    0.0000 |    14.9118 |       10.3514 |        19.4721 |


(*) Conditional on converting, so not randomised: read as descriptive only.


## 3. Novelty check: night orders per user, by week

|    week |   week_since_launch |   treat |   control |    diff |   ci_low |   ci_high |   p_value |   lift_pct |   lift_ci_low |   lift_ci_high |
|--------:|--------------------:|--------:|----------:|--------:|---------:|----------:|----------:|-----------:|--------------:|---------------:|
|  9.0000 |              1.0000 |  0.1084 |    0.0794 |  0.0290 |   0.0222 |    0.0358 |    0.0000 |    36.5735 |       26.9654 |        46.9086 |
| 10.0000 |              2.0000 |  0.1003 |    0.0789 |  0.0214 |   0.0149 |    0.0280 |    0.0000 |    27.1882 |       18.2153 |        36.8422 |
| 11.0000 |              3.0000 |  0.0954 |    0.0851 |  0.0103 |   0.0037 |    0.0169 |    0.0023 |    12.0466 |        4.1399 |        20.5535 |
| 12.0000 |              4.0000 |  0.0904 |    0.0790 |  0.0114 |   0.0051 |    0.0177 |    0.0004 |    14.4234 |        6.2345 |        23.2435 |
| 13.0000 |              5.0000 |  0.0883 |    0.0801 |  0.0082 |   0.0019 |    0.0145 |    0.0112 |    10.1906 |        2.2290 |        18.7723 |
| 14.0000 |              6.0000 |  0.0917 |    0.0815 |  0.0102 |   0.0038 |    0.0166 |    0.0017 |    12.5093 |        4.5081 |        21.1230 |
| 15.0000 |              7.0000 |  0.0880 |    0.0819 |  0.0061 |  -0.0003 |    0.0125 |    0.0620 |     7.4668 |       -0.3613 |        15.9100 |
| 16.0000 |              8.0000 |  0.0842 |    0.0843 | -0.0000 |  -0.0063 |    0.0063 |    0.9940 |    -0.0289 |       -7.2242 |         7.7246 |


Trend test (user-week panel, treat x week, SE clustered by user): the treatment effect changes by **-0.00337 night orders per user per week** (95% CI -0.00425 to -0.00250, p = 5.4e-14). Week-1 effect = 0.0239.


## 4. Business translation (8 weeks, free-delivery group of 21,098 users)

- Incremental night orders: **2,038** (vs control rate).
- Delivery fees waived: **Rs 393,850** (Rs 25 x 15,754 night orders).
- Change in total margin before store cost: **Rs -157,497** (Rs -7.47 per user, 95% CI -13.77 to -1.16).
- Lift in weeks 15-16 only: [7.5, -0.0] %.


## 5. Spillover check: night on-time % by group and week

Both groups share riders and stores, so extra free-delivery orders could slow control deliveries (which would break the 'no interference' assumption).

|   week |   control |   free_delivery |
|-------:|----------:|----------------:|
|      9 |     79.32 |           81.81 |
|     10 |     80.96 |           79.31 |
|     11 |     80.61 |           80.07 |
|     12 |     81.17 |           79.77 |
|     13 |     79.58 |           81.43 |
|     14 |     80.33 |           80.66 |
|     15 |     80.48 |           79.42 |
|     16 |     79.61 |           80.25 |