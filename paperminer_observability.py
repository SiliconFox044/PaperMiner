"""Local observability hooks used by PaperMiner.

The Mac development build keeps these hooks as no-op helpers so the core
pipeline can stay instrumented without depending on any external tracing SDK.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator


def observe(*args, **kwargs):
    """Decorator compatible with tracing-style call sites."""
    if args and callable(args[0]) and len(args) == 1 and not kwargs:
        return args[0]

    def decorator(func):
        return func

    return decorator


def update_current_span(*, input: Any = None, output: Any = None, metadata: dict[str, Any] | None = None) -> None:
    """No-op placeholder for code paths that report runtime context."""
    return None


class _NoopObservation:
    def update(self, *args, **kwargs) -> None:
        return None


@contextmanager
def start_observation(
    name: str,
    *,
    input_payload: Any = None,
    metadata: dict[str, Any] | None = None,
    trace_id_seed: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
    tags: list[str] | None = None,
) -> Iterator[_NoopObservation]:
    """No-op context manager matching the app's observability interface."""
    yield _NoopObservation()


def invoke_langchain_runnable(
    runnable,
    inputs: dict[str, Any],
    *,
    run_name: str,
    session_id: str | None = None,
    user_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
):
    """Invoke a LangChain runnable without external callbacks."""
    return runnable.invoke(inputs)


def observability_enabled() -> bool:
    return False


def observability_status() -> dict[str, Any]:
    return {"enabled": False, "provider": "local-noop"}


def shutdown_observability() -> None:
    return None
