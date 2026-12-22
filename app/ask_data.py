"""'Ask the data' chat: a plain-English question -> one read-only SQL query -> table + chart.

Who writes the SQL:
  1. Gemini (gemini-3.5-flash-lite, then gemini-3.8-flash as backup) when GEMINI_API_KEY is set
     in Streamlit secrets, the environment, or a local .env file. Gemini receives only the question,
     the table descriptions below and the SQL of the last few chat turns - never order data.
  2. A rule-based parser (no network) if there is no key or Gemini fails. Its definitions match
     outputs/answers.md.

Whoever writes it, the SQL is shown to the user and runs in a locked-down DuckDB: in-memory copies
of the dashboard tables, file and network access disabled, configuration locked, SELECT-only
check, 500-row cap, 10-second timeout.
"""
from __future__ import annotations

import json
import numbers
import os
import re
import threading
from pathlib import Path

import duckdb
import pandas as pd

DATA = Path(__file__).resolve().parent / "data"
ROOT = Path(__file__).resolve().parent.parent
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]  # fast first, stronger backup
GEMINI_TIMEOUT_MS = {"gemini-3.5-flash-lite": 15_000, "gemini-3.8-flash": 12_000}
GEMINI_BUSY_RETRIES = 3  # quick retries when Google answers 429/503 "busy" (these fail fast)
MAX_ROWS = 500
TIMEOUT_S = 10

SCHEMA = """
Table orders - one row per delivered, cleaned order (316,981 rows; test orders and duplicates removed,
timestamps in IST, refunds attached to the original order). Period 3 Aug - 22 Nov 2026 (weeks 1-16).
  order_id, customer_id, store_id (e.g. SBEN02), city (Bengaluru|Mumbai|Gurugram|Hyderabad)
  created_at_ist TIMESTAMP, order_date DATE, hour_ist INT (0-23), week INT (1-16, week 1 starts Mon 3 Aug)
  is_night BOOL (hour_ist 0-3, i.e. 00:00-03:59), since_launch BOOL (on/after 28 Sep 2026 = week 9, when night delivery launched)
  hour_band VARCHAR ('1 Night (00-04)','2 Morning (04-12)','3 Afternoon (12-17)','4 Evening (17-22)','5 Late evening (22-24)')
  experiment_group VARCHAR ('control' = Rs 25 night fee, 'free_delivery' = Rs 0 night fee, NULL = not in experiment)
  gmv DOUBLE (basket value, Rs), discount DOUBLE, delivery_fee DOUBLE, promo_code VARCHAR, on_time BOOL
  refund_amount DOUBLE (0 if none), net_revenue DOUBLE (0.22*(gmv-discount) + delivery_fee)
  rider_cost, packaging_cost (Rs 7), store_cost_alloc (night store cost Rs 2,300/store-night spread over that night's orders)
  cm_before_store DOUBLE, contribution_margin DOUBLE (= net_revenue - rider_cost - packaging_cost - store_cost_alloc)
Table store_nights - one row per night-enabled store per night since launch (896 rows):
  store_id, city, night_date DATE, store_cost DOUBLE (2300), night_orders INT
Table assignment - experiment assignment (42,000 users): customer_id, experiment_group, assigned_at DATE
Definitions: AOV = avg(gmv). Margin per order = avg(contribution_margin). On-time % = 100*avg(on_time::INT).
Refund rate = 100 * SUM(refund_amount) / SUM(gmv). Night = 00:00-03:59 IST.
"""


FORBIDDEN = re.compile(
    r"\b(attach|detach|copy|export|import|install|load|pragma|set|reset|call|create|insert|update|"
    r"delete|drop|alter|truncate|vacuum|checkpoint|replace|grant|use|read_\w+|write_\w+|glob|"
    r"sniff_csv|parquet_\w+|query_table|getenv)\b", re.I)


