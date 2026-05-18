# 01 — Architecture

## High-Level Topology

```
                                  ┌─────────────────────────────┐
                                  │         OpenAI API          │
                                  │   (gpt-4o-mini, external)   │
                                  └──────────────▲──────────────┘
                                                 │
                          ┌──────────────────────┼───────────────────────┐
                          │                      │                       │
                          │   kind cluster (local Kubernetes)            │
                          │                                              │
   curl / Postman         │   ┌────────────────────────────────────┐    │
   POST /chat ───────────▶│   │  orchestrator   (FastAPI + LangGraph) │ │
                          │   └───────┬────────────────────────┬───┘    │
                          │           │ POST /run              │        │
                          │           ▼                        ▼        │
                          │   ┌──────────────┐         ┌──────────────┐ │
                          │   │  classifier  │         │ enhancement_ │ │
                          │   │              │         │   agent      │ │
                          │   └──────────────┘         └──────────────┘ │
                          │                                              │
                          │   ┌──────────────┐  ┌──────────────┐         │
                          │   │  data_agent  │  │ code_search_ │         │
                          │   │              │  │   agent      │         │
                          │   └──────────────┘  └──────────────┘         │
                          │                                              │
                          │   ┌──────────────┐  ┌──────────────┐         │
                          │   │ oncall_agent │  │  summarizer  │         │
                          │   └──────────────┘  └──────────────┘         │
                          │                                              │
                          │   ┌──────────────┐  ┌──────────────┐         │
                          │   │    redis     │  │   postgres   │         │
                          │   │ (sessions)   │  │ (run history)│         │
                          │   └──────────────┘  └──────────────┘         │
                          └──────────────────────────────────────────────┘
```

## Service Boundaries

Each service is a single FastAPI app, packaged as its own Docker image, deployed as its own k8s `Deployment` with a `ClusterIP` Service in front.

### `orchestrator` — the only service that knows the graph

**Responsibilities**
- Accept user requests at `POST /chat`
- Construct & persist a `SessionState` in Redis
- Run the LangGraph state machine
- Make HTTP calls to other services
- Write the completed run to Postgres
- Return the final answer

**Does NOT**
- Call OpenAI directly (delegated to classifier/agents)
- Know how individual agents produce results

**Dependencies**: Redis, Postgres, every agent service.

---

### `classifier` — LLM-backed routing

**Responsibilities**
- Accept `POST /classify` with the user question
- Send a single OpenAI prompt asking for a JSON routing decision
- Return `{ track, agents[] }`

**Why it's a service, not a function**
This is the part of the system that decides everything else. Isolating it means:
- The routing prompt can be updated independently
- A future "Classifier v2" with retrieval can replace it without touching the orchestrator

**Dependencies**: OpenAI.

---

### `enhancement_agent`, `data_agent`, `code_search_agent`, `oncall_agent` — symmetric stubs

All four expose the same contract: `POST /run`. Each:
- Receives `{ session_id, question, prior_messages[] }`
- Sends ONE prompt to OpenAI describing its role:
  > *"You are the Data Agent. The user asks: '\{question\}'. Pretend you queried the warehouse. In 3 sentences, describe what you found."*
- Returns `{ agent_name, output }`

The only thing distinguishing them is the **role description in their system prompt**. This is intentional — it shows the *shape* of multi-agent systems without us pretending to implement five different specialist skills.

**Dependencies**: OpenAI.

---

### `summarizer` — the final synthesis step

**Responsibilities**
- Receive `{ session_id, question, prior_messages[] }`
- Send the question + all prior agent outputs to OpenAI
- Ask: *"Write a final answer combining the agent findings."*
- Return `{ output }`

Structurally identical to the other agents, but its prompt is special-cased because it operates on outputs, not on the original question.

**Dependencies**: OpenAI.

---

### `redis` — session/checkpoint store

Used by:
- LangGraph's `RedisSaver` checkpointer (persists the graph state between node executions, enables resume-on-crash)
- Storing the `messages[]` array that accumulates across the run

Key schema:
```
session:{session_id}              → JSON SessionState
langgraph:checkpoint:{thread_id}  → managed by langgraph
```

---

### `postgres` — durable run history

Used only by the orchestrator. One table for MVP:

```sql
CREATE TABLE runs (
  session_id   UUID PRIMARY KEY,
  question     TEXT NOT NULL,
  track        TEXT NOT NULL,
  agents_used  TEXT[] NOT NULL,
  final_answer TEXT NOT NULL,
  is_reviewed  BOOLEAN NOT NULL DEFAULT FALSE,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

In production this is where annotations, edits, and human review would live (mirroring Grab's trust loop). MVP just records the run.

---

## Why Each Boundary Exists

| Decision | Reason |
|---|---|
| Orchestrator owns LangGraph | Centralizing state-machine logic; agents stay stateless |
| Agents are HTTP services, not in-process functions | Mirrors blog's "specialist agents over monolith" — independently deployable, scalable, version-able |
| Classifier separated from orchestrator | The routing prompt is the most-evolved artifact in this kind of system; deserves its own deploy lifecycle |
| Redis between orchestrator nodes | LangGraph needs a checkpointer; Redis is the canonical choice |
| Postgres only on orchestrator | Single writer; agents are stateless |
| Shared `contracts.py` package | One source of truth for the Pydantic message types every service speaks |

## Data Flow Patterns

There are two flows:

### Enhancement track (single agent)
```
user → orchestrator → classifier → orchestrator → enhancement_agent → orchestrator → user
                                       ▲                                  │
                                       └── writes run to postgres ←───────┘
```

### Investigation track (multi-agent chain)
```
user → orchestrator → classifier → orchestrator
                                   │
                                   ├──▶ data_agent ──▶ orchestrator (appends to messages[])
                                   ├──▶ code_search_agent ──▶ orchestrator
                                   ├──▶ oncall_agent ──▶ orchestrator
                                   └──▶ summarizer ──▶ orchestrator
                                                          │
                                                          ▼
                                                       user + postgres
```

The classifier's output decides which agents to invoke and in what order. The orchestrator's LangGraph node is essentially:
```python
for agent_name in classifier_output.agents:
    result = await call_agent(agent_name, state)
    state.messages.append(result)
```

## Cross-Cutting Concerns

| Concern | How MVP handles it |
|---|---|
| Authentication | None — local only |
| Secrets | k8s `Secret` for `OPENAI_API_KEY`, mounted as env var |
| Logging | Structured JSON to stdout; `kubectl logs` reads them |
| Tracing | Optional `LANGSMITH_API_KEY` env var; works without |
| Retries | None (MVP) |
| Rate limiting | None (MVP) |
| Idempotency | Session ID is client-supplied OR orchestrator-generated UUID |

## Design Decisions Worth Highlighting

1. **OpenAI is the only "logic"** — every "skill" is a single prompt. This keeps the demo believable without implementing anything domain-specific.
2. **`kind` over `minikube`** — faster startup, native Docker integration, easier image loading via `kind load docker-image`.
3. **No mesh, no gateway, no Ingress** — port-forward the orchestrator. Saves complexity that doesn't teach anything.
4. **Shared base image** — every service inherits from one `Dockerfile.base` with FastAPI + OpenAI + Pydantic. Each service Dockerfile is 4 lines.
5. **Symmetric agent code** — the 5 agent services share 90% of their code. Differences live in `prompts/{agent_name}.txt`. This makes the architecture visible without code duplication noise.
