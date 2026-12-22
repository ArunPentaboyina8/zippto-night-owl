"""Smoke test: the dashboard runs without exceptions (all tabs render)."""
import os

from streamlit.testing.v1 import AppTest

os.environ["ASK_DATA_OFFLINE"] = "1"  # smoke test uses the built-in rules; Gemini is tested in eval_chat.py

at = AppTest.from_file("../app/streamlit_app.py", default_timeout=120).run()
assert not at.exception, at.exception
assert all(len(m.value) == 0 for m in at.sidebar.multiselect), "filters should start empty (= all)"
assert any("316,981" in m.value for m in at.markdown), "empty filters must show all 316,981 orders"
print("default filters (empty = all): OK")
# narrow filters: one city, night band only, post-launch weeks
at.sidebar.multiselect[0].set_value(["Hyderabad"]).run()
at.sidebar.multiselect[1].set_value(["1 Night (00-04)"]).run()
at.sidebar.slider[0].set_value((9, 16)).run()
assert not at.exception, at.exception
print("Hyderabad / night / weeks 9-16: OK")
# pre-launch only: post-launch tabs must degrade gracefully
at.sidebar.multiselect[1].set_value(sorted(["1 Night (00-04)", "2 Morning (04-12)"])).run()
at.sidebar.slider[0].set_value((1, 8)).run()
assert not at.exception, at.exception
print("pre-launch only: OK")

# bonus tab: ask-the-data chat (two turns, history kept)
at = AppTest.from_file("../app/streamlit_app.py", default_timeout=120).run()
at.chat_input[0].set_value("Which city loses the most money at night?").run()
assert not at.exception, at.exception
assert any("Hyderabad" in m.value for m in at.markdown), "expected Hyderabad as worst night city"
at.chat_input[0].set_value("Refund rate night vs day").run()
assert not at.exception, at.exception
assert len(at.session_state["chat"]) == 2, "chat history should keep both turns"
assert any("is_night" in c.value for c in at.code), "SQL should be shown"
print("ask-the-data chat: OK")

# SQL sandbox used by the chat
import sys
sys.path.insert(0, "../app")
import ask_data
con = ask_data.connect()
for bad in ["DROP TABLE orders", "select 1; drop table orders", "COPY orders TO 'x.csv'",
            "select * from read_csv('../data/raw/stores.csv')", "select * from '../data/raw/stores.csv'"]:
    try:
        ask_data.run_sql(con, bad)
        raise AssertionError(f"not blocked: {bad}")
    except AssertionError:
        raise
    except Exception:
        pass
assert ask_data.run_sql(con, "SELECT COUNT(*) AS n FROM orders").n[0] == 316981
print("SQL sandbox: OK")
