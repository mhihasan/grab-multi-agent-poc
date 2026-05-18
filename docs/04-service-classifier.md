# 04 — Service: Classifier

The single most important service to get right in this kind of system. It decides what happens next.

## Responsibilities

- One endpoint: `POST /classify`
- Single OpenAI call
- Strict JSON output parsing

## Public Contract

```
POST /classify
Body:    { "question": str }
Returns: { "track": "enhancement" | "investigation",
           "agents": [str, ...] }
```

## How It Decides

A single prompt with two examples. We ask OpenAI to choose between the two tracks
and return the agent sequence. **The classifier never invokes agents — it only describes the plan.**

## Implementation

`services/classifier/app/main.py`

```python
import os
import json
from fastapi import FastAPI, HTTPException
from openai import OpenAI
from shared.contracts import ClassifyRequest, ClassifyResponse

app = FastAPI(title="classifier")
client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

SYSTEM_PROMPT = """You are a routing classifier for a data warehouse support system.

Given a user question, decide:

1. `track`: one of
   - "enhancement"      → the user wants to add/change/remove a column,
                          table, or pipeline (a code change).
   - "investigation"    → the user wants to understand why something is
                          happening: missing data, weird values, slow
                          queries, incident impact, lineage, etc.

2. `agents`: an ordered list of agent names to invoke.
   - For "enhancement", always return exactly: ["enhancement_agent"].
   - For "investigation", select from: "data_agent",
     "code_search_agent", "oncall_agent", and ALWAYS end with
     "summarizer". Order them in the most useful sequence for the
     specific question.

Output strict JSON only. Schema:
{ "track": "...", "agents": ["...", ...] }

Examples
========

Question: "Add a column `discount_pct` to the orders table"
Answer:
{ "track": "enhancement", "agents": ["enhancement_agent"] }

Question: "Why are there no rows in bookings_fact for today?"
Answer:
{ "track": "investigation",
  "agents": ["data_agent", "code_search_agent", "oncall_agent", "summarizer"] }

Question: "What does the column `is_zombie` mean in trips?"
Answer:
{ "track": "investigation",
  "agents": ["code_search_agent", "data_agent", "summarizer"] }
"""


@app.post("/classify", response_model=ClassifyResponse)
def classify(req: ClassifyRequest) -> ClassifyResponse:
    resp = client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},
        temperature=0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": req.question},
        ],
    )
    raw = resp.choices[0].message.content
    try:
        parsed = json.loads(raw)
        return ClassifyResponse(**parsed)
    except (json.JSONDecodeError, ValueError) as e:
        raise HTTPException(500, f"Classifier returned invalid JSON: {raw!r}") from e


@app.get("/health")
def health(): return {"status": "ok"}
```

## Dependencies (`requirements.txt`)

```
fastapi==0.115.0
uvicorn[standard]==0.30.6
openai==1.51.0
pydantic==2.9.2
```

## Environment Variables

| Var | Required | Example |
|---|---|---|
| `OPENAI_API_KEY` | yes | `sk-...` |
| `OPENAI_MODEL`   | no  | `gpt-4o-mini` |

## Why `response_format={"type":"json_object"}` is required

Without it, OpenAI sometimes returns prose around the JSON ("Sure, here's the plan: { ... }"). With `json_object` mode plus `temperature=0`, the model is deterministic and produces parseable JSON every time. This is the single non-obvious detail in the whole classifier.

## Why this is its own service

In production this is where you'd:
- Swap in a retrieval-augmented classifier (look up similar past questions)
- Maintain a list of "known patterns" and only call the LLM for novel ones
- Add a confidence score and fall back to human routing
- A/B test classifier prompts

Keeping it isolated means none of that touches the orchestrator.
