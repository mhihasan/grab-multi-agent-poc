from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

_SEEDS_DIR = Path(__file__).parent.parent / "seeds"


class _Input(BaseModel):
    table: str


class _Column(BaseModel):
    name: str
    type: str
    nullable: bool


class _Output(BaseModel):
    columns: list[_Column]


def _load_schemas() -> dict[str, Any]:
    with open(_SEEDS_DIR / "schemas.json") as f:
        return json.load(f)  # type: ignore[no-any-return]


class _FakeSchemaLookup:
    name = "fake_schema_lookup"
    description = "Return the column list for a table from the seeded schema catalogue."
    input_schema = _Input
    output_schema = _Output
    risk = "safe"

    async def execute(self, args: _Input, ctx: Any) -> dict[str, Any]:
        schemas = _load_schemas()
        if args.table not in schemas:
            raise ValueError("table not found")
        result: dict[str, Any] = schemas[args.table]
        return result


fake_schema_lookup = _FakeSchemaLookup()
