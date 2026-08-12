"""
Data access layer — local SQLite database.
All data is kept in a single portfel.db file next to this script.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "test.db"


def _num(val, default: float = 0.0) -> float:
    """Safe conversion to float — guards against None, NaN, and empty strings.
    A plain `float(x or 0)` does NOT catch NaN (because bool(nan) == True in
    Python), so an empty cell in an editable table could silently end up in
    the database as NaN and break sums on charts with no error at all."""
    if val is None:
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    return default if f != f else f  # f != f is only true for NaN


@contextmanager
def get_conn():
    """Opens a SQLite connection with dict-like row access, commits on
    success and always closes the connection — use as `with get_conn() as conn:`."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Creates all tables if they don't exist yet, and applies lightweight
    migrations (ALTER TABLE ... ADD COLUMN) for columns added in later
    versions of the app, so existing databases keep working after an update."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                name TEXT NOT NULL,
                contribution REAL NOT NULL DEFAULT 0,
                current_value REAL NOT NULL DEFAULT 0,
                target_pct REAL NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL UNIQUE,
                total_value REAL NOT NULL,
                total_contribution REAL NOT NULL
            )
            """
        )
        # Migration: the app may have been run before the target_pct column existed.
        existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(positions)")}
        if "target_pct" not in existing_cols:
            conn.execute("ALTER TABLE positions ADD COLUMN target_pct REAL NOT NULL DEFAULT 0")

        # Detailed portfolio breakdown (per position) for a given date — feeds
        # the "Portfolio breakdown for a given month" bar chart on the History tab.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS positions_snapshot_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                category TEXT NOT NULL,
                name TEXT NOT NULL,
                value REAL NOT NULL,
                contribution REAL NOT NULL DEFAULT 0
            )
            """
        )
        # Migration: the app may have been run before the contribution column existed.
        snap_cols = {row["name"] for row in conn.execute("PRAGMA table_info(positions_snapshot_items)")}
        if "contribution" not in snap_cols:
            conn.execute(
                "ALTER TABLE positions_snapshot_items ADD COLUMN contribution REAL NOT NULL DEFAULT 0"
            )

        # ---- Net worth: remaining assets/liabilities (outside the investment portfolio) ----
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS net_worth_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_type TEXT NOT NULL CHECK (item_type IN ('Aktywo', 'Zobowiązanie')),
                name TEXT NOT NULL,
                current_value REAL NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS net_worth_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL UNIQUE,
                total_assets REAL NOT NULL,
                total_liabilities REAL NOT NULL
            )
            """
        )
        # Detailed breakdown (per item) for a given date — feeds the "breakdown
        # for a given month" bar chart. Only populated when saving the "current
        # state" (manual historical entries only have totals, no breakdown).
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS net_worth_snapshot_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                item_type TEXT NOT NULL,
                name TEXT NOT NULL,
                value REAL NOT NULL
            )
            """
        )


# ---------- Portfolio positions ----------

def get_positions():
    """Returns all portfolio positions, ordered for display (sort_order, then id)."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM positions ORDER BY sort_order, id"
        ).fetchall()
        return [dict(r) for r in rows]


def replace_positions(rows):
    """Overwrites the entire positions table (used after editing in data_editor)."""
    with get_conn() as conn:
        conn.execute("DELETE FROM positions")
        for i, r in enumerate(rows):
            name = (r.get("name") or "").strip()
            category = (r.get("category") or "").strip()
            if not name and not category:
                continue  # skip blank rows
            conn.execute(
                """INSERT INTO positions (category, name, contribution, current_value, target_pct, sort_order)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    category or "Bez kategorii",
                    name or "Bez nazwy",
                    _num(r.get("contribution")),
                    _num(r.get("current_value")),
                    _num(r.get("target_pct")),
                    i,
                ),
            )


def get_categories():
    """Returns the distinct list of categories currently used across positions."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT category FROM positions ORDER BY category"
        ).fetchall()
        return [r["category"] for r in rows]


# ---------- History (monthly entries) ----------

def get_history():
    """Returns all portfolio history entries, oldest first."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM history ORDER BY entry_date"
        ).fetchall()
        return [dict(r) for r in rows]


