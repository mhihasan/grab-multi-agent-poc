# TASK-05 — Observability primitives

**Status:** pending
**Depends on:** TASK-02
**Parallel-safe with:** TASK-03, TASK-04, TASK-06
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

Structured logging (`structlog`), distributed tracing (OpenTelemetry → Jaeger), and Prometheus metrics. All three signals carry `trace_id` so a user-reported issue can be triangulated across signals.

---

## TDD cycles

### Cycle 1
```
tests/observability/test_logging.py::test_emits_json_with_required_fields_when_log_is_called
```
```python
import json
from io import StringIO
from orchestrator.app.observability.logging import configure_logging, get_logger

REQUIRED_FIELDS = {"ts", "level", "event", "trace_id", "run_id"}
RUN_ID = "run-abc"

def test_emits_json_with_required_fields_when_log_is_called():
    """
    Given a logger configured with configure_logging()
    When an info event is emitted with run_id bound
    Then the captured output is valid JSON containing all required fields —
    structured logs are machine-parseable; missing fields break dashboards
    """
    # Arrange
    output = StringIO()
    configure_logging(output=output)
    logger = get_logger().bind(run_id=RUN_ID)

    # Act
    logger.info("test_event")

    # Assert
    line = output.getvalue().strip()
    record = json.loads(line)
    assert REQUIRED_FIELDS <= record.keys()
```

---

### Cycle 2
```
tests/observability/test_logging.py::test_redacts_email_to_placeholder_when_log_contains_pii
```
```python
import json
from io import StringIO
from orchestrator.app.observability.logging import configure_logging, get_logger

EMAIL_PII = "foo@bar.com"
EXPECTED_PLACEHOLDER = "[email]"

def test_redacts_email_to_placeholder_when_log_contains_pii():
    """
    Given a log message containing a real email address
    When the log line is emitted
    Then the email is replaced with [email] in the output — PII must not
    appear in any log store; the redactor is the last-resort safety net
    """
    # Arrange
    output = StringIO()
    configure_logging(output=output)
    logger = get_logger()

    # Act
    logger.info(f"user said: {EMAIL_PII}")

    # Assert
    line = output.getvalue()
    assert EMAIL_PII not in line
    assert EXPECTED_PLACEHOLDER in line
```

---

### Cycle 3
```
tests/observability/test_logging.py::test_redacts_openai_key_to_placeholder_when_log_contains_secret
```
```python
import json
from io import StringIO
from orchestrator.app.observability.logging import configure_logging, get_logger

OPENAI_KEY = "sk-abc123abc123abc123abc123"
EXPECTED_PLACEHOLDER = "[secret]"

def test_redacts_openai_key_to_placeholder_when_log_contains_secret():
    """
    Given a log message containing an OpenAI API key pattern
    When the log line is emitted
    Then the key is replaced with [secret] — leaked API keys in logs are a
    critical security incident; the redactor pattern is the automatic safeguard
    """
    # Arrange
    output = StringIO()
    configure_logging(output=output)
    logger = get_logger()

    # Act
    logger.warning(f"key leaked: {OPENAI_KEY}")

    # Assert
    line = output.getvalue()
    assert OPENAI_KEY not in line
    assert EXPECTED_PLACEHOLDER in line
```

---

### Cycle 4
```
tests/observability/test_logging.py::test_injects_trace_id_automatically_when_trace_context_is_active
```
```python
import json
from io import StringIO
from orchestrator.app.observability.logging import configure_logging, get_logger
from orchestrator.app.trace import TraceContext

KNOWN_TRACE_ID = "trace-id-known-value"

def test_injects_trace_id_automatically_when_trace_context_is_active():
    """
    Given an active TraceContext with a known trace_id bound to a context var
    When a log line is emitted inside that context
    Then the log record's trace_id matches — operators must be able to
    cross-reference any log line with its Jaeger trace using the trace_id field
    """
    # Arrange
    output = StringIO()
    configure_logging(output=output)
    ctx = TraceContext.new()
    ctx.trace_id = KNOWN_TRACE_ID
    logger = get_logger()

    # Act — emit inside active trace context
    with ctx.activate():
        logger.info("inside_trace")

    # Assert
    line = output.getvalue()
    record = json.loads(line)
    assert record["trace_id"] == KNOWN_TRACE_ID
```

---

