"""All configuration comes from environment variables (12-factor).

Local defaults work out of the box; remote deployment only changes env vars.
"""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_path: Path
    transport: str  # "stdio" (local) or "streamable-http" (remote)
    host: str
    port: int
    currency: str


def load_settings() -> Settings:
    default_db = Path.home() / ".expense-tracker" / "expenses.db"
    return Settings(
        db_path=Path(os.getenv("EXPENSE_DB_PATH", default_db)).expanduser(),
        transport=os.getenv("MCP_TRANSPORT", "stdio"),
        host=os.getenv("MCP_HOST", "127.0.0.1"),
        port=int(os.getenv("MCP_PORT", "8000")),
        currency=os.getenv("EXPENSE_CURRENCY", "INR"),
    )
