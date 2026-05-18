# TASK-10 — Verifier service

**Status:** pending
**Depends on:** TASK-02, TASK-04, TASK-05
**Parallel-safe with:** TASK-07, TASK-08, TASK-09
**Estimated effort:** S

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
LLM-as-judge that scores summarizer output against the agent traces. Catches hallucinated claims that slipped past structural `cite_agent` checks (paraphrase / inference / aggregation).

## Why this is its own task
Verifier prompt evolves independently of agent prompts. Isolating it makes A/B testing trivial and lets you swap models (e.g., `gpt-4o` for judging while agents use `gpt-4o-mini`).

## Test First
Scoring (stub LLM):
- `tests/services/verifier/test_scoring.py::test_passes_through_high_score_when_summary_is_well_cited` — stub returns `{score: 0.9, issues: []}` → response passes through.
- `tests/services/verifier/test_scoring.py::test_carries_issues_list_when_judge_returns_low_score` — stub returns `{score: 0.3, issues: ["claim X not supported"]}` → response carries issues.
- `tests/services/verifier/test_scoring.py::test_clamps_score_to_one_when_judge_returns_value_above_unit_interval` — stub returns 1.5 → server clamps to 1.0.
- `tests/services/verifier/test_scoring.py::test_returns_500_with_bad_json_error_code_when_judge_output_is_not_json` — stub returns prose, not JSON → 500 with `VERIFIER_BAD_JSON`.

Contract:
- `tests/services/verifier/test_contract.py::test_returns_422_when_required_verify_request_fields_are_missing` — `POST /verify` requires `question`, `agent_traces`, `summarizer_output`.
- `tests/services/verifier/test_contract.py::test_returns_score_issues_and_trace_id_in_verify_response` — `{score, issues, trace_id}`.

Reliability:
- `tests/services/verifier/test_reliability.py::test_retries_openai_call_and_opens_breaker_on_repeated_failure` — same harness as classifier.

Auth, health, metrics, infra: same shape as classifier — use same naming pattern (e.g., `test_returns_401_when_bearer_token_is_absent`, `test_returns_ok_status_when_health_is_checked`).

## Implementation
- `services/verifier/app/main.py` — FastAPI.
- `services/verifier/app/prompt.py` — judge prompt: "Score 0..1 how well `summarizer_output` is supported by the given `agent_traces`. Return strict JSON `{score: number, issues: [string]}`. Penalise: claims not present in any agent trace; aggregations not justified; numbers that don't match." Two-shot.
- Uses `gpt-4o` by default (judging is harder than agent loops); env-overridable via `VERIFIER_MODEL`.
- Same shared-modules layout as classifier; Dockerfile uses `ghcr.io/astral-sh/uv:python3.12-bookworm-slim` with `uv sync --no-dev`.

## Verification
```bash
make test-unit
docker compose up verifier
curl -X POST http://localhost:8003/verify -H "Authorization: Bearer dev" \
  -d '{"question":"x","agent_traces":[],"summarizer_output":"y"}'
```

## Done when
- [ ] All Test First tests pass.
- [ ] Default judge model is `gpt-4o`, env-overridable.
- [ ] Score is always in `[0,1]` after clamp.
