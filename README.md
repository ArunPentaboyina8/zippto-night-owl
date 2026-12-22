# Zippto Night Owl: are late-night orders making or losing money?

India AI Open, Round 2, Data Analyst (Gen AI) build.

## Layout
| Path | What |
|---|---|
| `data/raw/` | Original dataset (v1.1), unchanged |
| `sql/01_clean.sql` | Raw to clean: city map, UTC to IST, de-duplication, test orders, refunds |
| `sql/02_data_quality.sql` | Data-quality log (issue, rows, fix, before/after) + validation checks |
| `sql/03_unit_economics.sql` | Contribution-margin build-up per order, store-night cost grid |
| `sql/04_questions.sql` | The 12 business questions, one block each |
| `src/run_pipeline.py` | Runs everything, writes `outputs/*.md` and dashboard data |
| `src/experiment.py` | Experiment readout (M4): randomisation, effects with CIs, novelty, spillover. Writes `outputs/experiment.md` |
| `src/bonus.py` | Bonus: day-order halo of night users (DiD + experiment), 4-week night demand forecast with backtest. Writes `outputs/bonus.md`, `halo_weekly.csv`, `forecast.csv` |
| `outputs/` | Generated: `answers.md`, `data_quality.md`, `unit_economics.md`, `experiment.md`, `bonus.md` |
| `app/streamlit_app.py` | Streamlit dashboard (M5): KPIs, filters, unit economics, drill-down, experiment, halo & forecast, ask the data |
| `app/ask_data.py` | "Ask the data": plain-English question to one read-only SQL query (rule-based, no LLM, no network), run in a locked-down DuckDB |
| `tests/test_app.py` | Streamlit smoke test of every tab, filters, the ask-the-data chat and its SQL sandbox (run from `tests/`) |
| `tests/verify_answers.py` | Independent pandas re-computation of all 12 answers + sensitivity to alternative definitions |
| `docs/ai_log.md` | Where AI helped, how it was checked, where it was wrong |

## Run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python src/run_pipeline.py
python src/experiment.py
python src/bonus.py
streamlit run app/streamlit_app.py     # dashboard at http://localhost:8501
```

## Definitions
- **Night** = order placed 00:00-04:00 IST; everything else is day.
- **Since launch** = on or after 2026-09-28 00:00 IST.
- **Net revenue** = 22% x (GMV - discount) + delivery fee.
- **Contribution margin** = net revenue - rider cost (by hour) - packaging (Rs 7) - night store cost
  (Rs 2,300 per night-enabled store per night, spread over that store-night's orders; empty store-nights still count).
