# 06 — Shared Contracts

The Pydantic models used across the system. In the v2 design, contracts live in `orchestrator/app/contracts.py` (used in-process) and are re-exported by each FastAPI service for its own boundary types.

---

## Why Contracts Matter

- One source of truth for HTTP message shapes
- A change to `AgentRunRequest` is a startup error everywhere — drift is caught immediately
- Pydantic validates both inbound bodies and outbound responses

---

## Core Types

### Chat (user ↔ orchestrator)

```python
class ChatRequest(BaseModel):
    question: str
    session_id: str | None = None
    tenant_id: str = "default"             # reserved; single-tenant in prototype
    idempotency_key: str | None = None     # same key within 24h → cached response


class ChatResponse(BaseModel):
    run_id: UUID
    session_id: str
    trace_id: str                          # for support lookups in Jaeger
    track: Literal["enhancement", "investigation"]
    agents_used: list[str]
    final_answer: str
    citations: list[Citation]              # which agent produced which claim
    verifier_score: float                  # 0..1, from verifier service
    truncated: bool                        # any agent hit a budget cap
    usage: TokenUsage
    cost_usd: Decimal
    is_reviewed: bool
```

### Classifier (orchestrator → classifier)

```python
class ClassifyRequest(BaseModel):
    question: str


class ClassifyResponse(BaseModel):
    track: Literal["enhancement", "investigation"]
    agents: list[str] = Field(min_length=1)
```

### Agent messages (internal to orchestrator)

```python
class AgentMessage(BaseModel):
    agent: str
    output: str                            # final text from the agent loop
    steps: list[AgentStep]                 # full tool-call trace
    truncated: bool
    tokens: TokenUsage


class AgentStep(BaseModel):
    step_no: int
    thought: str | None
    tool_call: ToolCall | None
    observation: ToolResult | None
    tokens: TokenUsage
    latency_ms: int
    started_at: datetime


class ToolCall(BaseModel):
    tool: str
    arguments: dict[str, Any]             # validated against tool.input_schema


class ToolResult(BaseModel):
    ok: bool
    value: Any | None                     # validated against tool.output_schema
    error: str | None
    redacted: bool                        # true if output was PII-redacted
```

### Verifier (orchestrator → verifier)

```python
class VerifyRequest(BaseModel):
    question: str
    agent_traces: list[AgentMessage]
    summarizer_output: str


class VerifyResponse(BaseModel):
    score: float                          # 0..1
    issues: list[str]                     # human-readable flagged items
```

### Supporting types

```python
class TokenUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class Citation(BaseModel):
    agent: str
    claim: str                            # quoted span from final_answer
    evidence: str                         # quoted span from agent output


class AgentBudgets(BaseModel):
    max_steps: int = 8
    max_tokens: int = 4000
    max_wall_seconds: int = 120
```

---

## Contract Boundaries — Who Talks to Whom

| From | To | Uses |
|---|---|---|
| User | orchestrator | `ChatRequest` / `ChatResponse` |
| orchestrator | classifier | `ClassifyRequest` / `ClassifyResponse` |
| orchestrator | memory | `MemorySearchRequest` / `MemorySearchResponse` |
| orchestrator | verifier | `VerifyRequest` / `VerifyResponse` |
| `AgentLoop` (internal) | OpenAI | tool-use messages (not a contract type) |

`AgentMessage`, `AgentStep`, `ToolCall`, `ToolResult` are internal to the orchestrator process — they never cross a service boundary.

---

## Notable Choices

- **`trace_id` in the response.** Users contact support with a `trace_id`; ops look it up in Jaeger. Non-negotiable in production.
- **`idempotency_key` honored.** Same key within TTL → cached response, zero new LLM calls. Redis-backed.
- **`tenant_id` reserved.** Adding multi-tenancy means adding it to log/metric labels and a `WHERE tenant_id = ?` filter on every query. The field is already in every request.
- **`cost_usd` computed from usage.** Surface cost; people care. Computed from `usage × model price table` in the coordinator.
- **`citations` are structural**, not prose. Each citation has `agent`, `claim` (span in the final answer), and `evidence` (span in the agent output). The verifier checks each citation against agent traces.
- **`Literal` over `Enum`** for `track`. Same type safety, less ceremony for MVP. Swap to `Enum` if the track set grows.
