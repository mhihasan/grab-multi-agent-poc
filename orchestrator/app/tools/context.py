from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ToolContext:
    agent_outputs: dict[str, str] = field(default_factory=dict)
