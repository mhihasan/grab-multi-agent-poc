# 01 — Architecture

## High-Level Topology

```
                       ┌────────────────────────────────┐
                       │   Client (CLI / curl / Slack)  │
                       └───────────────┬────────────────┘
                                       │ POST /chat  (SSE)
                                       │ Authorization: Bearer …
                                       │ Idempotency-Key: …
                                       ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                        Orchestrator  (FastAPI)                            │
│                                                                           │
│  Middleware chain:                                                        │
│    auth → idempotency → trace_id → input_guardrails → rate_limit         │
│                                                                           │
│  ┌───────────────────────────────────────────────────────────────────┐   │
│  │  Run Coordinator                                                  │   │
│  │    1. Daily cost gate                                             │   │
│  │    2. Call Classifier  (HTTP, with retry + circuit breaker)       │   │
│  │    3. For each agent in plan → run AgentLoop sequentially         │   │
│  │    4. Verifier pass on summarizer output                          │   │
│  │    5. Output guardrails → persist run → emit trace                │   │
│  └────────────────────────┬──────────────────────────────────────────┘   │
│                           │                                               │
│  ┌────────────────────────▼──────────────────────────────────────────┐   │
│  │  AgentLoop  (in-process, one instance per agent invocation)       │   │
│  │    - tools allowlist (per agent)                                  │   │
│  │    - max_steps / max_tokens / max_wall_seconds                    │   │
│  │    - approval gate for dangerous tools                            │   │
│  │    - emits AgentStep spans to OTel                                │   │
│  └───────────────────────────────────────────────────────────────────┘   │
│                                                                           │
│  Cross-cutting: OTel exporter, structlog, Prometheus /metrics             │
└──────────────┬────────────────────┬─────────────────────┬────────────────┘
               │ HTTP               │ HTTP                │ HTTP
               ▼                    ▼                     ▼
      ┌─────────────────┐  ┌──────────────────┐  ┌──────────────────┐
      │  Classifier Svc │  │  Memory Service  │  │  Verifier Svc    │
      │  (FastAPI)      │  │  (FastAPI +      │  │  (FastAPI)       │
      │  JSON-mode, T=0 │  │   chromadb)      │  │  LLM-as-judge    │
      └────────┬────────┘  └────────┬─────────┘  └────────┬─────────┘
               │                   │                      │
               └───────────────────┼──────────────────────┘
                                   ▼
                           ┌──────────────┐
                           │   OpenAI     │
                           └──────────────┘

Sidecar services:
┌────────────────────┐  ┌──────────────────┐  ┌──────────────────┐
│  SQLite / Postgres │  │  Redis           │  │  Jaeger (OTel)   │
│  (runs, anns…)     │  │  (idempotency,   │  │  localhost:16686  │
│                    │  │   rate, budget)  │  │                  │
└────────────────────┘  └──────────────────┘  └──────────────────┘
```

---

## Service Boundaries

### `orchestrator` — the front door and brain

**Responsibilities**
- HTTP entrypoint (`POST /chat`, SSE streaming)
- Middleware: auth, idempotency, trace_id, input guardrails, rate limiting
- Run lifecycle: cost gate → classify → agent loops → verify → persist
- Owns `AgentLoop` (in-process) for all specialist agents
- Writes to SQLite/Postgres (`runs` table); only service touching the DB

**Agent loops run in-process** (not as separate HTTP services). Agents are Python objects, not pods. This avoids network hops on the hot path while keeping the agent abstraction clean.

**Dependencies**: Classifier, Memory, Verifier, Redis, SQLite/Postgres.

---

### `classifier` — LLM-backed routing

**Responsibilities**
- `POST /classify` — accepts a question, returns a routing plan
- Single OpenAI call with `json_object` mode + `temperature=0`
- Returns `{ track, agents[] }`

**Why it's a service**: The routing prompt is the fastest-evolving artifact in this kind of system. Keeping it isolated means a Classifier v2 (with RAG, confidence scores, A/B testing) can replace it without touching the orchestrator.

**Dependencies**: OpenAI.

---

### `memory` — shared vector store

**Responsibilities**
- `POST /search` — semantic search over 3 collections: `runbook`, `schemas`, `incidents`
- `POST /index` — add documents to a collection
- Backed by chromadb (local disk, swappable to hosted)

**Why it's a service**: Chromadb is stateful and shared across runs. Isolating it means swapping to a hosted vector DB (Pinecone, Weaviate) is a one-line URL change.

**Dependencies**: chromadb, OpenAI (for embeddings).

---

### `verifier` — LLM-as-judge

**Responsibilities**
- `POST /verify` — receives `(question, agent_traces, summarizer_output)`
- Returns `{ score: 0..1, issues: [...] }`
- Score < 0.6 → response is flagged in `ChatResponse.verifier_score`

**Why it's a service**: Isolating the verifier makes A/B testing verifier prompts (or swapping the judge model) trivial without redeploying the orchestrator.

