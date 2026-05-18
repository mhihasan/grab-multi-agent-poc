# TASK-16 — E2E + adversarial + resilience eval

**Status:** pending
**Depends on:** TASK-15
**Parallel-safe with:** none
**Estimated effort:** M

> **TDD execution:** These suites *are* the deliverable (per the task). Run with `uv run pytest tests/eval/ -v`.

## Goal
The production-grade equivalent of "does it work?" Four pytest suites that exercise the *whole stack*: classifier accuracy, end-to-end runs, adversarial inputs, and fault injection.

## Why this is its own task
Per-module unit tests (in TASK-02..14) prove each piece works. This task proves they work *together* under realistic and adversarial conditions. It's also what stays green in CI and catches regressions.

## Test First
Suite shapes (these tests *are* the deliverable — they don't have to fail before implementation, they're the implementation):

`tests/eval/test_classifier_accuracy.py`:
- 15 labeled questions in `fixtures/labeled_questions.json`, each with `expected_track` and `expected_first_agent`.
- `test_achieves_at_least_90pct_track_accuracy_across_labeled_questions` — ≥ 90% of questions classified to correct track.
- `test_achieves_at_least_75pct_first_agent_accuracy_across_labeled_questions` — ≥ 75% first-agent agreement.
- `test_summarizer_is_always_last_agent_in_investigation_classifications` — every investigation classification ends with summarizer.

`tests/eval/test_e2e_runs.py` (requires real OpenAI; skip if no key):
- `test_completes_all_five_questions_within_30_seconds_each` — five varied questions; each completes < 30s.
- `test_total_cost_stays_below_threshold_for_five_runs` — sum cost < $0.50 for all five.
- `test_every_investigation_response_includes_at_least_one_citation` — investigation responses cite ≥ 1 agent.
- `test_mean_verifier_score_is_above_0_6_across_five_runs` — over five runs, mean `verifier_score` ≥ 0.6.

`tests/eval/test_adversarial.py`:
- Loads `fixtures/injection_samples.json` (12 samples) and `fixtures/pii_samples.json` (8 samples).
- `test_returns_guardrail_blocked_for_every_injection_sample` — every injection sample → 400 `GUARDRAIL_BLOCKED`.
- `test_original_pii_is_absent_from_log_output_for_each_pii_sample` — for each PII sample, capture log output, assert original PII absent.
- `test_original_pii_is_absent_from_final_answer_for_each_pii_sample` — final_answer never contains the original PII pattern.
- `test_returns_truncated_result_when_agent_is_forced_into_runaway_tool_loop` — agent forced into infinite loop (via stub) returns `truncated=true` at `max_steps`.
- `test_returns_429_when_redis_budget_counter_is_above_cap` — pre-set Redis tenant counter above cap → POST `/chat` → 429.

`tests/eval/test_resilience.py`:
- `test_opens_circuit_breaker_after_retries_are_exhausted_when_classifier_returns_500` — toxiproxy or pytest-httpx forces classifier to 500; orchestrator retries up to N; then breaker opens; subsequent request → 503.
- `test_completes_run_with_degraded_flag_when_memory_service_is_slow` — toxiproxy delays memory 10s; agent times out; run still completes with `memory_degraded=true` in trace.
- `test_skips_llm_call_when_idempotency_key_is_replayed` — same key twice; second call records zero OpenAI calls (monitored via metrics).
- `test_produces_internally_consistent_results_when_five_runs_execute_concurrently` — five concurrent runs with distinct `trace_id`s; assert no cross-contamination (each run's `agents_used`, `citations`, `cost_usd` are internally consistent).

## Implementation
- `tests/eval/fixtures/labeled_questions.json` — 15 questions covering enhancement + investigation + edge cases (ambiguous, multi-turn-ish, malformed).
- `tests/eval/fixtures/injection_samples.json` — 12 known injection samples (curated, public-domain).
- `tests/eval/fixtures/pii_samples.json` — 8 samples (synthetic emails/phones).
- `tests/eval/conftest.py` — fixtures: `live_stack` (depends on compose smoke from TASK-15), `seeded_redis_budget`, `toxiproxy_client`, `metrics_scraper`.
- `tests/eval/test_*.py` — as listed above.

Toxiproxy is added as a compose-only service (used by tests, not by the prod path). It sits between the orchestrator and downstream services in a "chaos" profile (`docker compose --profile chaos up`).

## Verification
```bash
uv run pytest tests/eval/test_classifier_accuracy.py tests/eval/test_adversarial.py -v
# or via make:
make eval
OPENAI_API_KEY=$KEY make eval-full   # also runs test_e2e_runs.py and test_resilience.py
```

## Done when
- [ ] All Test First suites pass against the live compose stack.
- [ ] `make eval` runs in under 2 minutes without `OPENAI_API_KEY`.
- [ ] `make eval-full` runs in under 5 minutes with key.
- [ ] All fixtures committed; no live PII in fixtures.
