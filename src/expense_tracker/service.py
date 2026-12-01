"""Service layer: business rules and validation. Knows nothing about MCP or SQL.

Inputs come from an LLM, so nothing is trusted: amounts, dates, categories and
group_by are all validated here. Errors are raised as ValueError with a message
the model can read and use to fix its next call.
"""

from datetime import date as Date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from .repository import SQLiteExpenseRepository

CATEGORIES = [
    "food", "groceries", "transport", "rent", "utilities", "shopping",
    "entertainment", "health", "education", "travel", "bills", "other",
]
GROUP_BY = ("category", "month", "day")


class ExpenseService:
    def __init__(self, repo: SQLiteExpenseRepository, currency: str = "INR"):
        self.repo = repo
        self.currency = currency

    # ---------- public operations ----------
    def add(self, user_id: str, amount: float | str, category: str,
            date: str | None = None, note: str | None = None) -> dict[str, Any]:
        row = self.repo.add(
            user_id,
            self._to_minor(amount),
            self._category(category),
            self._date(date) if date else Date.today().isoformat(),
            self._note(note),
        )
        return self._present(row)

    def list_expenses(self, user_id: str, start_date: str | None = None, end_date: str | None = None,
             category: str | None = None) -> dict[str, Any]:
        start, end = self._range(start_date, end_date)
        rows = self.repo.list_expenses(user_id, start, end, self._category(category) if category else None)
        items = [self._present(r) for r in rows]
        total = sum(r["amount_minor"] for r in rows)
        return {"currency": self.currency, "count": len(items),
                "total": self._from_minor(total), "expenses": items}

    def summarize(self, user_id: str, start_date: str, end_date: str,
                  group_by: str = "category") -> dict[str, Any]:
        if group_by not in GROUP_BY:
            raise ValueError(f"group_by must be one of {list(GROUP_BY)}, got '{group_by}'.")
        start, end = self._range(start_date, end_date)
        rows = self.repo.summarize(user_id, start, end, group_by)
        grand = sum(r["total_minor"] for r in rows)
        return {
            "currency": self.currency, "start_date": start, "end_date": end, "group_by": group_by,
            "grand_total": self._from_minor(grand),
            "groups": [{group_by: r["grp"], "total": self._from_minor(r["total_minor"]), "count": r["count"]}
                       for r in rows],
        }

    def update(self, user_id: str, expense_id: int, amount: float | str | None = None,
               category: str | None = None, date: str | None = None,
               note: str | None = None) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if amount is not None:
            fields["amount_minor"] = self._to_minor(amount)
        if category is not None:
            fields["category"] = self._category(category)
        if date is not None:
            fields["date"] = self._date(date)
        if note is not None:
            fields["note"] = self._note(note)
        if not fields:
            raise ValueError("Nothing to update: provide at least one of amount, category, date, note.")
        row = self.repo.update(user_id, expense_id, fields)
        if row is None:
            raise ValueError(f"Expense {expense_id} not found.")
        return self._present(row)

    def delete(self, user_id: str, expense_id: int) -> dict[str, Any]:
        if not self.repo.delete(user_id, expense_id):
            raise ValueError(f"Expense {expense_id} not found.")
        return {"deleted": True, "id": expense_id}

    # ---------- validation helpers ----------
    @staticmethod
    def _to_minor(amount: float | str) -> int:
        # str() first so 0.1 becomes Decimal("0.1"), not 0.1000000000000000055...
        try:
            value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except (InvalidOperation, ValueError):
            raise ValueError(f"Invalid amount '{amount}'. Use a positive number like 250 or 99.50.")
        if value <= 0:
            raise ValueError("Amount must be greater than 0.")
        if value > Decimal("10000000"):
            raise ValueError("Amount is unrealistically large (max 1,00,00,000).")
        return int(value * 100)

    @staticmethod
    def _from_minor(minor: int) -> float:
        return float(Decimal(minor) / 100)

    @staticmethod
    def _category(category: str) -> str:
        c = category.strip().lower()
        if c not in CATEGORIES:
            raise ValueError(f"Unknown category '{category}'. Allowed: {', '.join(CATEGORIES)}.")
        return c

    @staticmethod
    def _date(value: str) -> str:
        try:
            return Date.fromisoformat(value.strip()).isoformat()
        except ValueError:
            raise ValueError(f"Invalid date '{value}'. Use YYYY-MM-DD.")

    def _range(self, start: str | None, end: str | None) -> tuple[str | None, str | None]:
        s = self._date(start) if start else None
        e = self._date(end) if end else None
        if s and e and s > e:
            raise ValueError(f"start_date {s} is after end_date {e}.")
        return s, e

    @staticmethod
    def _note(note: str | None) -> str | None:
        if note is None:
            return None
        note = note.strip()
        if len(note) > 500:
            raise ValueError("Note too long (max 500 characters).")
        return note or None

    def _present(self, row: dict[str, Any]) -> dict[str, Any]:
        return {"id": row["id"], "amount": self._from_minor(row["amount_minor"]), "currency": self.currency,
                "category": row["category"], "date": row["date"], "note": row["note"]}