# ------------------------------------------------------------------ sandbox
def connect() -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with the dashboard tables, then file/network access off and config locked."""
    con = duckdb.connect(":memory:")
    for name, fname in [("orders", "order_margin"), ("store_nights", "store_nights"),
                        ("assignment", "assignment")]:
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet(?)", [str(DATA / f"{fname}.parquet")])
    con.execute("ALTER TABLE store_nights ALTER night_date TYPE DATE")
    con.execute("ALTER TABLE assignment ALTER assigned_at TYPE DATE")
    con.execute("ALTER TABLE orders ALTER order_date TYPE DATE")
    con.execute("SET threads = 2")
    con.execute("SET memory_limit = '1GB'")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def check_sql(sql: str) -> str:
    """Return a cleaned single SELECT statement, or raise ValueError."""
    s = re.sub(r"--[^\n]*", " ", sql or "")
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S).strip().rstrip(";").strip()
    if not s:
        raise ValueError("Empty query.")
    if ";" in s:
        raise ValueError("Only one statement is allowed.")
    if not re.match(r"(?is)^(select|with)\b", s):
        raise ValueError("Only SELECT queries are allowed.")
    bad = FORBIDDEN.search(re.sub(r"'(?:[^']|'')*'", "''", s))  # ignore words inside string literals
    if bad:
        raise ValueError(f"Keyword not allowed: {bad.group(0).upper()}")
    return s


def run_sql(con: duckdb.DuckDBPyConnection, sql: str) -> pd.DataFrame:
    s = check_sql(sql)
    cur = con.cursor()
    timer = threading.Timer(TIMEOUT_S, cur.interrupt)
    timer.start()
    try:
        return cur.execute(f"SELECT * FROM ({s}) AS q LIMIT {MAX_ROWS}").df()
    finally:
        timer.cancel()
        cur.close()


# ------------------------------------------------------------------ rule-based parser
METRICS = [  # (pattern, sql expression, alias, kind)
    (r"margin per order|margin/order|cm per order|unit margin|profit per order|per[- ]order margin",
     "ROUND(AVG(contribution_margin), 2)", "margin_per_order_rs", "money"),
    (r"total margin|total profit|total loss|overall margin|how much (money|margin)",
     "ROUND(SUM(contribution_margin), 0)", "total_margin_rs", "money"),
    (r"margin|profit|losing|lose|loss|making money|make money|profitable",
     "ROUND(AVG(contribution_margin), 2)", "margin_per_order_rs", "money"),
    (r"\baov\b|average order value|basket", "ROUND(AVG(gmv), 2)", "aov_rs", "money"),
    (r"\bgmv\b|revenue|sales", "ROUND(SUM(gmv), 2)", "gmv_rs", "money"),
    (r"on[- ]time|late deliver|delivered late|punctual", "ROUND(100 * AVG(on_time::INT), 2)", "on_time_pct", "pct"),
    (r"refund", "ROUND(100 * SUM(refund_amount) / SUM(gmv), 2)", "refund_rate_pct", "pct"),
    (r"discount", "ROUND(AVG(discount), 2)", "avg_discount_rs", "money"),
    (r"delivery fee|\bfees?\b", "ROUND(AVG(delivery_fee), 2)", "avg_delivery_fee_rs", "money"),
    (r"rider cost", "ROUND(AVG(rider_cost), 2)", "avg_rider_cost_rs", "money"),
    (r"customers|users|people|shoppers", "COUNT(DISTINCT customer_id)", "customers", "int"),
    (r"orders|how many|count|volume|demand", "COUNT(*)", "orders", "int"),
]
DIMS = [  # (pattern, sql expression, alias)
    (r"night vs day|day vs night|night and day|day and night|night or day|nights vs days",
     "CASE WHEN is_night THEN 'Night' ELSE 'Day' END", "band"),
    (r"hour band|time of day|band", "hour_band", "hour_band"),
    (r"\bhour\b|hourly|per hour|which hour|what time", "hour_ist", "hour_ist"),
    (r"\bday of week|weekday|dayname", "dayname(order_date)", "weekday"),
    (r"\bweek|weekly|trend|over time", "week", "week"),
    (r"\bstores?\b|dark store", "store_id", "store_id"),
    (r"group|experiment|treatment|free delivery vs|vs control|control vs", "experiment_group", "experiment_group"),
    (r"cit(y|ies)|where|location", "city", "city"),
]
CITIES = {"bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru", "mumbai": "Mumbai",
          "bombay": "Mumbai", "gurugram": "Gurugram", "gurgaon": "Gurugram", "hyderabad": "Hyderabad"}


def rule_sql(question: str) -> tuple[str, str]:
    """Map a question onto metric x dimension x filters. Returns (sql, explanation)."""
    q = question.lower()
    metric = next((m for m in METRICS if re.search(m[0], q)), METRICS[-1])
    by = re.search(r"\b(?:by|per|across|for each|split by)\b(.*)$", q)
    dim = None
    if by:
        dim = next((d for d in DIMS if re.search(d[0], by.group(1))), None)
    if dim is None:
        dim = next((d for d in DIMS if re.search(d[0], q)), None)
    where, notes = [], []

    both_bands = dim is not None and dim[2] in ("band", "hour_band", "hour_ist")
    if not both_bands:
        if re.search(r"\bnights?\b|late[- ]night|midnight|night[- ]time", q):
            where.append("is_night")
            notes.append("night orders only (00:00-03:59 IST)")
        elif re.search(r"\bdaytime\b|during the day|\bday orders\b|\bday\b", q) and not re.search(r"day of week|per day|a day", q):
            where.append("NOT is_night")
            notes.append("day orders only (04:00-23:59 IST)")

    cities = sorted({v for k, v in CITIES.items() if re.search(rf"\b{k}\b", q)})
    if cities:
        where.append("city IN (" + ", ".join(f"'{c}'" for c in cities) + ")")
        notes.append("city = " + ", ".join(cities))
    if re.search(r"before (the )?launch|pre[- ]launch", q):
        where.append("NOT since_launch")
        notes.append("before the 28 Sep launch")
    elif re.search(r"since (the )?launch|after (the )?launch|post[- ]launch", q):
        where.append("since_launch")
        notes.append("since the 28 Sep launch")
    elif dim is not None and dim[2] == "band" and not re.search(r"all[- ]time|whole period|all weeks", q):
        where.append("since_launch")
        notes.append("since the 28 Sep launch, so night and day cover the same weeks (say 'all time' to drop this)")
    m = re.search(r"weeks? (\d{1,2})\s*(?:-|to|and)\s*(\d{1,2})", q)
    if m:
        where.append(f"week BETWEEN {int(m.group(1))} AND {int(m.group(2))}")
        notes.append(f"weeks {m.group(1)}-{m.group(2)}")
    else:
        m = re.search(r"\bweek (\d{1,2})\b", q)
        if m:
            where.append(f"week = {int(m.group(1))}")
            notes.append(f"week {m.group(1)}")
    if dim is None or dim[2] != "experiment_group":
        if re.search(r"free[- ]delivery (group|users|arm)|treatment group", q):
            where.append("experiment_group = 'free_delivery'")
            notes.append("free-delivery group")
        elif re.search(r"control (group|users|arm)", q):
            where.append("experiment_group = 'control'")
            notes.append("control group")
    if dim is not None and dim[2] == "experiment_group":
        where.append("experiment_group IS NOT NULL")

    order = ""
    if dim is not None:
        if re.search(r"worst|lowest|least|fewest|bottom|loses? (the )?most|losing (the )?most|biggest loss", q):
            order = f"ORDER BY {metric[2]} ASC"
        elif re.search(r"best|highest|most|top|largest|biggest|which", q):
            order = f"ORDER BY {metric[2]} DESC"
        else:
            order = f"ORDER BY {dim[2]}"

    select = (f"{dim[1]} AS {dim[2]}, " if dim else "") + f"{metric[1]} AS {metric[2]}"
    if metric[2] != "orders":
        select += ", COUNT(*) AS orders"
    sql = f"SELECT {select}\nFROM orders"
    if where:
        sql += "\nWHERE " + "\n  AND ".join(where)
    if dim:
        sql += f"\nGROUP BY {dim[2]}"
    if order:
        sql += "\n" + order
    expl = f"Metric: {metric[2].replace('_', ' ')}" + (f"; by {dim[2].replace('_', ' ')}" if dim else "")
    expl += ("; filters: " + ", ".join(notes)) if notes else "; all delivered orders"
    return sql, expl



# ------------------------------------------------------------------ Gemini
LLM_SYSTEM = f"""You turn a question about Zippto's quick-commerce orders into ONE DuckDB SQL query.
Return JSON with two fields: sql and explanation.
Rules for sql:
- A single SELECT (or WITH ... SELECT). No DDL or DML, no PRAGMA, SET, COPY, ATTACH, INSTALL, LOAD
  and no file or table functions such as read_csv or read_parquet. Use only the tables and columns below.
