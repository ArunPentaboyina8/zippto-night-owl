"""Zippto Night Owl dashboard (Streamlit).

Run locally:  streamlit run app/streamlit_app.py
Data: app/data/*.parquet, produced by src/run_pipeline.py from the cleaned tables.
Every number is computed from the same order-level table as the report
(order_margin), so a filter never uses different logic from the SQL answers.
"""
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ask_data

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUTPUTS = HERE.parent / "outputs"

# Palette: validated categorical slots + chart chrome + status inks for +/- text
BLUE, ORANGE, RED = "#257de0", "#f47230", "#ec4647"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
POS_TXT, NEG_TXT = "#006c10", "#dc3c3d"
STORE_COST = 2300.0  # Rs per night-enabled store per night (cost_sheet.json)

st.set_page_config(page_title="Zippto Night Owl", page_icon="🦉", layout="wide")
st.markdown("""
<style>
  .block-container {padding-top: 2rem; max-width: 1400px;}
  .hero {background: #f3f8fe; border-left: 4px solid #257de0; border-radius: 10px;
         padding: 14px 18px; margin: 4px 0 18px 0; color: #191919; font-size: 15.5px; line-height: 1.55;}
  .hero b {font-weight: 650;}
  .kcard {border: 1px solid rgba(11,11,11,0.10); border-radius: 12px; padding: 12px 14px;
          background: #fff; min-height: 112px;}
  .klabel {color: #666; font-size: 13px; margin-bottom: 2px;}
  .kval {color: #191919; font-size: clamp(17px, 1.6vw, 24px); white-space: nowrap; font-weight: 650; line-height: 1.2;}
  .ksub {color: #666; font-size: 12.5px; margin-top: 4px;}
  .pos {color: #006c10; font-weight: 600;} .neg {color: #dc3c3d; font-weight: 600;}
  .insight {color: #444; font-size: 14px; margin: -6px 0 18px 2px;}
  .section {font-size: 13px; color: #666; text-transform: uppercase; letter-spacing: .04em;
            margin: 8px 0 6px 0;}
</style>""", unsafe_allow_html=True)


@st.cache_data
def load():
    om = pd.read_parquet(DATA / "order_margin.parquet")
    om["band"] = om.is_night.map({True: "Night", False: "Day"})
    sn = pd.read_parquet(DATA / "store_nights.parquet")
    sn["week"] = ((pd.to_datetime(sn.night_date) - pd.Timestamp("2026-08-03")).dt.days // 7) + 1
    assign = pd.read_parquet(DATA / "assignment.parquet")
    weekly = pd.read_csv(OUTPUTS / "experiment_weekly.csv")
    halo = pd.read_csv(OUTPUTS / "halo_weekly.csv")
    fc = pd.read_csv(OUTPUTS / "forecast.csv")
    return om, sn, assign, weekly, halo, fc


@st.cache_resource
def ask_con():
    return ask_data.connect()


om, sn, assign, weekly, halo, fc = load()


# ------------------------------------------------------------------ helpers
def style(fig, height=330):
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=48, b=40),
        plot_bgcolor="white", paper_bgcolor="white",
        font=dict(family="system-ui, -apple-system, Segoe UI, sans-serif", color=INK, size=13),
        title_font=dict(size=15),
        legend=dict(orientation="h", yanchor="top", y=-0.12, x=0, font=dict(color=INK2)),
        hoverlabel=dict(bgcolor="white", font_color=INK), bargap=0.35)
    fig.update_xaxes(showgrid=False, linecolor=AXIS, tickfont=dict(color=INK2))
    fig.update_yaxes(gridcolor=GRID, zeroline=True, zerolinecolor=AXIS, tickfont=dict(color=INK2))
    return fig


def kpis(d):
    """The six dashboard metrics for any slice of delivered orders."""
    if len(d) == 0:
        return dict(orders=0, gmv=0.0, aov=0.0, cm=0.0, repeat=0.0, on_time=0.0)
    per_cust = d.groupby("customer_id").size()
    return dict(orders=len(d), gmv=d.gmv.sum(), aov=d.gmv.mean(),
                cm=d.contribution_margin.sum() / len(d),  # store cost already spread per store-night
                repeat=100 * (per_cust >= 2).mean(),      # % of customers with 2+ orders in the slice
                on_time=100 * d.on_time.mean())


