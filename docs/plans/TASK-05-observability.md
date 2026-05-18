# TASK-05 — Observability primitives

**Status:** pending
**Depends on:** TASK-02
**Parallel-safe with:** TASK-03, TASK-04, TASK-06
**Estimated effort:** M

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
Structured logging (`structlog`), distributed tracing (OpenTelemetry → Jaeger), and Prometheus metrics. All three signals carry `trace_id` so a user-reported issue can be triangulated.

The `TraceBus` from TASK-02 becomes a subscriber to OTel here.

## Why this is its own task
Observability bolt-ons after the fact never stick. Building it before the agents exist forces every later module to plug into it. Real test: can you, after a single run, see the full agent chain in Jaeger and the cost in `/metrics`?

## Test First
Logging:
- `tests/observability/test_logging.py::test_emits_json_with_required_fields_when_log_is_called` — emitting `logger.info("x", run_id="r1")` produces JSON with `ts, level, event, trace_id, run_id`.
- `tests/observability/test_logging.py::test_redacts_email_to_placeholder_when_log_contains_pii` — log message containing `foo@bar.com` is redacted to `[email]` in the output.
- `tests/observability/test_logging.py::test_redacts_openai_key_to_placeholder_when_log_contains_secret` — `sk-abc123...` is redacted to `[secret]`.
- `tests/observability/test_logging.py::test_injects_trace_id_automatically_when_trace_context_is_active` — within a `TraceContext.new()`, log calls automatically include that `trace_id`.

Tracing:
- `tests/observability/test_tracing.py::test_records_single_span_when_traced_function_is_called` — using OTel InMemorySpanExporter, an `@traced` function produces one span with the function's name.
- `tests/observability/test_tracing.py::test_records_parent_child_relationship_when_spans_are_nested` — outer `chat` calls inner `agent.data_agent`; assert parent-child relationship.
- `tests/observability/test_tracing.py::test_preserves_custom_attributes_when_span_is_exported` — a span set with `set_attr("llm.tokens", 100)` is present on the exported span.
- `tests/observability/test_tracing.py::test_creates_otel_span_when_tracebus_event_is_emitted` — emitting a span event to the TraceBus creates a corresponding OTel span.

Metrics:
- `tests/observability/test_metrics.py::test_increments_counter_when_chat_request_label_is_incremented` — `chat_requests_total.labels(tenant="t", status="ok").inc()`; `/metrics` exposes value 1.
- `tests/observability/test_metrics.py::test_records_observation_when_histogram_sample_is_added` — `chat_duration_seconds.observe(0.5)`; `/metrics` exposes a bucket count.
- `tests/observability/test_metrics.py::test_updates_gauge_when_circuit_breaker_state_changes` — setting breaker state to `open` updates the gauge.
- `tests/observability/test_metrics.py::test_exposes_all_required_series_when_metrics_endpoint_is_scraped` — `/metrics` text contains all of: `chat_requests_total`, `chat_duration_seconds`, `llm_tokens_total`, `llm_cost_usd_total`, `circuit_breaker_state`, `tool_calls_total`, `budget_exceeded_total`.

Infra:
- `tests/infra/test_jaeger_compose.py::test_uses_otlp_exporter_when_jaeger_endpoint_env_var_is_set` — when `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318`, exporter is the OTLP exporter, not in-memory. (Real Jaeger reachability is tested in TASK-15.)

## Implementation
- `orchestrator/app/observability/logging.py` — `configure_logging()`. structlog processors: timestamp → trace_id injector → PII redactor → JSON renderer. PII redactor uses regex patterns from `redactor_patterns.py`.
- `orchestrator/app/observability/redactor.py` — `redact(text) -> str`. Patterns: emails, phone-shaped, credit-card-shaped, OpenAI key shape (`sk-[A-Za-z0-9-_]{20,}`), GitHub PAT shape (`ghp_...`), basic auth header values.
- `orchestrator/app/observability/tracing.py` — `configure_tracing(service_name)`. Returns OTel tracer. `@traced` decorator. `TraceContext` (from TASK-02) wraps OTel spans transparently.
- `orchestrator/app/observability/metrics.py` — Prometheus registry + the metrics listed above. `metrics_app` for FastAPI mounting at `/metrics`.

New deps added to `pyproject.toml` and synced with `uv sync`: `structlog>=25.1`, `opentelemetry-sdk>=1.29`, `opentelemetry-instrumentation-fastapi>=0.50`, `opentelemetry-exporter-otlp-proto-http>=1.29`, `prometheus-client>=0.21`.

## Verification
```bash
make test-unit
# all observability tests green
```

## Done when
- [ ] All Test First tests pass.
- [ ] Logging output is valid JSON (round-trips through `json.loads`).
- [ ] No log line in tests contains an un-redacted PII pattern (smoke-tested by the redactor tests).
- [ ] OTel exporter swaps based on env var without code changes.
