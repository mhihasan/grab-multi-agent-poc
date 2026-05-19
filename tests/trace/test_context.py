import uuid

from orchestrator.app.trace import TraceBus, TraceContext


def test_generates_nonempty_uuid4_ids_when_new_context_is_created():
    """
    Given no prior context
    When TraceContext.new() is called
    Then both trace_id and run_id are non-empty valid UUID4 strings —
    every run must be independently addressable in Jaeger and the runs table
    """
    # Act
    ctx = TraceContext.new()

    # Assert
    assert ctx.trace_id
    assert ctx.run_id
    uuid.UUID(ctx.trace_id, version=4)
    uuid.UUID(ctx.run_id, version=4)


def test_preserves_trace_id_and_creates_new_run_id_when_child_is_derived():
    """
    Given an existing TraceContext
    When child() is called
    Then the child shares the parent's trace_id but has a distinct run_id —
    a trace spans multiple agent runs; each run is individually identifiable
    """
    # Arrange
    parent = TraceContext.new()

    # Act
    child = parent.child()

    # Assert
    assert child.trace_id == parent.trace_id
    assert child.run_id != parent.run_id


def test_grows_span_stack_when_nested_spans_are_entered():
    """
    Given an active TraceContext
    When two spans are entered as nested context managers
    Then the inner span is on top of the stack; exiting restores the previous depth —
    correct nesting drives OTel parent-child span relationships
    """
    # Arrange
    ctx = TraceContext.new()
    OUTER_SPAN = "a"
    INNER_SPAN = "b"
    EXPECTED_DEPTH_AFTER_INNER = 2
    EXPECTED_DEPTH_AFTER_OUTER = 0

    # Act / Assert
    with ctx.span(OUTER_SPAN):
        with ctx.span(INNER_SPAN):
            assert ctx.span_depth == EXPECTED_DEPTH_AFTER_INNER
    assert ctx.span_depth == EXPECTED_DEPTH_AFTER_OUTER


def test_emits_span_event_with_start_and_end_when_span_exits():
    """
    Given a TraceBus and a TraceContext wired to it
    When a span context manager exits
    Then one SpanEvent is emitted to the bus with non-null started_at and ended_at —
    the in-memory bus is the seam the OTel exporter subscribes to in TASK-05
    """
    # Arrange
    bus = TraceBus()
    ctx = TraceContext.new(bus=bus)
    SPAN_NAME = "x"

    # Act
    with ctx.span(SPAN_NAME):
        pass

    # Assert
    assert len(bus.events) == 1
    event = bus.events[0]
    assert event.name == SPAN_NAME
    assert event.started_at is not None
    assert event.ended_at is not None
