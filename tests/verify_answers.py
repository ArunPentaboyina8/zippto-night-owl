"""Independent re-computation of the 12 answers in pandas (no SQL, no shared code
with the pipeline), plus sensitivity to alternative definitions.

Usage:  python tests/verify_answers.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"

raw = pd.read_csv(RAW / "orders.csv", dtype=str, keep_default_na=False)
stores = pd.read_csv(RAW / "stores.csv")
assign = pd.read_csv(RAW / "experiment_assignment.csv")
customers = pd.read_csv(RAW / "customers.csv")
rider = pd.read_csv(RAW / "cost_rider_by_hour.csv").set_index("hour")["rider_cost_per_order"]
cs = json.loads((RAW / "cost_sheet.json").read_text())

# --- timestamps: parse each format separately
is_utc = raw.created_at.str.endswith("Z")
ts = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
ts[is_utc] = pd.to_datetime(raw.created_at[is_utc], format="%Y-%m-%dT%H:%M:%SZ") + pd.Timedelta(hours=5, minutes=30)
ts[~is_utc] = pd.to_datetime(raw.created_at[~is_utc], format="%Y-%m-%d %H:%M:%S")
df = raw.assign(ts=ts)
# --- city: derive from store_id prefix instead of the text column (independent method)
prefix = {"SBEN": "Bengaluru", "SMUM": "Mumbai", "SGUR": "Gurugram", "SHYD": "Hyderabad"}
df["city_c"] = df.store_id.str[:4].map(prefix)
for c in ["gmv", "discount", "delivery_fee", "promised_minutes"]:
    df[c] = df[c].astype(float)
df["delivered_minutes"] = pd.to_numeric(df.delivered_minutes, errors="coerce")

res = {}
res["Q11 raw UTC rows"] = int(is_utc.sum())
res["Q10 duplicate rows"] = int(len(df) - df.order_id.nunique())
res["(info) byte-identical dup rows"] = int(raw.duplicated().sum())
df = df.drop_duplicates("order_id")
test = (df.is_test == "True") | (df.customer_id == "C_TEST_QA") | df.order_id.str.startswith("T")
df = df[~test]
ref = df[df.status == "REFUNDED"].copy()
ref["oid"] = ref.order_id.str.replace("-R", "", regex=False)
ref_amt = (-ref.groupby("oid").gmv.sum()).rename("refund")
d = df[df.status == "DELIVERED"].copy()
d = d.join(ref_amt, on="order_id").fillna({"refund": 0})
d["hour"] = d.ts.dt.hour
d["night"] = d.hour < 4
d["post"] = d.ts >= pd.Timestamp("2026-09-28")
res["Q1 delivered orders"] = len(d)
p = d[d.post]
res["Q2 net GMV by city"] = (p.groupby("city_c").gmv.sum() - p.groupby("city_c").refund.sum()).sort_values(ascending=False).round(2).to_dict()
res["Q3 night share %"] = round(100 * p.night.mean(), 2)
res["Q4 AOV night/day"] = p.groupby("night").gmv.mean().round(2).to_dict()
res["Q5 on-time % night/day (<=)"] = (100 * (p.delivered_minutes <= p.promised_minutes).groupby(p.night).mean()).round(2).to_dict()

# margin: store cost = 2300 x every (night-enabled store, night) since launch, total, not per order
p = p.assign(cm_pre=cs["gross_margin_on_goods"] * (p.gmv - p.discount) + p.delivery_fee
             - p.hour.map(rider) - cs["packaging_cost_per_order"])
n_nights = (p.ts.dt.normalize().max() - pd.Timestamp("2026-09-28")).days + 1
night_stores = stores[stores.night_enabled].groupby("city").size()
store_cost_city = night_stores * n_nights * cs["night_store_cost_per_store_per_night_inr"]
pn, pdy = p[p.night], p[~p.night]
res["(info) nights, store cost total"] = (n_nights, float(store_cost_city.sum()))
res["Q6 CM/order night"] = round((pn.cm_pre.sum() - store_cost_city.sum()) / len(pn), 2)
res["Q6 CM/order day"] = round(pdy.cm_pre.mean(), 2)
cm_city = ((pn.groupby("city_c").cm_pre.sum() - store_cost_city) / pn.groupby("city_c").size()).round(2)
res["Q7 CM/night order by city"] = cm_city.sort_values().to_dict()
cnt = pn.groupby("customer_id").size()
res["Q8 night repeat %"] = round(100 * (cnt >= 2).mean(), 2)
res["Q9 refund rate % night/day"] = (100 * p.groupby("night").refund.sum() / p.groupby("night").gmv.sum()).round(2).to_dict()
g = pn.merge(assign, on="customer_id").groupby("experiment_group").size() / assign.groupby("experiment_group").size()
res["Q12 night orders/assigned user"] = g.round(4).to_dict()
res["Q12 lift %"] = round(100 * (g["free_delivery"] / g["control"] - 1), 2)

# ---------------- sensitivity to alternative readings ----------------
alt = {}
alt["Q11 if counted AFTER de-dup"] = int(df.created_at.str.endswith("Z").sum() + 0)  # (test removed too)
alt["Q5 on-time with strict <"] = (100 * (p.delivered_minutes < p.promised_minutes).groupby(p.night).mean()).round(2).to_dict()
alt["Q6 night CM if refunds = lost goods margin (22%)"] = round((pn.cm_pre.sum() - 0.22 * pn.refund.sum() - store_cost_city.sum()) / len(pn), 2)
alt["Q6 day CM if refunds = lost goods margin (22%)"] = round((pdy.cm_pre.sum() - 0.22 * pdy.refund.sum()) / len(pdy), 2)
alt["Q6 night CM if refunds = full cash loss"] = round((pn.cm_pre.sum() - pn.refund.sum() - store_cost_city.sum()) / len(pn), 2)
alt["Q6 day CM if refunds = full cash loss"] = round((pdy.cm_pre.sum() - pdy.refund.sum()) / len(pdy), 2)
any_post = p.groupby("customer_id").size()
alt["Q8 if '2+ orders of ANY time' among night customers"] = round(100 * (any_post[cnt.index] >= 2).mean(), 2)
rp = ref.assign(rpost=ref.ts >= pd.Timestamp("2026-09-28"), rnight=ref.ts.dt.hour < 4)
alt["Q9 if refunds bucketed by REFUND timestamp"] = (100 * rp[rp.rpost].groupby("rnight").gmv.sum().abs() / p.groupby("night").gmv.sum()).round(2).to_dict()
act = pn.merge(assign, on="customer_id")
active = p.merge(assign, on="customer_id").groupby("experiment_group").customer_id.nunique()
g2 = act.groupby("experiment_group").size() / active
alt["Q12 if denominator = users active since launch"] = {**g2.round(4).to_dict(), "lift%": round(100 * (g2["free_delivery"] / g2["control"] - 1), 2)}
for lbl, k in [("22% of refund", 0.22), ("full refund", 1.0)]:
    alt[f"Q7 city ranking if refunds cost {lbl}"] = ((pn.groupby("city_c").cm_pre.sum() - k * pn.groupby("city_c").refund.sum() - store_cost_city)
                                                    / pn.groupby("city_c").size()).round(2).sort_values().to_dict()
alt["(info) customers signed up after assignment"] = int((pd.to_datetime(customers.signup_date) > pd.Timestamp("2026-09-28")).sum())

print("=== independent answers ===")
for k, v in res.items():
    print(f"{k}: {v}")
print("\n=== alternative definitions ===")
for k, v in alt.items():
    print(f"{k}: {v}")
