# 06 — Shared Contracts

The Pydantic models every service uses. Lives in `shared/contracts.py`,
copied into each Docker image at build time.

## Why a Shared Module

- One source of truth for HTTP message shapes
- A change in `AgentRunRequest` is felt everywhere (TypeError at startup → catch drift early)
- Pydantic validates both inbound bodies and outbound responses

## The File

`shared/contracts.py`

```python
from typing import Literal
from pydantic import BaseModel, Field


# ------- chat with the user -------

class ChatRequest(BaseModel):
    question: str
    session_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    track: Literal["enhancement", "investigation"]
    agents_used: list[str]
    final_answer: str
    is_reviewed: bool


# ------- classifier -------

class ClassifyRequest(BaseModel):
    question: str


class ClassifyResponse(BaseModel):
    track: Literal["enhancement", "investigation"]
    agents: list[str] = Field(min_length=1)


# ------- agent <-> orchestrator -------

class AgentMessage(BaseModel):
    agent: str
    output: str


class AgentRunRequest(BaseModel):
    session_id: str
    question: str
    prior_messages: list[AgentMessage] = []


class AgentRunResponse(BaseModel):
    output: str


# ------- LangGraph state -------

class SessionState(BaseModel):
    session_id: str
    question: str
    track: Literal["enhancement", "investigation"] | None = None
    agents_to_run: list[str] = []
    messages: list[AgentMessage] = []
    final_answer: str | None = None
```

## Contract Boundaries — Who Talks to Whom

| From | To | Request | Response |
|---|---|---|---|
| User | orchestrator | `ChatRequest` | `ChatResponse` |
| orchestrator | classifier | `ClassifyRequest` | `ClassifyResponse` |
| orchestrator | any agent | `AgentRunRequest` | `AgentRunResponse` |

`SessionState` and `AgentMessage` are internal — they never cross a service boundary by themselves, only embedded inside the request/response types above.

## Why `Literal` types instead of `Enum`

For MVP, `Literal["enhancement", "investigation"]` gives the same type safety with less ceremony. If the track set grows, swap to `Enum` and update producers/consumers in one PR — they all import from this file.

## How Each Image Gets It

The Dockerfile pattern (see [07-infrastructure.md](07-infrastructure.md)) copies `shared/` into the image before installing dependencies. Every service imports as `from shared.contracts import ...`.

For local dev outside Docker, add `PYTHONPATH=.` (the repo root) and the imports work the same way.