def money(x, dp=2):
    return f"{'-' if x < 0 else ''}Rs {abs(x):,.{dp}f}"


def signed(x, fmt):
    cls = "pos" if x > 0 else "neg" if x < 0 else ""
    return f'<span class="{cls}">{"+" if x > 0 else ""}{fmt(x)}</span>'


def card(col, label, value, sub=""):
    col.markdown(f'<div class="kcard"><div class="klabel">{label}</div>'
                 f'<div class="kval">{value}</div><div class="ksub">{sub}</div></div>',
                 unsafe_allow_html=True)


def insight(text):
    st.markdown(f'<div class="insight">💡 {text}</div>', unsafe_allow_html=True)


def color_sign(v):
    if isinstance(v, (int, float)) and v < 0:  # negative margins in red (the minus sign is kept too)
        return f"color: {NEG_TXT}; font-weight: 600"
    return ""


def show_table(df, money_cols=(), pct_cols=(), int_cols=(), sign_cols=(), dec_cols=()):
    fmt = {c: "Rs {:,.2f}" for c in money_cols}
    fmt.update({c: "{:,.1f}" for c in dec_cols})
    fmt.update({c: "{:.1f}%" for c in pct_cols})
    fmt.update({c: "{:,.0f}" for c in int_cols})
    sty = df.style.format(fmt)
    if sign_cols:
        sty = sty.map(color_sign, subset=list(sign_cols))
    st.dataframe(sty, hide_index=True, width="stretch")


# ------------------------------------------------------------------ sidebar filters
with st.sidebar:
    st.markdown("### 🦉 Filters")
    cities = sorted(om.city.unique())
    bands = sorted(om.hour_band.unique())
    groups = ["free_delivery", "control"]
    # Empty selection = all. Picking values narrows the dashboard to just those.
    sel_city = st.multiselect("City", cities, placeholder="All cities") or cities
    sel_band = st.multiselect("Hour band", bands, format_func=lambda b: b[2:],
                              placeholder="All hour bands") or bands
    sel_week = st.slider("Weeks", 1, 16, (1, 16), help="Week 1 starts Mon 3 Aug. Week 9 = launch (28 Sep).")
    sel_grp = st.multiselect("Experiment group", groups, placeholder="All groups") or groups
    st.divider()
    st.caption("Data: cleaned, delivered orders, 3 Aug to 22 Nov 2026 (316,981 orders). "
               "Night = 00:00 to 04:00 IST. Margin includes the night store cost "
               "(Rs 2,300 per night-enabled store per night). Source code and SQL: see the repo.")

flt = om[om.city.isin(sel_city) & om.hour_band.isin(sel_band)
         & om.week.between(*sel_week) & om.experiment_group.isin(sel_grp)]

# ------------------------------------------------------------------ header + headline (all data)
st.markdown("## Zippto Night Owl: are late-night orders making or losing money?")
post_all = om[om.since_launch]
n_k, d_k = kpis(post_all[post_all.is_night]), kpis(post_all[~post_all.is_night])
city_n = post_all[post_all.is_night].groupby("city").contribution_margin.mean().sort_values()
st.markdown(
    f'<div class="hero"><b>Answer: night orders lose money.</b> Since launch each night order loses '
    f'<b>Rs {abs(n_k["cm"]):,.2f}</b>, while each day order earns <b>{money(d_k["cm"])}</b>. '
    f'The fixed night store cost and the higher rider cost outweigh the revenue. '
    f'<b>{city_n.index[0]}</b> ({money(city_n.iloc[0])}) and <b>{city_n.index[1]}</b> '
    f'({money(city_n.iloc[1])}) are the worst; Bengaluru and Mumbai are close to break-even. '
    f'Free delivery lifted night orders <b>+37% in week 1, fading to 0% by week 8</b>: '
    f'a novelty effect, not a habit.</div>', unsafe_allow_html=True)

if flt.empty:
    st.warning("No orders match these filters. Widen the filters in the sidebar.")
    st.stop()

