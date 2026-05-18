# TASK-15 — docker-compose + Makefile + infra smoke

**Status:** pending
**Depends on:** TASK-13, TASK-08, TASK-09, TASK-10
**Parallel-safe with:** TASK-14
**Estimated effort:** M

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code. Infra tests count — a compose service is "tested" by the smoke test that fails until the service exists.

## Goal
The single-command up: `make up` brings the entire stack (orchestrator + classifier + memory + chroma + verifier + redis + postgres + jaeger) online. Smoke tests assert each piece is reachable and wired.

## Why this is its own task
Compose files lie until they're tested. A failing test that runs `docker compose up`, hits each health endpoint, and tears down is the only way to know the wiring is real.

## Test First
Config-only (no compose up):
- `tests/infra/test_compose_config.py::test_exits_zero_when_compose_config_is_validated` — `docker compose config -q` exits 0.
- `tests/infra/test_compose_config.py::test_lists_all_expected_services_in_compose_config` — `compose config --services` includes: orchestrator, classifier, memory, chroma, verifier, redis, postgres, jaeger.
- `tests/infra/test_compose_config.py::test_orchestrator_declares_all_required_dependencies` — orchestrator's `depends_on` lists classifier, memory, verifier, redis, postgres.
- `tests/infra/test_compose_config.py::test_no_service_uses_host_network_mode` — security baseline.
- `tests/infra/test_compose_config.py::test_no_service_has_inline_openai_key_literal` — no service has `OPENAI_API_KEY: sk-...` literal.

Smoke (`@pytest.mark.infra`, runs `docker compose up`):
- `tests/infra/test_smoke_up.py::test_returns_ok_when_orchestrator_health_endpoint_is_polled_after_stack_starts` — after up, `GET http://localhost:8000/health` returns ok within 60s.
- `tests/infra/test_smoke_up.py::test_reports_classifier_as_up_in_orchestrator_health_response` — orchestrator's health response lists `classifier: up`.
- `tests/infra/test_smoke_up.py::test_reports_memory_as_up_in_orchestrator_health_response` — likewise.
- `tests/infra/test_smoke_up.py::test_reports_verifier_as_up_in_orchestrator_health_response` — likewise.
- `tests/infra/test_smoke_up.py::test_returns_prometheus_text_with_expected_series_when_metrics_endpoint_is_scraped` — `GET /metrics` content-type and presence of expected series.
- `tests/infra/test_smoke_up.py::test_returns_200_when_jaeger_ui_is_accessed` — `GET http://localhost:16686/` returns 200.

End-to-end one-shot:
- `tests/infra/test_smoke_up.py::test_returns_final_answer_when_stub_llm_chat_round_trip_completes` — set `LLM_BACKEND=stub` in compose, POST a question, get a 200 response with `final_answer`. Confirms full chain.

Make targets:
- `tests/infra/test_make.py::test_exits_zero_when_make_up_is_dry_run` — `make -n up` exits 0.
- `tests/infra/test_make.py::test_exits_zero_when_make_eval_is_dry_run` — `make -n eval` exits 0.
- `tests/infra/test_make.py::test_exits_zero_when_make_load_test_is_dry_run` — `make -n load-test` exits 0.

## Implementation
- `docker-compose.yml` — all 8 services. Bind-mounts `./` for fast iteration. `${OPENAI_API_KEY}` interpolated from `.env`. Jaeger via `jaegertracing/all-in-one:2.3`. All service images built from Dockerfiles that use `ghcr.io/astral-sh/uv:python3.12-bookworm-slim`.
- `.env.example` — `OPENAI_API_KEY=`, `CLASSIFIER_API_KEY=dev`, `MEMORY_API_KEY=dev`, `VERIFIER_API_KEY=dev`, `ORCHESTRATOR_API_KEY=dev`, `ORCHESTRATOR_ADMIN_KEY=dev-admin`, `STORAGE_DSN=postgresql://app:app@postgres:5432/app`, `REDIS_URL=redis://redis:6379/0`, `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318`, `LLM_BACKEND=openai`.
- `Makefile` (extends TASK-01) — `up`, `down`, `logs`, `eval`, `load-test`, `smoke`. All targets use `uv run` for consistency. `make smoke` runs the `@pytest.mark.infra` smoke suite.
- `scripts/wait_for_health.sh` — used by smoke tests to poll `/health` with a timeout.
- `tests/infra/conftest.py` — fixtures: `compose_up` (session-scoped), `compose_down`, `wait_for_url`.

## Verification
```bash
make up
make smoke   # all smoke tests pass
make down
```

## Done when
- [ ] All Test First tests pass.
- [ ] `make up` completes within 90s on a warm cache.
- [ ] `make smoke` exits 0.
- [ ] Jaeger UI shows traces from a `make smoke` run.
- [ ] `.env.example` is committed; `.env` is gitignored.
