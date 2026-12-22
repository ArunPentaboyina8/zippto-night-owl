"""Smoke test: the dashboard runs without exceptions (all tabs render)."""
from streamlit.testing.v1 import AppTest

at = AppTest.from_file("../app/streamlit_app.py", default_timeout=120).run()
assert not at.exception, at.exception
print("default filters: OK")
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

# bonus tab: ask the data (typed question, then own SQL incl. a blocked one)
at = AppTest.from_file("../app/streamlit_app.py", default_timeout=120).run()
at.text_input[0].set_value("Which city loses the most money at night?")
next(b for b in at.button if b.label == "Ask").click().run()
assert not at.exception, at.exception
assert any("Hyderabad" in m.value for m in at.markdown), "expected Hyderabad as worst night city"
assert any("is_night" in c.value for c in at.code), "SQL should be shown"
print("ask the data (question): OK")
at.text_area[0].set_value("DROP TABLE orders")
next(b for b in at.button if b.label == "Run SQL").click().run()
assert not at.exception, at.exception
assert any("Only SELECT" in e.value for e in at.error), "DROP must be blocked"
at.text_area[0].set_value("SELECT COUNT(*) AS n FROM orders")
next(b for b in at.button if b.label == "Run SQL").click().run()
assert not at.exception and not at.error, (at.exception, at.error)
print("ask the data (own SQL, sandbox): OK")
