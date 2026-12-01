"""MCP layer: thin wrappers that expose the service as MCP tools/resources/prompts.

The docstrings and type hints ARE the tool schema the LLM sees, so they are
written as instructions to the model. No business logic lives here.
"""

import json
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

try:
    from .config import load_settings
    from .repository import SQLiteExpenseRepository
    from .service import CATEGORIES, ExpenseService
except ImportError:
    from expense_tracker.config import load_settings
    from expense_tracker.repository import SQLiteExpenseRepository
    from expense_tracker.service import CATEGORIES, ExpenseService

settings = load_settings()
service = ExpenseService(SQLiteExpenseRepository(settings.db_path), currency=settings.currency)

mcp = MCPServer(
    name="expense-tracker",
    version="0.1.0",
    instructions=(
        f"Personal expense tracker. All amounts are in {settings.currency}. "
        "Dates are YYYY-MM-DD. Read expense://categories for valid categories. "
        "Use list_expenses to find an expense id before updating or deleting it."
    ),
)


def current_user() -> str:
    """Local stdio = one user. Phase B (remote) returns the user id from the auth token."""
    return "local"


def _call(fn, *args, **kwargs):
    """Turn validation errors into MCP tool errors the model can read and recover from."""
    try:
        return fn(*args, **kwargs)
    except ValueError as e:
        raise ToolError(str(e)) from e


# ---------------- Tools (model-controlled actions) ----------------

@mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
def add_expense(amount: float, category: str, date: str | None = None, note: str | None = None) -> dict:
    """Record a new expense.

    Args:
        amount: Positive amount, e.g. 450 or 99.50.
        category: One of the categories in expense://categories (e.g. food, transport).
        date: YYYY-MM-DD. Omit for today.
        note: Optional short description, e.g. "lunch with team".
    """
    return _call(service.add, current_user(), amount, category, date, note)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def list_expenses(start_date: str | None = None, end_date: str | None = None,
                  category: str | None = None) -> dict:
    """List expenses (newest first), optionally filtered by inclusive date range and category.
    Returns each expense with its id, plus the count and total."""
    return _call(service.list_expenses, current_user(), start_date, end_date, category)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def summarize(start_date: str, end_date: str,
              group_by: Literal["category", "month", "day"] = "category") -> dict:
    """Total spending between two dates (inclusive, YYYY-MM-DD), grouped by category, month or day.
    Use this instead of list_expenses when the user asks 'how much did I spend'."""
    return _call(service.summarize, current_user(), start_date, end_date, group_by)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True))
def update_expense(expense_id: int, amount: float | None = None, category: str | None = None,
                   date: str | None = None, note: str | None = None) -> dict:
    """Change fields of an existing expense. Only the fields you pass are changed."""
    return _call(service.update, current_user(), expense_id, amount, category, date, note)


@mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True))
def delete_expense(expense_id: int) -> dict:
    """Permanently delete an expense by id. Confirm with the user first."""
    return _call(service.delete, current_user(), expense_id)


# ---------------- Resource (application-controlled context) ----------------

@mcp.resource("expense://categories", name="categories", mime_type="application/json",
              description="Allowed expense categories")
def categories() -> str:
    return json.dumps({"currency": settings.currency, "categories": CATEGORIES})


# ---------------- Prompt (user-controlled template) ----------------

@mcp.prompt(title="Monthly spending review")
def monthly_review(month: str) -> str:
    """Analyze spending for a month given as YYYY-MM."""
    return (
        f"Review my spending for {month}. Call summarize with start_date {month}-01 and the last day "
        f"of that month, once grouped by category and once by day. Then tell me: total spent, top 3 "
        f"categories with share of total, any unusual spikes, and one practical tip to save money."
    )


def main() -> None:
    """Entry point. Transport is chosen by env var so the same code runs local or remote."""
    if settings.transport == "stdio":
        mcp.run("stdio")  # local: client spawns us; stdout is reserved for JSON-RPC
    elif settings.transport == "streamable-http":
        mcp.run("streamable-http", host=settings.host, port=settings.port)
    else:
        raise SystemExit(f"Unsupported MCP_TRANSPORT '{settings.transport}'")


if __name__ == "__main__":
    main()
