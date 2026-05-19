from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from orchestrator.app.tools.context import ToolContext


class _Input(BaseModel):
    agent: str
    claim: str


class _Output(BaseModel):
    cited: bool
    agent: str


class _CiteAgent:
    name = "cite_agent"
    description = "Verify that a claim is grounded in a prior agent's output."
    input_schema = _Input
    output_schema = _Output
    risk = "safe"

    async def execute(self, args: _Input, ctx: Any) -> dict[str, Any]:
        agent_outputs: dict[str, str] = {}
        if isinstance(ctx, ToolContext):
            agent_outputs = ctx.agent_outputs

        output = agent_outputs.get(args.agent, "")
        if args.claim.lower() not in output.lower():
            raise ValueError("uncited")
        return {"cited": True, "agent": args.agent}


cite_agent = _CiteAgent()