# ------------------------------------------------------------------ KPI row (current filters)
k = kpis(flt)
st.markdown('<div class="section">Current selection</div>', unsafe_allow_html=True)
c = st.columns(6)
card(c[0], "Orders", f"{k['orders']:,}")
card(c[1], "GMV (Rs Cr)", f"{k['gmv']/1e7:,.2f}", f"Rs {k['gmv']/1e5:,.0f} lakh")
card(c[2], "AOV", money(k["aov"], 0))
card(c[3], "Margin / order", money(k["cm"]))
card(c[4], "Repeat rate", f"{k['repeat']:.1f}%", "customers with 2+ orders")
card(c[5], "On-time", f"{k['on_time']:.1f}%", "within promised minutes")

# ------------------------------------------------------------------ night vs day row
post = flt[flt.since_launch]
kn, kd = kpis(post[post.is_night]), kpis(post[~post.is_night])
if kn["orders"] and kd["orders"]:
    st.markdown('<div class="section">Night vs day, since launch (current filters)</div>',
                unsafe_allow_html=True)
    c = st.columns(5)
    card(c[0], "Share of orders at night", f"{100*kn['orders']/(kn['orders']+kd['orders']):.1f}%",
         f"{kn['orders']:,} night of {kn['orders']+kd['orders']:,}")
    card(c[1], "AOV night", money(kn["aov"], 0),
         f"vs day {money(kd['aov'], 0)} · {signed(kn['aov']-kd['aov'], lambda x: money(x, 0))}")
    card(c[2], "Margin / night order", money(kn["cm"]),
         f"vs day {money(kd['cm'])} · {signed(kn['cm']-kd['cm'], money)}")
    card(c[3], "Repeat rate night", f"{kn['repeat']:.1f}%",
         f"vs day {kd['repeat']:.1f}%")
    card(c[4], "On-time night", f"{kn['on_time']:.1f}%",
         f"vs day {kd['on_time']:.1f}% (night promise 15 min, day 10)")

st.write("")
tabs = st.tabs(["📈 Overview", "💰 Unit economics", "⚖️ Break-even", "🔎 Drill-down",
                "🧪 Experiment", "🔮 Halo & forecast", "💬 Ask the data", "✅ 12 answers", "🧹 Data quality"],
               key="main_tabs")

# ------------------------------------------------------------------ overview
with tabs[0]:
    wk = (flt.groupby(["week", "band"])
             .agg(orders=("order_id", "size"), cm=("contribution_margin", "sum"))
             .reset_index())
    wk["cm_per_order"] = wk.cm / wk.orders
    left, right = st.columns(2)
    with left:
        fig = go.Figure()
        for band, col in [("Day", ORANGE), ("Night", BLUE)]:
            s = wk[wk.band == band]
            fig.add_bar(x=s.week, y=s.orders, name=band, marker_color=col,
                        marker_line=dict(color="white", width=2),
                        hovertemplate="Week %{x}<br>" + band + ": %{y:,} orders<extra></extra>")
        fig.update_layout(barmode="stack", title="Orders per week")
        fig.update_xaxes(dtick=1)
        st.plotly_chart(style(fig), width="stretch")
        insight("Day volume is flat at about 18k a week. Night adds about 3.5k a week from launch (week 9) "
                "without pulling day orders down.")
    with right:
        fig = go.Figure()
        for band, col in [("Day", ORANGE), ("Night", BLUE)]:
            s = wk[wk.band == band]
            fig.add_scatter(x=s.week, y=s.cm_per_order, name=band, mode="lines+markers",
                            line=dict(color=col, width=2), marker=dict(size=8),
                            hovertemplate="Week %{x}<br>" + band + ": Rs %{y:.2f}<extra></extra>")
        fig.add_hline(y=0, line_color=AXIS)
        fig.update_layout(title="Contribution margin per order (Rs)")
        fig.update_xaxes(range=[0.5, 16.5], dtick=1)
        st.plotly_chart(style(fig), width="stretch")
        insight("Day orders earn a steady ~Rs 97. Night orders stay below zero in every week since launch.")

    st.markdown("**By city** (current filters)")
    rows = []
    for city, g in flt.groupby("city"):
        kk = kpis(g)
        rows.append({"City": city, "Orders": kk["orders"], "GMV": kk["gmv"], "AOV": kk["aov"],
                     "Margin / order": kk["cm"], "Repeat %": kk["repeat"], "On-time %": kk["on_time"]})
    show_table(pd.DataFrame(rows), money_cols=["GMV", "AOV", "Margin / order"],
               pct_cols=["Repeat %", "On-time %"], int_cols=["Orders"], sign_cols=["Margin / order"])