- Round money and percentages to 2 decimals, use readable snake_case column aliases, add ORDER BY
  when ranking, and return at most 200 rows.
Definitions you must follow (they match the official answers):
- Margin per order = AVG(contribution_margin); total margin = SUM(contribution_margin).
- AOV = AVG(gmv). Net GMV = SUM(gmv) - SUM(refund_amount).
- On-time % = 100 * AVG(on_time::INT). Refund rate % = 100 * SUM(refund_amount) / SUM(gmv).
- Night = is_night. Night delivery only exists since launch, so whenever night is compared with day,
  or a night share is asked, filter on since_launch unless the user explicitly asks for all time.
- Repeat customer = customer with 2 or more orders in the scope asked about.
- Per assigned user in the experiment = orders divided by the number of users per group in table assignment.
If the question cannot be answered from these tables, return sql as an empty string and say why.
explanation: one short plain-English sentence saying what the query computes and any assumption made.
{SCHEMA}"""

LLM_SCHEMA = {
    "type": "object",
    "properties": {"sql": {"type": "string"}, "explanation": {"type": "string"}},
    "required": ["sql", "explanation"],
}


def _clean_key(v) -> str | None:
    v = str(v or "").strip().strip('"').strip("'").strip()
    return v or None


def find_key(secrets=None) -> str | None:
    """GEMINI_API_KEY from Streamlit secrets, then the environment, then ROOT/.env. None if absent."""
    if os.environ.get("ASK_DATA_OFFLINE"):
        return None
    try:
        if secrets is not None and "GEMINI_API_KEY" in secrets:
            return _clean_key(secrets["GEMINI_API_KEY"])
    except Exception:  # no secrets.toml at all
        pass
    if os.environ.get("GEMINI_API_KEY"):
        return _clean_key(os.environ["GEMINI_API_KEY"])
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                return _clean_key(line.split("=", 1)[1])
    return None


def gemini_sql(question: str, key: str, model: str, history=(), error: str | None = None) -> tuple[str, str]:
    """Ask one Gemini model for {sql, explanation}. Raises on API errors or unusable output."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key, http_options=types.HttpOptions(
        timeout=GEMINI_TIMEOUT_MS.get(model, 15_000),
        retry_options=types.HttpRetryOptions(attempts=GEMINI_BUSY_RETRIES, initial_delay=1.0, max_delay=3.0,
                                             http_status_codes=[429, 503])))
    parts = []
    if history:
        parts.append("Earlier in this chat (use it for follow-up questions):")
        parts += [f"Q: {q}\nSQL: {s}" for q, s in history]
    parts.append(f"Question: {question}")
    if error:
        parts.append(f"Your previous SQL for this question failed with this error; return a corrected query:\n{error}")
    resp = client.models.generate_content(
        model=model,
        contents="\n\n".join(parts),
        config=types.GenerateContentConfig(
            system_instruction=LLM_SYSTEM,
            response_mime_type="application/json",
            response_json_schema=LLM_SCHEMA,
            thinking_config=types.ThinkingConfig(thinking_level="low"),
        ),
    )
    out = json.loads(resp.text)
    return str(out.get("sql", "")), str(out.get("explanation", ""))


