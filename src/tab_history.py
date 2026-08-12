"""
History tab — monthly portfolio entries, position breakdown and gain over time.
"""

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db
import helpers as h


def render(CATEGORY_COLOR_MAP: dict, ELEMENT_COLOR_MAP: dict):
    st.subheader("Wpis miesięczny")
    st.caption(
        "Na początku każdego miesiąca zapisz aktualny stan portfela inwestycyjnego. "
        "To zasila wykres na Dashboardzie."
    )

    df = h.compute_positions_df()
    total_value, total_contribution, total_gain, total_gain_pct = h.totals_from_df(df)

    col1, col2 = st.columns([1, 2])
    with col1:
        entry_date = st.date_input("Data wpisu", value=date.today(), key="hist_entry_date")
        st.metric("Wartość z tabeli Inwestycje", h.fmt_money(total_value))
        st.metric("Wkład z tabeli Inwestycje", h.fmt_money(total_contribution))
        if st.button("➕ Zapisz obecny stan portfela inwestycyjnego jako wpis", type="primary", key="save_hist_current"):
            # Save both the aggregate totals (for the value-over-time chart) and
            # a full per-position breakdown (for the bar chart and gain-over-time chart).
            db.upsert_history_entry(entry_date.isoformat(), total_value, total_contribution)
            snapshot_items = [
                {
                    "category": r["category"], "name": r["name"],
                    "value": r["current_value"], "contribution": r["contribution"],
                }
                for r in df.to_dict("records")
            ]
            db.save_positions_snapshot(entry_date.isoformat(), snapshot_items)
            st.success(f"Zapisano wpis na {entry_date.isoformat()} (razem ze szczegółowym składem).")
            st.rerun()

    with col2:
        st.markdown("**Albo wpisz wartości ręcznie** (np. uzupełniając dane z przeszłości):")
        with st.form("manual_entry"):
            m_date = st.date_input("Data", value=date.today(), key="manual_date")
            m_value = st.number_input("Wartość portfela inwestycyjnego [zł]", min_value=0.0, step=100.0, key="hist_manual_value")
            m_contribution = st.number_input("Wkład [zł]", min_value=0.0, step=100.0, key="hist_manual_contribution")
            submitted = st.form_submit_button("Zapisz ręczny wpis")
            if submitted:
                db.upsert_history_entry(m_date.isoformat(), m_value, m_contribution)
                st.success(f"Zapisano wpis na {m_date.isoformat()}.")
                st.rerun()

    with st.expander("📝 Albo rozpisz szczegółowo pozycje portfela inwestycyjnego z danego okresu"):
        st.caption(
            "Jeśli chcesz mieć wykres słupkowy „Rozkład portfela inwestycyjnego w danym miesiącu” (poniżej) "
            "też dla przeszłych dat, a nie tylko dla „obecnego stanu” — wypełnij tu pełną listę "
            "pozycji tak, jak wyglądały w wybranym miesiącu."
        )
        detail_date_p = st.date_input("Miesiąc do rozpisania", value=date.today(), key="pos_detail_date")
        detail_date_p_iso = detail_date_p.isoformat()

        existing_pos_snapshot = db.get_positions_snapshot(detail_date_p_iso)
        if existing_pos_snapshot:
            detail_pos_df = pd.DataFrame(existing_pos_snapshot)[["category", "name", "contribution", "value"]]
            st.caption(f"Wczytano istniejący zapis dla {detail_date_p_iso} — możesz go poprawić.")
        else:
            # Starting point: the current list of positions from the Portfolio tab,
            # to be edited down to whatever the values actually were back then.
            detail_pos_df = pd.DataFrame(
                [
                    {
                        "category": r["category"], "name": r["name"],
                        "contribution": r["contribution"], "value": r["current_value"],
                    }
                    for r in df.to_dict("records")
                ]
            )

        detail_pos_edited = st.data_editor(
            detail_pos_df,
            num_rows="dynamic",
            width='stretch',
            column_config={
                "category": st.column_config.TextColumn("Kategoria", required=True),
                "name": st.column_config.TextColumn("Element", required=True),
                "contribution": st.column_config.NumberColumn("Wkład [zł]", format="%.2f", min_value=0.0),
                "value": st.column_config.NumberColumn("Wartość [zł]", format="%.2f", min_value=0.0),
            },
            key=f"pos_detail_editor_{detail_date_p_iso}",
        )

        if st.button("💾 Zapisz szczegółowy rozkład portfela inwestycyjnego dla tej daty", key="save_pos_detail"):
            items_p = []
            for r in detail_pos_edited.to_dict("records"):
                name = (r.get("name") or "").strip()
                category = (r.get("category") or "").strip()
                if not name and not category:
                    continue
                items_p.append(
                    {
                        "category": category or "Bez kategorii",
                        "name": name or "Bez nazwy",
                        "value": float(r.get("value") or 0),
                        "contribution": float(r.get("contribution") or 0),
                    }
                )
            total_v = sum(it["value"] for it in items_p)
            total_c = sum(it["contribution"] for it in items_p)
            db.save_positions_snapshot(detail_date_p_iso, items_p)
            db.upsert_history_entry(detail_date_p_iso, total_v, total_c)
            st.success(f"Zapisano szczegółowy rozkład portfela inwestycyjnego dla {detail_date_p_iso}.")
            st.rerun()

    st.divider()
    st.subheader("Rozkład portfela inwestycyjnego w danym miesiącu")
    pos_snapshot_dates = db.get_positions_snapshot_dates()
    if pos_snapshot_dates:
        chosen_pos_date = st.selectbox(
            "Wybierz miesiąc (dostępne są te zapisane przyciskiem „Zapisz obecny stan”)",
            options=pos_snapshot_dates,
            key="pos_snapshot_month_select",
        )
        snap_pos_items = db.get_positions_snapshot(chosen_pos_date)
        if snap_pos_items:
            snap_pos_df = pd.DataFrame(snap_pos_items).sort_values("value")
            fig_bar_pos = go.Figure()
            bar_colors = snap_pos_df["category"].map(CATEGORY_COLOR_MAP).fillna(h.GRAY_INNE)
            fig_bar_pos.add_trace(
                go.Bar(
                    x=snap_pos_df["value"], y=snap_pos_df["name"], orientation="h",
                    marker_color=bar_colors,
                    text=snap_pos_df["value"].apply(lambda v: h.fmt_money(v)),
                    textposition="auto",
                    textfont=dict(color="white"),
                    hovertemplate="%{y}: %{text}<extra></extra>",
                    customdata=snap_pos_df["category"],
                )
            )
            fig_bar_pos.update_layout(
                height=max(320, 40 * len(snap_pos_df)),
                margin=dict(l=10, r=10, t=10, b=10),
                xaxis_title="zł",
                showlegend=False,
            )
            st.plotly_chart(fig_bar_pos, width='stretch')
        else:
            st.info("Brak szczegółowego składu dla tej daty.")
    else:
        st.info(
            "Szczegółowy rozkład pojawi się tutaj po pierwszym zapisaniu „obecnego stanu” "
            "(ręczne wpisy historyczne mają tylko sumy, bez rozbicia na pozycje)."
        )

    st.divider()
    st.subheader("Zysk poszczególnych pozycji w czasie")
    all_snapshots = db.get_all_positions_snapshots()
    if all_snapshots:
        snap_hist_df = pd.DataFrame(all_snapshots)
        snap_hist_df["entry_date"] = pd.to_datetime(snap_hist_df["entry_date"])
        available_names = sorted(snap_hist_df["name"].unique())
        chosen_names = st.multiselect(
            "Wybierz pozycje do porównania", options=available_names,
            default=available_names[: min(3, len(available_names))],
            key="gain_history_names",
        )
        metric_choice = st.radio(
            "Pokaż jako", options=["Zysk %", "Zysk zł"], horizontal=True, key="gain_history_metric"
        )
        if chosen_names:
            fig_gain_hist = go.Figure()
            for nm in chosen_names:
                el_df = snap_hist_df[snap_hist_df["name"] == nm].sort_values("entry_date")
                el_df = el_df[el_df["contribution"] > 0]  # can't compute % gain without a contribution
                if el_df.empty:
                    continue
                gain_pln = el_df["value"] - el_df["contribution"]
                gain_pct = gain_pln / el_df["contribution"] * 100
                y_vals = gain_pct if metric_choice == "Zysk %" else gain_pln
                fig_gain_hist.add_trace(
                    go.Scatter(
                        x=el_df["entry_date"], y=y_vals, mode="lines+markers", name=nm,
                        line=dict(color=ELEMENT_COLOR_MAP.get(nm, h.GRAY_INNE), width=2),
                    )
                )
            fig_gain_hist.update_layout(
                height=420,
                margin=dict(l=10, r=10, t=30, b=80),
                yaxis_title="%" if metric_choice == "Zysk %" else "zł",
                hovermode="x unified",
                legend=dict(orientation="h", yanchor="top", y=-0.2, xanchor="center", x=0.5),
            )
            st.plotly_chart(fig_gain_hist, width='stretch')
            st.caption(
                "Pozycje bez zapisanego wkładu w danym miesiącu (np. snapshoty sprzed tej "
                "funkcji) są pomijane na wykresie dla tego miesiąca."
            )
        else:
            st.info("Wybierz co najmniej jedną pozycję powyżej.")
    else:
        st.info(
            "Ten wykres pojawi się, gdy zapiszesz „obecny stan” portfela inwestycyjnego co najmniej dwa razy "
            "w różnych miesiącach."
        )

    st.divider()
    st.subheader("Wszystkie wpisy")
    history = db.get_history()
    if history:
        hdf = pd.DataFrame(history)
        hdf["gain"] = hdf["total_value"] - hdf["total_contribution"]
        hdf["gain_pct"] = hdf.apply(
            lambda r: (r["gain"] / r["total_contribution"] * 100) if r["total_contribution"] else 0.0,
            axis=1,
        )
        display_df = hdf[["id", "entry_date", "total_value", "total_contribution", "gain", "gain_pct"]]
        display_df.columns = ["ID", "Data", "Wartość [zł]", "Wkład [zł]", "Zysk [zł]", "Zysk [%]"]
        st.dataframe(
            display_df.style.format(
                {"Wartość [zł]": "{:,.0f}", "Wkład [zł]": "{:,.0f}",
                 "Zysk [zł]": "{:,.0f}", "Zysk [%]": "{:.2f}%"}
            ),
            width='stretch', hide_index=True,
        )

        del_id = st.selectbox(
            "Usuń wpis (wybierz ID)", options=[None] + display_df["ID"].tolist(), key="del_hist_select"
        )
        if del_id and st.button("🗑️ Usuń wybrany wpis", key="del_hist_button"):
            db.delete_history_entry(del_id)
            st.success("Usunięto.")
            st.rerun()

        with st.expander("🔧 Uporządkowanie ID (opcjonalne)"):
            st.caption(
                "Po usuwaniu wpisów (np. testowych) numery ID mogą mieć luki — to nie wpływa "
                "na dane ani na wykresy, ale jeśli wolisz czyste liczenie od 1, kliknij poniżej. "
                "Wpisy zostaną przenumerowane w kolejności dat."
            )
            if st.button("Przenumeruj ID od 1", key="reset_hist_ids"):
                db.reset_history_ids()
                st.success("Gotowe — ID przenumerowane.")
                st.rerun()
    else:
        st.info("Brak wpisów historycznych.")