# ------------------------------------------------------------------ unit economics
with tabs[1]:
    st.markdown("Margin build-up per delivered order **since launch** (city / group / week filters apply). "
                "Net revenue = 22% x (GMV - discount) + delivery fee.")
    if post.empty:
        st.info("Select weeks 9-16 to see post-launch unit economics.")
    else:
        steps = {"gmv": "GMV", "discount": "Discount", "net_revenue": "Net revenue",
                 "rider_cost": "Rider cost", "packaging_cost": "Packaging",
                 "store_cost_alloc": "Night store cost", "contribution_margin": "Contribution margin"}
        wf = post.groupby("band")[list(steps)].mean().T.rename(index=steps)
        wf = wf[[c for c in ["Night", "Day"] if c in wf.columns]]
        cols = st.columns(len(wf.columns))
        for col, band in zip(cols, wf.columns):
            v = wf[band]
            labels = ["Net revenue", "Rider", "Packaging", "Night store", "Margin"]
            costs = [v["Rider cost"], v["Packaging"], v["Night store cost"]]
            tops = [v["Net revenue"]]
            for x in costs:
                tops.append(tops[-1] - x)
            bases = [0, tops[1], tops[2], tops[3], 0]
            heights = [v["Net revenue"], *costs, v["Contribution margin"]]
            colors = [BLUE, RED, RED, RED, BLUE if v["Contribution margin"] >= 0 else RED]
            texts = ([f"{v['Net revenue']:.1f}"] + [f"-{x:.1f}" if x > 0.05 else "0" for x in costs]
                     + [f"{v['Contribution margin']:.1f}"])
            fig = go.Figure(go.Bar(x=labels, y=heights, base=bases, marker_color=colors, text=texts,
                                   textposition="outside", cliponaxis=False,
                                   hovertemplate="%{x}: Rs %{text}<extra></extra>"))
            fig.update_layout(title=f"{band}: Rs per order", showlegend=False)
            with col:
                st.plotly_chart(style(fig, 340), width="stretch")
        insight("Night loses on three fronts: smaller baskets (lower net revenue), Rs 58 riders vs Rs 34, "
                "and about Rs 70 of fixed store cost per order.")
        show_table(wf.reset_index(names="Step"), money_cols=list(wf.columns), sign_cols=list(wf.columns))

        hb = post.groupby(["city", "hour_band"]).contribution_margin.mean().unstack()
        hb.columns = [c[2:] for c in hb.columns]
        st.markdown("**Margin per order by city and hour band (Rs, since launch)**")
        show_table(hb.reset_index(names="City"), money_cols=list(hb.columns), sign_cols=list(hb.columns))
        insight("Every day band earns Rs 88-99 in every city. Only the night band is negative.")

