"""
Portfolio tab — editing positions, model targets, rebalancing recommendations.
"""

import pandas as pd
import streamlit as st

import db
import helpers as h


def render(ELEMENT_COLOR_MAP: dict):
    st.subheader("Pozycje w portfelu inwestycyjnym")
    st.caption(
        "Dodawaj, edytuj i usuwaj wiersze bezpośrednio w tabeli. "
        "Zysk, zysk % i udział % liczą się automatycznie."
    )

    raw_rows = db.get_positions()
    base_df = pd.DataFrame(raw_rows) if raw_rows else pd.DataFrame(
        columns=["category", "name", "contribution", "current_value", "target_pct"]
    )
    edit_df = (
        base_df[["category", "name", "contribution", "current_value", "target_pct"]].copy()
        if not base_df.empty else base_df
    )

    edited = st.data_editor(
        edit_df,
        num_rows="dynamic",
        width='stretch',
        column_config={
            "category": st.column_config.TextColumn("Kategoria", required=True),
            "name": st.column_config.TextColumn("Element", required=True),
            "contribution": st.column_config.NumberColumn("Wkład [zł]", format="%.2f", min_value=0.0),
            "current_value": st.column_config.NumberColumn("Wartość aktualna [zł]", format="%.2f", min_value=0.0),
            "target_pct": st.column_config.NumberColumn(
                "Cel modelowy [%]", format="%.1f%%", min_value=0.0, max_value=100.0,
                help="Docelowy % tego elementu w całym portfelu inwestycyjnym. Suma wszystkich celów powinna dać 100%.",
            ),
        },
        key="positions_editor",
    )

    # Model targets should add up to 100% across all positions, otherwise the
    # buy/sell recommendations below would be based on an inconsistent baseline.
    target_sum = float(edited["target_pct"].fillna(0).sum()) if not edited.empty else 0.0
    if not edited.empty and abs(target_sum - 100) > 0.5:
        st.warning(
            f"Suma celów modelowych wynosi {target_sum:.1f}%, a powinna dać 100% — "
            "rekomendacje dokup/sprzedaż będą nieprecyzyjne, dopóki się to nie zgadza."
        )

    # Live preview: recalculated straight from the (not-yet-saved) editor
    # contents, so gain updates instantly as the user types, before saving.
    if not edited.empty:
        st.caption("Zysk poszczególnych pozycji (podgląd na bieżąco, jeszcze przed zapisaniem):")
        live = edited.copy()
        live["contribution"] = pd.to_numeric(live["contribution"], errors="coerce").fillna(0)
        live["current_value"] = pd.to_numeric(live["current_value"], errors="coerce").fillna(0)
        live["zysk_zł"] = live["current_value"] - live["contribution"]
        live["zysk_%"] = live.apply(
            lambda r: (r["zysk_zł"] / r["contribution"] * 100) if r["contribution"] else 0.0, axis=1
        )
        display_live = live[["category", "name", "contribution", "current_value", "zysk_zł", "zysk_%"]].copy()
        display_live.columns = ["Kategoria", "Element", "Wkład [zł]", "Wartość [zł]", "Zysk [zł]", "Zysk [%]"]

        def _color_gain(val):
            if isinstance(val, (int, float)):
                if val > 0:
                    return "color: #2E7D32; font-weight: 600"
                if val < 0:
                    return "color: #C62828; font-weight: 600"
            return ""

        styled_live = display_live.style.format(
            {"Wkład [zł]": "{:.2f}", "Wartość [zł]": "{:.2f}",
             "Zysk [zł]": "{:+.2f}", "Zysk [%]": "{:+.2f}%"}
        )
        styled_live = h.style_map_compat(styled_live, _color_gain, ["Zysk [zł]", "Zysk [%]"])
        st.dataframe(styled_live, width='stretch', hide_index=True)

    if st.button("💾 Zapisz zmiany w portfelu inwestycyjnym", type="primary", key="save_positions"):
        db.replace_positions(edited.to_dict("records"))
        st.success("Zapisano.")
        st.rerun()

    st.divider()
    st.subheader("Podsumowanie wg kategorii")
    df = h.compute_positions_df()
    if not df.empty:
        summary = df.groupby("category", as_index=False).agg(
            wartość_zł=("current_value", "sum"),
            wkład_zł=("contribution", "sum"),
        )
        summary["zysk_zł"] = summary["wartość_zł"] - summary["wkład_zł"]
        summary["zysk_%"] = summary.apply(
            lambda r: (r["zysk_zł"] / r["wkład_zł"] * 100) if r["wkład_zł"] else 0.0, axis=1
        )
        total_v = summary["wartość_zł"].sum()
        summary["udział_%"] = summary["wartość_zł"] / total_v * 100 if total_v else 0.0
        st.dataframe(
            summary.style.format(
                {"wartość_zł": "{:,.0f}", "wkład_zł": "{:,.0f}", "zysk_zł": "{:,.0f}",
                 "zysk_%": "{:.2f}%", "udział_%": "{:.1f}%"}
            ),
            width='stretch', hide_index=True,
        )
    else:
        st.info("Brak pozycji — dodaj pierwszą w tabeli powyżej.")

    st.divider()
    st.subheader("🎯 Rekomendacje: co dokupić / sprzedać")
    st.caption(
        "Na podstawie różnicy między celem modelowym a faktyczną wartością każdego elementu."
    )
    if not df.empty and df["target_pct"].sum() > 0:
        reco = df[["category", "name", "target_pct", "share_pct", "target_value", "current_value", "diff_pln", "suggestion"]].copy()
        # Sort by |difference| descending, so the position furthest off-target appears first.
        reco = reco.reindex(reco["diff_pln"].abs().sort_values(ascending=False).index)
        reco.columns = ["Kategoria", "Element", "Cel %", "Faktyczny %", "Wartość modelowa", "Wartość faktyczna", "Różnica [zł]", "Sugestia"]

        def _highlight_suggestion(val):
            if val == "Dokup":
                return "color: #2E7D32; font-weight: 600"
            if val == "Sprzedaj":
                return "color: #C62828; font-weight: 600"
            return ""

        styled = reco.style.format(
            {"Cel %": "{:.1f}%", "Faktyczny %": "{:.1f}%", "Wartość modelowa": "{:,.0f}",
             "Wartość faktyczna": "{:,.0f}", "Różnica [zł]": "{:+,.0f}"}
        )
        styled = h.style_map_compat(styled, _highlight_suggestion, ["Sugestia"])

        st.dataframe(styled, width='stretch', hide_index=True)

        st.markdown("&nbsp;")

        pie_col1, pie_col2 = st.columns(2)
        with pie_col1:
            h.pie_grouped(df, "target_value", "name", "Skład modelowy (cel)", ELEMENT_COLOR_MAP)
        with pie_col2:
            h.pie_grouped(df, "current_value", "name", "Skład faktyczny (obecnie)", ELEMENT_COLOR_MAP)
    else:
        st.info(
            "Ustaw cele modelowe [%] w tabeli powyżej (kolumna „Cel modelowy [%]”), "
            "żeby zobaczyć tutaj rekomendacje."
        )