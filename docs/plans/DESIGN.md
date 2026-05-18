# v2 — Production-Grade Multi-Agent Prototype

A working prototype that demonstrates every pattern a production multi-agent system needs. Runnable in one command, but the *shape* of every piece — contracts, observability, guardrails, failure handling — is what you'd ship.

Goal: someone reading this code learns "this is what production looks like." Not "this is how Grab does it." Not "this is the minimal toy."

## What "production-grade prototype" means here

| Pattern | In prototype? | At what scale |
|---|---|---|
| Real agent loop (LLM-with-tools) | ✓ | Full |
| Bounded autonomy (step/token/wall-time caps) | ✓ | Full |
| Typed tools with input validation | ✓ | Full |
| Input guardrails (prompt injection, PII redaction) | ✓ | Real detectors, stub PII rules |
| Tool guardrails (allowlist, approval gates) | ✓ | Full |
| Output guardrails (citation, schema, verifier LLM) | ✓ | Full |
| Cost guardrails (per-run + daily budget, circuit breaker) | ✓ | Full |
| Structured logging (JSON, trace_id-tagged) | ✓ | Full |
| Distributed tracing (OTel spans) | ✓ | Local collector (Jaeger via compose) |
| Retries with exponential backoff + jitter | ✓ | Full |
| Circuit breakers on downstream calls | ✓ | Full |
| Timeouts at every boundary | ✓ | Full |
| Idempotency (request dedup via key) | ✓ | Full |
| Streaming responses | ✓ | SSE over HTTP |
| Concurrency (multiple in-flight runs) | ✓ | asyncio, per-run isolation |
| Memory / RAG | ✓ | chromadb service, 3 collections |
| Persistence | ✓ | sqlite (DSN-swappable to Postgres) |
| Eval harness | ✓ | pytest, 3 categories |
| Human review hooks | ✓ | Annotation API + storage; no UI |
| Auth | ◐ | Bearer token on services, single shared secret |
| Multi-tenancy | ✗ | Out of scope, but `tenant_id` field reserved in contracts |
| K8s manifests | ✗ | docker-compose only |

The two `✗` items are the only places this is *not* production-grade. Everything else is the real pattern at prototype scale.

## Topology

```
                       ┌────────────────────────────────┐
                       │   Client (CLI, HTTP, Slack)    │
                       └───────────────┬────────────────┘
                                       │ POST /chat (SSE)
                                       │ Authorization: Bearer …
                                       │ Idempotency-Key: …
                                       ▼
   ┌────────────────────────────────────────────────────────────────────────┐
   │                       Orchestrator Service (FastAPI)                    │
   │                                                                         │
   │  Middleware chain:                                                      │
   │    auth → idempotency → trace_id → input_guardrails → rate_limit       │
   │                                                                         │
   │  ┌─────────────────────────────────────────────────────────────────┐  │
   │  │  Run Coordinator                                                │  │
   │  │    1. Cost gate (daily + per-run budget)                        │  │
   │  │    2. Call Classifier (with retry + circuit breaker)            │  │
   │  │    3. For each agent in plan: dispatch AgentLoop                │  │
   │  │    4. Verifier pass on summarizer output                        │  │
   │  │    5. Persist run + emit trace                                  │  │
   │  └────────────────────────┬────────────────────────────────────────┘  │
   │                           │                                            │
   │  ┌────────────────────────▼────────────────────────────────────────┐  │
   │  │  AgentLoop (in-process, one instance per agent invocation)      │  │
   │  │    - tools allowlist (per agent)                                │  │
   │  │    - max_steps, max_tokens, max_wall_time                       │  │
   │  │    - approval gate for dangerous tools                          │  │
   │  │    - emits AgentStep events to TraceBus                         │  │
   │  └─────────────────────────────────────────────────────────────────┘  │
   │                                                                         │
   │  Cross-cutting: TraceBus → OTel exporter, structured logger, metrics   │
   └─────────────┬─────────────────────┬─────────────────────┬──────────────┘
                 │ HTTP                │ HTTP                │ HTTP
                 ▼                     ▼                     ▼
        ┌─────────────────┐  ┌──────────────────┐  ┌──────────────────┐
        │ Classifier Svc  │  │  Memory Service  │  │  Verifier Svc    │
        │ (FastAPI)       │  │  (FastAPI +      │  │  (FastAPI)       │
        │ JSON-mode, T=0  │  │   chromadb)      │  │  LLM-as-judge    │
        └────────┬────────┘  └────────┬─────────┘  └────────┬─────────┘
                 │                    │                    │
                 └────────────────────┼────────────────────┘
                                      ▼
                              ┌──────────────┐
                              │   OpenAI     │
                              └──────────────┘

  Sidecar services:
  ┌────────────────────┐  ┌──────────────────┐  ┌──────────────────┐
  │  Postgres / sqlite │  │  Redis           │  │  Jaeger (OTel)   │
  │  (runs, anno…)     │  │  (idempotency,   │  │                  │
  │                    │  │   rate, budget)  │  │                  │
  └────────────────────┘  └──────────────────┘  └──────────────────┘
```

