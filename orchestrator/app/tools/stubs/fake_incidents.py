from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

_SEEDS_DIR = Path(__file__).parent.parent / "seeds"


class _Input(BaseModel):
    keywords: list[str]
    window_hours: int = 24


class _Incident(BaseModel):
    id: str
    status: str
    summary: str
    started_at: str


class _Output(BaseModel):
    incidents: list[_Incident]


def _load_incidents() -> list[dict[str, Any]]:
    with open(_SEEDS_DIR / "incidents.json") as f:
        return json.load(f)  # type: ignore[no-any-return]


class _FakeIncidents:
    name = "fake_incidents"
    description = "Search seeded incidents by keyword."
    input_schema = _Input
    output_schema = _Output
    risk = "safe"

    async def execute(self, args: _Input, ctx: Any) -> dict[str, Any]:
        all_incidents = _load_incidents()
        kws = [k.lower() for k in args.keywords]
        matched = [
            {"id": inc["id"], "status": inc["status"], "summary": inc["summary"], "started_at": inc["started_at"]}
            for inc in all_incidents
            if any(kw in " ".join(inc.get("keywords", [])).lower() or kw in inc["summary"].lower() for kw in kws)
        ]
        return {"incidents": matched}


fake_incidents = _FakeIncidents()
