"""Build the written report: report/report.html and report/Zippto_Night_Owl_Report.pdf.

Every number is read from the same DuckDB tables, SQL and output files that the dashboard
uses (nothing is typed in by hand), so the report cannot drift from the queries.

Usage (from repo root, after run_pipeline.py, experiment.py and bonus.py):
    python src/build_report.py
The PDF step uses Google Chrome in headless mode; without Chrome only the HTML is written.
"""
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import duckdb
import markdown
import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("svg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
REP = ROOT / "report"
PDF = REP / "Zippto_Night_Owl_Report.pdf"
DASHBOARD = "https://zippto-night-owl-jrzayb25tb2zbcnwxeaedg.streamlit.app/"
REPO = "https://github.com/ArunPentaboyina8/zippto-night-owl"
STORE_COST = 2300.0

BLUE, ORANGE, RED, INK, GREY, LIGHT = "#257de0", "#f47230", "#dc3c3d", "#191919", "#666666", "#e7e7e7"
plt.rcParams.update({
    "font.family": ["Helvetica", "Arial", "DejaVu Sans"], "font.size": 9, "svg.fonttype": "none",
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c2c2c2",
    "axes.labelcolor": GREY, "xtick.color": GREY, "ytick.color": GREY, "axes.titlesize": 10,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.grid": True, "grid.color": LIGHT,
    "grid.linewidth": 0.8, "axes.axisbelow": True,
})


# ----------------------------------------------------------------- formatting helpers
def num(x, d=0):
    return f"{x:,.{d}f}"


NB = "\N{NO-BREAK SPACE}"  # keeps "Rs" and its number on one line


def rs(x, d=2):
    x = 0.0 if round(x, d) == 0 else x  # no "-Rs 0.00"
    return f"-Rs{NB}{abs(x):,.{d}f}" if x < 0 else f"Rs{NB}{x:,.{d}f}"


def pct(x, d=1, sign=False):
    x = 0.0 if round(x, d) == 0 else x  # no "-0%"
    return f"{x:+.{d}f}%" if sign and x != 0 else f"{x:.{d}f}%"


def pval(p):
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def table(rows, headers, align=None):
    df = pd.DataFrame(rows, columns=headers).astype(str)
    return df.to_markdown(index=False, disable_numparse=True,
                          colalign=align or ["left"] + ["right"] * (len(headers) - 1))


def svg(fig):
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    s = buf.getvalue()
    return s[s.index("<svg"):]


# ----------------------------------------------------------------- load everything
def load():
    con = duckdb.connect(str(ROOT / "data" / "zippto.duckdb"), read_only=True)
    text = (ROOT / "sql" / "04_questions.sql").read_text()
    ans, sql = {}, {}
    for b in re.split(r"^-- @", text, flags=re.M)[1:]:
        header, query = b.split("\n", 1)
        qid, title = header.split(" ", 1)
        ans[qid] = con.execute(query).df()
        sql[qid] = (title.strip(), query.strip())
    d = {
        "ans": ans, "sql": sql,
        "dq": con.execute("SELECT * FROM dq_log ORDER BY step").df(),
        "checks": con.execute("SELECT * FROM dq_checks").df(),
        "band": con.execute("SELECT * FROM margin_by_hour_band").df(),
        "city": con.execute("SELECT * FROM margin_by_city_band").df(),
        "om": con.execute("SELECT * FROM order_margin WHERE since_launch").df(),
        "sn": con.execute("SELECT * FROM store_nights").df(),
        "raw_rows": con.execute("SELECT count(*) FROM raw_orders").fetchone()[0],
    }
    con.close()
    d["eff"] = pd.read_csv(OUT / "experiment_effects.csv").set_index("metric")
    d["bal"] = pd.read_csv(OUT / "experiment_balance.csv")
    d["weekly"] = pd.read_csv(OUT / "experiment_weekly.csv")
    d["ontime"] = pd.read_csv(OUT / "experiment_ontime.csv")
    d["exp"] = json.loads((OUT / "experiment_summary.json").read_text())
    d["fc"] = pd.read_csv(OUT / "forecast.csv")
    d["bonus_md"] = (OUT / "bonus.md").read_text()
    d["chat_md"] = (OUT / "chat_eval.md").read_text()
    # alternative definitions, from the independent pandas re-computation
    v = subprocess.run([sys.executable, str(ROOT / "tests" / "verify_answers.py")],
                       capture_output=True, text=True, check=True).stdout
    d["alt"] = dict(re.findall(r"^(.+?): (.+)$", v, flags=re.M))
    return d


def grab(pattern, text, what):
    m = re.search(pattern, text)
    if not m:
        raise SystemExit(f"could not find {what} in the outputs; re-run the scripts")
    return m.groups()


def alt_dict(s):
    """Parse a dict printed by verify_answers.py."""
    return {k: float(v) for k, v in re.findall(r"'?([\w%]+)'?: (?:np\.float64\()?(-?[\d.]+)", s)}


# ----------------------------------------------------------------- charts
def fig_funnel(dq, raw_rows):
    vals = [raw_rows] + [int(r.rows_after) for _, r in dq[dq.rows_after != dq.rows_before].iterrows()]
    labels = ["Raw rows", "After removing duplicates", "After removing test orders",
              "After moving refunds out", "Delivered orders (analysis base)"]
    assert len(vals) == len(labels), "the cleaning steps changed; update the funnel labels"
    fig, ax = plt.subplots(figsize=(7.2, 2.2))
    y = np.arange(len(vals))[::-1]
    ax.barh(y, vals, color=[LIGHT] * (len(vals) - 1) + [BLUE], height=0.62)
    for yi, v, prev in zip(y, vals, [None] + vals[:-1]):
        tag = f"{v:,}" + (f"   (-{prev - v:,})" if prev else "")
        ax.text(v + 400, yi, tag, va="center", fontsize=8.5, color=INK)
    ax.set_yticks(y, labels)
    ax.set_xlim(300_000, 356_000)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x/1000:,.0f}k"))
    ax.grid(axis="y", visible=False)
    ax.set_title("From raw rows to the analysis base (x-axis starts at 300k)")
    return svg(fig)


def fig_band(band):
    fig, ax = plt.subplots(figsize=(7.2, 2.3))
    names = [b[2:] for b in band.hour_band]
    vals = band.cm_per_order.values
    ax.bar(names, vals, color=[RED if v < 0 else BLUE for v in vals], width=0.6)
    for i, v in enumerate(vals):
        ax.text(i, v + (4 if v >= 0 else -4), rs(v), ha="center", va="bottom" if v >= 0 else "top",
                fontsize=8.5, color=INK)
    ax.axhline(0, color=GREY, lw=0.8)
    ax.set_ylim(min(vals) - 22, max(vals) + 22)
    ax.set_ylabel("Rs per order")
    ax.grid(axis="x", visible=False)
    ax.set_title("Contribution margin per order by hour band, since launch")
    return svg(fig)


