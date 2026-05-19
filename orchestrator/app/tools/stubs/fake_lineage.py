from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

_SEEDS_DIR = Path(__file__).parent.parent / "seeds"
_MAX_DEPTH = 5


class _Input(BaseModel):
    table: str
    depth: int = 1


class _Output(BaseModel):
    upstream: list[str]
    downstream: list[str]
    effective_depth: int


def _load_lineage() -> dict[str, Any]:
    with open(_SEEDS_DIR / "lineage.json") as f:
        return json.load(f)  # type: ignore[no-any-return]


class _FakeLineage:
    name = "fake_lineage"
    description = "Return upstream/downstream tables for a given table up to a depth limit."
    input_schema = _Input
    output_schema = _Output
    risk = "safe"

    async def execute(self, args: _Input, ctx: Any) -> dict[str, Any]:
        lineage = _load_lineage()
        effective_depth = min(args.depth, _MAX_DEPTH)
        node = lineage.get(args.table, {"upstream": [], "downstream": []})
        return {
            "upstream": node["upstream"],
            "downstream": node["downstream"],
            "effective_depth": effective_depth,
        }


fake_lineage = _FakeLineage()
