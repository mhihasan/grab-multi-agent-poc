# Multi-Agent AI System — Production-Grade Prototype

> A local-only prototype demonstrating every pattern a production multi-agent system needs.
> Runnable in one command (`docker-compose up`), but the shape of every piece —
> contracts, observability, guardrails, failure handling — is what you'd ship.
>
> The goal is not to solve a real data warehouse problem. It is to show **what production looks like**.

---

## What This PoC Demonstrates

| Pattern | In prototype? |
|---|---|
| Real agent loop (LLM-with-tools) | Full |
| Bounded autonomy (step / token / wall-time caps) | Full |
| Typed tools with input validation | Full |
| Input guardrails (prompt injection, PII redaction) | Full |
| Tool guardrails (allowlist, approval gates) | Full |
| Output guardrails (citation, schema, verifier LLM) | Full |
| Cost guardrails (per-run + daily budget, circuit breaker) | Full |
| Structured logging (JSON, trace_id-tagged) | Full |
| Distributed tracing (OTel → local Jaeger) | Full |
| Retries with exponential backoff + jitter | Full |
| Circuit breakers on downstream calls | Full |
| Idempotency (request dedup via key) | Full |
| Streaming responses (SSE) | Full |
| Memory / RAG (chromadb) | Full |
| Persistence (SQLite, DSN-swappable to Postgres) | Full |
| Eval harness (pytest, 4 categories) | Full |
| Human review hooks (annotation API, no UI) | Full |
| Auth (Bearer token, single shared secret) | Partial |
| Multi-tenancy | Out of scope (`tenant_id` field reserved) |
| Kubernetes manifests | Out of scope (docker-compose only) |

## What It Does NOT Do

- No real Trino/Hive/Delta Lake queries (tools are stubs)
- No GitLab integration (code search tool is a stub)
- No Slack integration (HTTP API only)
- No multi-tenancy beyond the reserved `tenant_id` field
- No Kubernetes / cloud deployment

---

## Repository Layout

```
grab-multi-agent-poc/
├── docs/                          ← you are here
│   ├── tasks/                     ← implementation task specs (TASK-01 … TASK-17)
│   ├── 00-master.md
│   ├── 01-architecture.md
│   ├── 02-sequence-diagrams.md
│   ├── 03-service-orchestrator.md
│   ├── 04-service-classifier.md
│   ├── 05-service-agents.md
│   ├── 06-shared-contracts.md
│   ├── 07-infrastructure.md
│   └── 08-runbook.md
├── orchestrator/                  ← main FastAPI app + agent loops + guardrails
│   └── app/
│       ├── main.py
│       ├── coordinator.py
│       ├── agent_loop.py
│       ├── agents.py
│       ├── tools.py
│       ├── guardrails/
│       ├── reliability/
│       ├── observability/
│       ├── contracts.py
│       └── store.py
├── services/
│   ├── classifier/                ← routing LLM service
│   ├── memory/                    ← chromadb vector store service
│   └── verifier/                  ← LLM-as-judge service
├── eval/                          ← pytest eval harness (4 test categories)
├── docker-compose.yml             ← one-command spin-up
├── Makefile                       ← make up / make eval / make lint
├── pyproject.toml
└── uv.lock
```

---

## Quick Reference: The 6 Components

| # | Component | How it runs | Why it exists |
|---|---|---|---|
| 1 | `orchestrator` | FastAPI service | Front door: auth, middleware, run coordinator, agent loops, persistence |
| 2 | `classifier` | FastAPI service | LLM-backed routing; fastest-evolving prompt, independent deploy |
| 3 | `memory` | FastAPI + chromadb | Stateful vector store shared across runs; swap-to-hosted story |
| 4 | `verifier` | FastAPI service | LLM-as-judge; isolated so verifier prompt can be A/B tested |
| 5 | `redis` | sidecar | Idempotency keys, rate-limit counters, daily budget counters |
| 6 | `postgres` / sqlite | sidecar | Run history, annotations, audit log |

**Plus Jaeger** as an OTel trace collector sidecar.

Agent loops (`data_agent`, `code_search_agent`, `oncall_agent`, `enhancement_agent`, `summarizer`) run **in-process inside the orchestrator** — they are Python classes, not separate HTTP services.

---

## End-to-End Request (2-minute version)

1. `POST /chat` arrives at the orchestrator with an optional `Idempotency-Key` header.
2. Middleware chain: auth → idempotency check → trace_id injection → input guardrails → rate limit.
3. Run Coordinator checks the daily cost budget (Redis counter). Refuses with `429` if exceeded.
4. Coordinator calls the **classifier** service: returns `{ track, agents[] }`.
5. Coordinator instantiates one `AgentLoop` per agent in the plan, runs them **sequentially** (each agent sees prior agents' outputs).
6. Each `AgentLoop` calls the LLM with a tool-use prompt. The loop calls tools, collects observations, loops until the model emits a final answer or a budget is exceeded.
7. After the last agent (summarizer), the Coordinator calls the **verifier** service with the full trace. Low score → response is flagged.
8. Output guardrails: citation check, PII scan, schema validation.
9. Run is persisted to SQLite (one row in `runs`). OTel spans and structured logs are emitted throughout.
10. Orchestrator returns `ChatResponse` with `trace_id`, `citations`, `verifier_score`, `cost_usd`.

---

## Where to Read Next

| If you want to understand… | Read |
|---|---|
| Full topology and why each piece exists | [01-architecture.md](01-architecture.md) |
| Exact message flows | [02-sequence-diagrams.md](02-sequence-diagrams.md) |
| Orchestrator internals (coordinator, agent loop, guardrails) | [03-service-orchestrator.md](03-service-orchestrator.md) |
| Classifier routing service | [04-service-classifier.md](04-service-classifier.md) |
| Agent configs and tool stubs | [05-service-agents.md](05-service-agents.md) |
| Pydantic contracts every service speaks | [06-shared-contracts.md](06-shared-contracts.md) |
| docker-compose, Makefile, eval harness | [07-infrastructure.md](07-infrastructure.md) |
| Step-by-step "from zero to running" | [08-runbook.md](08-runbook.md) |

---

## Prerequisites

- Docker Desktop (≥ 4 GB RAM assigned)
- Python 3.12
- `uv` ≥ 0.5 (dependency management)
- An OpenAI API key

No cloud account. No Kubernetes. No separate database install.