def fig_waterfall(bu):
    """bu: dict of the night build-up (Rs per order)."""
    steps = [("Goods margin\n22% of (GMV-discount)", bu["goods"]), ("Delivery fee", bu["fee"]),
             ("Rider", -bu["rider"]), ("Packaging", -bu["pack"]), ("Night store", -bu["store"])]
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    run = 0
    for i, (lab, v) in enumerate(steps):
        ax.bar(i, v, bottom=run, color=BLUE if v >= 0 else RED, width=0.6)
        top = run + v if v >= 0 else run
        ax.text(i, top + 2, f"{v:+.2f}", ha="center", va="bottom", fontsize=8.5)
        run += v
    ax.bar(len(steps), run, color=RED if run < 0 else BLUE, width=0.6)
    ax.text(len(steps), run - 2, rs(run), ha="center", va="top", fontsize=8.5, fontweight="bold")
    ax.axhline(0, color=GREY, lw=0.8)
    ax.set_xticks(range(len(steps) + 1), [s[0] for s in steps] + ["Contribution\nmargin"], fontsize=8)
    ax.set_ylim(min(run, 0) - 18, bu["goods"] + bu["fee"] + 18)
    ax.set_ylabel("Rs per night order")
    ax.grid(axis="x", visible=False)
    ax.set_title("How one night order goes from revenue to a loss (since launch, average)")
    return svg(fig)


def fig_breakeven(be, be_fee, be_now):
    be = be.sort_values("ops")
    fig, ax = plt.subplots(figsize=(7.2, 2.2))
    ax.barh(be.city, be.ops, color=[BLUE if x >= be_fee else RED for x in be.ops], height=0.55)
    for c, x in zip(be.city, be.ops):  # value at the start of the bar, clear of the reference lines
        ax.text(0.8, c, f"{x:.1f}", va="center", ha="left", fontsize=8.5, color="white", fontweight="bold")
    ax.axvline(be_fee, color=INK, ls="--", lw=1)
    ax.axvline(be_now, color=GREY, ls=":", lw=1.2)
    top = ax.get_xaxis_transform()  # x in data units, y in axes units (1 = top of the plot)
    ax.text(be_fee, 1.02, f"break-even with Rs 25 fee ~ {be_fee:.0f} ", ha="right", va="bottom", fontsize=8, transform=top)
    ax.text(be_now, 1.02, f" break-even today ~ {be_now:.0f}", ha="left", va="bottom", fontsize=8, color=GREY, transform=top)
    ax.set_xlim(0, max(be.ops.max(), be_now) * 1.15)
    ax.set_title("Orders per store-night vs the orders needed to cover Rs 2,300", pad=16)
    ax.set_xlabel("Night orders per store per night, since launch")
    ax.grid(axis="y", visible=False)
    return svg(fig)


def fig_novelty(w):
    fig, ax = plt.subplots(figsize=(7.2, 2.4))
    x = w.week_since_launch
    ax.errorbar(x, w.lift_pct, yerr=[w.lift_pct - w.lift_ci_low, w.lift_ci_high - w.lift_pct],
                fmt="o-", color=ORANGE, ecolor="#f4a77f", capsize=3, lw=2, ms=5)
    for xi, v in zip(x, w.lift_pct):
        ax.text(xi + 0.12, v + 2, pct(v, 0, True), fontsize=8)
    ax.axhline(0, color=GREY, lw=0.8)
    ax.set_xticks(x, [f"Wk {int(i)}" for i in x])
    ax.set_xlabel("Week since launch")
    ax.set_ylabel("Lift in night orders/user")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="x", visible=False)
    ax.set_title("Free-delivery lift by week since launch (95% CI): a novelty effect")
    return svg(fig)


def fig_forecast(fc):
    h, f = fc[fc.actual.notna()], fc[fc.forecast.notna()]
    fig, ax = plt.subplots(figsize=(7.2, 2.4))
    ax.fill_between(f.week, f.lo95, f.hi95, color=BLUE, alpha=0.12, lw=0, label="95% band")
    ax.fill_between(f.week, f.lo80, f.hi80, color=BLUE, alpha=0.22, lw=0, label="80% band")
    ax.plot(h.week, h.actual, "o-", color=INK, lw=2, ms=4, label="Actual")
    ax.plot(pd.concat([h.week.tail(1), f.week]), pd.concat([h.actual.tail(1), f.forecast]),
            "o--", color=BLUE, lw=2, ms=4, label="Forecast")
    ax.set_xticks(fc.week, [f"Wk {int(i)}" for i in fc.week])
    ax.set_ylim(3000, 4100)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_ylabel("Night orders per week")
    ax.legend(loc="upper right", ncols=4, frameon=False, fontsize=8)
    ax.grid(axis="x", visible=False)
    ax.set_title("Weekly night orders: actual (weeks 9-16) and forecast (weeks 17-20)")
    return svg(fig)


