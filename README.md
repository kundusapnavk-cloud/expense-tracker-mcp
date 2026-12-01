# Expense Tracker MCP Server

An MCP server that lets an AI client (Claude Code) record and analyze expenses.
It runs **locally over stdio** today. It's designed so that going **remote over HTTP** needs only config, auth and a database swap.

## Architecture

```
server.py      MCP layer        tools / resource / prompt; thin wrappers, docstrings = schema for the LLM
service.py     Service layer    validation + business rules (no MCP, no SQL)
repository.py  Repository layer the only code that knows SQL (SQLite now → Postgres later)
config.py      Config           everything from env vars (12-factor)
```
**Why:** each layer has one reason to change. Going remote changes `config` and the transport; scaling changes `repository`. Tools and business logic stay the same.

## MCP surface
| Primitive | Name | Controlled by |
|---|---|---|
| Tool | `add_expense`, `list_expenses`, `summarize`, `update_expense`, `delete_expense` | Model |
| Resource | `expense://categories` | Application |
| Prompt | `monthly_review(month)` | User |

## Build steps and why

1. **Scaffold with uv:** `uv init`, `uv add "mcp[cli]"`. Isolated venv + lockfile give reproducible builds, and `uv run` is how MCP clients usually launch Python servers.
2. **Use the official SDK's high-level server.** In `mcp` 2.x, FastMCP was renamed `MCPServer` (`from mcp.server.mcpserver import MCPServer`). The decorators generate JSON Schema from type hints and docstrings.
3. **Schema:** store money as integer minor units (`amount_minor`), never float, because `0.1 + 0.2 != 0.3` in floating point. Dates are ISO `YYYY-MM-DD`, so string comparison works as date comparison.
4. **`user_id` on every row and every query, even locally.** Locally it's always `"local"`. Remote becomes multi-user without a schema migration.
5. **Parameterized SQL plus whitelisted column names.** The inputs come from an LLM, so SQL injection has to be impossible.
6. **Validate in the service layer** (amount > 0, valid date, known category, start ≤ end). Never trust model-generated input.
7. **Errors → `ToolError`.** The client gets `isError: true` with a readable message ("Unknown category 'crypto'. Allowed: …"), so the model can fix its own call instead of the server crashing.
8. **Tool annotations** (`read_only_hint`, `destructive_hint`). They tell clients which tools are safe and which should ask for confirmation (e.g. delete).
9. **Docstrings written for the model.** The tool description is effectively a prompt: it says when to use `summarize` instead of `list_expenses`, and to look up the id before deleting.
10. **Transport from env var** (`MCP_TRANSPORT=stdio|streamable-http`). The same binary runs locally and remotely.
11. **Tests:** unit tests on the service using in-memory SQLite (fast, no I/O). An end-to-end test spawns the real server over stdio and speaks MCP to it, the same way Claude Code does.
12. **Register with Claude Code** at project scope, which writes `.mcp.json` so the config can be committed and shared.

## Run

```bash
uv sync
uv run pytest -q                      # 10 tests: unit + stdio end-to-end
uv run mcp dev src/expense_tracker/server.py   # MCP Inspector (interactive debugging UI)
```

Add to Claude Code (already in `.mcp.json`; approve it the first time `claude` starts here):
```bash
claude mcp add expense-tracker -s project -- uv --directory "$(pwd)" run expense-tracker-mcp
```
Then ask Claude: *"I spent 450 on lunch today"*, *"How much did I spend on food this month?"*, or `/mcp__expense-tracker__monthly_review 2026-11`.

Config (env vars): `EXPENSE_DB_PATH` (default `~/.expense-tracker/expenses.db`), `EXPENSE_CURRENCY` (default `INR`),
`MCP_TRANSPORT`, `MCP_HOST`, `MCP_PORT`.

## Local → remote (Phase B)
Running it over HTTP already works: `MCP_TRANSPORT=streamable-http uv run expense-tracker-mcp` serves `http://127.0.0.1:8000/mcp`.
For production:
1. **Auth:** OAuth 2.1 / bearer token via `MCPServer(token_verifier=..., auth=AuthSettings(...))`. `current_user()` returns the token's subject instead of `"local"`.
2. **Postgres:** add a `PostgresExpenseRepository` with the same methods. SQLite doesn't handle concurrent writers well.
3. **Deploy:** Dockerfile, bind `0.0.0.0` behind HTTPS, then `claude mcp add --transport http expense-tracker https://<host>/mcp`.
