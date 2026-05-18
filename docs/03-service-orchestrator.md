# 03 — Service: Orchestrator

The front door and brain of the system. Every other service is dumb compared to this one.

## Responsibilities

- HTTP entrypoint (`POST /chat`, SSE streaming)
- Middleware chain: auth → idempotency → trace_id → input guardrails → rate limit
- Run lifecycle via `RunCoordinator`: cost gate → classify → agent loops → verify → persist
- Owns `AgentLoop` for all five specialist agents (in-process, not HTTP services)
- Writes to SQLite/Postgres; only service that touches the database
- Exposes `/metrics` (Prometheus) and emits OTel spans to Jaeger

## Public Contract

```
POST /chat
Headers: Authorization: Bearer <API_KEY>
         Idempotency-Key: <uuid>        (optional)
Body:    {
           "question": str,
           "session_id": str | null,
           "tenant_id": str = "default",
           "idempotency_key": str | null
         }
Returns: {
           "run_id": str,
           "session_id": str,
           "trace_id": str,
           "track": "investigation" | "enhancement",
           "agents_used": [str, ...],
           "final_answer": str,
           "citations": [...],
           "verifier_score": float,
           "truncated": bool,
           "usage": { "prompt_tokens": int, "completion_tokens": int },
           "cost_usd": str,
           "is_reviewed": bool
         }

GET /runs/{run_id}          → fetch a stored run
POST /runs/{run_id}/review  → flip is_reviewed = true
GET /admin/costs            → aggregated spend by tenant + date range
GET /health                 → { "status": "ok" }
GET /metrics                → Prometheus text format
```

## Internal Structure

```
orchestrator/app/
├── main.py           ← FastAPI app, middleware wiring, /chat endpoint
├── coordinator.py    ← RunCoordinator: full run lifecycle
├── agent_loop.py     ← AgentLoop: LLM-with-tools execution engine
├── agents.py         ← 5 AgentConfig objects (system prompt + tool allowlist)
├── tools.py          ← Tool protocol + 6 stub implementations
├── contracts.py      ← Pydantic models (source of truth)
├── store.py          ← SQLite/Postgres adapter (DSN-swappable)
├── guardrails/
│   ├── input.py      ← length cap, injection detector, PII redactor
│   ├── tool.py       ← allowlist enforcer, approval gate
│   ├── output.py     ← citation validator, schema validator, PII scan
│   └── cost.py       ← budget enforcer, circuit breaker on OpenAI
├── reliability/
│   ├── retry.py      ← exponential backoff + jitter decorator
│   ├── breaker.py    ← pybreaker wrappers for each downstream
│   ├── idempotency.py← Redis SETNX + TTL
│   └── timeouts.py   ← per-call timeout constants + httpx timeout config
└── observability/
    ├── logging.py    ← structlog setup, PII-redacting formatter
    ├── tracing.py    ← OTel SDK setup, span helpers
    └── metrics.py    ← Prometheus counters, histograms, gauges
```

## AgentLoop

The core execution engine. One instance per agent invocation.

```python
class AgentLoop:
    name: str
    system_prompt: str
    tools: list[Tool]           # allowlist set at construction
    budgets: AgentBudgets       # max_steps, max_tokens, max_wall_seconds
    approval_gate: ApprovalGate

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
                response = await self._llm_call_with_retry(...)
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

Key properties:

- **No unbounded loops.** `_check_budgets` raises before the next LLM call. A runaway agent costs at most one extra LLM call beyond its budget.
- **No out-of-allowlist tools.** A hallucinated tool name returns an error observation; the LLM corrects itself.
- **Budget exceeded is a partial result**, not an exception. `AgentResult.truncated = True`; the summarizer adds a caveat.
- **Every step is an OTel span.** Open Jaeger → see `chat → agent.data_agent → agent.step → tool.fake_trino_query`.

## Middleware Chain

```python
app.add_middleware(AuthMiddleware)        # 401 on missing/wrong Bearer token
app.add_middleware(IdempotencyMiddleware) # Redis SETNX; return cached if hit
app.add_middleware(TraceMiddleware)       # inject trace_id into request context
app.add_middleware(InputGuardrailMiddleware)  # 400 on injection/PII/length
app.add_middleware(RateLimitMiddleware)   # 429 on per-session sliding window
```

Order matters: auth first, then idempotency (pointless to check rate limits on a replay), then tracing (trace_id needed for all subsequent logging), then guardrails.

## RunCoordinator

```python
class RunCoordinator:
    async def run(self, req: ChatRequest, trace_ctx: TraceContext) -> ChatResponse:
        # 1. Cost gate
        await self._check_daily_budget(req.tenant_id)

        # 2. Classify
        plan = await self._classify_with_retry(req.question)

        # 3. Agent loops (sequential)
        messages: list[AgentMessage] = []
        for agent_name in plan.agents:
            loop = build_agent_loop(agent_name)
            result = await loop.run(req.question, messages, trace_ctx)
            messages.append(AgentMessage(agent=agent_name, result=result))

        # 4. Verify
        verdict = await self._verify(req.question, messages)

        # 5. Output guardrails
        final = messages[-1].result.text
        self._output_guardrails.check(final, messages)

        # 6. Persist + return
        run = await self.store.save_run(...)
        return build_response(run, verdict)
```

## Environment Variables

| Var | Example | Required |
|---|---|---|
| `CLASSIFIER_URL` | `http://classifier:8000` | yes |
| `MEMORY_URL` | `http://memory:8000` | yes |
| `VERIFIER_URL` | `http://verifier:8000` | yes |
| `REDIS_URL` | `redis://redis:6379/0` | yes |
| `STORAGE_DSN` | `sqlite:///./runs.db` | yes |
| `OPENAI_API_KEY` | `sk-...` | yes |
| `API_KEY` | `local-dev-key` | yes |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://jaeger:4317` | no |
| `MAX_TOKENS_PER_RUN` | `8000` | no |
| `MAX_USD_PER_RUN` | `0.10` | no |
| `DAILY_TOKEN_BUDGET` | `100000` | no |
| `AUTO_APPROVE_TOOLS` | `false` | no |

## Why It Looks Like This

- **No LangGraph.** The original design used LangGraph for the state machine. A plain `RunCoordinator` with a `for` loop over the agent plan is simpler, easier to debug, and teaches the same architectural lesson without the framework overhead.
- **Agents in-process, not HTTP services.** The hot path benefits from direct Python calls. Tool results, spans, and budget state don't need serialization. The five agent "personalities" are five config objects — same architectural insight as separate services, zero network overhead.
- **`investigate_node` is sequential, not parallel.** Agents inform each other: data → code search → oncall → summarizer. Parallelism would lose the chain of reasoning.
- **`finalize` writes one row, not incrementally.** The entire run is committed atomically at the end. This keeps the DB schema simple and avoids partial-run rows.
