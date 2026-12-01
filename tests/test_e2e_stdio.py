"""End-to-end: spawn the real server over stdio (exactly like Claude Code does) and speak MCP to it."""

import json
import sys

import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters


def _text(result) -> str:
    return result.content[0].text


def test_stdio_roundtrip(tmp_path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "expense_tracker.server"],
        env={"EXPENSE_DB_PATH": str(tmp_path / "e2e.db")},
    )

    async def run():
        async with Client(params) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            assert tools == {"add_expense", "list_expenses", "summarize", "update_expense", "delete_expense"}

            added = await client.call_tool("add_expense", {"amount": 450, "category": "food",
                                                           "date": "2026-11-20", "note": "lunch"})
            assert not added.is_error and json.loads(_text(added))["amount"] == 450.0

            bad = await client.call_tool("add_expense", {"amount": 10, "category": "crypto"})
            assert bad.is_error and "Unknown category" in _text(bad)  # model-readable error

            summary = await client.call_tool("summarize", {"start_date": "2026-11-01", "end_date": "2026-11-30"})
            assert json.loads(_text(summary))["grand_total"] == 450.0

            res = await client.read_resource("expense://categories")
            assert "food" in json.loads(res.contents[0].text)["categories"]

            prompt = await client.get_prompt("monthly_review", {"month": "2026-11"})
            assert "2026-11" in prompt.messages[0].content.text

    anyio.run(run)