def upsert_history_entry(entry_date: str, total_value: float, total_contribution: float):
    """Inserts a new history entry, or overwrites the existing one for the
    same date (one entry per calendar date, enforced by the UNIQUE constraint)."""
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO history (entry_date, total_value, total_contribution)
               VALUES (?, ?, ?)
               ON CONFLICT(entry_date) DO UPDATE SET
                 total_value = excluded.total_value,
                 total_contribution = excluded.total_contribution""",
            (entry_date, _num(total_value), _num(total_contribution)),
        )


def delete_history_entry(entry_id: int):
    """Deletes a history entry and cascades to remove its associated
    positions snapshot (if any), keeping the two tables in sync."""
    with get_conn() as conn:
        row = conn.execute("SELECT entry_date FROM history WHERE id = ?", (entry_id,)).fetchone()
        conn.execute("DELETE FROM history WHERE id = ?", (entry_id,))
        if row:
            conn.execute(
                "DELETE FROM positions_snapshot_items WHERE entry_date = ?", (row["entry_date"],)
            )


def save_positions_snapshot(entry_date: str, items: list):
    """Saves a detailed portfolio breakdown (per position) for a given date —
    overwrites any previous snapshot for the same day, if one existed.
    items = [{'category', 'name', 'value', 'contribution' (optional)}, ...]."""
    with get_conn() as conn:
        conn.execute("DELETE FROM positions_snapshot_items WHERE entry_date = ?", (entry_date,))
        for it in items:
            conn.execute(
                """INSERT INTO positions_snapshot_items (entry_date, category, name, value, contribution)
                   VALUES (?, ?, ?, ?, ?)""",
                (entry_date, it["category"], it["name"], _num(it["value"]), _num(it.get("contribution"))),
            )


def get_positions_snapshot(entry_date: str):
    """Returns the detailed position breakdown for one specific date, largest first."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM positions_snapshot_items WHERE entry_date = ? ORDER BY value DESC",
            (entry_date,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_positions_snapshot_dates():
    """Dates for which we have a detailed portfolio breakdown — used to
    populate the month selector."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT entry_date FROM positions_snapshot_items ORDER BY entry_date DESC"
        ).fetchall()
        return [r["entry_date"] for r in rows]


def get_all_positions_snapshots():
    """The full snapshot history for every position across every saved date —
    used for the 'how did this investment perform over time' chart."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM positions_snapshot_items ORDER BY entry_date"
        ).fetchall()
        return [dict(r) for r in rows]


def reset_history_ids():
    """Renumbers History entry IDs starting from 1, in date order.
    Purely cosmetic — closes gaps left behind by adding/deleting test entries."""
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM history ORDER BY entry_date").fetchall()
        conn.execute("DELETE FROM history")
        try:
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'history'")
        except sqlite3.OperationalError:
            pass  # sqlite_sequence doesn't exist if AUTOINCREMENT was never used
        for r in rows:
            conn.execute(
                """INSERT INTO history (entry_date, total_value, total_contribution)
                   VALUES (?, ?, ?)""",
                (r["entry_date"], r["total_value"], r["total_contribution"]),
            )


def seed_example_if_empty():
    """On first run, inserts example data so the app isn't empty out of the box."""
    with get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM positions").fetchone()["c"]
        if count == 0:
            conn.execute(
                """INSERT INTO positions (category, name, contribution, current_value, target_pct, sort_order)
                   VALUES ('Poduszka bezpieczeństwa', 'Konto oszczędnościowe', 4874, 5000, 50, 0)"""
            )
            conn.execute(
                """INSERT INTO positions (category, name, contribution, current_value, target_pct, sort_order)
                   VALUES ('Długoterminowy', 'Akcje Spółek Rozwiniętych (S&P500)', 9900, 10000, 50, 1)"""
            )


# ---------- Net worth: remaining assets/liabilities ----------

