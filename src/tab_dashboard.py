"""
Dashboard tab — portfolio and net worth summary, charts over time.
"""

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db
import helpers as h


def render(CATEGORY_COLOR_MAP: dict, ELEMENT_COLOR_MAP: dict):
    df = h.compute_positions_df()
    total_value, total_contribution, total_gain, total_gain_pct = h.totals_from_df(df)
    history = db.get_history()

    
    # ---- Net worth preview (full details and history live on their own tab) ----
    st.subheader("💼 Wartość netto — podgląd")
    nw_items_dash = db.get_net_worth_items()
    other_assets_dash = sum(
        i["current_value"] for i in nw_items_dash if i["item_type"] == "Aktywo"
    )
    liabilities_dash = sum(
        i["current_value"] for i in nw_items_dash if i["item_type"] == "Zobowiązanie"
    )
    total_assets_dash = total_value + other_assets_dash
    net_worth_dash = total_assets_dash - liabilities_dash

    n1, n2, n3, n4 = st.columns(4)
    n1.metric("Wartość netto", h.fmt_money(net_worth_dash))
    n2.metric("Portfel inwestycyjny", h.fmt_money(total_value))
    n3.metric("Pozostałe aktywa", h.fmt_money(other_assets_dash))
    n4.metric("Zobowiązania", f"-{liabilities_dash:,.0f} zł".replace(",", " "))
    st.caption("Pełna historia, wykresy i szczegółowy rozkład — w zakładce 💼 Wartość netto.")

    st.divider()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Łączna wartość portfela inwestycyjnego", h.fmt_money(total_value))
    c2.metric("Łączny wkład", h.fmt_money(total_contribution))
    c3.metric("Łączny zysk", h.fmt_money(total_gain))
    c4.metric("Zysk %", f"{total_gain_pct:.2f}%")

    # ---- Month-over-month change and CAGR (needs at least 2 History entries) ----
    if len(history) >= 2:
        hist_sorted = sorted(history, key=lambda r: r["entry_date"])
        prev_entry, last_entry = hist_sorted[-2], hist_sorted[-1]

        mom_change = last_entry["total_value"] - prev_entry["total_value"]
        mom_pct = (mom_change / prev_entry["total_value"] * 100) if prev_entry["total_value"] else 0.0

        first_entry = hist_sorted[0]
        days_elapsed = (
            date.fromisoformat(last_entry["entry_date"]) - date.fromisoformat(first_entry["entry_date"])
        ).days
        years_elapsed = days_elapsed / 365.25

        cagr = None
        if years_elapsed > 0 and first_entry["total_value"] > 0:
            cagr = ((last_entry["total_value"] / first_entry["total_value"]) ** (1 / years_elapsed) - 1) * 100

        d1, d2, d3, d4 = st.columns(4)
        d1.metric(
            "Zmiana m/m (wartość)",
            f"{mom_change:+,.0f} zł".replace(",", " "),
            delta=f"{mom_change:+,.0f} zł".replace(",", " "),
        )
        d2.metric("Zmiana m/m (%)", f"{mom_pct:+.2f}%", delta=f"{mom_pct:+.2f}%")
        if cagr is not None:
            d3.metric("CAGR (od pierwszego wpisu)", f"{cagr:+.2f}%")
        else:
            d3.metric("CAGR (od pierwszego wpisu)", "—")
        # d4 is deliberately left empty — keeps the 4-column grid aligned with the row above
        st.caption(
            "CAGR to uproszczona roczna stopa wzrostu wartości portfela inwestycyjnego od pierwszego do "
            "ostatniego wpisu w Historii — nie uwzględnia momentów dopłacania środków "
            "(to dokładniejsza metryka typu XIRR, którą można dodać później)."
        )
    else:
        st.info(
            "Zmiana m/m i CAGR pojawią się, gdy będziesz mieć co najmniej 2 wpisy w zakładce 🗓️ Historia."
        )

    st.divider()

    col_left, col_right = st.columns([3, 2])

    with col_left:
        st.subheader("Wartość portfela inwestycyjnego w czasie")
        if history:
            hdf = pd.DataFrame(history)
            hdf["entry_date"] = pd.to_datetime(hdf["entry_date"])
            hdf = hdf.sort_values("entry_date")
            hdf["gain"] = hdf["total_value"] - hdf["total_contribution"]

            # Gain-area color depends on the current result (latest entry)
            latest_gain = hdf["gain"].iloc[-1]
            gain_line_color = "#2E7D32" if latest_gain >= 0 else "#C62828"
            gain_fill_color = "rgba(46,125,50,0.35)" if latest_gain >= 0 else "rgba(198,40,40,0.35)"

            fig = go.Figure()
            # Layer 1 (base): amount invested (contribution)
            fig.add_trace(
                go.Scatter(
                    x=hdf["entry_date"], y=hdf["total_contribution"],
                    mode="lines+markers", name="Kwota zainwestowana (wkład)",
                    line=dict(color="#9E9E9E", width=2),
                    fill="tozeroy", fillcolor="rgba(158,158,158,0.30)",
                    stackgroup="one",
                    hovertemplate="Wkład: %{y:,.0f} zł<extra></extra>",
                )
            )
            # Layer 2 (stacked on top): gain — together with layer 1 gives the total portfolio value
            fig.add_trace(
                go.Scatter(
                    x=hdf["entry_date"], y=hdf["gain"],
                    mode="lines+markers", name="Zysk",
                    line=dict(color=gain_line_color, width=2),
                    fill="tonexty", fillcolor=gain_fill_color,
                    stackgroup="one",
                    customdata=hdf["total_value"],
                    hovertemplate="Zysk: %{y:,.0f} zł<br>Wartość razem: %{customdata:,.0f} zł<extra></extra>",
                )
            )
            fig.update_layout(
                height=460,
                margin=dict(l=10, r=10, t=50, b=10),
                yaxis_title="zł",
                hovermode="x unified",
                # Legend BELOW the chart (under the zoom slider) so it doesn't collide
                # with the range buttons (6m/1y/3y) sitting above the chart.
                legend=dict(orientation="h", yanchor="top", y=-0.28, xanchor="center", x=0.5),
                xaxis=h.zoom_xaxis_config(),
            )
            st.plotly_chart(fig, width='stretch')
            st.caption("Przeciągnij suwak pod wykresem albo użyj przycisków zakresu, żeby przybliżyć wybrany okres.")
        else:
            st.info("Brak jeszcze wpisów w Historii. Dodaj pierwszy wpis w zakładce 🗓️ Historia.")

    with col_right:
        st.subheader("Skład wg kategorii")
        if not df.empty and total_value > 0:
            by_cat = df.groupby("category", as_index=False)["current_value"].sum()
            h.pie_grouped(by_cat, "current_value", "category", "", CATEGORY_COLOR_MAP)
        else:
            st.info("Dodaj pozycje w zakładce 📋 Inwestycje, żeby zobaczyć skład.")

    with col_right:
        st.subheader("Skład wg elementu")
        if not df.empty and total_value > 0:
            by_element = df.groupby("name", as_index=False)["current_value"].sum()
            h.pie_grouped(by_element, "current_value", "name", "", ELEMENT_COLOR_MAP)
        else:
            st.info("Dodaj pozycje w zakładce 📋 Inwestycje, żeby zobaczyć skład.")