# 02 — Sequence Diagrams

Two end-to-end scenarios, drawn in Mermaid. Render them with any Markdown viewer
(GitHub, VS Code preview, mermaid.live).

---

## Scenario 1: Investigation Track ("Why is the bookings table empty today?")

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant O as orchestrator
    participant R as redis
    participant C as classifier
    participant D as data_agent
    participant CS as code_search_agent
    participant OC as oncall_agent
    participant S as summarizer
    participant P as postgres
    participant LLM as OpenAI

    User->>O: POST /chat { question: "why is bookings empty today?" }
    O->>O: session_id = uuid4()
    O->>R: SET session:{sid} { question, messages: [] }
    Note over O: LangGraph: start
    O->>C: POST /classify { question }
    C->>LLM: prompt: "route this question"
    LLM-->>C: { track: "investigation", agents: ["data_agent","code_search_agent","oncall_agent","summarizer"] }
    C-->>O: same JSON
    O->>R: append decision to session

    Note over O: LangGraph: investigation_loop node

    O->>D: POST /run { session_id, question, prior_messages: [] }
    D->>LLM: "You are Data Agent…"
    LLM-->>D: "I queried bookings, returned 0 rows"
    D-->>O: { agent: "data_agent", output: "…" }
    O->>R: append to messages[]

    O->>CS: POST /run { session_id, question, prior_messages: [...1 msg] }
    CS->>LLM: "You are Code Search Agent…"
    LLM-->>CS: "Pipeline last commit 2d ago; reads from raw.bookings"
    CS-->>O: { agent: "code_search_agent", output: "…" }
    O->>R: append to messages[]

    O->>OC: POST /run { session_id, question, prior_messages: [...2 msgs] }
    OC->>LLM: "You are On-call Agent…"
    OC-->>O: { agent: "oncall_agent", output: "Incident INC-991 affected upstream" }
    O->>R: append to messages[]

    O->>S: POST /run { session_id, question, prior_messages: [...3 msgs] }
    S->>LLM: "Summarize the agent findings"
    LLM-->>S: "The bookings table is empty because incident INC-991 …"
    S-->>O: { output: "final answer" }
    O->>R: store final

    O->>P: INSERT INTO runs(...)
    O-->>User: 200 { session_id, final_answer, agents_used, is_reviewed: false }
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
    participant E as enhancement_agent
    participant P as postgres
    participant LLM as OpenAI

    User->>O: POST /chat { question: "add discount_pct column to orders" }
    O->>R: SET session:{sid}
    O->>C: POST /classify { question }
    C->>LLM: routing prompt
    LLM-->>C: { track: "enhancement", agents: ["enhancement_agent"] }
    C-->>O: same JSON

    Note over O: LangGraph: enhancement_branch node

    O->>E: POST /run { session_id, question, prior_messages: [] }
    E->>LLM: "You are Enhancement Agent. Pretend to draft DDL + MR"
    LLM-->>E: "ALTER TABLE orders ADD COLUMN discount_pct ... | MR https://gitlab/...123"
    E-->>O: { output: "..." }
    O->>R: store

    O->>P: INSERT INTO runs(...)
    O-->>User: 200 { session_id, final_answer, agents_used }
```

---

## What the diagrams reveal about the architecture

1. **The orchestrator is the only chatty node.** It talks to Redis, Postgres, the classifier, and every agent. Everyone else has at most one peer.
2. **OpenAI is called once per agent invocation.** No nested LLM calls, no chaining inside an agent. This keeps reasoning easy.
3. **Redis is written after every step, not just at the end.** This is what enables LangGraph's resume-on-crash behavior (we won't exercise it in MVP, but the wiring is there).
4. **Postgres is touched once per session, at the very end.** The orchestrator commits the entire run as one row.
5. **Agents never talk to each other.** Even though the agents are HTTP services, the graph is a star, not a mesh. Agents only know the orchestrator.

---

## What's NOT shown (and why)

- **Human review path** — would be a separate `POST /runs/{id}/review` endpoint that flips `is_reviewed=true`. Out of MVP scope; mentioned in the schema for completeness.
- **Retries / circuit breakers** — every arrow could fail; MVP propagates failures as HTTP 500.
- **LangGraph internal node transitions** — drawn as `Note over O:` for clarity. The real LangGraph state machine is described in [03-service-orchestrator.md](03-service-orchestrator.md).
