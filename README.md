# Financial Tracker

A local-first Streamlit app for tracking net worth and an investment
portfolio: monthly entries, charts over time, and model-based rebalancing
recommendations. All data stays in a local SQLite file — nothing is sent
anywhere.

The project started as a simple monthly portfolio-value tracker (a
replacement for a personal Excel sheet) and grew into a small full net-worth
tracker, with the investment portfolio as one component of the bigger
picture.

<p align="center">
 <img src="preview.gif" alt="App demo" >
</p>

## Features

- **Dashboard** — net worth snapshot, portfolio totals, month-over-month
  change, a simplified CAGR, a stacked area chart of contributions vs. gain
  over time, and pie charts of the portfolio composition by category and by
  individual holding.
- **Net worth** — the investment portfolio is pulled in automatically as
  one asset line; add everything else (real estate, car, loans, credit
  cards…). Includes a value-over-time chart (assets / liabilities / net
  worth), a bar chart of the breakdown for any given month, and a
  bar+line chart of monthly growth for a selected year.
- **Investments** — an editable position table (category, contribution,
  current value, target allocation %). A recommendations panel compares
  target vs. actual allocation and suggests what to buy/sell to rebalance,
  with pie charts for target vs. actual composition.
- **History** — monthly snapshots of the whole portfolio (not just totals),
  which power a per-position gain-over-time chart and a monthly breakdown
  bar chart. Past months can also be backfilled manually.

## Tech stack

- [Streamlit](https://streamlit.io/) — UI
- [Plotly](https://plotly.com/python/) — charts
- [pandas](https://pandas.pydata.org/) — data wrangling
- SQLite (via the standard library `sqlite3`) — local persistence, no
  external database server

## Project structure

```
src/
├── app.py             — entry point: page config, shared color maps, tabs
├── db.py               — SQLite access layer (schema, migrations, CRUD)
├── helpers.py          — logic/formatting/chart helpers shared across tabs
├── tab_dashboard.py     — Dashboard tab
├── tab_net_worth.py     — Net worth tab
├── tab_portfolio.py     — Investments tab
├── tab_history.py       — History tab
└── _test_harness.py     — mocks Streamlit/the DB and actually executes
                            every tab's render() function; catches import
                            and reference errors that a plain syntax check
                            wouldn't (run with `python _test_harness.py`)
```

Each tab is a self-contained module with a single `render(...)` function;
`app.py` wires them together and passes down shared state (e.g. consistent
colors per category/holding across every chart in the app). Adding a new
tab is just a new `tab_*.py` file plus two lines in `app.py`.