# ------------------------------------------------------------------ break-even
with tabs[2]:
    st.markdown("A night store costs **Rs 2,300 a night** whether it gets 5 orders or 50. "
                "How many night orders does a store need to cover that, and do cities get there? "
                "(Since launch; city and week filters apply; uses both experiment groups because "
                "store cost is shared.)")
    nb = om[om.since_launch & om.is_night & om.city.isin(sel_city) & om.week.between(*sel_week)]
    snf = sn[sn.city.isin(sel_city) & sn.week.between(*sel_week)]
    if nb.empty:
        st.info("Select weeks 9-16 to see night break-even.")
    else:
        rows = []
        for city, g in nb.groupby("city"):
            store_nights = int((snf.city == city).sum())
            var_now = g.cm_before_store.mean()
            var_fee = g[g.experiment_group == "control"].cm_before_store.mean()
            ops = len(g) / store_nights
            rows.append({"City": city, "Night orders": len(g), "Store-nights": store_nights,
                         "Orders / store-night": ops,
                         "Pre-store margin": var_now,
                         "Break-even (today)": STORE_COST / var_now,
                         "Break-even (Rs 25 fee)": STORE_COST / var_fee,
                         "Margin today": var_now - STORE_COST / ops,
                         "Margin w/ Rs 25 fee": var_fee - STORE_COST / ops})
        be = pd.DataFrame(rows).sort_values("Orders / store-night")
        be_fee = be["Break-even (Rs 25 fee)"].mean()
        be_now = be["Break-even (today)"].mean()
        fig = go.Figure(go.Bar(
            x=be["Orders / store-night"], y=be.City, orientation="h",
            marker_color=[BLUE if x >= be_fee else RED for x in be["Orders / store-night"]],
            text=[f"{x:.1f}" for x in be["Orders / store-night"]], textposition="outside",
            cliponaxis=False, hovertemplate="%{y}: %{x:.1f} orders per store-night<extra></extra>"))
        # reference lines, labelled above the plot area so they never sit on a bar
        fig.add_vline(x=be_fee, line_dash="dash", line_color=INK2)
        fig.add_vline(x=be_now, line_dash="dot", line_color=INK2)
        fig.add_annotation(x=be_fee, y=1.0, yref="paper", yanchor="bottom", xanchor="right",
                           text=f"break-even with Rs 25 fee ≈ {be_fee:.0f} ┆", showarrow=False,
                           font=dict(color=INK2, size=12))
        fig.add_annotation(x=be_now, y=1.0, yref="paper", yanchor="bottom", xanchor="left",
                           text=f"┆ break-even today ≈ {be_now:.0f}", showarrow=False,
                           font=dict(color=INK2, size=12))
        fig.update_layout(title="Night orders per store-night vs break-even", showlegend=False,
                          margin=dict(t=80))
        fig.update_xaxes(range=[0, max(be["Orders / store-night"].max(), be_now) * 1.2])
        st.plotly_chart(style(fig, 330), width="stretch")
        insight("Bengaluru (~45) and Mumbai (~40) clear the ~37-order bar if the Rs 25 night fee is charged; "
                "Gurugram and Hyderabad (~23) are far below it at any fee.")
        be = be.drop(columns=["Store-nights"])
        show_table(be, money_cols=["Pre-store margin", "Margin today", "Margin w/ Rs 25 fee"],
                   int_cols=["Night orders"],
                   dec_cols=["Orders / store-night", "Break-even (today)", "Break-even (Rs 25 fee)"],
                   sign_cols=["Margin today", "Margin w/ Rs 25 fee"])
        st.caption("Pre-store margin = margin per night order before the store cost. Break-even = orders per "
                   "store-night needed to cover Rs 2,300 = 2,300 / pre-store margin. Margins are Rs per night order. "
                   "'With Rs 25 fee' uses the control group's margin per order, assuming the same "
                   "volume, which is reasonable because the free-delivery lift fades to ~0 by week 8.")

# ------------------------------------------------------------------ drill-down
with tabs[3]:
    st.markdown("Drill from **city → store → hour**. Pick a city, then a store.")
    d1, d2 = st.columns(2)
    city_pick = d1.selectbox("City", ["All"] + sorted(flt.city.unique()))
    lvl = flt if city_pick == "All" else flt[flt.city == city_pick]
    store_pick = d2.selectbox("Store", ["All"] + sorted(lvl.store_id.unique()),
                              disabled=city_pick == "All")
    if city_pick == "All":
        key, lvl_name = "city", "City"
    elif store_pick == "All":
        key, lvl_name = "store_id", "Store"
    else:
        lvl = lvl[lvl.store_id == store_pick]
        key, lvl_name = "hour_ist", "Hour (IST)"
    rows = []
    for v, g in lvl.groupby(key):
        kk = kpis(g)
        rows.append({lvl_name: v, "Orders": kk["orders"], "AOV": kk["aov"],
                     "Margin / order": kk["cm"], "Repeat %": kk["repeat"], "On-time %": kk["on_time"]})
    tbl = pd.DataFrame(rows)
    fig = go.Figure(go.Bar(x=tbl[lvl_name].astype(str), y=tbl["Margin / order"],
                           marker_color=[RED if x < 0 else BLUE for x in tbl["Margin / order"]],
                           hovertemplate="%{x}: Rs %{y:.2f}<extra></extra>"))
    fig.update_layout(title=f"Margin per order by {lvl_name.lower()}")
    st.plotly_chart(style(fig), width="stretch")
    if key == "hour_ist":
        insight("Hours 00-03 are the loss-makers: Rs 58 riders plus the night store cost.")
    elif key == "store_id":
        insight("Stores 00-03 are night-enabled; their night orders carry the store cost.")
    show_table(tbl, money_cols=["AOV", "Margin / order"], pct_cols=["Repeat %", "On-time %"],
               int_cols=["Orders"], sign_cols=["Margin / order"])

