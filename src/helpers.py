"""
Helper functions shared across multiple tabs: calculations on portfolio
positions, formatting, pie charts, colors.
"""

import pandas as pd
import plotly.express as px
import streamlit as st

import db


def compute_positions_df():
    """Loads all positions from the DB and enriches them with computed
    columns: gain (PLN/%), portfolio share (%), model target value, the
    difference vs. the actual value, and a buy/sell suggestion."""
    rows = db.get_positions()
    if not rows:
        return pd.DataFrame(
            columns=["id", "category", "name", "contribution", "current_value", "target_pct"]
        )
    df = pd.DataFrame(rows)
    df["gain_pln"] = df["current_value"] - df["contribution"]
    df["gain_pct"] = df.apply(
        lambda r: (r["gain_pln"] / r["contribution"] * 100) if r["contribution"] else 0.0,
        axis=1,
    )
    total_value = df["current_value"].sum()
    df["share_pct"] = df.apply(
        lambda r: (r["current_value"] / total_value * 100) if total_value else 0.0, axis=1
    )
    # Model % -> model value (PLN) -> difference vs. actual value -> suggestion
    df["target_value"] = df["target_pct"] / 100 * total_value
    df["diff_pln"] = df["target_value"] - df["current_value"]

    def _suggestion(diff):
        if abs(diff) < 1:
            return "OK"
        return "Dokup" if diff > 0 else "Sprzedaj"

    df["suggestion"] = df["diff_pln"].apply(_suggestion)
    return df


def totals_from_df(df: pd.DataFrame):
    """Aggregates a positions DataFrame into portfolio-wide totals:
    total value, total contribution, total gain (PLN and %)."""
    total_value = float(df["current_value"].sum()) if not df.empty else 0.0
    total_contribution = float(df["contribution"].sum()) if not df.empty else 0.0
    total_gain = total_value - total_contribution
    total_gain_pct = (total_gain / total_contribution * 100) if total_contribution else 0.0
    return total_value, total_contribution, total_gain, total_gain_pct


def fmt_money(value: float) -> str:
    """Formats an amount as '12 345 zł' (space as thousands separator, no cents)."""
    return f"{value:,.0f} zł".replace(",", " ")


def zoom_xaxis_config() -> dict:
    """X-axis config with a zoom range slider and quick-range buttons
    (6m/1y/3y/All time) — used on every time-series chart in the app."""
    return dict(
        rangeslider=dict(visible=True, thickness=0.08),
        rangeselector=dict(
            y=1.12, yanchor="bottom", x=0, xanchor="left",
            buttons=[
                dict(count=6, label="6m", step="month", stepmode="backward"),
                dict(count=1, label="1r", step="year", stepmode="backward"),
                dict(count=3, label="3l", step="year", stepmode="backward"),
                dict(step="all", label="Cały okres"),
            ],
        ),
    )


def style_map_compat(styled, fn, subset):
    """Applies conditional styling to a table (Styler) regardless of the
    installed pandas version — older pandas only has Styler.applymap,
    newer only has Styler.map (applymap was removed in pandas 3.0)."""
    style_fn = styled.map if hasattr(styled, "map") else styled.applymap
    return style_fn(fn, subset=subset)


# ---------------------------------------------------------------
# Consistent color palette — every category/element ALWAYS gets the same
# color on every chart in the app (Dashboard and Portfolio).
# Categories and elements currently share the same palette; they're kept
# as separate constants so they could be customized independently later
# (e.g. a more muted palette for categories vs. a bolder one for elements).
# ---------------------------------------------------------------
CATEGORY_PALETTE = px.colors.qualitative.Plotly
ELEMENT_PALETTE = px.colors.qualitative.Plotly
GRAY_INNE = "#9E9E9E"  # color for the aggregated "Other" slice/bar on charts


def build_color_map(names, palette):
    """Fixed, alphabetical color assignment — does not depend on row order in the DB,
    so a given name always maps to the same color across app reruns."""
    uniq = sorted({str(n) for n in names if n is not None})
    return {name: palette[i % len(palette)] for i, name in enumerate(uniq)}


def pie_grouped(data: pd.DataFrame, value_col: str, name_col: str, title: str, color_map: dict):
    """Pie chart that groups slices below 5% into a single 'Inne' (Other)
    slice for readability, using a fixed, consistent color per name."""
    grouped = data[[name_col, value_col]].rename(columns={name_col: "name", value_col: "value"})
    grouped = grouped[grouped["value"] > 0]
    total = grouped["value"].sum()
    if total <= 0:
        st.info(f"Brak danych do wykresu „{title}”.")
        return
    grouped["share"] = grouped["value"] / total
    small = grouped[grouped["share"] < 0.05]
    local_map = dict(color_map)
    if len(small) > 1:
        # Only collapse into "Other" when there's more than one small slice —
        # a single small slice on its own is still readable and informative.
        big = grouped[grouped["share"] >= 0.05][["name", "value"]]
        inne_name = f"Inne ({len(small)} poz.)"
        inne_row = pd.DataFrame([{"name": inne_name, "value": small["value"].sum()}])
        grouped = pd.concat([big, inne_row], ignore_index=True)
        local_map[inne_name] = GRAY_INNE
    fig_pie = px.pie(
        grouped, values="value", names="name", hole=0.5, title=title,
        color="name", color_discrete_map=local_map,
    )
    fig_pie.update_traces(
        textposition="auto", textinfo="percent+label", insidetextorientation="horizontal",
        # Force white/light text — Plotly's default text color has poor
        # contrast against several colors in the palette (see earlier fix).
        textfont=dict(color="white", size=13),
        insidetextfont=dict(color="white", size=13),
        outsidetextfont=dict(color="#EEEEEE", size=13),
        marker=dict(line=dict(color="#0E1117", width=1.5)),
    )
    fig_pie.update_layout(height=340, margin=dict(l=10, r=10, t=40, b=10), showlegend=False)
    st.plotly_chart(fig_pie, width='stretch')
    if len(small) > 1:
        st.caption(f"„{inne_name}” to pozycje poniżej 5% portfela: " + ", ".join(small["name"].tolist()))