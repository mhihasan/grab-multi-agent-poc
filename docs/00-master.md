# Multi-Agent AI System — Local PoC

> A local-only, no-business-logic MVP of the architecture described in Grab Engineering's blog post
> [*From Firefighting to Building*](https://engineering.grab.com/from-firefighting-to-building).
>
> The goal is to **see how the multi-agent system fits together end-to-end**, not to solve any data warehouse problem.
> Every agent's "skill" is replaced by a single OpenAI prompt that pretends to do its job.

---

## What This PoC Demonstrates

| Concept from the blog | How it's shown here |
|---|---|
| Specialist agents over a monolith | Each agent is its own FastAPI service in its own pod |
| Classifier-driven routing | A real LLM-backed `classifier` service returns the agent sequence |
| LangGraph orchestration | The `orchestrator` service runs a LangGraph state machine over HTTP calls |
| Investigation vs. Enhancement tracks | Two branches in the graph, gated by classifier output |
| Session state | Redis-backed LangGraph checkpointer |
| Persistent storage (annotations, runs) | Postgres, accessed only by the orchestrator |
| Human review / unreviewed responses | Run records carry an `is_reviewed` flag (no UI in MVP) |

## What It Does NOT Do

- No real Trino/Hive/Delta Lake queries
- No GitLab integration
- No Slack integration (HTTP API only)
- No PII safeguards, SQL validation, or governance checks
- No retrieval / RAG
- No human review UI (just the data model)

This is a **scaffold**, not a product.

---

## Repository Layout

```
grab-multi-agent-poc/
├── docs/                          ← you are here
│   ├── 00-master.md
│   ├── 01-architecture.md
│   ├── 02-sequence-diagrams.md
│   ├── 03-service-orchestrator.md
│   ├── 04-service-classifier.md
│   ├── 05-service-agents.md
│   ├── 06-shared-contracts.md
│   ├── 07-infrastructure.md
│   └── 08-runbook.md
├── services/
│   ├── orchestrator/
│   ├── classifier/
│   ├── enhancement_agent/
│   ├── data_agent/
│   ├── code_search_agent/
│   ├── oncall_agent/
│   └── summarizer/
├── shared/
│   └── contracts.py               ← Pydantic models reused by every service
├── k8s/                           ← all kubectl-apply-able manifests
├── docker/
│   └── Dockerfile.base            ← shared Python base image
└── Makefile                       ← one-command spin-up
```

---

## Quick Reference: The 9 Components

| # | Component | Image | Replicas | Why it exists |
|---|---|---|---|---|
| 1 | `orchestrator` | local/orchestrator | 1 | Owns the LangGraph, drives the run |
| 2 | `classifier` | local/classifier | 1 | LLM-backed routing decision |
| 3 | `enhancement-agent` | local/enhancement-agent | 1 | Stub: "would generate DDL + MR" |
| 4 | `data-agent` | local/data-agent | 1 | Stub: "would run SQL on Trino" |
| 5 | `code-search-agent` | local/code-search-agent | 1 | Stub: "would trace lineage in GitLab" |
| 6 | `oncall-agent` | local/oncall-agent | 1 | Stub: "would check incident logs" |
| 7 | `summarizer` | local/summarizer | 1 | Combines all agent outputs into one answer |
| 8 | `redis` | redis:7 | 1 | LangGraph checkpointer / session state |
| 9 | `postgres` | postgres:16 | 1 | Run history + annotations |

All 9 run inside a single `kind` cluster on your laptop.

---

## End-to-End Request (90 seconds version)

1. You `POST /chat` to the orchestrator with `{ "question": "why is the bookings table empty today?" }`.
2. Orchestrator creates a `session_id`, stores it in Redis.
3. Orchestrator's LangGraph hits the **classifier**.
4. Classifier asks OpenAI: *"Is this enhancement or investigation? Which agents are needed?"*
5. Classifier returns `{ "track": "investigation", "agents": ["data_agent", "oncall_agent", "summarizer"] }`.
6. Orchestrator calls each agent in turn, accumulating their outputs into a `messages[]` array in Redis.
7. Summarizer reads the accumulated `messages[]`, returns a final answer.
8. Orchestrator writes the full run to Postgres (`is_reviewed=false`).
9. Orchestrator returns the final answer + `session_id` to the user.

---

## Where to Read Next

| If you want to understand... | Read |
|---|---|
| The full topology and why each piece exists | [01-architecture.md](01-architecture.md) |
| The exact message flows | [02-sequence-diagrams.md](02-sequence-diagrams.md) |
| How the orchestrator runs the LangGraph | [03-service-orchestrator.md](03-service-orchestrator.md) |
| How the classifier makes its routing call | [04-service-classifier.md](04-service-classifier.md) |
| What an agent service looks like inside | [05-service-agents.md](05-service-agents.md) |
| The shared contracts every service speaks | [06-shared-contracts.md](06-shared-contracts.md) |
| Kubernetes manifests, Dockerfiles, kind setup | [07-infrastructure.md](07-infrastructure.md) |
| Step-by-step "from zero to working PoC" | [08-runbook.md](08-runbook.md) |

---

## Prerequisites

- Docker Desktop (with at least 4 GB RAM)
- `kind` v0.20+
- `kubectl` v1.28+
- Python 3.11+ (only if you want to run services outside k8s)
- An OpenAI API key

That's it. No cloud account, no Kubernetes cluster, no real database.
