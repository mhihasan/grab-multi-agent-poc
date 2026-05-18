# 08 — Runbook: From Zero to Running

## Prerequisites

- Docker Desktop (≥ 4 GB RAM assigned in settings)
- Python 3.12 and `uv` ≥ 0.5
- An OpenAI API key

## 1. Clone and Install

```bash
git clone https://github.com/<you>/grab-multi-agent-poc.git
cd grab-multi-agent-poc
uv sync --all-extras   # installs all deps including dev/test/eval groups
```

## 2. Configure

```bash
cp .env.example .env
# edit .env — set OPENAI_API_KEY and optionally API_KEY
```

`.env` minimum:
```
OPENAI_API_KEY=sk-...
API_KEY=local-dev-key
```

## 3. Start Everything

```bash
make up
# equivalent to: docker compose up --build
```

This starts: orchestrator, classifier, memory, verifier, redis, jaeger.
Wait until you see `orchestrator | INFO: Application startup complete.`

## 4. Send a Request

```bash
curl -sS http://localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer local-dev-key' \
  -d '{"question":"Why are there no rows in bookings_fact for today?"}' | jq
```

Expected response shape:
```json
{
  "run_id": "...",
  "session_id": "...",
  "trace_id": "...",
  "track": "investigation",
  "agents_used": ["data_agent", "code_search_agent", "oncall_agent", "summarizer"],
  "final_answer": "...",
  "citations": [...],
  "verifier_score": 0.87,
  "truncated": false,
  "usage": { "prompt_tokens": 1234, "completion_tokens": 456, "total_tokens": 1690 },
  "cost_usd": "0.0034",
  "is_reviewed": false
}
```

## 5. Try the Enhancement Track

```bash
curl -sS http://localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer local-dev-key' \
  -d '{"question":"Add a discount_pct column to the orders table"}' | jq
```

## 6. View Traces

Open http://localhost:16686, select service `orchestrator`, click the most recent trace.
You'll see the full span tree: classify → agent loops → tool calls → verify → persist.

## 7. Run the Eval Harness

```bash
make eval          # all 4 categories (needs OPENAI_API_KEY)
make eval-fast     # skip e2e tests (fast, no LLM calls)
```

Eval categories:
- `test_classifier.py` — 15 labeled questions, asserts routing accuracy ≥ 90%
- `test_e2e.py` — 5 full runs, asserts no exceptions + verifier_score ≥ 0.6
- `test_guardrails.py` — adversarial inputs, prompt injection, budget breach
- `test_resilience.py` — fault injection: classifier down, memory slow, idempotency replay

## 8. Iterating

### Change an agent's behavior

Edit `orchestrator/app/prompts/{agent_name}.txt`, then restart just the orchestrator:
```bash
docker compose restart orchestrator
```

### Change classifier routing

Edit `services/classifier/app/prompts/system.txt`, then:
```bash
docker compose restart classifier
```

### Swap to Postgres

```bash
# in .env:
STORAGE_DSN=postgresql://app:app@localhost:5432/app

docker compose --profile postgres up -d postgres
docker compose restart orchestrator
```

### Enable tool auto-approval (skip CLI prompts)

```bash
# in .env:
AUTO_APPROVE_TOOLS=true
docker compose restart orchestrator
```

## 9. Inspect Run History

SQLite (default):
```bash
sqlite3 data/runs.db "SELECT run_id, track, agents_used, verifier_score, is_reviewed FROM runs;"
```

Postgres (if enabled):
```bash
docker compose exec postgres psql -U app -d app \
  -c "SELECT run_id, track, agents_used, verifier_score, is_reviewed FROM runs;"
```

Mark a run as reviewed:
```bash
curl -sS -X POST http://localhost:8000/runs/<run_id>/review \
  -H 'Authorization: Bearer local-dev-key'
```

## 10. Tear Down

```bash
make down        # stops containers, keeps data/
make down -v     # stops containers AND deletes volumes (wipes runs.db, chroma)
```

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `401 Unauthorized` | Missing or wrong `Authorization` header | Add `-H 'Authorization: Bearer local-dev-key'` |
| `400 GUARDRAIL_BLOCKED` | Input triggered injection/PII detector | Rephrase the question |
| `429 BUDGET_EXCEEDED` | Daily token budget hit | Increase `DAILY_TOKEN_BUDGET` in `.env` |
| `503` on classifier call | Circuit breaker tripped (OpenAI errors) | Check OpenAI API key; wait 60s for breaker to half-open |
| Empty `citations` | Summarizer didn't follow citation format | Check `prompts/summarizer.txt`; try again |
| `verifier_score` very low | Summarizer hallucinated claims | Check full trace in Jaeger; review agent outputs |
| Jaeger shows no traces | OTel exporter not connected | Ensure `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4317` in env |
