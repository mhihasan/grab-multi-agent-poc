# 02 — Sequence Diagrams

Two end-to-end scenarios in Mermaid. Render with GitHub, VS Code + Markdown Preview Enhanced, or [mermaid.live](https://mermaid.live).

> **Note on agent loops**: agents run in-process inside the orchestrator, not as separate HTTP services. The diagrams show them as participants for clarity, but there is no network hop between `coordinator` and the agent loops.

---

## Scenario 1: Investigation Track ("Why is the bookings table empty today?")

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant O as orchestrator
    participant R as redis
    participant C as classifier
    participant M as memory
    participant AL as agent loops (in-process)
    participant V as verifier
    participant DB as sqlite/postgres
    participant LLM as OpenAI

    User->>O: POST /chat { question, idempotency_key }
    Note over O: middleware: auth → idempotency check → trace_id → input guardrails → rate limit
    O->>R: SETNX idempotency:{key} (miss → proceed)
    O->>R: check daily budget counter
    Note over O: coordinator starts

    O->>C: POST /classify { question }
    C->>LLM: routing prompt (json_object, T=0)
    LLM-->>C: { track: "investigation", agents: ["data_agent","code_search_agent","oncall_agent","summarizer"] }
    C-->>O: ClassifyResponse

    Note over AL: AgentLoop(data_agent) — prior_context=[]
    O->>M: POST /search { query, collection: "schemas" }
    M-->>O: top-k schema snippets
    AL->>LLM: system prompt + tool list + question
    LLM-->>AL: tool_call: fake_trino_query(...)
    AL->>AL: execute tool → observation
    AL->>LLM: observation
    LLM-->>AL: final answer
    Note over O: messages[] += data_agent output

    Note over AL: AgentLoop(code_search_agent) — prior_context=[data_agent]
    AL->>LLM: system prompt + prior outputs + question
    LLM-->>AL: tool_call: fake_gitlab_grep(...)
    AL->>AL: execute tool → observation
    AL->>LLM: observation
    LLM-->>AL: final answer
    Note over O: messages[] += code_search_agent output

    Note over AL: AgentLoop(oncall_agent) — prior_context=[..., code_search_agent]
    AL->>LLM: system prompt + prior outputs + question
    LLM-->>AL: final answer (no tool call)
    Note over O: messages[] += oncall_agent output

    Note over AL: AgentLoop(summarizer) — prior_context=[all 3 outputs]
    AL->>LLM: synthesize all findings
    LLM-->>AL: final answer with citations

    O->>V: POST /verify { question, traces, summarizer_output }
    V->>LLM: judge prompt (gpt-4o)
    LLM-->>V: { score: 0.87, issues: [] }
    V-->>O: VerifyResponse

    Note over O: output guardrails: citation check, PII scan
    O->>DB: INSERT INTO runs(...)
    O->>R: SET idempotency:{key} = cached response (24h TTL)
    O-->>User: 200 { run_id, trace_id, final_answer, citations, verifier_score, cost_usd }
```

---

## Scenario 2: Enhancement Track ("Add a new column `discount_pct` to orders")

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant O as orchestrator
    participant R as redis
    participant C as classifier
    participant AL as agent loops (in-process)
    participant V as verifier
    participant DB as sqlite/postgres
    participant LLM as OpenAI

    User->>O: POST /chat { question: "add discount_pct column to orders" }
    Note over O: middleware chain runs
    O->>R: check idempotency + budget

    O->>C: POST /classify { question }
    C->>LLM: routing prompt
    LLM-->>C: { track: "enhancement", agents: ["enhancement_agent"] }
    C-->>O: ClassifyResponse

    Note over AL: AgentLoop(enhancement_agent) — prior_context=[]
    AL->>LLM: system prompt + tool list + question
    LLM-->>AL: tool_call: fake_schema_lookup("orders")
    AL->>AL: execute tool → schema observation
    AL->>LLM: schema + question
    LLM-->>AL: tool_call: fake_ddl_generator(...)
    AL->>AL: execute tool → DDL observation
    AL->>LLM: DDL + question
    LLM-->>AL: EnhancementOutput (structured)
    Note over O: schema validation on EnhancementOutput

    O->>V: POST /verify { question, traces, output }
    V->>LLM: judge prompt
    LLM-->>V: { score: 0.91, issues: [] }
    V-->>O: VerifyResponse

    O->>DB: INSERT INTO runs(...)
    O-->>User: 200 { run_id, trace_id, final_answer, citations, verifier_score, cost_usd }
```

---

## What the Diagrams Reveal About the Architecture

1. **The orchestrator is the only chatty node.** It talks to Redis, the DB, the classifier, memory, verifier, and all agent loops. Classifier, memory, and verifier each have at most one peer (OpenAI).
2. **OpenAI is called once per agent step.** No nested LLM calls, no chaining inside the LLM. The loop drives the iteration.
3. **Memory is queried before the first agent**, not inside the agent loop. This keeps the RAG fetch outside the step budget.
4. **Idempotency is checked before any work begins.** A replayed request never reaches the LLM.
5. **Verifier runs once**, after all agents complete. It sees the full trace, not just the final answer.
6. **Agents never talk to each other.** The flow is a star: coordinator fans out to each agent loop in sequence, each loop fans out to tools and LLM.

---

## What's NOT Shown (and Why)

- **SSE streaming** — the orchestrator streams partial answers as `AgentStep` events. The diagrams show the final response for clarity.
- **Retry/circuit-breaker paths** — every HTTP arrow can fail; retries and breaker state are in `reliability/` modules, not visible in the happy path.
- **Budget exceeded path** — if an AgentLoop hits `max_steps` or `max_tokens`, it returns `truncated=true`; the summarizer adds a caveat. Not shown to keep the diagram readable.
- **Human review path** — a `POST /runs/{run_id}/review` endpoint flips `is_reviewed=true`. Out of MVP scope.
