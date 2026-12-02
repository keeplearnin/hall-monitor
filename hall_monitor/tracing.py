"""Langfuse tracing, off unless a deployment turns it on (architect review point 6).

Langfuse sends spans through its own exporter, not the egress guard (egress.py), so it is a
second outbound path. It stays off unless all of these hold: HALL_MONITOR_TRACING=1 is set,
LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set, and the Langfuse host (LANGFUSE_HOST or
LANGFUSE_BASE_URL, if either is set) is one pinned in TRACING_HOSTS. Keys found in a .env file
are not enough on their own, and another host is a code change, reviewed like an egress rule.

Spans carry IDs, versions, hashes and token counts only. Function arguments and return values
are never captured, because they hold claim text, medical details and policy records. A traced
function that raises marks its span as an error with the exception's type only: the message can
repeat the model's output, so it never reaches Langfuse. The Anthropic SDK's own spans default
to metadata only, and the model client pins that in code (egress.model_client), so
ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE=content in the environment has no effect on it.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable
from typing import Any, ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")


FLAG = "HALL_MONITOR_TRACING"
# The only hosts spans may go to: Langfuse's own cloud, its default. A self-hosted Langfuse is a
# change here, reviewed like a new egress rule.
TRACING_HOSTS = ("https://cloud.langfuse.com",)


def why_off() -> str | None:
    """Why tracing is off, or None if it is on."""
    if os.getenv(FLAG, "").strip().lower() not in {"1", "true", "yes"}:
        return f"{FLAG} isn't set"
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return "the Langfuse keys aren't set"
    for variable in ("LANGFUSE_HOST", "LANGFUSE_BASE_URL"):
        host = os.getenv(variable, "").strip().rstrip("/")
        if host and host not in TRACING_HOSTS:
            return f"{variable} names a host that isn't pinned in tracing.TRACING_HOSTS"
    return None


def enabled() -> bool:
    return why_off() is None


def _contained[**P, R](fn: Callable[P, R]) -> Callable[P, tuple[R | None, BaseException | None]]:
    """Run fn inside the span without letting an exception escape it: Langfuse would record the
    exception's message, and a validation error's message repeats the model's output (claim
    text). The span is marked as an error by type only; the caller re-raises the exception."""

    @functools.wraps(fn)
    def inner(*args: P.args, **kwargs: P.kwargs) -> tuple[R | None, BaseException | None]:
        try:
            return fn(*args, **kwargs), None
        except Exception as exc:
            try:
                from langfuse import get_client

                get_client().update_current_span(level="ERROR", status_message=type(exc).__name__)
            except Exception:  # tracing must never change what the claim does
                pass
            return None, exc

    return inner


def observe(name: str, as_type: str = "span") -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Trace the decorated function when tracing is on. Checked per call, so .env can load late."""

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        traced: Callable[P, R] | None = None

        @functools.wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            nonlocal traced
            if not enabled():
                return fn(*args, **kwargs)
            if traced is None:
                from langfuse import observe as langfuse_observe

                traced = langfuse_observe(
                    name=name, as_type=as_type, capture_input=False, capture_output=False
                )(_contained(fn))
            result, error = traced(*args, **kwargs)
            if error is not None:
                raise error
            return result

        return wrapper

    return decorator


def update_span(**fields: Any) -> None:
    if enabled():
        from langfuse import get_client

        get_client().update_current_span(**fields)


def flush() -> None:
    if enabled():
        from langfuse import get_client

        get_client().flush()
