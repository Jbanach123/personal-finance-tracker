"""
Net worth tab — remaining assets/liabilities, history, charts.
"""

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db
import helpers as h


def render():
    st.subheader("Pozostałe aktywa i zobowiązania")
    st.caption(
        "Portfel inwestycyjny (zakładka 📋 Inwestycje) wlicza się tutaj automatycznie jako "
        "jedna pozycja aktywów — nie wpisuj go ponownie. Tutaj dodajesz wszystko inne: "
        "nieruchomości, samochód, sprzęty, kredyty, karty kredytowe itd."
    )

    portfolio_value = db.get_investment_portfolio_value()

    raw_nw_items = db.get_net_worth_items()
    nw_base_df = pd.DataFrame(raw_nw_items) if raw_nw_items else pd.DataFrame(
        columns=["item_type", "name", "current_value"]
    )
    nw_edit_df = (
        nw_base_df[["item_type", "name", "current_value"]].copy()
        if not nw_base_df.empty else nw_base_df
    )

    nw_edited = st.data_editor(
        nw_edit_df,
        num_rows="dynamic",
        width='stretch',
        column_config={
            "item_type": st.column_config.SelectboxColumn(
                "Typ", options=["Aktywo", "Zobowiązanie"], required=True
            ),
            "name": st.column_config.TextColumn("Nazwa", required=True),
            "current_value": st.column_config.NumberColumn(
                "Wartość [zł]", format="%.2f", min_value=0.0,
                help=(
                    "Dla zobowiązań wpisz kwotę dodatnią (np. saldo kredytu 50000) — "
                    "appka sama odejmie ją od aktywów."
                ),
            ),
        },
        key="net_worth_editor",
    )

    if st.button("💾 Zapisz zmiany", type="primary", key="save_net_worth_items"):
        db.replace_net_worth_items(nw_edited.to_dict("records"))
        st.success("Zapisano.")
        st.rerun()

    # ---- Live summary (computed straight from the current editor state, before saving) ----
    nw_live = nw_edited.copy()
    if not nw_live.empty:
        nw_live["current_value"] = pd.to_numeric(nw_live["current_value"], errors="coerce").fillna(0)
        other_assets = float(nw_live.loc[nw_live["item_type"] == "Aktywo", "current_value"].sum())
        liabilities = float(nw_live.loc[nw_live["item_type"] == "Zobowiązanie", "current_value"].sum())
    else:
        other_assets = 0.0
        liabilities = 0.0

    total_assets = portfolio_value + other_assets
    net_worth = total_assets - liabilities

    st.divider()
    st.subheader("Dodaj wpis do historii")

    wpis_col1, wpis_col2 = st.columns([1, 1])
    with wpis_col1:
        st.markdown("**Zapisz obecny stan** (z tabeli powyżej)")
        m1, m2 = st.columns(2)
        m1.metric("Portfel inwestycyjny (auto)", h.fmt_money(portfolio_value))
        m2.metric("Pozostałe aktywa", h.fmt_money(other_assets))
        m3, m4 = st.columns(2)
        m3.metric("Zobowiązania", f"-{liabilities:,.0f} zł".replace(",", " "))
        m4.metric("Wartość netto", h.fmt_money(net_worth))

        entry_date_nw = st.date_input("Data wpisu", value=date.today(), key="nw_entry_date")
        if st.button("➕ Zapisz obecny stan jako wpis w historii", type="primary", key="save_nw_current"):
            db.upsert_net_worth_history_entry(entry_date_nw.isoformat(), total_assets, liabilities)
            # The investment portfolio is always included as its own asset line,
            # on top of whatever other items are in the editor above.
            snapshot_items = [{"item_type": "Aktywo", "name": "Portfel inwestycyjny", "value": portfolio_value}]
            for r in nw_live.to_dict("records"):
                name = (r.get("name") or "").strip()
                if name:
                    snapshot_items.append(
                        {"item_type": r.get("item_type") or "Aktywo", "name": name, "value": r.get("current_value") or 0}
                    )
            db.save_net_worth_snapshot(entry_date_nw.isoformat(), snapshot_items)
            st.success(f"Zapisano wpis na {entry_date_nw.isoformat()} (razem ze szczegółowym składem).")
            st.rerun()

    with wpis_col2:
        st.markdown("**Albo uzupełnij dane z przeszłości** (jak wyglądało to wcześniej)")
        st.caption(
            "Przydatne, żeby dodać historyczne miesiące, zanim zacząłeś korzystać z appki — "
            "nie musisz odtwarzać starej listy aktywów, wpisz po prostu sumy z tamtego okresu."
        )
        with st.form("manual_nw_entry"):
            hist_date = st.date_input("Data", value=date.today(), key="nw_manual_date")
            hist_assets = st.number_input(
                "Aktywa razem [zł]", min_value=0.0, step=1000.0,
                help="Portfel inwestycyjny + wszystko inne (nieruchomości, samochód itd.) na tamten dzień.",
                key="nw_manual_assets",
            )
            hist_liabilities = st.number_input(
                "Zobowiązania razem [zł]", min_value=0.0, step=1000.0,
                help="Suma kredytów, kart kredytowych itd. na tamten dzień.",
                key="nw_manual_liabilities",
            )
            submitted_nw = st.form_submit_button("Zapisz historyczny wpis")
            if submitted_nw:
                db.upsert_net_worth_history_entry(hist_date.isoformat(), hist_assets, hist_liabilities)
                st.success(f"Zapisano wpis na {hist_date.isoformat()}.")
                st.rerun()

    with st.expander("📝 Albo rozpisz szczegółowo pozycje z danego okresu"):
        st.caption(
            "Jeśli chcesz mieć wykres słupkowy „Rozkład w danym miesiącu” (poniżej) też dla "
            "przeszłych dat, a nie tylko dla „obecnego stanu” — wypełnij tu pełną listę pozycji "
            "tak, jak wyglądały w wybranym miesiącu."
        )
        detail_date = st.date_input("Miesiąc do rozpisania", value=date.today(), key="nw_detail_date")
        detail_date_iso = detail_date.isoformat()

        existing_snapshot = db.get_net_worth_snapshot(detail_date_iso)
        if existing_snapshot:
            detail_base_df = pd.DataFrame(existing_snapshot)[["item_type", "name", "value"]]
            st.caption(f"Wczytano istniejący zapis dla {detail_date_iso} — możesz go poprawić.")
        else:
            # Starting point: the current list of items, so the user isn't starting
            # from a blank table — the values still need editing down to the past period.
            detail_base_df = pd.DataFrame(
                [{"item_type": "Aktywo", "name": "Portfel inwestycyjny", "value": portfolio_value}]
                + [
                    {"item_type": r["item_type"], "name": r["name"], "value": r["current_value"]}
                    for r in raw_nw_items
                ]
            )

        detail_edited = st.data_editor(
            detail_base_df,
            num_rows="dynamic",
            width='stretch',
            column_config={
                "item_type": st.column_config.SelectboxColumn(
                    "Typ", options=["Aktywo", "Zobowiązanie"], required=True
                ),
                "name": st.column_config.TextColumn("Nazwa", required=True),
                "value": st.column_config.NumberColumn("Wartość [zł]", format="%.2f", min_value=0.0),
            },
            key=f"detail_editor_{detail_date_iso}",
        )

        if st.button("💾 Zapisz szczegółowy rozkład dla tej daty", key="save_nw_detail"):
            items = []
            for r in detail_edited.to_dict("records"):
                name = (r.get("name") or "").strip()
                if not name:
                    continue
                items.append(
                    {
                        "item_type": r.get("item_type") or "Aktywo",
                        "name": name,
                        "value": float(r.get("value") or 0),
                    }
                )
            total_a = sum(it["value"] for it in items if it["item_type"] == "Aktywo")
            total_l = sum(it["value"] for it in items if it["item_type"] == "Zobowiązanie")
            db.save_net_worth_snapshot(detail_date_iso, items)
            db.upsert_net_worth_history_entry(detail_date_iso, total_a, total_l)
            st.success(f"Zapisano szczegółowy rozkład dla {detail_date_iso}.")
            st.rerun()

    st.divider()
    st.subheader("Wartość netto w czasie")
    nw_history = db.get_net_worth_history()
    if nw_history:
        nwdf = pd.DataFrame(nw_history)
        nwdf["entry_date"] = pd.to_datetime(nwdf["entry_date"])
        nwdf = nwdf.sort_values("entry_date")
        nwdf["net_worth"] = nwdf["total_assets"] - nwdf["total_liabilities"]

        fig_nw = go.Figure()
        fig_nw.add_trace(go.Scatter(
            x=nwdf["entry_date"], y=nwdf["total_assets"], mode="lines+markers",
            name="Aktywa", line=dict(color="#2E7D32", width=2),
        ))
        fig_nw.add_trace(go.Scatter(
            x=nwdf["entry_date"], y=nwdf["total_liabilities"], mode="lines+markers",
            name="Zobowiązania", line=dict(color="#C62828", width=2),
        ))
        fig_nw.add_trace(go.Scatter(
            x=nwdf["entry_date"], y=nwdf["net_worth"], mode="lines+markers",
            name="Wartość netto", line=dict(color="#1976D2", width=3),
        ))
        fig_nw.update_layout(
            height=460, margin=dict(l=10, r=10, t=40, b=10), yaxis_title="zł",
            hovermode="x unified",
            legend=dict(orientation="h", yanchor="top", y=-0.28, xanchor="center", x=0.5),
            xaxis=h.zoom_xaxis_config(),
        )
        st.plotly_chart(fig_nw, width='stretch')
        st.caption("Przeciągnij suwak pod wykresem albo użyj przycisków zakresu, żeby przybliżyć wybrany okres.")

        if len(nwdf) >= 2:
            prev_nw = nwdf["net_worth"].iloc[-2]
            last_nw = nwdf["net_worth"].iloc[-1]
            mom_nw_change = last_nw - prev_nw
            mom_nw_pct = (mom_nw_change / prev_nw * 100) if prev_nw else 0.0
            c1, c2 = st.columns(2)
            c1.metric(
                "Zmiana m/m (wartość netto)",
                f"{mom_nw_change:+,.0f} zł".replace(",", " "),
                delta=f"{mom_nw_change:+,.0f} zł".replace(",", " "),
            )
            c2.metric("Zmiana m/m (%)", f"{mom_nw_pct:+.2f}%", delta=f"{mom_nw_pct:+.2f}%")

        st.divider()
        st.subheader("Przyrost wartości netto (wybrany rok)")
        if len(nwdf) >= 2:
            growth_df = nwdf.copy()
            growth_df["month_growth"] = growth_df["net_worth"].diff()
            growth_df["year"] = growth_df["entry_date"].dt.year

            PL_MONTHS = {1: "sty", 2: "lut", 3: "mar", 4: "kwi", 5: "maj", 6: "cze",
                         7: "lip", 8: "sie", 9: "wrz", 10: "paź", 11: "lis", 12: "gru"}
            growth_df["label"] = growth_df["entry_date"].apply(
                lambda d: f"{PL_MONTHS[d.month]} {d.year}"
            )

            year_options = sorted(growth_df["year"].unique(), reverse=True)
            selected_year = st.selectbox("Wybierz rok", options=year_options, key="nw_growth_year")

            year_df = growth_df[growth_df["year"] == selected_year].copy()
            # Cumulative growth resets to zero at the start of each selected year
            # (rather than accumulating since the very first history entry).
            year_df["cumulative"] = year_df["month_growth"].fillna(0).cumsum()

            if year_df["month_growth"].notna().any():
                fig_growth = go.Figure()
                fig_growth.add_trace(
                    go.Bar(
                        x=year_df["label"], y=year_df["month_growth"],
                        name="Przyrost wartości netto w miesiącu",
                        marker_color="#1976D2",
                        yaxis="y1",
                    )
                )
                fig_growth.add_trace(
                    go.Scatter(
                        x=year_df["label"], y=year_df["cumulative"],
                        name="Skumulowany przyrost wartości netto (od stycznia)",
                        mode="lines+markers", line=dict(color="#E91E8C", width=3),
                        yaxis="y2",
                    )
                )
                fig_growth.update_layout(
                    height=420,
                    margin=dict(l=10, r=10, t=30, b=80),
                    legend=dict(orientation="h", yanchor="top", y=-0.15, xanchor="center", x=0.5),
                    yaxis=dict(title="Przyrost w miesiącu [zł]"),
                    yaxis2=dict(title="Skumulowany przyrost [zł]", overlaying="y", side="right"),
                )
                st.plotly_chart(fig_growth, width='stretch')
                st.caption(
                    "Skumulowany przyrost liczony od stycznia wybranego roku (resetuje się co rok) — "
                    "słupek pierwszego miesiąca może porównywać się do grudnia roku poprzedniego, "
                    "jeśli masz tam dane."
                )
            else:
                st.info(f"Za mało danych, żeby policzyć przyrost dla {selected_year} r.")
        else:
            st.info("Ten wykres pojawi się, gdy będziesz mieć co najmniej 2 wpisy w historii.")

        st.divider()
        st.subheader("Rozkład w danym miesiącu")
        snapshot_dates = db.get_net_worth_snapshot_dates()
        if snapshot_dates:
            chosen_date = st.selectbox(
                "Wybierz miesiąc (dostępne są te zapisane przyciskiem „Zapisz obecny stan”)",
                options=snapshot_dates,
                key="nw_snapshot_month_select",
            )
            snap_items = db.get_net_worth_snapshot(chosen_date)
            if snap_items:
                snap_df = pd.DataFrame(snap_items)
                # Liabilities are shown as negative bars, assets as positive —
                # makes it visually obvious what pulls net worth down.
                snap_df["display_value"] = snap_df.apply(
                    lambda r: -r["value"] if r["item_type"] == "Zobowiązanie" else r["value"], axis=1
                )
                snap_df = snap_df.sort_values("display_value")
                fig_bar = go.Figure()
                colors = snap_df["item_type"].map({"Aktywo": "#1976D2", "Zobowiązanie": "#C62828"})
                fig_bar.add_trace(
                    go.Bar(
                        x=snap_df["display_value"], y=snap_df["name"], orientation="h",
                        marker_color=colors,
                        text=snap_df["value"].apply(lambda v: h.fmt_money(v)),
                        textposition="auto",
                        textfont=dict(color="white"),
                        hovertemplate="%{y}: %{text}<extra></extra>",
                    )
                )
                fig_bar.update_layout(
                    height=max(320, 40 * len(snap_df)),
                    margin=dict(l=10, r=10, t=10, b=10),
                    xaxis_title="zł (zobowiązania pokazane jako ujemne)",
                    showlegend=False,
                )
                st.plotly_chart(fig_bar, width='stretch')
            else:
                st.info("Brak szczegółowego składu dla tej daty.")
        else:
            st.info(
                "Szczegółowy rozkład pojawi się tutaj po pierwszym zapisaniu „obecnego stanu” "
                "(ręczne wpisy historyczne mają tylko sumy, bez rozbicia na pozycje)."
            )

        st.divider()
        st.subheader("Wszystkie wpisy")
        display_nw = nwdf[["id", "entry_date", "total_assets", "total_liabilities", "net_worth"]].copy()
        display_nw["entry_date"] = display_nw["entry_date"].dt.strftime("%Y-%m-%d")
        display_nw.columns = ["ID", "Data", "Aktywa [zł]", "Zobowiązania [zł]", "Wartość netto [zł]"]
        st.dataframe(
            display_nw.style.format(
                {"Aktywa [zł]": "{:,.0f}", "Zobowiązania [zł]": "{:,.0f}", "Wartość netto [zł]": "{:,.0f}"}
            ),
            width='stretch', hide_index=True,
        )

        del_nw_id = st.selectbox(
            "Usuń wpis (wybierz ID)", options=[None] + display_nw["ID"].tolist(), key="del_nw_select"
        )
        if del_nw_id and st.button("🗑️ Usuń wybrany wpis", key="del_nw_button"):
            db.delete_net_worth_history_entry(del_nw_id)
            st.success("Usunięto.")
            st.rerun()

        with st.expander("🔧 Uporządkowanie ID (opcjonalne)"):
            if st.button("Przenumeruj ID od 1", key="reset_nw_ids"):
                db.reset_net_worth_history_ids()
                st.success("Gotowe — ID przenumerowane.")
                st.rerun()
    else:
        st.info("Brak jeszcze wpisów. Kliknij „➕ Zapisz obecny stan…” powyżej, żeby dodać pierwszy.")