# ------------------------------------------------------------------ answer text
def label(col: str) -> str:
    """margin_per_order_rs -> 'margin per order (Rs)'."""
    c = re.sub(r"_rs$", " (Rs)", re.sub(r"_pct$", " (%)", col))
    return c.replace("_", " ")


def summarise(df: pd.DataFrame) -> str:
    """One plain sentence from the result, without any model."""
    if df.empty:
        return "No rows match."
    cols = list(df.columns[1:]) if len(df) > 1 else list(df.columns)
    num = [c for c in cols if pd.api.types.is_numeric_dtype(df[c]) and (c not in ("week", "hour_ist") or len(df) == 1)]
    val = next((c for c in num if c != "orders"), num[0] if num else df.columns[-1])

    def fmt(v):
        if isinstance(v, numbers.Integral) and not isinstance(v, bool):
            return f"{int(v):,}"
        if isinstance(v, numbers.Real):
            return f"{float(v):,.2f}"
        return str(v)

    if len(df) == 1:
        return "; ".join(f"**{label(c)}** = {fmt(df[c].iloc[0])}" for c in df.columns)
    key = df.columns[0]
    if key == val:
        return f"{len(df)} rows."
    return (f"{len(df)} rows. First: **{df[key].iloc[0]}** ({label(val)} {fmt(df[val].iloc[0])}); "
            f"last: **{df[key].iloc[-1]}** ({fmt(df[val].iloc[-1])}).")


def ask(con, question: str, key: str | None = None, history=()) -> dict:
    """Question -> dict(source, sql, explanation, df | error). Gemini first (if key), then rules."""
    notes = []
    if key:
        for model in GEMINI_MODELS:
            try:
                sql, expl = gemini_sql(question, key, model, history)
                src = f"Gemini ({model})"
                if not sql.strip():
                    return {"source": src, "sql": "", "explanation": expl, "error": expl or "No query."}
                try:
                    df = run_sql(con, sql)
                except Exception as e:  # one repair round, feeding back the error
                    sql, expl = gemini_sql(question, key, model, history, error=str(e)[:400])
                    df = run_sql(con, sql)
                return {"source": src, "sql": check_sql(sql), "explanation": expl, "df": df}
            except Exception as e:
                notes.append(f"{model}: {getattr(e, 'code', None) or type(e).__name__}")
    sql, expl = rule_sql(question)
    if notes:
        expl = "Gemini unavailable (" + ", ".join(map(str, notes)) + "), so the built-in rules answered. " + expl
    try:
        return {"source": "Built-in rules", "sql": sql, "explanation": expl, "df": run_sql(con, sql)}
    except Exception as e:
        return {"source": "Built-in rules", "sql": sql, "explanation": expl, "error": str(e)}
