"""Repository layer: the ONLY code that knows about SQL / SQLite.

Swapping to Postgres later means writing another class with the same methods.
Every query is parameterized (never string-formatted) to prevent SQL injection,
and every query is scoped by user_id so the same code is safe multi-user.
"""

import sqlite3
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      TEXT    NOT NULL DEFAULT 'local',
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),  -- paise/cents, never float
    category     TEXT    NOT NULL,
    date         TEXT    NOT NULL,                           -- ISO 8601 YYYY-MM-DD
    note         TEXT,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_expenses_user_date ON expenses (user_id, date);
"""

UPDATABLE = {"amount_minor", "category", "date", "note"}


class SQLiteExpenseRepository:
    def __init__(self, db_path: Path | str):
        if str(db_path) != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def add(self, user_id: str, amount_minor: int, category: str, date: str, note: str | None) -> dict[str, Any]:
        cur = self._conn.execute(
            "INSERT INTO expenses (user_id, amount_minor, category, date, note) VALUES (?, ?, ?, ?, ?)",
            (user_id, amount_minor, category, date, note),
        )
        self._conn.commit()
        return self.get(user_id, cur.lastrowid)  # type: ignore[return-value]

    def get(self, user_id: str, expense_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id)
        ).fetchone()
        return dict(row) if row else None

    def list_expenses(
        self, user_id: str, start_date: str | None, end_date: str | None, category: str | None
    ) -> list[dict[str, Any]]:
        sql, params = self._filtered("SELECT * FROM expenses", user_id, start_date, end_date, category)
        rows = self._conn.execute(sql + " ORDER BY date DESC, id DESC", params).fetchall()
        return [dict(r) for r in rows]

    def summarize(
        self, user_id: str, start_date: str, end_date: str, group_by: str
    ) -> list[dict[str, Any]]:
        # group_by is whitelisted by the service layer; map it to a fixed SQL expression.
        group_expr = {"category": "category", "month": "substr(date, 1, 7)", "day": "date"}[group_by]
        sql, params = self._filtered(
            f"SELECT {group_expr} AS grp, SUM(amount_minor) AS total_minor, COUNT(*) AS count FROM expenses",
            user_id, start_date, end_date, None,
        )
        rows = self._conn.execute(sql + " GROUP BY grp ORDER BY total_minor DESC", params).fetchall()
        return [dict(r) for r in rows]

    def update(self, user_id: str, expense_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
        fields = {k: v for k, v in fields.items() if k in UPDATABLE}
        if fields:
            assignments = ", ".join(f"{col} = ?" for col in fields)  # column names come from whitelist
            self._conn.execute(
                f"UPDATE expenses SET {assignments} WHERE id = ? AND user_id = ?",
                (*fields.values(), expense_id, user_id),
            )
            self._conn.commit()
        return self.get(user_id, expense_id)

    def delete(self, user_id: str, expense_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id))
        self._conn.commit()
        return cur.rowcount > 0

    @staticmethod
    def _filtered(base, user_id, start_date, end_date, category):
        clauses, params = ["user_id = ?"], [user_id]
        if start_date:
            clauses.append("date >= ?"); params.append(start_date)
        if end_date:
            clauses.append("date <= ?"); params.append(end_date)
        if category:
            clauses.append("category = ?"); params.append(category)
        return f"{base} WHERE {' AND '.join(clauses)}", params