def get_net_worth_items():
    """Returns all non-investment assets/liabilities (e.g. car, mortgage)."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM net_worth_items ORDER BY sort_order, id"
        ).fetchall()
        return [dict(r) for r in rows]


def replace_net_worth_items(rows):
    """Overwrites the entire remaining-assets/liabilities table (after editing in data_editor)."""
    with get_conn() as conn:
        conn.execute("DELETE FROM net_worth_items")
        for i, r in enumerate(rows):
            name = (r.get("name") or "").strip()
            item_type = r.get("item_type") or "Aktywo"
            if not name:
                continue  # skip blank rows
            if item_type not in ("Aktywo", "Zobowiązanie"):
                item_type = "Aktywo"
            conn.execute(
                """INSERT INTO net_worth_items (item_type, name, current_value, sort_order)
                   VALUES (?, ?, ?, ?)""",
                (item_type, name, _num(r.get("current_value")), i),
            )


def get_investment_portfolio_value() -> float:
    """Total value of the investment portfolio (Portfolio tab) — automatically
    included as a single asset line item in Net worth."""
    with get_conn() as conn:
        row = conn.execute("SELECT COALESCE(SUM(current_value), 0) AS v FROM positions").fetchone()
        return float(row["v"])


# ---------- Net worth: monthly history entries ----------

def get_net_worth_history():
    """Returns all net worth history entries, oldest first."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM net_worth_history ORDER BY entry_date"
        ).fetchall()
        return [dict(r) for r in rows]


def upsert_net_worth_history_entry(entry_date: str, total_assets: float, total_liabilities: float):
    """Inserts a new net worth history entry, or overwrites the existing one
    for the same date."""
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO net_worth_history (entry_date, total_assets, total_liabilities)
               VALUES (?, ?, ?)
               ON CONFLICT(entry_date) DO UPDATE SET
                 total_assets = excluded.total_assets,
                 total_liabilities = excluded.total_liabilities""",
            (entry_date, _num(total_assets), _num(total_liabilities)),
        )


def delete_net_worth_history_entry(entry_id: int):
    """Deletes a net worth history entry and cascades to remove its
    associated snapshot (if any), keeping the two tables in sync."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT entry_date FROM net_worth_history WHERE id = ?", (entry_id,)
        ).fetchone()
        conn.execute("DELETE FROM net_worth_history WHERE id = ?", (entry_id,))
        if row:
            conn.execute(
                "DELETE FROM net_worth_snapshot_items WHERE entry_date = ?", (row["entry_date"],)
            )


def reset_net_worth_history_ids():
    """Renumbers net worth history entry IDs starting from 1, in date order."""
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM net_worth_history ORDER BY entry_date").fetchall()
        conn.execute("DELETE FROM net_worth_history")
        try:
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'net_worth_history'")
        except sqlite3.OperationalError:
            pass
        for r in rows:
            conn.execute(
                """INSERT INTO net_worth_history (entry_date, total_assets, total_liabilities)
                   VALUES (?, ?, ?)""",
                (r["entry_date"], r["total_assets"], r["total_liabilities"]),
            )


def save_net_worth_snapshot(entry_date: str, items: list):
    """Saves a detailed breakdown (per item) for a given date — overwrites
    any previous snapshot for the same day, if one existed.
    items = [{'item_type', 'name', 'value'}, ...]."""
    with get_conn() as conn:
        conn.execute("DELETE FROM net_worth_snapshot_items WHERE entry_date = ?", (entry_date,))
        for it in items:
            conn.execute(
                """INSERT INTO net_worth_snapshot_items (entry_date, item_type, name, value)
                   VALUES (?, ?, ?, ?)""",
                (entry_date, it["item_type"], it["name"], _num(it["value"])),
            )


def get_net_worth_snapshot(entry_date: str):
    """Returns the detailed item breakdown for one specific date, largest first."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM net_worth_snapshot_items WHERE entry_date = ? ORDER BY value DESC",
            (entry_date,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_net_worth_snapshot_dates():
    """Dates for which we have a detailed breakdown (not just totals) — used
    to populate the month selector."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT entry_date FROM net_worth_snapshot_items ORDER BY entry_date DESC"
        ).fetchall()
        return [r["entry_date"] for r in rows]