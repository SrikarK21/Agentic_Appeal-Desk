"""OpenTelemetry setup.  All span attributes are PHI-masked before writing.

Rule: message content NEVER enters a span attribute.
Only: agent name, tool name, input hash, token count, duration, error type.

PII masking is applied to any string set via span().  This is the safety net;
callers must still avoid passing raw message content.
"""
from __future__ import annotations

import hashlib
import os
from contextlib import contextmanager
from typing import Generator

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor

from src.security.pii import mask

_TRACER_NAME = "appeal-desk"
_tracer: trace.Tracer | None = None


def _input_hash(data: str) -> str:
    return hashlib.sha256(data.encode()).hexdigest()[:16]


def init() -> None:
    global _tracer
    provider = TracerProvider()
    if os.environ.get("OTEL_CONSOLE_EXPORT", "").lower() == "true":
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(_TRACER_NAME)


def get_tracer() -> trace.Tracer:
    if _tracer is None:
        init()
    return _tracer  # type: ignore[return-value]


@contextmanager
def span(operation: str, **attrs: str | int | float) -> Generator[trace.Span, None, None]:
    """Create a span, masking all string attribute values before writing."""
    tracer = get_tracer()
    with tracer.start_as_current_span(operation) as s:
        for k, v in attrs.items():
            # Mask strings; leave numbers as-is
            safe_v = mask(v) if isinstance(v, str) else v
            s.set_attribute(k, safe_v)
        try:
            yield s
        except Exception as exc:
            # Only record the exception type, never the message (may contain PHI)
            s.set_attribute("error.type", type(exc).__name__)
            raise
