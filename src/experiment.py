"""Experiment readout: free night delivery vs control (M4).

Usage (after run_pipeline.py):  python src/experiment.py

Design facts (checked in the data):
  * Unit = customer. 42,000 customers assigned on 2026-09-28 (launch day).
  * Treatment = night delivery fee waived (Rs 0 vs Rs 25). Compliance is 100%:
    every free_delivery night order has fee 0, every control night order fee 25.
  * Analysis = intention-to-treat on ALL assigned users (users who never
    ordered count as zeros), since launch (8 weeks, weeks 9-16).

Writes outputs/experiment.md and outputs/experiment_weekly.csv, plus CSV/JSON copies
of the results (experiment_effects.csv, _balance.csv, _ontime.csv, _summary.json) for the report.
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
Z = stats.norm.ppf(0.975)  # 1.96 for 95% CIs

# --------------------------------------------------------------------------
# 1. One row per assigned user: pre-launch behaviour (for the balance check)
#    and post-launch outcomes. Margin here is BEFORE night store cost: store
#    cost is fixed per store-night and does not depend on the group, so it
#    cannot be part of the treatment effect.
# --------------------------------------------------------------------------
USERS_SQL = """
SELECT
    a.customer_id,
    a.experiment_group,
    (a.experiment_group = 'free_delivery')::INT                  AS treat,
    c.city,
    date_diff('day', c.signup_date, DATE '2026-09-28')           AS tenure_days,
    -- pre-launch (weeks 1-8)
    count(m.order_id) FILTER (WHERE NOT m.since_launch)          AS pre_orders,
    coalesce(sum(m.gmv) FILTER (WHERE NOT m.since_launch), 0)    AS pre_gmv,
    -- post-launch night
    count(m.order_id) FILTER (WHERE m.since_launch AND m.is_night)              AS night_orders,
    coalesce(sum(m.gmv) FILTER (WHERE m.since_launch AND m.is_night), 0)        AS night_gmv,
    coalesce(sum(m.cm_before_store) FILTER (WHERE m.since_launch AND m.is_night), 0) AS night_cm,
    -- post-launch day
    count(m.order_id) FILTER (WHERE m.since_launch AND NOT m.is_night)          AS day_orders,
    coalesce(sum(m.cm_before_store) FILTER (WHERE m.since_launch AND NOT m.is_night), 0) AS day_cm