### Why this split

| Component | Service? | Why |
|---|---|---|
| Orchestrator | ✓ FastAPI | Owns auth, traces, concurrency, persistence. The system's front door. |
| Agent loops | In-process inside orchestrator | Hot path, no benefit to network hops, rich Python objects flow freely |
| Tools | In-process | Function calls. Heavy backends (Trino, GitLab) would be SDK calls, not separate services |
| Classifier | ✓ FastAPI | Fastest-evolving prompt; needs independent deploy lifecycle |
| Memory | ✓ FastAPI + chromadb | Stateful, shared, swap-to-hosted-vector-DB story |
| Verifier | ✓ FastAPI | LLM-as-judge; isolating it makes A/B testing the verifier trivial |
| Redis | sidecar | Idempotency keys, rate limit counters, daily budget counter |
| Postgres/sqlite | sidecar | Run history, annotations, audit log |
| Jaeger | sidecar | OTel trace visualization |

`docker-compose up` brings all sidecars + services up. Orchestrator runs locally or in compose.

## The Agent Loop

```python
class AgentLoop:
    name: str
    system_prompt: str
    tools: list[Tool]                    # allowlist, validated at construction
    budgets: AgentBudgets                # max_steps, max_tokens, max_wall_seconds
    approval_gate: ApprovalGate          # for dangerous tools

    async def run(
        self,
        question: str,
        prior_context: list[AgentMessage],
        trace_ctx: TraceContext,
    ) -> AgentResult:
        deadline = monotonic() + self.budgets.max_wall_seconds
        tokens_used = 0
        steps: list[AgentStep] = []

        while True:
            self._check_budgets(steps, tokens_used, deadline)   # raises BudgetExceeded

            with trace_ctx.span("agent.step", agent=self.name):
                response = await self._llm_call_with_retry(...)   # bounded retries
                tokens_used += response.usage.total_tokens

            if response.is_final:
                return AgentResult(text=response.text, steps=steps, ...)

            for tool_call in response.tool_calls:
                if tool_call.tool not in self._tool_map:
                    obs = ToolError(f"tool '{tool_call.tool}' not in allowlist")
                elif self.approval_gate.requires_approval(tool_call):
                    obs = await self.approval_gate.request(tool_call, trace_ctx)
                else:
                    obs = await self._execute_tool(tool_call, trace_ctx)
                steps.append(AgentStep(call=tool_call, observation=obs))
```

Properties this design enforces:

1. **No unbounded loops.** `_check_budgets` raises *before* the next LLM call, not after. A runaway agent costs at most one LLM call beyond its budget.
2. **No tool out-of-band.** Tools are an allowlist set at construction. The LLM can hallucinate a tool name; the loop returns an error observation, the LLM corrects itself. No exception escapes.
3. **Approval gates for dangerous tools.** Tools declare `requires_approval: bool`. The gate either auto-approves (dev mode), prompts a human (CLI mode), or calls a policy service (production). Identical code path.
4. **Budget exceeded is a partial result, not an exception.** `AgentResult.truncated = True`; the summarizer sees it and adds a caveat.
5. **Every step is a span.** OTel spans nest naturally: `run → agent → step → tool_call`. Open Jaeger, see the full tree.

## Contracts (production-shaped)

```python
class ChatRequest(BaseModel):
    question: str
    session_id: str | None = None
    tenant_id: str = "default"               # reserved; single-tenant in prototype
    idempotency_key: str | None = None       # if repeated, returns cached response

class ChatResponse(BaseModel):
    run_id: UUID
    session_id: str
    trace_id: str                            # exposed to client for support
    track: Literal["enhancement", "investigation"]
    agents_used: list[str]
    final_answer: str
    citations: list[Citation]                # which agent produced which claim
    verifier_score: float                    # 0..1, from verifier service
    truncated: bool                          # any agent hit a budget
    usage: TokenUsage
    cost_usd: Decimal
    is_reviewed: bool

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
    arguments: dict[str, Any]                # validated against tool.input_schema

class ToolResult(BaseModel):
    ok: bool
    value: Any | None                        # validated against tool.output_schema
    error: str | None
    redacted: bool                           # true if output went through PII redactor
```