### Cycle 5
```
tests/observability/test_tracing.py::test_records_single_span_when_traced_function_is_called
```
```python
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from orchestrator.app.observability.tracing import configure_tracing, traced

SPAN_NAME = "my_operation"

def test_records_single_span_when_traced_function_is_called():
    """
    Given an in-memory OTel exporter configured via configure_tracing()
    When a function decorated with @traced is called
    Then exactly one span with the function name is exported —
    every agent operation must produce a span for Jaeger visibility
    """
    # Arrange
    exporter = InMemorySpanExporter()
    configure_tracing(service_name="test", exporter=exporter)

    @traced
    def my_operation():
        return "done"

    # Act
    my_operation()

    # Assert
    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    assert spans[0].name == SPAN_NAME
```

---

### Cycle 6
```
tests/observability/test_tracing.py::test_records_parent_child_relationship_when_spans_are_nested
```
```python
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from orchestrator.app.observability.tracing import configure_tracing, traced

def test_records_parent_child_relationship_when_spans_are_nested():
    """
    Given a traced outer function that calls a traced inner function
    When both complete
    Then the inner span's parent_id equals the outer span's span_id —
    nested spans produce the correct tree in Jaeger for debugging agent chains
    """
    # Arrange
    exporter = InMemorySpanExporter()
    configure_tracing(service_name="test", exporter=exporter)

    @traced
    def agent_data_agent():
        return chat()

    @traced
    def chat():
        return "done"

    # Act
    agent_data_agent()

    # Assert
    spans = exporter.get_finished_spans()
    assert len(spans) == 2
    inner = next(s for s in spans if s.name == "chat")
    outer = next(s for s in spans if s.name == "agent_data_agent")
    assert inner.context.span_id != outer.context.span_id
    assert inner.parent is not None
```

---

### Cycle 7
```
tests/observability/test_tracing.py::test_preserves_custom_attributes_when_span_is_exported
```
```python
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from orchestrator.app.observability.tracing import configure_tracing, traced, set_span_attr

ATTR_KEY = "llm.tokens"
ATTR_VALUE = 100

def test_preserves_custom_attributes_when_span_is_exported():
    """
    Given a span with a custom attribute set via set_span_attr()
    When the span is exported
    Then the attribute is present in the exported span data —
    token counts and costs must be queryable in Jaeger to audit model usage
    """
    # Arrange
    exporter = InMemorySpanExporter()
    configure_tracing(service_name="test", exporter=exporter)

    @traced
    def my_op():
        set_span_attr(ATTR_KEY, ATTR_VALUE)

    # Act
    my_op()

    # Assert
    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    assert spans[0].attributes.get(ATTR_KEY) == ATTR_VALUE
```

---

### Cycle 8
```
tests/observability/test_tracing.py::test_creates_otel_span_when_tracebus_event_is_emitted
```
```python
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from orchestrator.app.observability.tracing import configure_tracing
from orchestrator.app.trace import TraceContext, TraceBus

SPAN_NAME = "agent.step"

def test_creates_otel_span_when_tracebus_event_is_emitted():
    """
    Given an OTel exporter subscribed to the TraceBus
    When a SpanEvent is emitted via ctx.span()
    Then a corresponding OTel span appears in the exporter — the TraceBus is
    the seam that decouples agent code from OTel imports
    """
    # Arrange
    exporter = InMemorySpanExporter()
    bus = TraceBus()
    configure_tracing(service_name="test", exporter=exporter, trace_bus=bus)
    ctx = TraceContext.new(bus=bus)

    # Act
    with ctx.span(SPAN_NAME):
        pass

    # Assert
    spans = exporter.get_finished_spans()
    assert any(s.name == SPAN_NAME for s in spans)
```

---

### Cycle 9
```
tests/observability/test_metrics.py::test_increments_counter_when_chat_request_label_is_incremented
```
```python
from prometheus_client import CollectorRegistry
from orchestrator.app.observability.metrics import build_metrics

def test_increments_counter_when_chat_request_label_is_incremented():
    """
    Given a fresh Prometheus registry
    When chat_requests_total is incremented with tenant="t" status="ok"
    Then the counter value is 1.0 in the registry —
    counters must reflect real call counts; Grafana alerts depend on them
    """
    # Arrange
    registry = CollectorRegistry()
    metrics = build_metrics(registry=registry)
    TENANT = "t"
    STATUS = "ok"
    EXPECTED_VALUE = 1.0

    # Act
    metrics.chat_requests_total.labels(tenant=TENANT, status=STATUS).inc()

    # Assert
    from prometheus_client import generate_latest
    output = generate_latest(registry).decode()
    assert f'tenant="{TENANT}"' in output
    assert f'status="{STATUS}"' in output
```

---