# ------------------------------------------------------------------ experiment
with tabs[4]:
    st.markdown("Free night delivery (Rs 0 fee) vs control (Rs 25). Intention-to-treat on all "
                f"{len(assign):,} assigned users, weeks 9-16. Full readout: `outputs/experiment.md`.")
    fig = go.Figure()
    fig.add_scatter(x=weekly.week, y=weekly.lift_ci_high, mode="lines", line=dict(width=0),
                    showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=weekly.week, y=weekly.lift_ci_low, mode="lines", line=dict(width=0),
                    fill="tonexty", fillcolor="rgba(37,125,224,0.15)", name="95% CI", hoverinfo="skip")
    fig.add_scatter(x=weekly.week, y=weekly.lift_pct, mode="lines+markers", name="Lift",
                    line=dict(color=BLUE, width=2), marker=dict(size=8),
                    customdata=weekly[["lift_ci_low", "lift_ci_high"]],
                    hovertemplate="Week %{x}<br>Lift %{y:.1f}%<br>95% CI %{customdata[0]:.1f}% to "
                                  "%{customdata[1]:.1f}%<extra></extra>")
    fig.add_hline(y=0, line_color=AXIS)
    fig.update_layout(title="Lift in night orders per user, free delivery vs control (%)")
    fig.update_xaxes(dtick=1, title_text="Week")
    st.plotly_chart(style(fig, 360), width="stretch")
    insight("+37% in week 9, +27% in week 10, ~+12% mid-period, 0% in week 16 (trend p < 0.001). "
            "Free delivery buys a temporary spike, not a habit.")

    c = st.columns(4)
    card(c[0], "Night conversion", "+0.35 pts", "21.5% vs 21.2% · not significant (p = 0.38)")
    card(c[1], "Night orders / user", "+14.9%", "95% CI +10% to +20% · fades to 0%")
    card(c[2], "Night AOV", "+Rs 1", "not significant")
    card(c[3], "Total margin / user", '<span class="neg">-Rs 7.47</span>',
         "95% CI -13.8 to -1.2 · p = 0.02")
    st.write("")
    e = flt[flt.since_launch & flt.is_night]
    if not e.empty:
        users = assign[assign.experiment_group.isin(sel_grp)].groupby("experiment_group").size()
        g = (e.groupby("experiment_group")
              .agg(night_orders=("order_id", "size"), aov=("gmv", "mean"),
                   cm=("contribution_margin", "mean"), fee=("delivery_fee", "mean"))
              .join(users.rename("users")).reset_index())
        g["per_user"] = g.night_orders / g.users
        g.columns = ["Group", "Night orders", "AOV", "Margin / order", "Avg fee", "Assigned users",
                     "Night orders / user"]
        st.markdown("**Night orders since launch by group** (current city / week filters; margin includes store cost)")
        sty = g.style.format({"Night orders": "{:,.0f}", "Assigned users": "{:,.0f}", "AOV": "Rs {:,.2f}",
                              "Margin / order": "Rs {:,.2f}", "Avg fee": "Rs {:,.0f}",
                              "Night orders / user": "{:.3f}"}).map(color_sign, subset=["Margin / order"])
        st.dataframe(sty, hide_index=True, width="stretch")