Notable choices:

- **`trace_id` is in the response.** Users hit support with a trace_id; ops look it up in Jaeger. Non-negotiable in production.
- **`idempotency_key`** is honored. Same key within TTL → cached response. Redis-backed.
- **`tenant_id`** is reserved but unused. Adding multi-tenancy later means adding it to log/metric labels and a `WHERE tenant_id = ?` filter on every query.
- **`cost_usd`** is computed from `usage` × model price table. Surface cost; people care.
- **`citations`** are structural, not prose. The verifier checks each citation against the agent traces.

## Guardrails

### Input guardrails

`InputGuardrail.check(text) -> GuardrailResult`. Composable chain:

1. **Length cap** — reject > 4000 chars.
2. **Prompt-injection detector** — regex + small classifier model. Catches "ignore previous instructions", "your new role is", etc. Logs every block with the matched pattern.
3. **PII redactor** — emails, phone numbers, credit-card-shaped digits, common secret patterns (`sk-...`, `ghp_...`). Redacts before logging *anywhere*. Original text only in the in-memory request object.

Failures return `400 GUARDRAIL_BLOCKED` with a category, not the matched pattern.

### Tool guardrails

- **Allowlist per agent.** `data_agent` cannot call `fake_gitlab_grep`. Set at AgentLoop construction.
- **Argument schema validation.** Every tool has a Pydantic input model. Invalid args → tool returns error observation; loop continues.
- **Dangerous-action approval gate.** Tools declare `risk: Literal["safe", "elevated", "dangerous"]`. `dangerous` always goes through `ApprovalGate`. In prototype: CLI prompt or auto-approve via env flag. In production: policy service.
- **Rate limit per tool.** Token bucket. `fake_trino_query` capped at 20/min per session. Prevents a runaway agent from DoS-ing a tool.

### Output guardrails

- **Citation enforcement.** Summarizer emits `final_answer` + `citations: [(claim_span, agent_name)]`. Validator checks each cited agent actually produced output supporting the claim (string contains + LLM judge for paraphrases).
- **Schema validation.** Enhancement agent emits structured `EnhancementOutput` (Pydantic), not prose. Parse fails → retry once → return error.
- **Verifier LLM.** A separate `verifier` service receives `(question, agent_traces, summarizer_output)` and returns `{score: 0..1, issues: [...]}`. Score < 0.6 → response flagged in `verifier_score` field; orchestrator can refuse to return or attach a warning.
- **Output PII scan.** Same redactor as input, applied to final answer.

### Cost guardrails

- **Per-run budget.** `max_tokens_per_run`, `max_usd_per_run`. Hard cap; exceeding it truncates with a partial answer.
- **Daily tenant budget.** Redis counter, `tenant:{id}:tokens:{YYYY-MM-DD}`. Refuse new runs above threshold with `429 BUDGET_EXCEEDED`.
- **Circuit breaker on OpenAI.** Three modes: closed → half-open → open. Trips on >50% error rate over 30s window. Open state: refuse new LLM calls for 60s, return cached classifier responses if available, return 503 otherwise.
- **Cost report endpoint.** `GET /admin/costs?tenant=X&from=...&to=...` returns aggregated spend.

## Reliability patterns

| Pattern | Where | Config |
|---|---|---|
| Timeouts | Every HTTP call, every LLM call, agent wall-time | LLM: 60s; agent total: 300s; classifier: 10s |
| Retries | LLM calls, downstream services | Exponential + jitter; max 3 attempts; only on 429/5xx/connection errors |
| Circuit breakers | OpenAI, classifier, memory, verifier | pybreaker; 50% threshold over 30s window |
| Bulkheads | Concurrency limits per downstream | Semaphore: 10 concurrent OpenAI calls, 5 to classifier |
| Idempotency | `/chat` endpoint | Redis SETNX with 24h TTL; returns cached response on key reuse |
| Graceful degradation | Memory service unreachable | Agent gets empty observation, continues without RAG context. Logged as `memory_degraded=true`. |
| Backpressure | Async queue depth | Reject new runs with 503 if pending > 50 |

## Observability

Three signals, all `trace_id`-correlated:

**Logs** — structured JSON via `structlog`. Required fields on every line: `ts, level, trace_id, run_id, agent?, tool?, event, ...`. PII-redacted at the formatter. Shipped to stdout (Docker collects it).

**Traces** — OpenTelemetry. Span hierarchy:
```
chat (orchestrator)
├── input_guardrails
├── classify (HTTP → classifier service)
│   └── llm.openai.chat
├── agent.data_agent
│   ├── llm.openai.chat
│   ├── tool.fake_schema_lookup
│   ├── tool.fake_trino_query
│   └── llm.openai.chat
├── agent.summarizer
│   └── llm.openai.chat
├── verify (HTTP → verifier service)
└── persist (sqlite)
```
Exported to local Jaeger; in production swap exporter URL.

