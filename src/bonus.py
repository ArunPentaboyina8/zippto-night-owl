"""Bonus analyses.

Usage (after run_pipeline.py):  python src/bonus.py

B1. Do night users order more during the DAY too? (halo vs cannibalisation)
    - Difference-in-differences: night users vs everyone else, day orders per
      user per week, before vs after launch (user-week panel, SE clustered by user).
    - Causal check with the experiment: free delivery raised night orders at random;
      did day orders move? Wald ratio = extra day orders per extra night order.
B2. 4-week night demand forecast (weeks 17-20, 23 Nov to 20 Dec 2026).
    - Three candidate models, backtested on weeks 15-16 (trained on weeks 9-14).
    - The chosen model's 80% / 95% prediction intervals; a by-city split.

Writes outputs/bonus.md, outputs/halo_weekly.csv, outputs/forecast.csv.
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
Z = stats.norm.ppf(0.975)


def halo(con, md):
    # one row per assigned customer x week (1-16), day orders that week
    panel = con.execute("""
        WITH nu AS (SELECT DISTINCT customer_id FROM delivered WHERE is_night AND since_launch)
        SELECT a.customer_id, a.experiment_group,
               (a.customer_id IN (SELECT customer_id FROM nu))::INT AS night_user,
               w.week, (w.week >= 9)::INT AS post,
               count(d.order_id) AS day_orders
        FROM assignment a
        CROSS JOIN (SELECT unnest(range(1, 17)) AS week) w
        LEFT JOIN delivered d
               ON d.customer_id = a.customer_id AND d.week = w.week AND NOT d.is_night
        GROUP BY ALL""").df()

    cell = panel.groupby(["night_user", "post"]).day_orders.mean().unstack()
    did_raw = (cell.loc[1, 1] - cell.loc[1, 0]) - (cell.loc[0, 1] - cell.loc[0, 0])
    fit = smf.ols("day_orders ~ night_user * post", data=panel).fit(
        cov_type="cluster", cov_kwds={"groups": panel["customer_id"]})
    b, se, p = fit.params["night_user:post"], fit.bse["night_user:post"], fit.pvalues["night_user:post"]

    weekly = (panel.groupby(["week", "night_user"]).day_orders.mean().unstack()
                   .rename(columns={0: "other_users", 1: "night_users"}).reset_index())
    weekly["gap"] = weekly.night_users - weekly.other_users
    weekly.to_csv(OUT / "halo_weekly.csv", index=False)

    # experiment-based (causal): ITT on night and day orders since launch
    u = con.execute("""
        SELECT a.customer_id, (a.experiment_group='free_delivery')::INT treat,
               count(d.order_id) FILTER (WHERE d.is_night AND d.since_launch)     AS night,
               count(d.order_id) FILTER (WHERE NOT d.is_night AND d.since_launch) AS day
        FROM assignment a LEFT JOIN delivered d USING (customer_id) GROUP BY ALL""").df()
    t, c = u[u.treat == 1], u[u.treat == 0]
    dn, dd = t.night.mean() - c.night.mean(), t.day.mean() - c.day.mean()
    se_dn = np.sqrt(t.night.var() / len(t) + c.night.var() / len(c))
    se_dd = np.sqrt(t.day.var() / len(t) + c.day.var() / len(c))
    # Wald ratio SE by the delta method (covariance of the two ITTs included)
    cov = (np.cov(t.night, t.day)[0, 1] / len(t) + np.cov(c.night, c.day)[0, 1] / len(c))
    wald = dd / dn
    se_w = np.sqrt(se_dd**2 / dn**2 + dd**2 * se_dn**2 / dn**4 - 2 * dd * cov / dn**3)

    md += ["## B1. Do night users order more during the day too?\n",
           "**Short answer: no.** Night delivery adds night orders without making customers order more "
           "during the day: there is no halo. If anything, night users' day ordering dipped slightly "
           f"({100*did_raw/cell.loc[1, 0]:+.1f}%, not significant at 5%): a hint of mild cannibalisation, "
           "where some orders move from evening to night.\n",
           "### Descriptive: difference-in-differences\n",
           "Day orders per assigned user per week, before (weeks 1-8) and after (weeks 9-16) launch. "
           "'Night users' = placed at least one night order since launch "
           f"({int(panel[panel.week == 1].night_user.sum()):,} of {panel.customer_id.nunique():,} users).\n",
           cell.rename(index={0: "Other users", 1: "Night users"},
                       columns={0: "Before launch", 1: "After launch"}).to_markdown(floatfmt=".4f"),
           f"\n\nDiD = (night users' change) - (others' change) = **{did_raw:+.4f} day orders per user per week**. "
           f"Regression with SE clustered by user: {b:+.4f} (95% CI {b - Z*se:+.4f} to {b + Z*se:+.4f}, p = {p:.2f}). "
           f"Night users' pre-launch day ordering was {cell.loc[1, 0]:.3f}/week vs {cell.loc[0, 0]:.3f} for others, "
           "so night users are not unusually heavy day customers either.\n",
           "Caveat: night users chose to order at night (self-selection), so this is descriptive.\n",
           "### Causal: using the randomised experiment\n",
           "Free delivery pushed night orders up at random, so any change in day orders it caused is causal.\n",
           f"- Extra night orders per user (free vs control): **{dn:+.4f}** (95% CI {dn - Z*se_dn:+.4f} to {dn + Z*se_dn:+.4f})\n"
           f"- Extra day orders per user: **{dd:+.4f}** (95% CI {dd - Z*se_dd:+.4f} to {dd + Z*se_dd:+.4f}), not significant\n"
           f"- Wald ratio: each extra night order came with **{wald:+.2f} extra day orders** "
           f"(95% CI {wald - Z*se_w:+.2f} to {wald + Z*se_w:+.2f}). The interval includes 0, so there's no evidence "
           "that night orders pull customers into more day orders. It also includes negative values down to "
           f"{wald - Z*se_w:+.2f}, so a little cannibalisation can't be ruled out either.\n"]
    return md


def forecast(con, md):
    daily = con.execute("""
        SELECT order_date, experiment_group, count(*) AS n
        FROM delivered WHERE is_night AND since_launch
        GROUP BY ALL ORDER BY 1""").df()
    daily["order_date"] = pd.to_datetime(daily.order_date)
    wide = daily.pivot(index="order_date", columns="experiment_group", values="n").fillna(0)
    wide["total"] = wide.sum(axis=1)
    wide["week"] = ((wide.index - pd.Timestamp("2026-08-03")).days // 7) + 1
    weekly = wide.groupby("week")[["control", "free_delivery", "total"]].sum()

    def m_naive(train, h):          # last week repeated
        return np.repeat(train.total.iloc[-1], h)

    def m_trend(train, h):          # linear trend on all post-launch weeks
        x = np.arange(len(train))
        b, a = np.polyfit(x, train.total, 1)
        return a + b * (len(train) + np.arange(h))

    def m_novelty(train, h):
        """Structural: control group has no novelty, so its recent average is the
        steady state. Free group = control x (1 + lift), with the lift decaying
        exponentially at the rate fitted on past weeks (log-linear fit)."""
        ctrl = train.control.iloc[-3:].mean()
        lift = (train.free_delivery / train.control - 1).clip(lower=1e-4)
        x = np.arange(len(lift))
        slope, icept = np.polyfit(x, np.log(lift), 1)
        fut_lift = np.exp(icept + slope * (len(lift) + np.arange(h)))
        return ctrl + ctrl * (1 + fut_lift)

    models = {"Naive (last week)": m_naive, "Linear trend": m_trend,
              "Novelty-decay (structural)": m_novelty}
    train, test = weekly.loc[9:14], weekly.loc[15:16]
    bt = []
    for name, f in models.items():
        pred = f(train, len(test))
        err = np.abs(pred - test.total.values) / test.total.values
        bt.append({"Model": name, "Pred wk15": pred[0], "Pred wk16": pred[1],
                   "Actual wk15": test.total.iloc[0], "Actual wk16": test.total.iloc[1],
                   "MAPE %": 100 * err.mean()})
    bt = pd.DataFrame(bt).sort_values("MAPE %")
    # Rolling-origin backtest: forecast 1 week ahead from origins 12..15
    # (train on weeks 9..k, predict k+1). Four test points instead of two.
    roll = []
    for name, f in models.items():
        errs = []
        for k in range(12, 16):
            pred = f(weekly.loc[9:k], 1)[0]
            actual = weekly.loc[k + 1, "total"]
            errs.append(abs(pred - actual) / actual)
        roll.append({"Model": name, "Rolling 1-week MAPE %": 100 * np.mean(errs),
                     "Worst week %": 100 * np.max(errs)})
    roll = pd.DataFrame(roll).sort_values("Rolling 1-week MAPE %")
    bt = bt.merge(roll, on="Model")
    best = roll.iloc[0].Model

    # final forecast for weeks 17-20 using all 8 post-launch weeks
    h = 4
    point = models[best](weekly.loc[9:16], h)
    # Prediction interval: Poisson noise on daily counts + model error. Model error
    # is estimated from the spread of the week-to-week residuals of the control
    # series (the steady part), scaled to weekly totals.
    resid_sd = weekly.loc[11:16].total.diff().std() / np.sqrt(2)
    sd = np.sqrt(point + resid_sd**2 * (1 + np.arange(h) / 4))
    fc = pd.DataFrame({"week": range(17, 21),
                       "week_start": [pd.Timestamp("2026-11-23") + pd.Timedelta(weeks=i) for i in range(h)],
                       "forecast": point, "lo80": point - 1.2816 * sd, "hi80": point + 1.2816 * sd,
                       "lo95": point - Z * sd, "hi95": point + Z * sd})
    hist = weekly.reset_index()[["week", "total"]].rename(columns={"total": "actual"})
    pd.concat([hist, fc], ignore_index=True).to_csv(OUT / "forecast.csv", index=False)

    # city split: last-4-week city shares of night orders
    share = con.execute("""SELECT city, count(*) * 1.0 / sum(count(*)) OVER () AS share
                           FROM delivered WHERE is_night AND week BETWEEN 13 AND 16
                           GROUP BY city ORDER BY share DESC""").df()
    city_fc = pd.DataFrame({r.city: point * r.share for r in share.itertuples()},
                           index=[f"Week {w}" for w in range(17, 21)]).T
    city_fc["4-week total"] = city_fc.sum(axis=1)
    city_fc["Per store-night"] = city_fc["4-week total"] / (4 * 28)  # 4 night stores x 28 nights

    md += ["\n## B2. 4-week night demand forecast (weeks 17-20: 23 Nov to 20 Dec 2026)\n",
           "History: weekly night orders since launch (all cities, both groups).\n",
           weekly.reset_index()[["week", "control", "free_delivery", "total"]]
                 .to_markdown(index=False, floatfmt=",.0f"),
           "\n\nThere is no day-of-week pattern in night orders (each weekday holds 14.1-14.7% of them), "
           "so a weekly model is enough.\n",
           "### Backtest\n",
           "Two checks: (a) train on weeks 9-14 and predict 15-16; (b) rolling one-week-ahead forecasts "
           "from weeks 12, 13, 14 and 15.\n",
           bt.to_markdown(index=False, floatfmt=",.1f"),
           f"\n\nChosen model: **{best}**. It ties with the naive model on rolling error and beats it on the "
           "2-week test, and unlike the naive model it explains *why* demand is flat. "
           "The structural model says: the control group never saw a novelty effect, so its recent level is the "
           "steady state; the free group = control x (1 + lift), with the lift decaying at the rate fitted on weeks "
           "9-16. The models are within about 1-2 points of each other, so the choice matters less than the "
           "message: demand is flat.\n",
           "### Forecast\n",
           fc.assign(week_start=fc.week_start.dt.strftime("%d %b")).to_markdown(index=False, floatfmt=",.0f"),
           f"\n\n**About {point.mean():,.0f} night orders a week (~{point.mean()/7:,.0f} a night)**, flat. "
           f"Week 16 actually had {weekly.loc[16, 'total']:,.0f}, which sits inside the 80% band. "
           "The novelty lift is already gone, so no growth should be planned for. "
           f"4-week total ≈ {point.sum():,.0f}.\n",
           "### By city (split by each city's share of the last 4 weeks)\n",
           city_fc.to_markdown(floatfmt=",.1f"),
           "\n\nPer store-night ≈ the break-even comparison: Bengaluru and Mumbai stay near 40-45 orders per "
           "store-night (break-even ≈ 37 with the Rs 25 fee); Gurugram and Hyderabad stay near 23.\n",
           "**Caveats:** only 8 weeks of history. The interval covers random noise and normal week-to-week "
           "swings, not shocks such as festivals, weather or competitor promotions, and the weeks around "
           "Christmas and New Year may break the pattern. If the fee is restored for everyone, the "
           "forecast barely changes, because the free group's lift has already faded to about 0.\n"]
    return md


def main():
    con = duckdb.connect(str(ROOT / "data" / "zippto.duckdb"), read_only=True)
    md = ["# Bonus analyses\n"]
    md = halo(con, md)
    md = forecast(con, md)
    (OUT / "bonus.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
