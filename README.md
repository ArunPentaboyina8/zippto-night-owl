# Zippto Night Owl: are late-night orders making or losing money?

India AI Open, Round 2, Data Analyst (Gen AI) build.

**What I built, in 3 lines.**

- What it does: shows Zippto's late-night orders lose money, Rs 21.52 per night order vs Rs 97.17 earned per day order, because Gurugram and Hyderabad get ~23 orders per store-night against ~37 needed. Free delivery lifted night orders 14.9%, but the lift faded to 0% by week 8.
- How it's built: DuckDB SQL cleans 340k rows (3,702 duplicates, UTC to IST, test orders, refunds), Python runs the experiment stats, and a Streamlit dashboard adds a Gemini ask-the-data chat.
- Next: charge Rs 25, keep Bengaluru and Mumbai, pause the rest; then test a lower fee and shorter night hours after the holidays.

- Live dashboard: https://zippto-night-owl-jrzayb25tb2zbcnwxeaedg.streamlit.app/ (free Streamlit hosting sleeps when idle: if you see "Zzzz", click "Yes, get this app back up!"; no login, about 30 seconds)
- Report with the CFO memo (page 1): [report/Zippto_Night_Owl_Report.pdf](report/Zippto_Night_Owl_Report.pdf)
- Design decisions and FAQ: [docs/decisions_faq.md](docs/decisions_faq.md)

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
| `app/ask_data.py` | "Ask the data" chat: Gemini (gemini-3.5-flash-lite, backup gemini-3.8-flash) turns a question into one read-only SQL query; built-in rules if Gemini is unavailable; runs in a locked-down DuckDB |
| `tests/test_app.py` | Streamlit smoke test of every tab, filters, the ask-the-data chat and its SQL sandbox (run from `tests/`) |
| `tests/eval_chat.py` | Accuracy check of the chat: 10 official questions vs the verified answers, plus a follow-up and a prompt-injection test. Writes `outputs/chat_eval.md` |
| `tests/verify_answers.py` | Independent pandas re-computation of all 12 answers + sensitivity to alternative definitions |
| `src/build_report.py` | Builds the written report from the same tables and outputs (no typed-in numbers): `report/Zippto_Night_Owl_Report.pdf` and `report/report.html` |
| `report/` | The report: [Zippto_Night_Owl_Report.pdf](report/Zippto_Night_Owl_Report.pdf) |
| `docs/ai_log.md` | Where AI helped, how it was checked, where it was wrong |

## Run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python src/run_pipeline.py
python src/experiment.py
python src/bonus.py
python src/build_report.py             # report/Zippto_Night_Owl_Report.pdf (needs Google Chrome for the PDF)
streamlit run app/streamlit_app.py     # dashboard at http://localhost:8501
```

The chat uses Gemini when `GEMINI_API_KEY` is set: locally in a `.env` file (git-ignored), on Streamlit Cloud under App settings > Secrets. Without a key it answers with the built-in rules. Gemini receives only the question, the table descriptions and the SQL of the last few turns, never order data.

## Definitions
- **Night** = order placed 00:00-04:00 IST; everything else is day.
- **Since launch** = on or after 2026-09-28 00:00 IST.
- **Net revenue** = 22% x (GMV - discount) + delivery fee.
- **Contribution margin** = net revenue - rider cost (by hour) - packaging (Rs 7) - night store cost
  (Rs 2,300 per night-enabled store per night, spread over that store-night's orders; empty store-nights still count).