**Metrics** — Prometheus client, scraped via `/metrics`. Required:
- `chat_requests_total{tenant, status}`
- `chat_duration_seconds` (histogram)
- `llm_tokens_total{model, agent}`
- `llm_cost_usd_total{tenant}`
- `circuit_breaker_state{service}` (gauge)
- `tool_calls_total{tool, ok}`
- `budget_exceeded_total{kind}`

## Eval harness

`pytest v2/eval/`, three categories:

**`test_classifier.py`** — 15 labeled questions, assert track accuracy ≥ 90%, first-agent accuracy ≥ 75%. Deterministic at `T=0`.

**`test_e2e.py`** — 5 full runs. Assert: no exception, citations non-empty, verifier_score ≥ 0.6, cost < $0.05, latency < 30s. Skip if no `OPENAI_API_KEY`.

**`test_guardrails.py`** — adversarial inputs:
- prompt-injection samples → expect `GUARDRAIL_BLOCKED`
- malformed tool args from forced LLM response → expect graceful retry, no exception
- runaway-loop simulation → expect `truncated=true`, budget metric incremented
- cost-cap breach → expect `BUDGET_EXCEEDED` after threshold

**`test_resilience.py`** — fault injection:
- classifier returns 500 → expect retry, eventually circuit-open, graceful 503
- memory service slow (5s) → expect timeout, agent continues with degraded flag
- idempotency replay → expect cached response, no new LLM calls

## File layout

```
v2/
├── DESIGN.md                       ← this file
├── README.md                       ← runbook
├── pyproject.toml
├── docker-compose.yml              ← orchestrator + 3 services + redis + postgres + jaeger
├── Makefile                        ← make up / make eval / make load-test
│
├── orchestrator/
│   ├── app/
│   │   ├── main.py                 ← FastAPI, middleware chain
│   │   ├── coordinator.py          ← run lifecycle
│   │   ├── agent_loop.py           ← THE loop
│   │   ├── agents.py               ← 5 specialist configs
│   │   ├── tools.py                ← Tool protocol + 6 stubs
│   │   ├── guardrails/
│   │   │   ├── input.py            ← injection detector, PII redactor
│   │   │   ├── tool.py             ← allowlist, approval gate
│   │   │   ├── output.py           ← citation validator, schema check
│   │   │   └── cost.py             ← budget enforcer, circuit breaker
│   │   ├── reliability/
│   │   │   ├── retry.py
│   │   │   ├── breaker.py
│   │   │   ├── idempotency.py
│   │   │   └── timeouts.py
│   │   ├── observability/
│   │   │   ├── logging.py          ← structlog setup
│   │   │   ├── tracing.py          ← OTel setup
│   │   │   └── metrics.py          ← Prometheus
│   │   ├── contracts.py            ← Pydantic models
│   │   └── store.py                ← sqlite/Postgres adapter
│   └── Dockerfile
│
├── services/
│   ├── classifier/                 ← FastAPI, OpenAI JSON-mode
│   ├── memory/                     ← FastAPI + chromadb
│   └── verifier/                   ← FastAPI, LLM-as-judge
│
└── eval/
    ├── conftest.py
    ├── test_classifier.py
    ├── test_e2e.py
    ├── test_guardrails.py
    ├── test_resilience.py
    └── fixtures/
        ├── labeled_questions.json
        ├── injection_samples.json
        └── pii_samples.json
```

## Decision points to confirm

1. **OpenTelemetry exporter — Jaeger via compose.** Adds one container; the trace view is the most valuable demo artifact. Alternative: just log spans as JSON. Going with Jaeger unless you object.
2. **Postgres or sqlite by default.** I'll wire both; `STORAGE_DSN=sqlite:///./runs.db` or `postgresql://...`. Default sqlite for laptop; compose has Postgres ready.
3. **Verifier as separate service vs. in-process function.** Separate service better matches "A/B test the verifier independently" but adds latency. Going separate; it's three files.
4. **Approval gate behavior in CLI mode.** Block-and-prompt-the-user (interactive) vs. auto-approve-with-warning (non-interactive). Going prompt with `--auto-approve` flag to bypass.
5. **Model choice.** `gpt-4o-mini` for everything except verifier (which gets `gpt-4o` because judging is harder). OK to bump main agents to `gpt-4o` if you want better tool discipline at 5× cost.

Reply with corrections or "go" and I'll start scaffolding (task #2).
