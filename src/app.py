"""
Financial tracker — net worth and investment portfolio in one place,
monthly entries, charts over time.

Run:
    pip install -r requirements.txt
    streamlit run app.py

Project structure:
    app.py            — this file: page config, shared color maps, tabs
    db.py              — SQLite database access layer
    helpers.py         — helper functions shared across tabs
    tab_dashboard.py   — Dashboard tab
    tab_net_worth.py   — Net worth tab
    tab_portfolio.py   — Portfolio tab
    tab_history.py     — History tab
"""

import streamlit as st

import db
import helpers as h
import tab_dashboard
import tab_net_worth
import tab_portfolio
import tab_history

st.set_page_config(page_title="Tracker finansowy", page_icon="graph.ico", layout="wide")
db.init_db()
db.seed_example_if_empty()

# Color maps are built once per page run, based on ALL positions (not just
# the ones currently shown on a given chart) — this keeps a category's/
# element's color identical across every chart in the app.
_all_positions_df = h.compute_positions_df()
CATEGORY_COLOR_MAP = h.build_color_map(
    _all_positions_df["category"] if not _all_positions_df.empty else [], h.CATEGORY_PALETTE
)
ELEMENT_COLOR_MAP = h.build_color_map(
    _all_positions_df["name"] if not _all_positions_df.empty else [], h.ELEMENT_PALETTE
)

st.title("💰 Wartość netto i portfel inwestycyjny")

tab_dash, tab_nw, tab_portf, tab_hist = st.tabs(
    ["📊 Dashboard", "💼 Wartość netto", "📋 Inwestycje", "🗓️ Historia"]
)

# Each tab is a self-contained module (tab_*.py) with its own render()
# function — see tab_dashboard.py for the reference layout when adding a
# new tab. Color maps are computed once above and passed in as parameters
# so every tab uses the exact same colors, instead of each tab recomputing
# (and potentially disagreeing on) its own mapping.
with tab_dash:
    tab_dashboard.render(CATEGORY_COLOR_MAP, ELEMENT_COLOR_MAP)

with tab_nw:
    tab_net_worth.render()

with tab_portf:
    tab_portfolio.render(ELEMENT_COLOR_MAP)

with tab_hist:
    tab_history.render(CATEGORY_COLOR_MAP, ELEMENT_COLOR_MAP)