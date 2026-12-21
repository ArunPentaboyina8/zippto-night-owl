"""Run the full SQL pipeline and write outputs.

Usage (from repo root):  python src/run_pipeline.py

1. Runs sql/01..03 to build cleaned + margin tables in data/zippto.duckdb
2. Runs each "-- @Qn" block in sql/04_questions.sql
3. Writes outputs/answers.md (query + result for every question),
   outputs/data_quality.md, outputs/unit_economics.md
4. Exports parquet files used by the Streamlit dashboard (app/data/)
"""
import re
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
SQL = ROOT / "sql"
OUT = ROOT / "outputs"
APP_DATA = ROOT / "app" / "data"


def md(df, floatfmt=",.2f"):
    return df.to_markdown(index=False, floatfmt=floatfmt)


def main():
    OUT.mkdir(exist_ok=True)
    APP_DATA.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(ROOT / "data" / "zippto.duckdb"))
    # paths in the SQL are relative to the repo root
    import os
    os.chdir(ROOT)

    for f in ["01_clean.sql", "02_data_quality.sql", "03_unit_economics.sql"]:
        print("running", f)
        con.execute((SQL / f).read_text())

    # ---- data quality report
    dq = con.execute("SELECT * FROM dq_log ORDER BY step").df()
    checks = con.execute("SELECT * FROM dq_checks").df()
    (OUT / "data_quality.md").write_text(
        "# Data quality log\n\n" + md(dq, ",.0f")
        + "\n\n## Validation checks\n\n" + md(checks, ",.0f") + "\n")

    # ---- unit economics report
    ue_band = con.execute("SELECT * FROM margin_by_hour_band").df()
    ue_city = con.execute("SELECT * FROM margin_by_city_band").df()
    sn = con.execute("""SELECT count(*) store_nights, sum(store_cost) total_store_cost,
                               count(*) FILTER (WHERE night_orders = 0) empty_store_nights
                        FROM store_nights""").df()
    (OUT / "unit_economics.md").write_text(
        "# Unit economics (since launch, delivered orders, Rs per order)\n\n"
        "## By hour band\n\n" + md(ue_band)
        + "\n\n## By city and night/day\n\n" + md(ue_city)
        + "\n\n## Night store cost base\n\n" + md(sn, ",.0f") + "\n")

    # ---- the 12 questions
    text = (SQL / "04_questions.sql").read_text()
    blocks = re.split(r"^-- @", text, flags=re.M)[1:]
    parts = ["# Answer table: the 12 business questions\n",
             "All numbers come from `sql/04_questions.sql` run on the cleaned data "
             "(`python src/run_pipeline.py`).\n"]
    for b in blocks:
        header, query = b.split("\n", 1)
        qid, title = header.split(" ", 1)
        res = con.execute(query).df()
        print(qid, title)
        print(res.to_string(index=False), "\n")
        parts.append(f"## {qid}. {title}\n\n**Answer**\n\n{md(res)}\n\n"
                     f"<details><summary>Query</summary>\n\n```sql\n{query.strip()}\n```\n</details>\n")
    (OUT / "answers.md").write_text("\n".join(parts))

    # ---- exports for the dashboard
    con.execute(f"""COPY (SELECT order_id, customer_id, store_id, city, created_at_ist, order_date,
                                hour_ist, is_night, since_launch, hour_band, week, experiment_group,
                                gmv, discount, delivery_fee, promo_code, on_time, refund_amount,
                                net_revenue, rider_cost, packaging_cost, store_cost_alloc,
                                cm_before_store, contribution_margin
                         FROM order_margin)
                    TO '{APP_DATA / 'order_margin.parquet'}' (FORMAT parquet, COMPRESSION zstd)""")
    con.execute(f"COPY (SELECT * FROM store_nights) TO '{APP_DATA / 'store_nights.parquet'}' (FORMAT parquet)")
    con.execute(f"COPY (SELECT * FROM assignment) TO '{APP_DATA / 'assignment.parquet'}' (FORMAT parquet)")
    con.close()
    print("done")


if __name__ == "__main__":
    main()