FROM assignment a
JOIN customers c USING (customer_id)
LEFT JOIN order_margin m USING (customer_id)
GROUP BY ALL
"""


def two_prop(x1, n1, x0, n0):
    """Difference in proportions (treat - control), 95% CI, z-test p-value."""
    p1, p0 = x1 / n1, x0 / n0
    se = np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)
    p_pool = (x1 + x0) / (n1 + n0)
    se0 = np.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n0))
    p = 2 * stats.norm.sf(abs((p1 - p0) / se0))
    return p1, p0, p1 - p0, (p1 - p0 - Z * se, p1 - p0 + Z * se), p


def mean_diff(t, c):
    """Welch difference in means + relative lift with a delta-method CI."""
    t, c = np.asarray(t, float), np.asarray(c, float)
    m1, m0 = t.mean(), c.mean()
    v1, v0 = t.var(ddof=1) / len(t), c.var(ddof=1) / len(c)
    se = np.sqrt(v1 + v0)
    p = stats.ttest_ind(t, c, equal_var=False).pvalue
    # relative lift: log-ratio CI (delta method), back-transformed
    lr_se = np.sqrt(v1 / m1**2 + v0 / m0**2) if m1 > 0 and m0 > 0 else np.nan
    lift = m1 / m0 - 1
    lift_ci = (np.exp(np.log(m1 / m0) - Z * lr_se) - 1, np.exp(np.log(m1 / m0) + Z * lr_se) - 1)
    return dict(treat=m1, control=m0, diff=m1 - m0, ci_low=m1 - m0 - Z * se,
                ci_high=m1 - m0 + Z * se, p_value=p, lift_pct=100 * lift,
                lift_ci_low=100 * lift_ci[0], lift_ci_high=100 * lift_ci[1])


def clustered_order_level(df, y):
    """Order-level mean difference with SEs clustered by customer
    (a customer's orders are not independent)."""
    fit = smf.ols(f"{y} ~ treat", data=df).fit(
        cov_type="cluster", cov_kwds={"groups": df["customer_id"]})
    b, se = fit.params["treat"], fit.bse["treat"]
    m0 = fit.params["Intercept"]
    return dict(treat=m0 + b, control=m0, diff=b, ci_low=b - Z * se, ci_high=b + Z * se,
                p_value=fit.pvalues["treat"], lift_pct=100 * b / m0,
                lift_ci_low=100 * (b - Z * se) / m0, lift_ci_high=100 * (b + Z * se) / m0)


def smd(t, c):
    """Standardised mean difference; |SMD| < 0.1 is the usual 'balanced' bar."""
    return (np.mean(t) - np.mean(c)) / np.sqrt((np.var(t, ddof=1) + np.var(c, ddof=1)) / 2)


def main():
    con = duckdb.connect(str(ROOT / "data" / "zippto.duckdb"), read_only=True)
    u = con.execute(USERS_SQL).df()
    trt, ctl = u[u.treat == 1], u[u.treat == 0]  # treatment / control users
    md = ["# Experiment readout: free night delivery vs control\n",
          "Intention-to-treat on all 42,000 assigned users, since launch (28 Sep to 22 Nov 2026, "
          "weeks 9-16). Margin = contribution **before** night store cost (store cost is fixed "
          "and identical for both groups). 95% confidence intervals.\n"]

    # ---------------- 2. Randomisation checks ----------------
    n1, n0 = len(trt), len(ctl)
    srm = stats.chisquare([n1, n0])
    md.append("## 1. Randomisation checks\n")
    md.append(f"**Sample ratio:** free_delivery {n1:,} vs control {n0:,} "
              f"({100*n1/(n1+n0):.2f}% / {100*n0/(n1+n0):.2f}%). Chi-square vs 50/50: "
              f"p = {srm.pvalue:.3f} -> {'no' if srm.pvalue > 0.01 else 'POSSIBLE'} sample-ratio mismatch.\n")

    city_tab = pd.crosstab(u.city, u.experiment_group)
    city_p = stats.chi2_contingency(city_tab).pvalue
    bal = []
    for col, label in [("tenure_days", "Tenure at launch (days)"),
                       ("pre_orders", "Pre-launch orders per user"),
                       ("pre_gmv", "Pre-launch GMV per user (Rs)")]:
        bal.append(dict(covariate=label, free_delivery=trt[col].mean(), control=ctl[col].mean(),
                        smd=smd(trt[col], ctl[col]),
                        p_value=stats.ttest_ind(trt[col], ctl[col], equal_var=False).pvalue))
    a1, a0 = (trt.pre_orders > 0).sum(), (ctl.pre_orders > 0).sum()
    r = two_prop(a1, n1, a0, n0)
    bal.append(dict(covariate="Active before launch (share)", free_delivery=r[0], control=r[1],
                    smd=smd((trt.pre_orders > 0).astype(float), (ctl.pre_orders > 0).astype(float)),
                    p_value=r[4]))
    bal = pd.DataFrame(bal)
    md.append("**Pre-launch balance** (weeks 1-8, before anyone was treated):\n")
    md.append(bal.to_markdown(index=False, floatfmt=".4f"))
    md.append(f"\n\nCity mix: chi-square p = {city_p:.3f}.\n")
    md.append(city_tab.assign(free_share=lambda d: d.free_delivery / d.sum(axis=1)).to_markdown(floatfmt=".3f"))

    # ---------------- 3. Effects ----------------
    rows = []
    c = two_prop((trt.night_orders > 0).sum(), n1, (ctl.night_orders > 0).sum(), n0)
    rows.append(dict(metric="Night conversion (% users with 1+ night order)",
                     treat=100*c[0], control=100*c[1], diff=100*c[2], ci_low=100*c[3][0],
                     ci_high=100*c[3][1], p_value=c[4], lift_pct=100*(c[0]/c[1]-1),
                     lift_ci_low=np.nan, lift_ci_high=np.nan))
    rows.append(dict(metric="Night orders per assigned user (frequency)",
                     **mean_diff(trt.night_orders, ctl.night_orders)))
    conv_t, conv_c = trt[trt.night_orders > 0], ctl[ctl.night_orders > 0]
    rows.append(dict(metric="Night orders per night customer (among converters)*",
                     **mean_diff(conv_t.night_orders, conv_c.night_orders)))
    night = con.execute("""SELECT customer_id, (experiment_group='free_delivery')::INT treat,
                                  gmv, cm_before_store, contribution_margin
                           FROM order_margin WHERE since_launch AND is_night""").df()
    rows.append(dict(metric="Night AOV, Rs (order level, clustered SE)",
                     **clustered_order_level(night, "gmv")))
    rows.append(dict(metric="Night margin per order before store cost, Rs (clustered SE)",
                     **clustered_order_level(night, "cm_before_store")))
    rows.append(dict(metric="Night margin per assigned user, Rs",
                     **mean_diff(trt.night_cm, ctl.night_cm)))
    rows.append(dict(metric="Day orders per assigned user (cannibalisation / halo)",
                     **mean_diff(trt.day_orders, ctl.day_orders)))
    rows.append(dict(metric="Total margin per assigned user (night + day), Rs",
                     **mean_diff(trt.night_cm + trt.day_cm, ctl.night_cm + ctl.day_cm)))

    # CUPED: use pre-launch orders to reduce variance (and adjust for any
    # chance pre-period imbalance). theta = cov(Y, X) / var(X), pooled.
    theta = np.cov(u.night_orders, u.pre_orders)[0, 1] / u.pre_orders.var()
    u["night_cuped"] = u.night_orders - theta * (u.pre_orders - u.pre_orders.mean())
    cup = mean_diff(u.loc[u.treat == 1, "night_cuped"], u.loc[u.treat == 0, "night_cuped"])
    rows.append(dict(metric="Night orders per user, CUPED-adjusted for pre-launch orders", **cup))
    # Regression adjustment: control for the covariates that looked slightly
    # imbalanced (tenure, active-before-launch) plus pre orders and city.
    u["active_pre"] = (u.pre_orders > 0).astype(int)
    adj = smf.ols("night_orders ~ treat + pre_orders + active_pre + tenure_days + C(city)",
                  data=u).fit(cov_type="HC1")
    b, se = adj.params["treat"], adj.bse["treat"]
    m0 = ctl.night_orders.mean()
    rows.append(dict(metric="Night orders per user, regression-adjusted (pre orders, active, tenure, city)",
                     treat=m0 + b, control=m0, diff=b, ci_low=b - Z * se, ci_high=b + Z * se,
                     p_value=adj.pvalues["treat"], lift_pct=100 * b / m0,
                     lift_ci_low=100 * (b - Z * se) / m0, lift_ci_high=100 * (b + Z * se) / m0))
    # Spillover check: free-delivery demand shares riders/stores with control.
    ot = con.execute("""SELECT experiment_group, week, avg(on_time::INT) on_time
                        FROM order_margin WHERE since_launch AND is_night
                        GROUP BY ALL ORDER BY week, experiment_group""").df()
    eff = pd.DataFrame(rows)
    md.append("\n\n## 2. Effect of free delivery (since launch)\n")
    md.append("Margin rows use contribution before night store cost. Conversion row is in percentage points.\n")
    md.append(eff.to_markdown(index=False, floatfmt=".4f"))
    md.append("\n\n(*) Conditional on converting, so not randomised: read as descriptive only.\n")

    # ---------------- 4. Novelty: lift by week ----------------
    wk = con.execute("""
        SELECT a.customer_id, (a.experiment_group='free_delivery')::INT treat, w.week,
               count(m.order_id) AS night_orders
        FROM assignment a
        CROSS JOIN (SELECT unnest(range(9, 17)) AS week) w
        LEFT JOIN order_margin m
               ON m.customer_id = a.customer_id AND m.week = w.week AND m.is_night
        GROUP BY ALL""").df()
    weekly = []
    for w, g in wk.groupby("week"):
        d = mean_diff(g[g.treat == 1].night_orders, g[g.treat == 0].night_orders)
        weekly.append(dict(week=w, week_since_launch=w - 8, **d))
    weekly = pd.DataFrame(weekly)
    weekly.to_csv(OUT / "experiment_weekly.csv", index=False)
    wk["wsl"] = wk.week - 9  # 0 = first week after launch
    trend = smf.ols("night_orders ~ treat * wsl", data=wk).fit(
        cov_type="cluster", cov_kwds={"groups": wk["customer_id"]})
    b, se, p = trend.params["treat:wsl"], trend.bse["treat:wsl"], trend.pvalues["treat:wsl"]
    md.append("\n## 3. Novelty check: night orders per user, by week\n")
    md.append(weekly[["week", "week_since_launch", "treat", "control", "diff", "ci_low", "ci_high",
                      "p_value", "lift_pct", "lift_ci_low", "lift_ci_high"]]
              .to_markdown(index=False, floatfmt=".4f"))
    md.append(f"\n\nTrend test (user-week panel, treat x week, SE clustered by user): the treatment "
              f"effect changes by **{b:+.5f} night orders per user per week** "
              f"(95% CI {b - Z*se:+.5f} to {b + Z*se:+.5f}, p = {p:.2g}). "
              f"Week-1 effect = {trend.params['treat']:.4f}.\n")

    # ---------------- 5. What it is worth ----------------
    fd = eff.set_index("metric")
    inc_orders = fd.loc["Night orders per assigned user (frequency)", "diff"] * n1
    fee_given_up = 25 * trt.night_orders.sum()
    inc_margin = fd.loc["Total margin per assigned user (night + day), Rs", "diff"] * n1
    last2 = weekly[weekly.week >= 15]
    md.append("\n## 4. Business translation (8 weeks, free-delivery group of "
              f"{n1:,} users)\n")
    md.append(f"- Incremental night orders: **{inc_orders:,.0f}** (vs control rate).\n"
              f"- Delivery fees waived: **Rs {fee_given_up:,.0f}** (Rs 25 x {trt.night_orders.sum():,} night orders).\n"
              f"- Change in total margin before store cost: **Rs {inc_margin:,.0f}** "
              f"(Rs {fd.loc['Total margin per assigned user (night + day), Rs', 'diff']:.2f} per user, "
              f"95% CI {fd.loc['Total margin per assigned user (night + day), Rs', 'ci_low']:.2f} to "
              f"{fd.loc['Total margin per assigned user (night + day), Rs', 'ci_high']:.2f}).\n"
              f"- Lift in weeks 15-16 only: " + ", ".join(f"{x:+.1f}%" for x in last2.lift_pct) + ".\n")
    md.append("\n## 5. Spillover check: night on-time % by group and week\n")
    md.append("Both groups share riders and stores, so extra free-delivery orders could slow control "
              "deliveries (which would break the 'no interference' assumption).\n")
    md.append(ot.pivot(index="week", columns="experiment_group", values="on_time")
              .mul(100).to_markdown(floatfmt=".2f"))
    (OUT / "experiment.md").write_text("\n".join(md))
    # machine-readable copies for the report (src/build_report.py)
    eff.to_csv(OUT / "experiment_effects.csv", index=False)
    bal.to_csv(OUT / "experiment_balance.csv", index=False)
    (ot.pivot(index="week", columns="experiment_group", values="on_time").mul(100)
       .reset_index().to_csv(OUT / "experiment_ontime.csv", index=False))
    (OUT / "experiment_summary.json").write_text(json.dumps({
        "n_free": int(n1), "n_control": int(n0), "srm_p": float(srm.pvalue), "city_p": float(city_p),
        "trend_per_week": float(b), "trend_ci": [float(b - Z * se), float(b + Z * se)], "trend_p": float(p),
        "week1_effect": float(trend.params["treat"]), "incremental_night_orders": float(inc_orders),
        "fees_waived": float(fee_given_up), "free_night_orders": int(trt.night_orders.sum()),
        "total_margin_change": float(inc_margin)}, indent=2))
    print("\n".join(md))


if __name__ == "__main__":
    main()
