# 03 — Service: Orchestrator

The brain of the system. Every other service is dumb compared to this one.

## Responsibilities

- HTTP entrypoint (`POST /chat`)
- Session lifecycle (create, persist in Redis, finalize in Postgres)
- LangGraph state machine: 3 nodes, conditional edge after classification
- HTTP client to every agent

## Public Contract

```
POST /chat
Body:    { "question": str, "session_id": str | null }
Returns: { "session_id": str,
           "track": "investigation" | "enhancement",
           "agents_used": [str, ...],
           "final_answer": str,
           "is_reviewed": bool }
```

## LangGraph State Machine

```
                         ┌──────────────────┐
                         │   classify_node  │
                         └─────────┬────────┘
                                   │
                  ┌────────────────┴────────────────┐
                  │                                 │
       track=="enhancement"                track=="investigation"
                  │                                 │
                  ▼                                 ▼
        ┌─────────────────┐               ┌─────────────────┐
        │ enhance_node    │               │ investigate_node│
        │ (calls 1 agent) │               │ (loops through  │
        │                 │               │  agents in order)│
        └────────┬────────┘               └────────┬────────┘
                 │                                 │
                 └─────────────┬───────────────────┘
                               ▼
                       ┌──────────────┐
                       │ finalize_node│
                       │ (write pg)   │
                       └──────────────┘
                               │
                               ▼
                            ( END )
```

Three nodes — `classify`, then conditional → `enhance` *or* `investigate`, then `finalize`.

## State Object

```python
# shared/contracts.py (excerpt)

class AgentMessage(BaseModel):
    agent: str
    output: str

class SessionState(BaseModel):
    session_id: str
    question: str
    track: Literal["enhancement", "investigation"] | None = None
    agents_to_run: list[str] = []
    messages: list[AgentMessage] = []
    final_answer: str | None = None
```

The state object is the only thing flowing through the graph. Each node returns a partial state delta which LangGraph merges.

## Implementation

`services/orchestrator/app/main.py`

```python
import os
import uuid
import httpx
import asyncpg
from fastapi import FastAPI
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.redis import RedisSaver
from shared.contracts import (
    ChatRequest, ChatResponse, SessionState,
    AgentMessage, ClassifyRequest, ClassifyResponse,
    AgentRunRequest, AgentRunResponse,
)

app = FastAPI(title="orchestrator")

CLASSIFIER_URL = os.environ["CLASSIFIER_URL"]      # http://classifier:8000
AGENT_URLS = {
    "enhancement_agent":  os.environ["ENHANCEMENT_AGENT_URL"],
    "data_agent":         os.environ["DATA_AGENT_URL"],
    "code_search_agent":  os.environ["CODE_SEARCH_AGENT_URL"],
    "oncall_agent":       os.environ["ONCALL_AGENT_URL"],
    "summarizer":         os.environ["SUMMARIZER_URL"],
}
POSTGRES_DSN = os.environ["POSTGRES_DSN"]
REDIS_URL = os.environ["REDIS_URL"]

# ---------- LangGraph nodes ----------

async def classify_node(state: SessionState) -> dict:
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            f"{CLASSIFIER_URL}/classify",
            json=ClassifyRequest(question=state.question).model_dump(),
        )
        r.raise_for_status()
        decision = ClassifyResponse(**r.json())
    return {"track": decision.track, "agents_to_run": decision.agents}


async def enhance_node(state: SessionState) -> dict:
    output = await _call_agent("enhancement_agent", state)
    return {
        "messages": state.messages + [output],
        "final_answer": output.output,
    }


async def investigate_node(state: SessionState) -> dict:
    messages = list(state.messages)
    final = None
    for agent_name in state.agents_to_run:
        msg = await _call_agent(agent_name, state.model_copy(update={"messages": messages}))
        messages.append(msg)
        if agent_name == "summarizer":
            final = msg.output
    return {"messages": messages, "final_answer": final or messages[-1].output}


async def finalize_node(state: SessionState) -> dict:
    conn = await asyncpg.connect(POSTGRES_DSN)
    try:
        await conn.execute(
            """
            INSERT INTO runs (session_id, question, track, agents_used,
                              final_answer, is_reviewed)
            VALUES ($1, $2, $3, $4, $5, $6)
            """,
            uuid.UUID(state.session_id), state.question, state.track,
            state.agents_to_run, state.final_answer, False,
        )
    finally:
        await conn.close()
    return {}


async def _call_agent(name: str, state: SessionState) -> AgentMessage:
    payload = AgentRunRequest(
        session_id=state.session_id,
        question=state.question,
        prior_messages=state.messages,
    ).model_dump()
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{AGENT_URLS[name]}/run", json=payload)
        r.raise_for_status()
        resp = AgentRunResponse(**r.json())
    return AgentMessage(agent=name, output=resp.output)


# ---------- Graph wiring ----------

def build_graph():
    g = StateGraph(SessionState)
    g.add_node("classify", classify_node)
    g.add_node("enhance", enhance_node)
    g.add_node("investigate", investigate_node)
    g.add_node("finalize", finalize_node)

    g.set_entry_point("classify")
    g.add_conditional_edges(
        "classify",
        lambda s: "enhance" if s.track == "enhancement" else "investigate",
        {"enhance": "enhance", "investigate": "investigate"},
    )
    g.add_edge("enhance", "finalize")
    g.add_edge("investigate", "finalize")
    g.add_edge("finalize", END)

    checkpointer = RedisSaver.from_conn_string(REDIS_URL)
    return g.compile(checkpointer=checkpointer)


GRAPH = build_graph()


# ---------- HTTP endpoint ----------

@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    session_id = req.session_id or str(uuid.uuid4())
    initial = SessionState(session_id=session_id, question=req.question)
    final_state = await GRAPH.ainvoke(
        initial,
        config={"configurable": {"thread_id": session_id}},
    )
    return ChatResponse(
        session_id=session_id,
        track=final_state["track"],
        agents_used=final_state["agents_to_run"],
        final_answer=final_state["final_answer"],
        is_reviewed=False,
    )


@app.get("/health")
def health(): return {"status": "ok"}
```

## Dependencies (`requirements.txt`)

```
fastapi==0.115.0
uvicorn[standard]==0.30.6
httpx==0.27.2
langgraph==0.2.30
langgraph-checkpoint-redis==0.0.5
asyncpg==0.29.0
pydantic==2.9.2
```

## Environment Variables

| Var | Example |
|---|---|
| `CLASSIFIER_URL` | `http://classifier:8000` |
| `ENHANCEMENT_AGENT_URL` | `http://enhancement-agent:8000` |
| `DATA_AGENT_URL` | `http://data-agent:8000` |
| `CODE_SEARCH_AGENT_URL` | `http://code-search-agent:8000` |
| `ONCALL_AGENT_URL` | `http://oncall-agent:8000` |
| `SUMMARIZER_URL` | `http://summarizer:8000` |
| `REDIS_URL` | `redis://redis:6379/0` |
| `POSTGRES_DSN` | `postgresql://app:app@postgres:5432/app` |

## Why It Looks Like This

- **`investigate_node` is a sequential loop**, not parallel — Grab's blog shows the agents *informing each other* in sequence (data → code search → oncall → summary). Parallelism would lose the chain of reasoning.
- **The conditional edge** is the smallest concession to LangGraph. We could have wired it as a giant if/else in one node, but using `add_conditional_edges` is the idiomatic LangGraph pattern and what you'd want when adding more tracks later.
- **`finalize_node` does Postgres only**, not the user response — the response object is constructed from the final state in the HTTP handler. This keeps node functions pure-ish (state in, state out).
