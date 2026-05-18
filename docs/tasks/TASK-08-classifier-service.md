# TASK-08 — Classifier service

**Status:** pending
**Depends on:** TASK-02, TASK-04, TASK-05
**Parallel-safe with:** TASK-07, TASK-09, TASK-10
**Estimated effort:** M

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
A FastAPI service that takes a question and returns a routing decision (`track` + ordered `agents`). OpenAI JSON mode, `temperature=0`, two-shot prompt, strict validation, bearer-token auth.

## Why this is its own task
The classifier is the most-evolved prompt in any production multi-agent system; isolating it lets the prompt iterate independently.

## Test First
Routing logic (with stub LLM):
- `tests/services/classifier/test_routing.py::test_returns_enhancement_track_when_question_matches_enhancement_intent` — question matching enhancement intent → `{track: "enhancement", agents: ["enhancement_agent"]}`.
- `tests/services/classifier/test_routing.py::test_returns_investigation_track_with_summarizer_last_when_question_matches_investigation_intent` — investigation intent → track investigation, summarizer last.
- `tests/services/classifier/test_routing.py::test_returns_500_with_bad_json_error_code_when_llm_response_is_malformed` — stub returns malformed JSON → 500 with body `{error_code: "CLASSIFIER_BAD_JSON"}`, no leaked raw LLM text.

Contract:
- `tests/services/classifier/test_contract.py::test_accepts_valid_request_and_returns_valid_response_shape` — happy-path request/response validates against `ClassifyRequest`/`ClassifyResponse`.
- `tests/services/classifier/test_contract.py::test_returns_500_with_unknown_agent_error_when_llm_uses_unrecognised_name` — LLM returns agent name not in the literal vocabulary → 500 with `CLASSIFIER_UNKNOWN_AGENT`.
- `tests/services/classifier/test_contract.py::test_returns_500_when_investigation_response_lacks_summarizer_at_end` — server-side validation catches this.

Auth:
- `tests/services/classifier/test_auth.py::test_returns_401_when_authorization_header_is_absent` — no `Authorization` header → 401.
- `tests/services/classifier/test_auth.py::test_returns_403_when_bearer_token_is_wrong` — wrong token → 403.
- `tests/services/classifier/test_auth.py::test_returns_200_when_bearer_token_is_correct` — correct → 200.

Reliability hookup:
- `tests/services/classifier/test_reliability.py::test_retries_openai_call_when_429_is_received` — wrapped client retries; one step request triggers two OpenAI calls.
- `tests/services/classifier/test_reliability.py::test_returns_503_without_calling_openai_when_breaker_is_open` — after threshold, returns 503 without calling OpenAI.

Health:
- `tests/services/classifier/test_health.py::test_returns_ok_status_and_breaker_state_when_health_is_checked` — `GET /health` → `{"status": "ok", "openai_breaker": "closed"}`.

Infra:
- `tests/infra/test_classifier_compose.py::test_classifier_service_is_defined_in_compose_file` — `services.classifier.image` defined; depends_on includes nothing (it's a leaf).

## Implementation
- `services/classifier/app/main.py` — FastAPI app.
  - `POST /classify` — auth → idempotency? (no — classifier is cheap; let orchestrator dedupe) → call OpenAI (via retry/breaker) → validate → respond.
  - `GET /health` — returns breaker state.
  - `GET /metrics` — Prometheus.
- `services/classifier/app/prompt.py` — system prompt with the Literal agent vocabulary baked in; few-shot examples from `examples.json`.
- `services/classifier/app/examples.json` — 4 labeled examples.
- `services/classifier/Dockerfile` — uses `ghcr.io/astral-sh/uv:python3.12-bookworm-slim` as base; copies `orchestrator/app/{contracts,observability,reliability}` shared modules; runs `uv sync --no-dev` for installation.
- `services/classifier/pyproject.toml` — fastapi>=0.115, uvicorn>=0.34, openai>=1.58, pydantic>=2.10, structlog>=25.1, OTel, prometheus-client>=0.21, tenacity>=9.0.

Shared modules (`orchestrator/app/{contracts,observability,reliability}`) are imported across services. This is enforced by:
- Each service Dockerfile copying those subtrees in as a "shared lib" layer.
- A `tests/contracts/test_shared_imports.py::test_classifier_imports_contracts` check that the classifier app actually uses `ClassifyRequest` from the shared module.

## Verification
```bash
make test-unit  # contract + routing + auth tests pass (in-process ASGI)
docker compose up classifier
curl -H "Authorization: Bearer dev" \
     -H "Content-Type: application/json" \
     -d '{"question":"why is bookings empty?"}' \
     http://localhost:8001/classify
```

## Done when
- [ ] All Test First tests pass.
- [ ] OpenAI calls use `response_format={"type":"json_object"}` and `temperature=0`.
- [ ] Service emits OTel spans for the OpenAI call.
- [ ] Bearer token loaded from `CLASSIFIER_API_KEY` env var.
