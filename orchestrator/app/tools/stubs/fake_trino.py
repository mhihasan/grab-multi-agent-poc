from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class _Input(BaseModel):
    sql: str


class _Output(BaseModel):
    columns: list[str]
    rows: list[list[Any]]


_CANNED: dict[str, dict[str, Any]] = {
    "bookings_fact": {
        "columns": ["booking_id", "created_at", "amount"],
        "rows": [["B001", "2025-01-01", 100], ["B002", "2025-01-02", 200]],
    },
    "drivers_dim": {
        "columns": ["driver_id", "name"],
        "rows": [["D001", "Alice"], ["D002", "Bob"]],
    },
}


def _match_table(sql: str) -> str | None:
    sql_upper = sql.upper()
    for table in _CANNED:
        if table.upper() in sql_upper:
            return table
    return None


class _FakeTrinoQuery:
    name = "fake_trino_query"
    description = "Execute a read-only SQL query against the stub data warehouse."
    input_schema = _Input
    output_schema = _Output
    risk = "safe"

    async def execute(self, args: _Input, ctx: Any) -> dict[str, Any]:
        table = _match_table(args.sql)
        if table is None:
            return {"columns": [], "rows": []}
        return _CANNED[table]


fake_trino_query = _FakeTrinoQuery()
