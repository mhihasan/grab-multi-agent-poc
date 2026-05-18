# 05 — Agent Services (×5)

This single document covers all five agent services because they share 95% of their code:

- `enhancement_agent`
- `data_agent`
- `code_search_agent`
- `oncall_agent`
- `summarizer`

Each is a FastAPI service exposing one endpoint, calling OpenAI once, returning text.

## Common Contract

```
POST /run
Body:    { "session_id": str,
           "question": str,
           "prior_messages": [{ "agent": str, "output": str }, ...] }
Returns: { "output": str }
```

## Common Skeleton

`services/_agent_template/app/main.py` — every agent's code, parametrized by env vars.

```python
import os
from fastapi import FastAPI
from openai import OpenAI
from shared.contracts import AgentRunRequest, AgentRunResponse

app = FastAPI(title=os.environ["AGENT_NAME"])
client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
AGENT_NAME = os.environ["AGENT_NAME"]

# Each agent's system prompt is read from a file baked into the image.
with open("/app/prompts/system.txt", "r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()


@app.post("/run", response_model=AgentRunResponse)
def run(req: AgentRunRequest) -> AgentRunResponse:
    prior = "\n\n".join(
        f"[{m.agent}] {m.output}" for m in req.prior_messages
    ) or "(none)"

    user_msg = (
        f"User question:\n{req.question}\n\n"
        f"Prior agent findings:\n{prior}\n\n"
        f"Now respond as the {AGENT_NAME}."
    )

    resp = client.chat.completions.create(
        model=MODEL,
        temperature=0.3,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
    )
    return AgentRunResponse(output=resp.choices[0].message.content)


@app.get("/health")
def health(): return {"status": "ok"}
```

## What Differs Between Agents: The System Prompt

Each agent's image bakes in a single `prompts/system.txt`. The five prompts:

### `enhancement_agent` — `services/enhancement_agent/prompts/system.txt`
```
You are the Enhancement Agent in a data warehouse support system.
Your role: given a user's request to ADD, CHANGE, or REMOVE a column,
table, or pipeline, pretend you have:

  1. Fetched the relevant table's schema and lineage.
  2. Generated the necessary DDL and transformation SQL.
  3. Opened a merge request on GitLab.
  4. Run unit tests in staging.

Respond in 4 short sections labeled:
  - Schema impact
  - Generated DDL
  - Merge request (fabricate a plausible URL)
  - Test status

You are NOT actually doing any of this — this is a demo. Make the
output realistic but explicitly note it is a stub at the end.
```

### `data_agent` — `services/data_agent/prompts/system.txt`
```
You are the Data Agent in a data warehouse support system. You
specialize in running SQL queries against Trino / Hive / Delta Lake
to answer questions about data.

Given the user's question, pretend you ran the most useful diagnostic
query. Respond in this shape:

  - Query I ran (a plausible SELECT)
  - Top 3 result rows or a single number
  - Brief interpretation (2 sentences)

This is a demo — invent realistic-looking numbers. Note that the data
is fabricated at the end of your reply.
```

### `code_search_agent` — `services/code_search_agent/prompts/system.txt`
```
You are the Code Search Agent. You specialize in tracing column
lineage through a GitLab monorepo of ETL pipelines.

Given the user's question, pretend you:

  1. Searched the codebase for the relevant table/column.
  2. Identified the upstream sources and SQL transformations.
  3. Identified the last commit that touched this code.

Respond in 3 short sections:
  - Pipeline file path (invent something plausible like
    `etl/pipelines/orders/orders_fact.sql`)
  - Lineage summary (which tables feed which)
  - Last change (commit hash + author + date, all fabricated)

Note at the end that the lineage is fabricated for this demo.
```

### `oncall_agent` — `services/oncall_agent/prompts/system.txt`
```
You are the On-call Agent. You specialize in checking Confluence
incident pages and oncall Slack channels for recent issues that
might be related to a user's question.

Given the user's question, pretend you searched the last 48 hours
of incidents. Respond in 3 short sections:

  - Matching incidents (0-2 incidents with fabricated INC-XXX IDs)
  - Status (open / mitigated / closed)
  - Impact summary (1-2 sentences)

If you can't think of a related incident, say so explicitly.
Note at the end that incidents are fabricated for this demo.
```

### `summarizer` — `services/summarizer/prompts/system.txt`
```
You are the Summarizer. You receive a user's question and the
findings of one or more specialist agents that ran before you.

Your job: produce ONE final answer for the user that synthesizes
the agents' findings into a coherent narrative.

Rules:
  - Lead with the direct answer (1-2 sentences).
  - Then a short "What we found" section that cites which agent
    contributed which piece (e.g. "The Data Agent confirmed...").
  - Do NOT invent facts that none of the agents mentioned.
  - Keep the entire response under 200 words.
```

## Dockerfile (shared by all 5)

`services/_agent_template/Dockerfile` — built once per agent with different `--build-arg AGENT_NAME=…`.

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY shared/         /app/shared/
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

ARG AGENT_DIR
COPY ${AGENT_DIR}/app/     /app/
COPY ${AGENT_DIR}/prompts/ /app/prompts/

ARG AGENT_NAME
ENV AGENT_NAME=${AGENT_NAME}

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Build commands (run from repo root):
```bash
docker build --build-arg AGENT_DIR=services/enhancement_agent \
             --build-arg AGENT_NAME=enhancement_agent \
             -f services/_agent_template/Dockerfile \
             -t local/enhancement-agent:dev .

# repeat for data_agent, code_search_agent, oncall_agent, summarizer
```

## Dependencies (`requirements.txt`)

```
fastapi==0.115.0
uvicorn[standard]==0.30.6
openai==1.51.0
pydantic==2.9.2
```

(Same for every agent.)

## Why This Symmetry Matters

Five services running the same code with different prompts is *exactly* what the blog describes — *"specialist agents over monolithic AI"*. Each agent is independently deployable, independently scalable, has its own prompt evolution lifecycle, and can be replaced (e.g. swap `data_agent` for one that actually queries Trino) without touching anyone else.

That's the architectural lesson, and it's the whole point of having 5 services instead of one switch statement.
