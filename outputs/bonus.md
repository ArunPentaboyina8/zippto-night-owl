# Bonus analyses

## B1. Do night users order more during the day too?

**Short answer: no.** Night delivery adds night orders without making customers order more during the day: there is no halo. If anything, night users' day ordering dipped slightly (-1.5%, not significant at 5%): a hint of mild cannibalisation, where some orders move from evening to night.

### Descriptive: difference-in-differences

Day orders per assigned user per week, before (weeks 1-8) and after (weeks 9-16) launch. 'Night users' = placed at least one night order since launch (8,968 of 42,000 users).

| night_user   |   Before launch |   After launch |
|:-------------|----------------:|---------------:|
| Other users  |          0.4249 |         0.4297 |
| Night users  |          0.4317 |         0.4299 |


DiD = (night users' change) - (others' change) = **-0.0066 day orders per user per week**. Regression with SE clustered by user: -0.0066 (95% CI -0.0143 to +0.0010, p = 0.09). Night users' pre-launch day ordering was 0.432/week vs 0.425 for others, so night users are not unusually heavy day customers either.

Caveat: night users chose to order at night (self-selection), so this is descriptive.

### Causal: using the randomised experiment

Free delivery pushed night orders up at random, so any change in day orders it caused is causal.

- Extra night orders per user (free vs control): **+0.0966** (95% CI +0.0670 to +0.1262)
- Extra day orders per user: **+0.0326** (95% CI -0.0260 to +0.0912), not significant
- Wald ratio: each extra night order came with **+0.34 extra day orders** (95% CI -0.28 to +0.95). The interval includes 0, so there's no evidence that night orders pull customers into more day orders. It also includes negative values down to -0.28, so a little cannibalisation can't be ruled out either.


## B2. 4-week night demand forecast (weeks 17-20: 23 Nov to 20 Dec 2026)

History: weekly night orders since launch (all cities, both groups).

|   week |   control |   free_delivery |   total |
|-------:|----------:|----------------:|--------:|
|      9 |      1659 |            2287 |    3946 |
|     10 |      1649 |            2117 |    3766 |
|     11 |      1779 |            2012 |    3791 |
|     12 |      1652 |            1908 |    3560 |
|     13 |      1675 |            1863 |    3538 |
|     14 |      1703 |            1934 |    3637 |
|     15 |      1711 |            1856 |    3567 |
|     16 |      1761 |            1777 |    3538 |


There is no day-of-week pattern in night orders (each weekday holds 14.1-14.7% of them), so a weekly model is enough.

### Backtest

Two checks: (a) train on weeks 9-14 and predict 15-16; (b) rolling one-week-ahead forecasts from weeks 12, 13, 14 and 15.

| Model                      |   Pred wk15 |   Pred wk16 |   Actual wk15 |   Actual wk16 |   MAPE % |   Rolling 1-week MAPE % |   Worst week % |
|:---------------------------|------------:|------------:|--------------:|--------------:|---------:|------------------------:|---------------:|
| Novelty-decay (structural) |     3,491.9 |     3,464.4 |          3567 |          3538 |      2.1 |                     1.5 |            2.8 |
| Naive (last week)          |     3,637.0 |     3,637.0 |          3567 |          3538 |      2.4 |                     1.5 |            2.7 |
| Linear trend               |     3,460.3 |     3,390.0 |          3567 |          3538 |      3.6 |                     3.3 |            6.1 |


Chosen model: **Novelty-decay (structural)**. It ties with the naive model on rolling error and beats it on the 2-week test, and unlike the naive model it explains *why* demand is flat. The structural model says: the control group never saw a novelty effect, so its recent level is the steady state; the free group = control x (1 + lift), with the lift decaying at the rate fitted on weeks 9-16. The models are within about 1-2 points of each other, so the choice matters less than the message: demand is flat.

### Forecast

|   week | week_start   |   forecast |   lo80 |   hi80 |   lo95 |   hi95 |
|-------:|:-------------|-----------:|-------:|-------:|-------:|-------:|
|     17 | 23 Nov       |      3,484 |  3,353 |  3,616 |  3,283 |  3,686 |
|     18 | 30 Nov       |      3,473 |  3,331 |  3,616 |  3,256 |  3,691 |
|     19 | 07 Dec       |      3,466 |  3,314 |  3,618 |  3,233 |  3,698 |
|     20 | 14 Dec       |      3,461 |  3,299 |  3,622 |  3,214 |  3,707 |


**About 3,471 night orders a week (~496 a night)**, flat. Week 16 actually had 3,538, which sits inside the 80% band. The novelty lift is already gone, so no growth should be planned for. 4-week total ≈ 13,884.

### By city (split by each city's share of the last 4 weeks)

|           |   Week 17 |   Week 18 |   Week 19 |   Week 20 |   4-week total |   Per store-night |
|:----------|----------:|----------:|----------:|----------:|---------------:|------------------:|
| Bengaluru |   1,181.9 |   1,178.2 |   1,175.7 |   1,174.0 |        4,709.7 |              42.1 |
| Mumbai    |   1,078.0 |   1,074.6 |   1,072.3 |   1,070.7 |        4,295.5 |              38.4 |
| Gurugram  |     626.3 |     624.4 |     623.0 |     622.1 |        2,495.8 |              22.3 |
| Hyderabad |     598.0 |     596.2 |     594.9 |     594.0 |        2,383.1 |              21.3 |


Per store-night ≈ the break-even comparison: Bengaluru and Mumbai stay near 40-45 orders per store-night (break-even ≈ 37 with the Rs 25 fee); Gurugram and Hyderabad stay near 23.

**Caveats:** only 8 weeks of history. The interval covers random noise and normal week-to-week swings, not shocks such as festivals, weather or competitor promotions, and the weeks around Christmas and New Year may break the pattern. If the fee is restored for everyone, the forecast barely changes, because the free group's lift has already faded to about 0.
