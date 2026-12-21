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