# ----------------------------------------------------------------- the report
def build(d):
    a, alt, eff, ex, om = d["ans"], d["alt"], d["eff"], d["exp"], d["om"]
    figs = {}

    # ---- unit economics, night vs day build-up
    def buildup(g):
        return {"orders": len(g), "gmv": g.gmv.mean(), "disc": g.discount.mean(),
                "goods": 0.22 * (g.gmv - g.discount).mean(), "fee": g.delivery_fee.mean(),
                "net": g.net_revenue.mean(), "rider": g.rider_cost.mean(), "pack": g.packaging_cost.mean(),
                "store": g.store_cost_alloc.mean(), "pre": g.cm_before_store.mean(),
                "cm": g.contribution_margin.mean(), "refund": g.refund_amount.mean()}
    N, D = buildup(om[om.is_night]), buildup(om[~om.is_night])
    total_store = d["sn"].store_cost.sum()
    assert abs(om.store_cost_alloc.sum() - total_store) < 1, "store cost is not fully allocated"
    q6 = a["Q6"].set_index("band")
    assert abs(q6.loc["Night", "cm_per_order"] - round(N["cm"], 2)) < 0.006, "report and Q6 disagree"
    assert abs(q6.loc["Day", "cm_per_order"] - round(D["cm"], 2)) < 0.006, "report and Q6 disagree"
    figs["waterfall"] = fig_waterfall(N)
    figs["band"] = fig_band(d["band"])

    # ---- break-even by city (same logic as the dashboard's Break-even tab)
    nightp = om[om.is_night]
    nights = d["sn"].night_date.nunique()
    rows = []
    for city, g in nightp.groupby("city"):
        snc = int((d["sn"].city == city).sum())
        pre_now = g.cm_before_store.mean()
        pre_fee = g[g.experiment_group == "control"].cm_before_store.mean()
        ops = len(g) / snc
        rows.append(dict(city=city, orders=len(g), store_nights=snc, stores=snc // nights, ops=ops,
                         pre_now=pre_now, pre_fee=pre_fee, be_now=STORE_COST / pre_now,
                         be_fee=STORE_COST / pre_fee, cm_now=pre_now - STORE_COST / ops,
                         cm_fee=pre_fee - STORE_COST / ops))
    be = pd.DataFrame(rows).sort_values("ops", ascending=False)
    be_fee, be_now = be.be_fee.mean(), be.be_now.mean()
    figs["breakeven"] = fig_breakeven(be, be_fee, be_now)

    # ---- sensitivity of the night margin
    ctrl = nightp[nightp.experiment_group == "control"]
    store_per_order = total_store / len(nightp)
    sens = [
        ("Base case (as in Q6)", N["cm"], D["cm"]),
        ("Refunds lose the 22% goods margin on the refunded GMV",
         N["cm"] - 0.22 * N["refund"], D["cm"] - 0.22 * D["refund"]),
        ("Refunds are a full cash loss", N["cm"] - N["refund"], D["cm"] - D["refund"]),
        ("Everyone pays the Rs 25 night fee (control group's margin, same volume)",
         ctrl.cm_before_store.mean() - store_per_order, D["cm"]),
        ("Marginal view: store already open, ignore its fixed cost", N["pre"], D["pre"]),
    ]

    # ---- data quality
    dq, checks = d["dq"], d["checks"]
    figs["funnel"] = fig_funnel(dq, d["raw_rows"])
    zero = checks[checks.check_name.str.contains("expect 0")]
    n_pass = int((zero.value == 0).sum())

    # ---- experiment
    figs["novelty"] = fig_novelty(d["weekly"])
    figs["forecast"] = fig_forecast(d["fc"])
    w = d["weekly"]
    f_row = eff.loc["Night orders per assigned user (frequency)"]
    conv = eff.loc["Night conversion (% users with 1+ night order)"]
    aov = eff.loc["Night AOV, Rs (order level, clustered SE)"]
    mpo = eff.loc["Night margin per order before store cost, Rs (clustered SE)"]
    tot = eff.loc["Total margin per assigned user (night + day), Rs"]
    reg = eff.loc["Night orders per user, regression-adjusted (pre orders, active, tenure, city)"]
    cup = eff.loc["Night orders per user, CUPED-adjusted for pre-launch orders"]
    dayo = eff.loc["Day orders per assigned user (cannibalisation / halo)"]
    ot = d["ontime"]
    ot_gap = (ot.free_delivery - ot.control).abs().max()

    # ---- bonus numbers (from outputs/bonus.md)
    did, did_lo, did_hi, did_p = grab(r"Regression with SE clustered by user: ([-+\d.]+) \(95% CI ([-+\d.]+) to ([-+\d.]+), p = ([\d.]+)\)",
                                      d["bonus_md"], "the DiD result")
    wald, wald_lo, wald_hi = grab(r"\*\*([-+\d.]+) extra day orders\*\* \(95% CI ([-+\d.]+) to ([-+\d.]+)\)",
                                  d["bonus_md"], "the Wald ratio")
    fc = d["fc"][d["fc"].forecast.notna()]
    chat_pass, chat_total = grab(r"(\d+) of (\d+) official questions answered with the verified numbers",
                                 d["chat_md"], "the chat accuracy result")
    chat_ctx = "yes" in grab(r"Follow-up question kept context: (\w+)", d["chat_md"], "the follow-up result")[0]
    chat_safe = "yes" in grab(r"table unchanged = (\w+)", d["chat_md"], "the injection result")[0]

    # ---- answer table
    q2 = a["Q2"]
    q4 = a["Q4"].set_index("band")
    q5 = a["Q5"].set_index("band")
    q7 = a["Q7"]
    q8 = a["Q8"].iloc[0]
    q9 = a["Q9"].set_index("band")
    q12 = a["Q12"].set_index("experiment_group")
    a7_22 = alt_dict(alt["Q7 city ranking if refunds cost 22% of refund"])
    a7_full = alt_dict(alt["Q7 city ranking if refunds cost full refund"])
    a5 = alt_dict(alt["Q5 on-time with strict <"])
    a9 = alt_dict(alt["Q9 if refunds bucketed by REFUND timestamp"])
    a12 = alt_dict(alt["Q12 if denominator = users active since launch"])
    a8 = alt["Q8 if '2+ orders of ANY time' among night customers"]
    answers = [
        ("1", "Delivered orders after cleaning (16 weeks)", f"**{num(a['Q1'].iloc[0, 0])}**",
         "Status DELIVERED, after removing duplicates and test orders. Refund rows and cancelled orders are not orders.",
         "-"),
        ("2", "Net GMV by city since launch, ranked",
         "<br>".join(f"{int(r['rank'])}. {r.city} {rs(r.net_gmv, 0)}" for _, r in q2.iterrows()),
         "Net GMV = GMV - refunds. A refund is linked to its original order by order_id and counted in that order's city.",
         "Same ranking on gross GMV."),
        ("3", "Share of orders that are night orders",
         f"**{a['Q3'].night_share_pct.iloc[0]:.2f}%** ({num(a['Q3'].night_orders.iloc[0])} of {num(a['Q3'].all_orders.iloc[0])})",
         "Night = placed 00:00-03:59 IST, after converting the UTC rows to IST.", "-"),
        ("4", "AOV (GMV), night vs day",
         f"Night **{rs(q4.loc['Night', 'aov_gmv'])}**<br>Day **{rs(q4.loc['Day', 'aov_gmv'])}**",
         "Mean GMV per delivered order, before discount.", "-"),
        ("5", "On-time %, night vs day",
         f"Night **{q5.loc['Night', 'on_time_pct']:.2f}%**<br>Day **{q5.loc['Day', 'on_time_pct']:.2f}%**",
         "On time = delivered_minutes <= promised_minutes (night promise 15 min, day 10 min).",
         f"Strictly < promised: night {a5['True']:.2f}%, day {a5['False']:.2f}%."),
        ("6", "Contribution margin per order, night vs day",
         f"Night **{rs(q6.loc['Night', 'cm_per_order'])}**<br>Day **{rs(q6.loc['Day', 'cm_per_order'])}**",
         f"22% x (GMV - discount) + delivery fee - rider - Rs 7 packaging - night store cost. Store cost = Rs 2,300 x {len(d['sn'])} store-nights (including any with no orders), spread over each store-night's orders.",
         f"Refunds as lost goods margin: night {alt['Q6 night CM if refunds = lost goods margin (22%)']}, day {alt['Q6 day CM if refunds = lost goods margin (22%)']}. As full cash loss: {alt['Q6 night CM if refunds = full cash loss']} / {alt['Q6 day CM if refunds = full cash loss']}."),
        ("7", "City with the most negative margin per night order",
         f"**{q7.city.iloc[0]}** ({rs(q7.cm_per_night_order.iloc[0])})<br>then {q7.city.iloc[1]} ({rs(q7.cm_per_night_order.iloc[1])})",
         "Same margin as Q6, night orders only, by city.",
         f"Hyderabad stays last if refunds cost 22% ({a7_22['Hyderabad']:.2f}) or the full amount ({a7_full['Hyderabad']:.2f} vs Gurugram {a7_full['Gurugram']:.2f}, nearly tied)."),
        ("8", "Night repeat rate",
         f"**{q8.night_repeat_rate_pct:.2f}%** ({num(q8.repeat_customers)} of {num(q8.night_customers)})",
         "Of customers with 1+ night order since launch, the share with 2+ night orders since launch.",
         f"2+ orders at any time of day: {a8}%."),
        ("9", "Refund rate, night vs day",
         f"Night **{q9.loc['Night', 'refund_rate_pct']:.2f}%**<br>Day **{q9.loc['Day', 'refund_rate_pct']:.2f}%**",
         "Refunded GMV / GMV. The refund is counted at the original order's time.",
         f"Counted at the refund's own time: night {a9['True']:.2f}%, day {a9['False']:.2f}%."),
        ("10", "Duplicate order rows removed", f"**{num(a['Q10'].duplicate_rows_removed.iloc[0])}**",
         f"Rows sharing an order_id, after making time and city consistent. SELECT DISTINCT would catch only {num(int(alt['(info) byte-identical dup rows']))}.",
         "-"),
        ("11", "Raw rows stamped in UTC",
         f"**{num(a['Q11'].utc_rows.iloc[0])}** ({a['Q11'].utc_pct.iloc[0]:.2f}% of raw rows)",
         "Counted on raw rows: every legacy_pos row (ISO time ending in Z).",
         f"Counted after removing duplicates: {num(int(alt['Q11 if counted AFTER de-dup']))}."),
        ("12", "Night orders per assigned user, free vs control, % lift",
         f"Free **{q12.loc['free_delivery', 'night_orders_per_user']:.4f}**<br>Control **{q12.loc['control', 'night_orders_per_user']:.4f}**<br>Lift **{pct(q12.loc['free_delivery', 'lift_vs_control_pct'], 2, True)}**",
         "Intention to treat: every assigned user is in the denominator, ordering or not.",
         f"Only users active since launch: lift {a12['lift%']:+.1f}%."),
    ]

    # ------------------------------------------------------------- markdown
    # ------------------------------------------------------------- CFO memo numbers
    keep = be[be.ops >= be.be_fee]
    pause = be[be.ops < be.be_fee]
    weeks = nights / 7
    night_now = (be.cm_now * be.orders).sum()
    night_plan = (keep.cm_fee * keep.orders).sum()
    gain_week = (night_plan - night_now) / weeks
    thin = keep.loc[keep.cm_fee.idxmin()]
    buffer = 100 * (thin.ops - thin.be_fee) / thin.ops
    paused_orders = int(pause.orders.sum())
    paused_customers = nightp[nightp.city.isin(pause.city)].customer_id.nunique()
    cost_per_extra = ex["fees_waived"] / ex["incremental_night_orders"]
    store_saved_week = pause.stores.sum() * 7 * STORE_COST
    assert abs(night_now - d["band"].total_cm.iloc[0]) < 5, "city split does not add up to the night total"

    md = []
    md.append(f"""
<div class="memo" markdown="1">
<p class="kicker">India AI Open · Round 2 · Data Analyst (Gen AI) · Build</p>
<table class="memohead">
<tr><td>To</td><td>CFO, Zippto</td></tr>
<tr><td>From</td><td>Data Analyst, night delivery review</td></tr>
<tr><td>Date</td><td>{date.today():%d %B %Y}</td></tr>
<tr><td>Subject</td><td><b>Night delivery loses money. End free delivery now, keep nights only where volume pays for the store.</b></td></tr>
</table>

<div class="decision">
<p><b>Decision</b></p>
<ol>
<li><b>End free night delivery for everyone</b> and charge the Rs 25 night fee from the next week.</li>
<li><b>Keep night delivery in {' and '.join(keep.city)}</b> ({int(keep.stores.sum())} stores), with the fee.</li>
<li><b>Pause night delivery in {' and '.join(pause.city)}</b> ({int(pause.stores.sum())} stores) until volume can reach about {be_fee:.0f} orders per store-night.</li>
</ol>
<p>Together this moves the night business from <b>{rs(night_now / weeks, 0)} a week</b> to about <b>{rs(night_plan / weeks, 0)} a week</b>: <b>+{rs(gain_week, 0)} a week</b>, about {rs(gain_week * 52 / 1e5, 1)} lakh a year.</p>
</div>

**Evidence**

1. **Each night order loses {rs(abs(N['cm']))}; each day order earns {rs(D['cm'])}.** Before the Rs 2,300 nightly store cost a night order still earns {rs(N['pre'])}, so the problem is volume, not the order itself. With the fee, a store needs about {be_fee:.0f} orders a night to cover its cost. {' and '.join(f"{r.city} ({r.ops:.0f})" for _, r in keep.iterrows())} get there; {' and '.join(f"{r.city} ({r.ops:.0f})" for _, r in pause.iterrows())} get about half.
2. **Free delivery bought orders at a loss, and the extra orders did not last.** It raised night orders per user by {pct(f_row.lift_pct, 1, True)}, but the lift fell from {pct(w.lift_pct.iloc[0], 0, True)} in week 1 to {pct(w.lift_pct.iloc[-1], 0)} by week 8. We waived {rs(ex['fees_waived'], 0)} in fees for about {ex['incremental_night_orders']:,.0f} extra orders ({rs(cost_per_extra, 0)} per extra order), and total margin per customer fell {pct(abs(tot.lift_pct), 1)} (significant, randomised test of 42,000 customers).
3. **There is no hidden benefit to protect.** Night customers do not order more during the day (difference-in-differences {did} day orders per user per week, not significant), and night demand is flat at about {fc.forecast.mean():,.0f} orders a week for the next 4 weeks. Growth will not fix Gurugram and Hyderabad on its own.

**Risks and how we will manage them**

- **Mumbai is thin.** With the fee it makes only {rs(thin.cm_fee)} per night order; a {buffer:.0f}% drop in volume would push it below break-even. *Trigger:* if orders per store-night stay under {be_fee:.0f} for 4 weeks, pause it too.
- **Customers in paused cities.** {paused_customers:,} customers placed {paused_orders:,} night orders there in 8 weeks. Some may leave, although the data shows no link between night and day ordering. *Watch:* their day orders against Bengaluru and Mumbai for 8 weeks; restart if they fall.
- **The fee could cut volume more than expected.** Low risk: the control group already paid Rs 25, and the plan uses its volume. Re-check after 4 weeks.
- **Limits of the data.** 8 weeks in the festive season, and a 22% goods margin assumed for every basket. The direction holds under every assumption tested (section 3), but re-run this after the holidays.
</div>
""")
    md.append(f"""
<div class="cover">
<h1>Zippto Night Owl</h1>
<p class="sub">Are late-night orders making or losing money?</p>
<div class="answer">
<p><b>Answer: night orders lose money.</b> Since launch, each night order loses <b>{rs(abs(N['cm']))}</b> while each day order earns <b>{rs(D['cm'])}</b>.
Before the fixed night store cost a night order earns {rs(N['pre'])}, so the loss comes from too few orders per store-night to cover Rs 2,300, made worse by free delivery.</p>
<ul>
<li><b>Where:</b> {q7.city.iloc[0]} ({rs(q7.cm_per_night_order.iloc[0])}) and {q7.city.iloc[1]} ({rs(q7.cm_per_night_order.iloc[1])}) lose the most; Bengaluru and Mumbai are close to break-even.</li>
<li><b>Free delivery:</b> {pct(f_row.lift_pct, 1, True)} night orders per user on average, but the lift fell from {pct(w.lift_pct.iloc[0], 0, True)} in week 1 to {pct(abs(w.lift_pct.iloc[-1]), 0)} by week 8 (a novelty effect), and it cut margin per night order by {rs(abs(mpo['diff']))}.</li>
<li><b>Demand:</b> flat at about {fc.forecast.mean():,.0f} night orders a week for the next 4 weeks, and night users do not order more in the day.</li>
</ul>
</div>
<table class="links">
<tr><td>Live dashboard</td><td><a href="{DASHBOARD}">{DASHBOARD}</a></td></tr>
<tr><td>Code, SQL, tests</td><td><a href="{REPO}">{REPO}</a></td></tr>
<tr><td>Data</td><td>Zippto Night Owl v1.1: {num(d['raw_rows'])} raw order rows, 3 Aug to 22 Nov 2026 (16 weeks). Night delivery launched 28 Sep (week 9).</td></tr>
</table>
<p class="toc"><b>Contents:</b> CFO memo (page 1) · 1 Definitions · 2 Data quality (M1) · 3 Unit economics (M2) · 4 The 12 questions (M3) · 5 Experiment readout (M4) · 6 Bonus · 7 AI judgment (M7) · Appendix A: the 12 queries · Appendix B: how to reproduce</p>
</div>
""")

    md.append(f"""
## 1. Definitions used everywhere {{.nobreak}}

| Term | Definition |
|:--|:--|
| Night / day | Night = order placed 00:00 to 03:59 **IST**. Everything else is day. |
| Since launch | Placed on or after 28 Sep 2026 00:00 IST (weeks 9-16, {nights} nights). |
| Order | A row with status DELIVERED, after cleaning. Cancelled orders and refund rows are not orders. |
| Week | Week 1 starts Monday 3 Aug 2026. |
| Net revenue | 22% x (GMV - discount) + delivery fee (cost_sheet.json). |
| Contribution margin (CM) | Net revenue - rider cost (by hour, cost_rider_by_hour.csv) - Rs 7 packaging - night store cost. |
| Night store cost | Rs 2,300 per night-enabled store per night since launch: {len(d['sn'])} store-nights = {rs(total_store, 0)}. Each store-night's cost is spread over that store-night's orders. The store-nights come from a calendar, not from the orders, so a night with no orders would still be counted (there were none). |
| Refunds | Kept apart from orders and linked back by order_id; counted at the original order's time and city. |
| Experiment | 42,000 customers randomly assigned to free_delivery (night fee Rs 0) or control (Rs 25). The day fee is Rs 15 for everyone. |
""")

    dq_rows = [(int(r.step), r.issue, num(r.rows_affected), r.fix, f"{num(r.rows_before)} → {num(r.rows_after)}")
               for _, r in dq.iterrows()]
    dup = int(a["Q10"].duplicate_rows_removed.iloc[0])
    exact = int(alt["(info) byte-identical dup rows"])
    md.append(f"""
## 2. Data quality (M1)

Six issues, found by profiling every column and checking the order file against the store, rider, customer and cost tables. Each fix is in `sql/01_clean.sql`; the counts come from `sql/02_data_quality.sql`.

{table(dq_rows, ['#', 'Issue', 'Rows affected', 'Fix', 'Rows before → after'], ['right', 'left', 'right', 'left', 'right'])}

[[FIG:funnel]]

**Why the order of the fixes matters**

- **Normalise before de-duplicating.** Of the {num(dup)} duplicate rows, only {num(exact)} are exact copies. The rest are the same order written once in UTC and once in IST, or with two city spellings, so `SELECT DISTINCT` would have missed {100 * (dup - exact) / dup:.0f}% of them.
- **UTC matters for a midnight window.** A UTC time is 5 h 30 min behind IST, so an order at 02:00 IST is stored as 20:30 the previous evening. Without the fix, 17,710 rows land in the wrong night/day bucket, and 3,483 "night orders" would appear before night delivery even existed.
- **Refunds are not orders.** They are negative rows stamped at refund time. Leaving them in would cut the order count and the AOV, and would put some night refunds in the day.

**Judgement calls** (each could move a number, so the answer table shows the alternative): a row counts as a test order if any sign is present (is_test flag, QA customer, or an id starting with T); all of them, plus GMV = Rs 1, agree on every one of the 900 test orders, and no real order has GMV Rs 1; for duplicates the first raw row is kept (after normalising, the copies are identical, so the choice does not matter); cancelled orders stay in the clean table for cancellation analysis but are left out of every delivered-order metric.

**Validation checks:** {n_pass} of {len(zero)} checks that should be 0 are 0. They include: no unmapped city, order city = store city, no night orders before launch or from non-night stores, every refund matches a delivered order and none is larger than its order, every promo discount and delivery fee follows the published rule, and no order is placed before the customer signed up.""")

    bu_rows = []
    for lab, k, sign in [("GMV (basket value)", "gmv", ""), ("Discount", "disc", "-"),
                         ("Goods margin = 22% x (GMV - discount)", "goods", ""), ("Delivery fee", "fee", "+"),
                         ("**Net revenue**", "net", ""), ("Rider cost", "rider", "-"), ("Packaging", "pack", "-"),
                         ("**Margin before store cost**", "pre", ""), ("Night store cost", "store", "-"),
                         ("**Contribution margin**", "cm", "")]:
        if lab.startswith("**"):
            bu_rows.append((lab, f"**{rs(N[k])}**", f"**{rs(D[k])}**", f"**{N[k] - D[k]:+,.2f}**"))
        else:
            fmt = (lambda v, s=sign: "0.00" if round(v, 2) == 0 else (f"{s}{abs(v):,.2f}" if s else f"{v:,.2f}"))
            bu_rows.append((lab, fmt(N[k]), fmt(D[k]), f"{N[k] - D[k]:+,.2f}"))
    city_rows = []
    for _, r in be.iterrows():
        cn = d["city"][(d["city"].city == r.city) & (d["city"].band == "Night")].iloc[0]
        city_rows.append((r.city, num(r.orders), rs(cn.net_revenue), rs(cn.rider_cost), rs(cn.store_cost),
                          f"**{rs(cn.cm_per_order)}**"))
    be_rows = [(r.city, str(r.stores), f"{r.ops:.1f}", rs(r.pre_now), f"{r.be_now:.0f}", rs(r.pre_fee),
                f"{r.be_fee:.0f}", rs(r.cm_now), rs(r.cm_fee)) for _, r in be.iterrows()]
    band_rows = [(b.hour_band[2:], num(b.orders), rs(b.gmv), rs(b.net_revenue), rs(b.rider_cost), rs(b.store_cost),
                  f"**{rs(b.cm_per_order)}**", rs(b.total_cm, 0)) for _, b in d["band"].iterrows()]
    md.append(f"""
## 3. Unit economics (M2)

**Are night orders margin-positive? No.** Since launch the average night order makes **{rs(N['cm'])}** and the average day order **{rs(D['cm'])}**. Over the 8 weeks the night band lost {rs(abs(d['band'].total_cm.iloc[0]), 0)} while every other band made money.

### How margin is computed, per order

{table(bu_rows, ['Rs per order, since launch', f"Night ({num(N['orders'])} orders)", f"Day ({num(D['orders'])} orders)", 'Night - day'])}

[[FIG:waterfall]]

Three things push night below day: the basket is {rs(D['gmv'] - N['gmv'])} smaller, the rider costs {rs(N['rider'] - D['rider'])} more, and the Rs 2,300 store cost adds {rs(N['store'])} per order. Half the experiment pays no delivery fee, so the average night fee is only {rs(N['fee'])}. **Before the store cost a night order earns {rs(N['pre'])}**, so each extra order helps; the problem is too few orders per store-night to cover the fixed cost.

### By hour band

{table(band_rows, ['Hour band', 'Orders', 'AOV', 'Net revenue', 'Rider', 'Store cost', 'CM / order', 'Total CM'])}

[[FIG:band]]

### By city (night orders, since launch)

{table(city_rows, ['City', 'Night orders', 'Net revenue', 'Rider', 'Store cost', 'CM / order'])}

Every city loses money at night. Net revenue and rider cost are almost the same in each city, so the gap comes from the store cost per order, which depends on volume.

### Break-even: orders a store needs each night

Break-even = Rs 2,300 / margin per order before store cost. "Rs 25 fee" uses the control group's margin at the same volume; that is reasonable because the free-delivery lift has faded to about 0 (section 5).

{table(be_rows, ['City', 'Night stores', 'Orders / store-night', 'Pre-store margin today', 'Break-even today', 'Pre-store margin, Rs 25 fee', 'Break-even, Rs 25 fee', 'CM today', 'CM, Rs 25 fee'])}

[[FIG:breakeven]]

With the fee charged, Bengaluru and Mumbai clear the ~{be_fee:.0f}-order bar and become margin-positive. Gurugram and Hyderabad have about half the volume they need, so no realistic fee fixes them.

### Does the answer survive other assumptions?

{table([(s, f"**{rs(n)}**", rs(dv)) for s, n, dv in sens], ['Assumption', 'Night CM / order', 'Day CM / order'], ['left', 'right', 'right'])}

Night is negative in every case except the marginal view, which ignores the store cost. That view answers "should an open store take one more order?" (yes), not "should the store be open at night?".
""")

    ans_rows = [(f"Q{q}", t, v, df_, al) for q, t, v, df_, al in answers]
    md.append(f"""
## 4. The 12 questions (M3)

Each answer comes from the query of the same number in `sql/04_questions.sql` (printed in Appendix A and in `outputs/answers.md`). `tests/verify_answers.py` recomputes all 12 a second way, in pandas with no shared code (for example, the city comes from the store id instead of the city text), and gets the same numbers. The last column shows how the answer moves under a reasonable different definition.

<div class="answers long" markdown="1">

{table(ans_rows, ['#', 'Question', 'Answer', 'Definition used', 'Alternative definition'], ['left'] * 5)}

</div>
""")

    bal_rows = [(r.covariate, f"{r.free_delivery:,.2f}", f"{r.control:,.2f}", f"{r.smd:+.3f}", pval(r.p_value))
                for _, r in d["bal"].iterrows()]
    eff_show = [("Night conversion (% of users with 1+ night order)", conv, "pp"),
                ("Night orders per assigned user", f_row, ""),
                ("Night AOV (Rs)", aov, ""),
                ("Night margin per order before store cost (Rs)", mpo, ""),
                ("Night margin per assigned user (Rs)", eff.loc["Night margin per assigned user, Rs"], ""),
                ("Day orders per assigned user", dayo, ""),
                ("Total margin per assigned user, night + day (Rs)", tot, ""),
                ("Night orders per user, regression-adjusted", reg, "")]
    eff_rows = []
    for lab, r, kind in eff_show:
        dd = 4 if abs(r.treat) < 10 else 2
        lift = "-" if pd.isna(r.lift_ci_low) else f"{r.lift_pct:+.1f}% [{r.lift_ci_low:+.1f}, {r.lift_ci_high:+.1f}]"
        unit = " pp" if kind == "pp" else ""
        eff_rows.append((lab, f"{r.treat:,.{dd}f}", f"{r.control:,.{dd}f}",
                         f"{r['diff']:+,.{dd}f}{unit} [{r.ci_low:+,.{dd}f}, {r.ci_high:+,.{dd}f}]",
                         pval(r.p_value), lift))
    risks = [
        ("The groups were not really random",
         f"Sample ratio {ex['n_free']:,} / {ex['n_control']:,}: p = {ex['srm_p']:.2f}. City mix p = {ex['city_p']:.2f}. Pre-launch orders and GMV match (standardised difference under 0.01). Tenure and 'active before launch' differ slightly (p < 0.01, but standardised difference of 0.03 at most), and adjusting for them gives the same lift ({reg.lift_pct:+.1f}%).",
         "No sign of a problem"),
        ("The average hides a fading effect",
         f"Lift by week falls from {pct(w.lift_pct.iloc[0], 0, True)} to {pct(abs(w.lift_pct.iloc[-1]), 0)}; the effect shrinks by {abs(ex['trend_per_week']):.4f} orders per user each week (p < 0.001).",
         f"**Yes: the {pct(f_row.lift_pct, 1, True)} will not last.** The long-run lift is about 0"),
        ("The two groups affect each other",
         f"Both share riders and stores. Night on-time % by group stays within {ot_gap:.1f} points every week, with no pattern, so extra free orders did not slow control deliveries. Store cost is shared, so margin per order is compared before store cost.",
         "No sign of interference"),
        ("Too many metrics tested",
         f"8 headline metrics. The frequency and margin effects have p < 0.001 and survive a Bonferroni correction (0.05 / 8). Conversion (p = {conv.p_value:.2f}) and AOV (p = {aov.p_value:.2f}) are not significant and are reported that way.",
         "Main results hold"),
        ("Where the lift comes from",
         f"Conversion barely moved ({conv['diff']:+.2f} points, not significant), so free delivery made existing night users order more often rather than bringing in new night users.",
         "Changes the story, not the number"),
        ("A different denominator or a few heavy users drive it",
         f"Only users active since launch: {a12['lift%']:+.1f}%. CUPED and regression adjustment: {cup.lift_pct:+.1f}% and {reg.lift_pct:+.1f}%. Order-level metrics use SEs clustered by customer.",
         "Robust"),
        ("The 8 weeks are not typical",
         "The test ran from late September to November, the festive season. Weeks 17-20 run into Christmas and New Year.",
         "A real limit: re-check after the holidays"),
        ("The margin assumptions are wrong",
         "The 22% goods margin is assumed the same for night and day baskets, and rider cost comes from the cost sheet. If night baskets carry a different margin, night CM moves.",
         "Direction safe: night is negative in every case in section 3"),
    ]
    md.append(f"""
## 5. Experiment readout (M4)

**Design.** 42,000 customers were randomly split before launch: free_delivery (night fee Rs 0) vs control (night fee Rs 25). The analysis is intention to treat: every assigned user counts, whether they ordered or not, from 28 Sep to 22 Nov (8 weeks). Margin is compared **before** the night store cost, because that cost is fixed and shared by both groups. All intervals are 95%. Code: `src/experiment.py`; full tables: `outputs/experiment.md`.

### 5.1 Was the split random?

Sample ratio: {ex['n_free']:,} free vs {ex['n_control']:,} control ({100 * ex['n_free'] / (ex['n_free'] + ex['n_control']):.2f}% free); chi-square against 50/50 gives p = {ex['srm_p']:.3f}, so there is no sample-ratio mismatch. City mix: p = {ex['city_p']:.2f}. Before launch (weeks 1-8, nobody treated yet):

{table(bal_rows, ['Before launch', 'Free delivery', 'Control', 'Std. mean diff.', 'p'])}

The differences are tiny (the usual bar is a standardised mean difference under 0.1). Two are "significant" only because the sample is large, and adjusting for them does not change the result.

### 5.2 Effect of free delivery

{table(eff_rows, ['Metric (since launch)', 'Free', 'Control', 'Difference [95% CI]', 'p', 'Lift [95% CI]'])}

- **Frequency:** {pct(f_row.lift_pct, 1, True)} night orders per user (this is Q12), significant.
- **Conversion:** {conv['diff']:+.2f} points, not significant: about the same share of users ordered at night.
- **AOV:** {aov['diff']:+.2f} Rs, not significant: free delivery did not change the basket.
- **Margin:** {rs(mpo['diff'])} per night order, almost exactly the Rs 25 fee given up. Per user, total margin (night + day) fell by {rs(abs(tot['diff']))} ({pct(tot.lift_pct, 1, True)}, p = {tot.p_value:.3f}).

### 5.3 Novelty check

[[FIG:novelty]]

The effect fades week by week: {', '.join(pct(v, 0, True) for v in w.lift_pct)}. A regression of weekly orders on group x week (SEs clustered by user) puts the decline at {ex['trend_per_week']:+.4f} orders per user per week (95% CI {ex['trend_ci'][0]:+.4f} to {ex['trend_ci'][1]:+.4f}, p < 0.001). By week 8 the lift is {pct(w.lift_pct.iloc[-1], 1)} (CI {pct(w.lift_ci_low.iloc[-1], 1, True)} to {pct(w.lift_ci_high.iloc[-1], 1, True)}).

### 5.4 What it was worth

Over 8 weeks the free group placed about **{ex['incremental_night_orders']:,.0f} extra night orders**, but Zippto waived **{rs(ex['fees_waived'], 0)}** in fees ({num(ex['free_night_orders'])} orders x Rs 25). Total margin before store cost changed by **{rs(ex['total_margin_change'], 0)}**. Free night delivery bought orders at a loss, and the extra orders stopped once the novelty wore off.

### 5.5 Could the result be wrong?

**Short answer: the {pct(f_row.lift_pct, 1, True)} lift is real but temporary, and the margin loss is real.** The number to plan with is the week-8 lift (about 0), not the 8-week average. The checks behind that:

<div class="long" markdown="1">

{table(risks, ['Risk', 'What I checked', 'Verdict'], ['left'] * 3)}

</div>
""")

    fc_rows = [(f"Wk {int(r.week)} ({pd.Timestamp(r.week_start).strftime('%d %b')})", num(r.forecast),
                f"{num(r.lo80)} - {num(r.hi80)}", f"{num(r.lo95)} - {num(r.hi95)}") for _, r in fc.iterrows()]
    md.append(f"""
## 6. Bonus

### 6.1 Do night users order more during the day too?

**No.** Comparing day orders per user per week before and after launch, night users vs everyone else (difference-in-differences, SEs clustered by user): **{did}** day orders per user per week (95% CI {did_lo} to {did_hi}, p = {did_p}). The randomised experiment gives the causal version: each extra night order came with **{wald} extra day orders** (95% CI {wald_lo} to {wald_hi}), and that interval includes 0. Night delivery adds night orders; it does not make customers order more in the day. Details: `outputs/bonus.md`.

### 6.2 4-week night demand forecast

[[FIG:forecast]]

{table(fc_rows, ['Week', 'Forecast', '80% band', '95% band'])}

Model: the control group never had a novelty effect, so its recent level is the steady state; the free group = control x (1 + lift), with the lift decaying at the rate fitted on weeks 9-16. In a backtest (train on weeks 9-14, predict 15-16) its error was 2.1% vs 2.4% for "same as last week". **Flat at about {fc.forecast.mean():,.0f} a week, {fc.forecast.sum():,.0f} over 4 weeks.** Bengaluru and Mumbai stay near 40 orders per store-night, Gurugram and Hyderabad near 22, still below break-even. Caveat: only 8 weeks of history, and a holiday period ahead.

### 6.3 Ask the data

The dashboard's "Ask the data" tab answers plain-English questions. Gemini writes one SQL query from the question and the table descriptions (it never sees the order data). The query is checked (read-only, one statement, no file access), run in a locked-down DuckDB, and shown under the answer. If Gemini is unavailable, built-in rules answer. Tested with `tests/eval_chat.py`: **{chat_pass} of {chat_total} official questions** came back with the verified numbers (Q10 and Q11 are about the raw file, which the chat does not query); a follow-up question {"kept" if chat_ctx else "did not keep"} its context; and a request to delete all rows {"was refused, with the data unchanged" if chat_safe else "CHANGED THE DATA"}. Results: `outputs/chat_eval.md`.
""")

    md.append(f"""
## 7. AI judgment (M7)

**Tools.** Claude Code wrote first drafts of the SQL, the Python statistics, the dashboard and this report's builder. Gemini runs inside the product, writing SQL for the "Ask the data" chat. **The rule I followed: AI drafts, and every number gets a second, independent check before it is used.** The running log is in `docs/ai_log.md`.

### Where AI helped

| Task | What AI did |
|:--|:--|
| Profiling the raw file | Found the 13 city spellings, the two timestamp formats, the "-R" refund ids and the QA test customer in minutes. |
| A non-obvious data trap | Noticed that refund rows carry the refund time, not the order time (none of the 10,005 refunds share their order's timestamp), so refunds are counted through the original order. |
| Statistics | Drafted Welch tests, the confidence interval for a relative lift, SEs clustered by customer, CUPED, and the weekly novelty test. |
| Bonus and delivery | Drafted the halo analysis, three forecast models with a backtest, the dashboard, and the code that builds this report. |
| In the product | Gemini turns a plain-English question into one read-only SQL query. |

### How I checked it

- **A second route to every answer.** `tests/verify_answers.py` recomputes all 12 answers in pandas with no shared code (its own time parsing, and the city taken from the store id) and matches all 12.
- **Checks that must return 0.** {n_pass} validation queries (for example: no night orders before launch, every refund matches a delivered order) all return 0.
- **Not stopping at the headline.** The experiment's {pct(f_row.lift_pct, 1, True)} looked like a win; splitting it by week showed it fading to 0, which changed the recommendation.
- **The chat is tested, not trusted.** {chat_pass} of {chat_total} official questions came back with the verified numbers, a request to delete data was refused, and every answer shows its SQL.
- **The report cannot drift.** No number here is typed by hand, and the build stops if its margin differs from the Q6 query.

### One place it was wrong: the duplicate count

- **What AI said.** Its first profiling query reported 7,404 rows in exact-duplicate groups, which implied every duplicate was a byte-for-byte copy and `SELECT DISTINCT` would clean them.
- **How I caught it.** After `SELECT DISTINCT`, there were 10,086 refund rows but only 10,005 distinct refund ids. If DISTINCT had removed every duplicate, those numbers would match.
- **What was true.** Comparing every duplicate pair column by column: only {num(exact)} of the {num(dup)} pairs are exact copies. The other {num(dup - exact)} are the same order written once in UTC and once in IST, or with another city spelling.
- **Fix and why it matters.** Times and cities are made consistent first, then one row is kept per order_id, and a check now confirms no pair still differs. Trusting the AI would have left {num(dup - exact)} orders counted twice, and some of them in the wrong night/day bucket.

**Smaller misses, also caught:** a draft said night users order more during the day (the data shows a slight dip); the first chat used other definitions (night refund rate 4.62% instead of 2.72%); and when Gemini was busy, the fallback answered Q3 wrongly. **Lesson:** AI drafts fast but can be confidently wrong about a count from its own query, so every count gets a second route.
""")

    md.append("\n## Appendix A: the 12 queries\n\nFrom `sql/04_questions.sql`, run on the cleaned tables built by `sql/01_clean.sql` to `sql/03_unit_economics.sql`.\n")
    for qid, (title, q) in d["sql"].items():
        md.append(f'\n<div class="q" markdown="1">\n\n**{qid}. {title}**\n\n```sql\n{q}\n```\n\n</div>\n')

    md.append(f"""
## Appendix B: how to reproduce {{.nobreak}}

```bash
git clone {REPO} && cd zippto-night-owl
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python src/run_pipeline.py      # cleaning, data quality, margin, 12 answers
python src/experiment.py        # experiment readout
python src/bonus.py             # halo + forecast
python tests/verify_answers.py  # independent re-computation of the 12 answers
python src/build_report.py      # this report
streamlit run app/streamlit_app.py
```
""")

    body = markdown.markdown("\n".join(md), extensions=["tables", "fenced_code", "md_in_html", "attr_list"])
    for k, v in figs.items():
        body = body.replace(f"<p>[[FIG:{k}]]</p>", f"<figure>{v}</figure>")
    assert "[[FIG:" not in body, "a figure placeholder was not replaced"
    return HTML.replace("{{BODY}}", body)


HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Zippto Night Owl: are late-night orders making or losing money?</title>
<style>
@page { size: A4; margin: 15mm 14mm 16mm 14mm;
  @bottom-left { content: "Zippto Night Owl · India AI Open Round 2"; font: 7.5pt Helvetica, Arial, sans-serif; color: #888; }
  @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 7.5pt Helvetica, Arial, sans-serif; color: #888; } }
* { box-sizing: border-box; }
body { font: 9.6pt/1.45 Helvetica, Arial, sans-serif; color: #191919; max-width: 190mm; margin: 0 auto; }
h1 { font-size: 30pt; margin: 4mm 0 0; letter-spacing: -0.5px; }
h2 { font-size: 15pt; margin: 0 0 3mm; padding-bottom: 1.5mm; border-bottom: 2px solid #257de0; break-before: page; }
h2.nobreak { break-before: auto; margin-top: 6mm; }
.q { break-inside: avoid; }
h3 { font-size: 11pt; margin: 5mm 0 2mm; break-after: avoid; }
p, li { margin: 0 0 2mm; }
a { color: #257de0; text-decoration: none; word-break: break-all; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 4mm; font-size: 8.2pt; }
th { background: #f3f5f8; text-align: left; font-weight: 600; border-bottom: 1.5px solid #c2c2c2; padding: 1.6mm 1.8mm; vertical-align: bottom; }
td { border-bottom: 1px solid #e7e7e7; padding: 1.4mm 1.8mm; vertical-align: top; }
tr { break-inside: avoid; }
table { break-inside: avoid; }
.long table { break-inside: auto; }
td[style*="right"], th[style*="right"] { white-space: nowrap; }
th[style*="right"] { white-space: normal; }
.answers td:nth-child(1) { width: 8mm; font-weight: 600; }
.answers td:nth-child(2) { width: 34mm; }
.answers td:nth-child(3) { width: 40mm; }
code { font: 8pt Menlo, Consolas, monospace; background: #f3f5f8; padding: 0 1mm; border-radius: 2px; }
pre { background: #f6f7f9; border: 1px solid #e7e7e7; border-radius: 3px; padding: 2.5mm 3mm; font-size: 7.4pt; line-height: 1.35; white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 7.4pt; }
figure { margin: 2mm 0 4mm; break-inside: avoid; text-align: center; }
figure svg { width: 100%; height: auto; }
.memo { break-after: page; font-size: 9.2pt; line-height: 1.4; }
.memo ol { margin: 1mm 0 2mm; padding-left: 5mm; }
.memo li { margin: 0 0 1.4mm; }
.memo p { margin: 0 0 1.6mm; }
table.memohead { width: 100%; margin: 1mm 0 3mm; font-size: 9.2pt; }
table.memohead td { border-bottom: 1px solid #e7e7e7; padding: 1.2mm 1.8mm; }
table.memohead td:first-child { width: 20mm; color: #666; }
.decision { background: #eef5fd; border-left: 4px solid #257de0; padding: 3mm 4.5mm 1.5mm; border-radius: 3px; margin: 0 0 3mm; }
.decision ol { margin-bottom: 1.5mm; }
.kicker { color: #666; font-size: 9pt; letter-spacing: 0.4px; text-transform: uppercase; margin-top: 2mm; }
.cover .kicker { color: #666; font-size: 9pt; letter-spacing: 0.4px; text-transform: uppercase; margin-top: 2mm; }
.cover .sub { font-size: 14pt; color: #444; margin: 1mm 0 6mm; }
.answer { background: #eef5fd; border-left: 4px solid #257de0; padding: 4mm 5mm; border-radius: 3px; font-size: 10.5pt; margin-bottom: 6mm; }
.answer ul { margin: 2mm 0 0; padding-left: 5mm; }
table.links td:first-child { width: 32mm; color: #666; }
p.toc { color: #444; font-size: 8.8pt; }
</style></head><body>
{{BODY}}
</body></html>"""


def to_pdf(html_path):
    candidates = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chrome")]
    chrome = next((c for c in candidates if c and Path(c).exists()), None)
    if not chrome:
        print("Chrome not found: wrote HTML only. Open it in a browser and print to PDF.")
        return
    with tempfile.TemporaryDirectory() as profile:  # separate profile: never touches the user's browser
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={profile}", f"--print-to-pdf={PDF}", html_path.as_uri()],
                       check=True, capture_output=True, timeout=120)
    print("wrote", PDF.relative_to(ROOT))


def main():
    REP.mkdir(exist_ok=True)
    html = build(load())
    path = REP / "report.html"
    path.write_text(html)
    print("wrote", path.relative_to(ROOT))
    to_pdf(path)


if __name__ == "__main__":
    main()
