from __future__ import annotations

import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class SpanEvent:
    name: str
    trace_id: str
    run_id: str
    started_at: datetime
    ended_at: datetime


class TraceBus:
    def __init__(self) -> None:
        self.events: list[SpanEvent] = []

    def publish(self, event: SpanEvent) -> None:
        self.events.append(event)


@dataclass
class TraceContext:
    trace_id: str
    run_id: str
    _bus: TraceBus | None = field(default=None, repr=False)
    _span_stack: list[str] = field(default_factory=list, repr=False)

    @classmethod
    def new(cls, *, bus: TraceBus | None = None) -> TraceContext:
        return cls(
            trace_id=str(uuid.uuid4()),
            run_id=str(uuid.uuid4()),
            _bus=bus,
        )

    def child(self) -> TraceContext:
        return TraceContext(trace_id=self.trace_id, run_id=str(uuid.uuid4()), _bus=self._bus)

    @property
    def span_depth(self) -> int:
        return len(self._span_stack)

    @contextmanager
    def span(self, name: str) -> Generator[None, None, None]:
        self._span_stack.append(name)
        started_at = datetime.now(UTC)
        try:
            yield
        finally:
            ended_at = datetime.now(UTC)
            self._span_stack.pop()
            if self._bus is not None:
                self._bus.publish(
                    SpanEvent(
                        name=name,
                        trace_id=self.trace_id,
                        run_id=self.run_id,
                        started_at=started_at,
                        ended_at=ended_at,
                    )
                )