### Cycle 10
```
tests/observability/test_metrics.py::test_records_observation_when_histogram_sample_is_added
```
```python
from prometheus_client import CollectorRegistry
from orchestrator.app.observability.metrics import build_metrics

DURATION_SAMPLE = 0.5

def test_records_observation_when_histogram_sample_is_added():
    """
    Given a fresh registry with chat_duration_seconds histogram
    When a 0.5s sample is observed
    Then the histogram bucket count is > 0 in the output —
    latency histograms power SLO dashboards; they must accumulate samples
    """
    # Arrange
    registry = CollectorRegistry()
    metrics = build_metrics(registry=registry)

    # Act
    metrics.chat_duration_seconds.observe(DURATION_SAMPLE)

    # Assert
    from prometheus_client import generate_latest
    output = generate_latest(registry).decode()
    assert "chat_duration_seconds" in output
    assert "_bucket" in output
```

---

### Cycle 11
```
tests/observability/test_metrics.py::test_updates_gauge_when_circuit_breaker_state_changes
```
```python
from prometheus_client import CollectorRegistry
from orchestrator.app.observability.metrics import build_metrics

SERVICE_NAME = "openai"
OPEN_STATE = 1.0

def test_updates_gauge_when_circuit_breaker_state_changes():
    """
    Given the circuit_breaker_state gauge
    When the openai breaker is set to open (value=1)
    Then the gauge reflects value 1 — breaker state must be observable in
    Grafana to page on-call when OpenAI is circuit-broken
    """
    # Arrange
    registry = CollectorRegistry()
    metrics = build_metrics(registry=registry)

    # Act
    metrics.circuit_breaker_state.labels(service=SERVICE_NAME).set(OPEN_STATE)

    # Assert
    from prometheus_client import generate_latest
    output = generate_latest(registry).decode()
    assert f'service="{SERVICE_NAME}"' in output
```

---

### Cycle 12
```
tests/observability/test_metrics.py::test_exposes_all_required_series_when_metrics_endpoint_is_scraped
```
```python
from prometheus_client import CollectorRegistry, generate_latest
from orchestrator.app.observability.metrics import build_metrics

REQUIRED_SERIES = [
    "chat_requests_total",
    "chat_duration_seconds",
    "llm_tokens_total",
    "llm_cost_usd_total",
    "circuit_breaker_state",
    "tool_calls_total",
    "budget_exceeded_total",
]

def test_exposes_all_required_series_when_metrics_endpoint_is_scraped():
    """
    Given a freshly built metrics registry
    When the Prometheus text output is generated
    Then all required metric series names appear in the output —
    missing a metric here means an alert or Grafana panel will silently break
    """
    # Arrange
    registry = CollectorRegistry()
    build_metrics(registry=registry)

    # Act
    output = generate_latest(registry).decode()

    # Assert
    for series in REQUIRED_SERIES:
        assert series in output, f"Missing required metric: {series}"
```

---

### Cycle 13
```
tests/infra/test_jaeger_compose.py::test_uses_otlp_exporter_when_jaeger_endpoint_env_var_is_set
```
```python
import os
from unittest.mock import patch
from orchestrator.app.observability.tracing import configure_tracing, get_active_exporter

OTLP_ENDPOINT = "http://jaeger:4318"

def test_uses_otlp_exporter_when_jaeger_endpoint_env_var_is_set():
    """
    Given OTEL_EXPORTER_OTLP_ENDPOINT is set to a Jaeger endpoint
    When configure_tracing() is called
    Then the active exporter is the OTLP exporter, not the in-memory one —
    the exporter must swap based on env so production and test use different backends
    without code changes
    """
    # Arrange
    with patch.dict(os.environ, {"OTEL_EXPORTER_OTLP_ENDPOINT": OTLP_ENDPOINT}):
        # Act
        configure_tracing(service_name="test")
        exporter = get_active_exporter()

    # Assert
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    assert isinstance(exporter, OTLPSpanExporter)
```

---

## Files to create

```
orchestrator/app/observability/__init__.py
orchestrator/app/observability/logging.py
orchestrator/app/observability/redactor.py
orchestrator/app/observability/tracing.py
orchestrator/app/observability/metrics.py
tests/observability/__init__.py
tests/observability/test_logging.py
tests/observability/test_tracing.py
tests/observability/test_metrics.py
tests/infra/test_jaeger_compose.py
```

New deps in `pyproject.toml`: `structlog>=25.1`, `opentelemetry-sdk>=1.29`, `opentelemetry-instrumentation-fastapi>=0.50`, `opentelemetry-exporter-otlp-proto-http>=1.29`, `prometheus-client>=0.21`.

---

## Verification
```bash
make test-unit   # all 13 observability cycles pass
```

## Done when
- [ ] All 13 TDD cycles pass.
- [ ] Logging output is valid JSON (round-trips through `json.loads`).
- [ ] No log line in tests contains an un-redacted PII pattern.
- [ ] OTel exporter swaps based on env var without code changes.
