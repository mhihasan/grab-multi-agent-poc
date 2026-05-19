from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

_SEEDS_DIR = Path(__file__).parent.parent / "seeds"


class _Input(BaseModel):
    pattern: str


class _Match(BaseModel):
    path: str
    line: int
    snippet: str


class _Output(BaseModel):
    matches: list[_Match]


def _load_snippets() -> list[dict[str, Any]]:
    with open(_SEEDS_DIR / "gitlab_snippets.json") as f:
        return json.load(f)  # type: ignore[no-any-return]


class _FakeGitlabGrep:
    name = "fake_gitlab_grep"
    description = "Search seeded GitLab code snippets by pattern."
    input_schema = _Input
    output_schema = _Output
    risk = "safe"

    async def execute(self, args: _Input, ctx: Any) -> dict[str, Any]:
        snippets = _load_snippets()
        pat = args.pattern.lower()
        matched = [s for s in snippets if pat in s["snippet"].lower() or pat in s["path"].lower()]
        return {"matches": matched}


fake_gitlab_grep = _FakeGitlabGrep()