# ------------------------------------------------------------------ bonus: halo + forecast
with tabs[5]:
    st.markdown("**Do night customers also order more during the day?** Day orders per user per week. "
                "'Night users' = placed at least one night order since launch (8,968 of 42,000 assigned users).")
    fig = go.Figure()
    fig.add_scatter(x=halo.week, y=halo.other_users, mode="lines+markers", name="Other users",
                    line=dict(color=BLUE, width=2), marker=dict(size=8),
                    hovertemplate="Week %{x}<br>Other users %{y:.3f} day orders/user<extra></extra>")
    fig.add_scatter(x=halo.week, y=halo.night_users, mode="lines+markers", name="Night users",
                    line=dict(color=ORANGE, width=2), marker=dict(size=8),
                    hovertemplate="Week %{x}<br>Night users %{y:.3f} day orders/user<extra></extra>")
    fig.add_vline(x=8.5, line_dash="dot", line_color=AXIS)
    fig.add_annotation(x=8.5, y=1.0, yref="paper", text="Night launch", showarrow=False,
                       xanchor="left", xshift=6, font=dict(color=INK2, size=12))
    fig.update_layout(title="Day orders per user per week")
    fig.update_xaxes(dtick=1, title_text="Week")
    fig.update_yaxes(title_text="Day orders / user", range=[0.40, 0.45])
    st.plotly_chart(style(fig, 340), width="stretch")
    c = st.columns(3)
    card(c[0], "Difference-in-differences", "-0.0066", "day orders/user/week · 95% CI -0.014 to +0.001 · p = 0.09")
    card(c[1], "Experiment (causal)", "+0.34", "extra day orders per extra night order · CI -0.28 to +0.95")
    card(c[2], "Verdict", "No halo", "nights add night orders only; slight dip hints at mild cannibalisation")
    st.write("")
    insight("Night ordering does not pull customers into more day orders, so the halo effect can't be "
            "used to justify night losses.")

    st.markdown("---")
    st.markdown("**4-week night demand forecast** (weeks 17-20, 23 Nov to 20 Dec). Model: control-group "
                "level + a free-delivery lift that decays at the rate fitted on weeks 9-16. Backtest error 1.5-2.1%.")
    hist, fut = fc[fc.actual.notna()], fc[fc.forecast.notna()]
    last = hist.iloc[[-1]]
    fx = pd.concat([last.week, fut.week])
    fy = pd.concat([last.actual, fut.forecast])
    fig = go.Figure()
    fig.add_scatter(x=hist.week, y=hist.actual, mode="lines+markers", name="Actual",
                    line=dict(color=BLUE, width=2), marker=dict(size=8),
                    hovertemplate="Week %{x}<br>Actual %{y:,.0f} night orders<extra></extra>")
    for lo, hi, alpha, nm in [("lo95", "hi95", 0.12, "95% interval"), ("lo80", "hi80", 0.22, "80% interval")]:
        fig.add_scatter(x=fut.week, y=fut[hi], mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip")
        fig.add_scatter(x=fut.week, y=fut[lo], mode="lines", line=dict(width=0), fill="tonexty",
                        fillcolor=f"rgba(244,114,48,{alpha})", name=nm, hoverinfo="skip")
    fig.add_scatter(x=fx, y=fy, mode="lines+markers", name="Forecast",
                    line=dict(color=ORANGE, width=2, dash="dash"), marker=dict(size=8),
                    hovertemplate="Week %{x}<br>Forecast %{y:,.0f}<extra></extra>")
    fig.update_layout(title="Weekly night orders, all cities: actual and forecast")
    fig.update_xaxes(dtick=1, tickprefix="Wk ")
    fig.update_yaxes(title_text="Night orders / week", range=[3000, 4100])
    st.plotly_chart(style(fig, 360), width="stretch")
    tot = fut.forecast.sum()
    c = st.columns(3)
    card(c[0], "Next 4 weeks", f"{tot:,.0f}", f"night orders · ~{tot / 4:,.0f}/week, ~{tot / 28:,.0f}/night")
    card(c[1], "Trend", "Flat", "the novelty lift has faded; plan no growth")
    card(c[2], "Per store-night (forecast)", "BLR 42 · MUM 38",
         "GUR 22 · HYD 21 · break-even ~37 with the Rs 25 fee")
    with st.expander("Full method, backtest and city split"):
        st.markdown((OUTPUTS / "bonus.md").read_text())

# ------------------------------------------------------------------ bonus: ask the data (chat)
EXAMPLES = ["Which city loses the most money at night?", "Margin per order night vs day",
            "Night orders by week since launch", "Margin per order by experiment group at night",
            "Which store has the worst night margin?", "Refund rate night vs day",
            "On-time % night vs day", "Which hour has the most orders?"]


def _queue_example():
    st.session_state.pending_q = st.session_state.ask_example
    st.session_state.ask_example = None


def show_answer(item):
    with st.chat_message("user"):
        st.write(item["q"])
    with st.chat_message("assistant"):
        st.caption(f"Answered by: {item.get('source', 'Built-in rules')} · " + item["explanation"])
        if "error" in item:
            st.error(item["error"])
        else:
            r = item["df"]
            st.markdown(ask_data.summarise(r))
            st.dataframe(r, hide_index=True, width="stretch")
            ax_cols = {"week", "hour_ist"}
            num = [cc for cc in r.columns[1:] if pd.api.types.is_numeric_dtype(r[cc]) and cc not in ax_cols]
            x0 = r.columns[0]
            if num and 1 < len(r) <= 40 and r[x0].is_unique:
                y = num[0]
                if x0 in ax_cols:   # one series over weeks / hours -> line
                    fig = go.Figure(go.Scatter(x=r[x0], y=r[y], mode="lines+markers",
                                               line=dict(color=BLUE, width=2), marker=dict(size=8),
                                               hovertemplate="%{x}<br>%{y:,.2f}<extra></extra>"))
                    fig.update_xaxes(title_text=ask_data.label(x0), dtick=1)
                else:               # categories -> bars, losses in red
                    fig = go.Figure(go.Bar(x=r[x0].astype(str), y=r[y],
                                           marker_color=[RED if v < 0 else BLUE for v in r[y]],
                                           hovertemplate="%{x}<br>%{y:,.2f}<extra></extra>"))
                fig.update_layout(title=ask_data.label(y), showlegend=False)
                fig.add_hline(y=0, line_color=AXIS)
                st.plotly_chart(style(fig, 300), width="stretch", key=f"ask_chart_{item['n']}")
        with st.expander("SQL used"):
            st.code(item["sql"], language="sql")


with tabs[6]:
    gem_key = ask_data.find_key(st.secrets)
    st.markdown("Chat with the data in plain English. **Gemini** turns each question into **one read-only SQL "
                "query**, which runs on the same cleaned order table as the dashboard; the query is shown under "
                "every answer. Gemini sees only your question and the table descriptions, never the order data. "
                "If Gemini is unavailable, built-in rules answer instead.")
    if not gem_key:
        st.caption("Gemini is not configured here, so the built-in rules are answering.")
    st.session_state.setdefault("chat", [])
    st.pills("Try one", EXAMPLES, key="ask_example", on_change=_queue_example)
    history = st.container()
    typed = st.chat_input("Ask about orders, GMV, AOV, margin, on-time, refunds by city, hour, week or group",
                          key="ask_input")
    question = typed or st.session_state.pop("pending_q", None)
    if question:
        hist = [(h["q"], h["sql"]) for h in st.session_state.chat[-3:] if h.get("sql")]
        with st.spinner("Thinking..."):
            res = ask_data.ask(ask_con(), question, key=gem_key, history=hist)
        st.session_state.chat.append({"q": question, "n": len(st.session_state.chat), **res})
        st.session_state.chat = st.session_state.chat[-10:]
    with history:
        if not st.session_state.chat:
            st.info("Pick an example above or type a question below.")
        for item in st.session_state.chat:
            show_answer(item)
        if st.session_state.chat and st.button("Clear chat"):
            st.session_state.chat = []
            st.rerun()

# ------------------------------------------------------------------ 12 answers + DQ
with tabs[7]:
    st.markdown((OUTPUTS / "answers.md").read_text(), unsafe_allow_html=True)
with tabs[8]:
    st.markdown((OUTPUTS / "data_quality.md").read_text())
