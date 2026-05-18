# 04 — Service: Classifier

The single most important service to get right. It decides everything that happens next.

## Responsibilities

- One endpoint: `POST /classify`
- Single OpenAI call, `json_object` mode, `temperature=0`
- Returns `{ track, agents[] }`

## Public Contract

```
POST /classify
Headers: Authorization: Bearer <API_KEY>
Body:    { "question": str }
Returns: { "track": "enhancement" | "investigation",
           "agents": [str, ...] }
```

## How It Decides

A single system prompt with few-shot examples. The classifier asks OpenAI to:

1. Choose `track`: `enhancement` (user wants a schema/pipeline change) or `investigation` (user wants to understand something).
2. Return `agents[]`: the ordered list of agent names to invoke. For investigation, it selects from `data_agent`, `code_search_agent`, `oncall_agent`, and must end with `summarizer`. For enhancement, always `["enhancement_agent"]`.

**The classifier never invokes agents — it only returns the plan.**

## Implementation Sketch

```python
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
        return ClassifyResponse(**json.loads(raw))
    except (json.JSONDecodeError, ValueError) as e:
        raise HTTPException(500, f"Classifier returned invalid JSON: {raw!r}") from e
```

## Why `response_format={"type":"json_object"}` is Required

Without it, OpenAI sometimes wraps JSON in prose ("Sure, here's the plan: { ... }"). With `json_object` mode plus `temperature=0`, the model is deterministic and produces parseable JSON every time. This is the single non-obvious LLM detail in the classifier.

## Environment Variables

| Var | Required | Example |
|---|---|---|
| `OPENAI_API_KEY` | yes | `sk-...` |
| `API_KEY` | yes | `local-dev-key` |
| `OPENAI_MODEL` | no | `gpt-4o-mini` |

## Why This Is Its Own Service

In production this is where you'd:
- Swap in a retrieval-augmented classifier (look up similar past questions)
- Maintain a cache of known patterns and only call the LLM for novel ones
- Add a confidence score and fall back to human routing below threshold
- A/B test classifier prompts without touching the orchestrator

Keeping it isolated means none of that requires a redeployment of anything else.

## Reliability

The orchestrator calls the classifier with:
- 10s timeout
- Retry on 429/5xx (max 3, exponential backoff)
- Circuit breaker (trips at >50% error rate over 30s window; open state returns cached last-known response or 503)