**Dependencies**: OpenAI (`gpt-4o` — judging is harder than generating).

---

### `redis` — shared key-value store

Used for:
- **Idempotency**: `SETNX` on `idempotency:{key}` with 24h TTL
- **Rate limiting**: sliding window counters per session
- **Daily budget**: `tenant:{id}:tokens:{YYYY-MM-DD}` counters

No LangGraph checkpointing — the new design does not use LangGraph.

---

### SQLite / Postgres — durable run history

Owned exclusively by the orchestrator. Schema:

```sql
CREATE TABLE runs (
  run_id        TEXT PRIMARY KEY,
  session_id    TEXT NOT NULL,
  question      TEXT NOT NULL,
  track         TEXT NOT NULL,
  agents_used   TEXT NOT NULL,   -- JSON array
  final_answer  TEXT NOT NULL,
  citations     TEXT NOT NULL,   -- JSON array
  verifier_score REAL NOT NULL,
  truncated     INTEGER NOT NULL DEFAULT 0,
  cost_usd      REAL NOT NULL,
  is_reviewed   INTEGER NOT NULL DEFAULT 0,
  created_at    TEXT NOT NULL
);
```

Default: `STORAGE_DSN=sqlite:///./runs.db`. Swap to `postgresql://...` with no code changes.

---

## Why Each Boundary Exists

| Decision | Reason |
|---|---|
| Agent loops in-process | Hot path; rich Python objects (tool results, spans) flow freely; no serialization overhead |
| Classifier as service | Fastest-evolving prompt; needs independent deploy lifecycle |
| Memory as service | Stateful (chromadb on disk); shared across concurrent runs; swap-to-hosted story |
| Verifier as service | A/B test the judge independently without redeploying orchestrator |
| Redis for idempotency/rate/budget | Atomic operations (`SETNX`, `INCR`); shared across multiple orchestrator replicas |
| Single writer to DB | Simplicity; agents are stateless |

## Data Flow Patterns

### Enhancement track

```
user → orchestrator middleware → coordinator
  → classifier (HTTP)
  → AgentLoop(enhancement_agent) [in-process]
      → tools (fake DDL, fake MR)
      → OpenAI
  → verifier (HTTP)
  → persist + respond
```

### Investigation track

```
user → orchestrator middleware → coordinator
  → classifier (HTTP)
  → AgentLoop(data_agent)        [in-process, sees prior=[]]
      → tools (fake_trino_query, fake_schema_lookup)
  → AgentLoop(code_search_agent) [in-process, sees prior=[data_agent output]]
      → tools (fake_gitlab_grep)
  → AgentLoop(oncall_agent)      [in-process, sees prior=[...2 outputs]]
      → tools (fake_incident_search)
  → AgentLoop(summarizer)        [in-process, sees prior=[...3 outputs]]
  → verifier (HTTP)
  → persist + respond
```

Agents run **sequentially**. Each sees the accumulated outputs of all agents that ran before it. This is the chain of reasoning that makes the investigation coherent.

## Cross-Cutting Concerns

| Concern | How it's handled |
|---|---|
| Authentication | Bearer token middleware; single shared secret (`API_KEY` env var) |
| Secrets | `.env` file for local dev; Docker compose `env_file` |
| Logging | structlog → JSON to stdout; every line carries `trace_id`, `run_id`, `agent` |
| Tracing | OTel spans exported to local Jaeger at `http://jaeger:4317` |
| Metrics | Prometheus client at `/metrics` |
| Retries | Exponential backoff + jitter; max 3 attempts; 429/5xx/connection errors only |
| Circuit breakers | pybreaker on OpenAI + classifier + memory + verifier |
| Timeouts | LLM: 60s; agent total: 300s; classifier: 10s; memory: 5s; verifier: 30s |
| Idempotency | Redis `SETNX`; same key within 24h returns cached response, no new LLM calls |
| Backpressure | Reject new runs with `503` if pending queue > 50 |

## Design Decisions Worth Highlighting

1. **No LangGraph.** The original v1 design used LangGraph for the state machine. The v2 design replaces it with a straightforward `AgentLoop` class and a `RunCoordinator`. LangGraph added complexity (Redis checkpointing, graph wiring) without teaching anything new at this scale.
2. **`docker-compose` over `kind`.** No Kubernetes. Saves 20 minutes of cluster setup and keeps the focus on the application patterns.
3. **SQLite by default, Postgres by config.** Anyone can run this on a laptop with no extra installs. Production swap is one env var.
4. **Symmetric agent configs.** The five agent "services" are now five `AgentConfig` objects in `orchestrator/app/agents.py`. The only meaningful difference between them is the system prompt and tool allowlist.
5. **Verifier score in the response.** Users and operators see `verifier_score` and `citations` in every response. This surfaces the quality signal directly, rather than hiding it in logs.
