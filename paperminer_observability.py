"""Langfuse tracing helpers with graceful fallback when tracing is not configured."""

from __future__ import annotations

import logging
import os
import re
from contextlib import contextmanager
from typing import Any, Iterator

from paperminer_runtime import APP_VERSION, ensure_runtime_environment

ensure_runtime_environment()

logger = logging.getLogger(__name__)

try:
    from langfuse import Langfuse as _Langfuse
    from langfuse import get_client as _get_langfuse_client
    from langfuse import observe as _observe
    from langfuse import propagate_attributes as _propagate_attributes
    from langfuse.langchain import CallbackHandler as _CallbackHandler

    LANGFUSE_SDK_AVAILABLE = True
except ImportError:
    _Langfuse = None
    _get_langfuse_client = None
    _observe = None
    _propagate_attributes = None
    _CallbackHandler = None
    LANGFUSE_SDK_AVAILABLE = False

_LANGFUSE_INITIALIZED = False
_LANGFUSE_ENABLED = False
_LANGFUSE_INIT_ERROR: str | None = None


def _noop_observe(*args, **kwargs):
    if args and callable(args[0]) and len(args) == 1 and not kwargs:
        return args[0]

    def decorator(func):
        return func

    return decorator


@contextmanager
def _noop_propagate_attributes(**kwargs):
    yield


observe = _observe if _observe is not None else _noop_observe
propagate_attributes = _propagate_attributes if _propagate_attributes is not None else _noop_propagate_attributes


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _langfuse_base_url() -> str | None:
    return (
        os.getenv("LANGFUSE_BASE_URL", "").strip()
        or os.getenv("LANGFUSE_HOST", "").strip()
        or None
    )


def _mask_string(value: str) -> str:
    value = re.sub(r"\b[\w.+-]+@[\w.-]+\.\w+\b", "[REDACTED EMAIL]", value)
    value = re.sub(r"\b(?:\+?\d[\d .()-]{7,}\d)\b", "[REDACTED PHONE]", value)
    value = re.sub(r"(?i)\b(bearer\s+)[A-Za-z0-9._-]+\b", r"\1[REDACTED TOKEN]", value)
    value = re.sub(r"(?i)\b(sk|pk)-lf-[A-Za-z0-9_-]+\b", r"\1-lf-[REDACTED]", value)
    value = re.sub(
        r"(?i)\b(api[_ -]?key|secret|token)\b\s*[:=]\s*['\"]?([A-Za-z0-9._-]{8,})['\"]?",
        lambda m: f"{m.group(1)}=[REDACTED]",
        value,
    )
    return value


def _mask_payload(data: Any, **kwargs) -> Any:
    if isinstance(data, str):
        return _mask_string(data)
    if isinstance(data, dict):
        return {key: _mask_payload(value, **kwargs) for key, value in data.items()}
    if isinstance(data, list):
        return [_mask_payload(item, **kwargs) for item in data]
    if isinstance(data, tuple):
        return tuple(_mask_payload(item, **kwargs) for item in data)
    return data


def configure_langfuse() -> bool:
    global _LANGFUSE_INITIALIZED, _LANGFUSE_ENABLED, _LANGFUSE_INIT_ERROR

    if _LANGFUSE_INITIALIZED:
        return _LANGFUSE_ENABLED

    _LANGFUSE_INITIALIZED = True

    if not LANGFUSE_SDK_AVAILABLE:
        _LANGFUSE_INIT_ERROR = "langfuse SDK not installed"
        return False

    if not _env_flag("LANGFUSE_TRACING_ENABLED", True):
        _LANGFUSE_INIT_ERROR = "LANGFUSE_TRACING_ENABLED is disabled"
        return False

    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()

    if not public_key or not secret_key:
        _LANGFUSE_INIT_ERROR = "LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY is missing"
        return False

    init_kwargs: dict[str, Any] = {
        "public_key": public_key,
        "secret_key": secret_key,
        "release": APP_VERSION,
        "environment": os.getenv("LANGFUSE_TRACING_ENVIRONMENT", os.getenv("APP_MODE", "development")),
        "mask": _mask_payload,
    }
    base_url = _langfuse_base_url()
    if base_url:
        init_kwargs["base_url"] = base_url
        os.environ.setdefault("LANGFUSE_BASE_URL", base_url)

    try:
        _Langfuse(**init_kwargs)
        _LANGFUSE_ENABLED = True
        logger.info("Langfuse tracing enabled")
        return True
    except Exception as exc:
        _LANGFUSE_INIT_ERROR = f"{type(exc).__name__}: {exc}"
        logger.warning("Langfuse tracing disabled: %s", _LANGFUSE_INIT_ERROR)
        return False


def tracing_enabled() -> bool:
    return configure_langfuse()


def tracing_status() -> dict[str, Any]:
    enabled = configure_langfuse()
    return {
        "enabled": enabled,
        "sdk_available": LANGFUSE_SDK_AVAILABLE,
        "error": _LANGFUSE_INIT_ERROR,
        "base_url": _langfuse_base_url(),
        "environment": os.getenv("LANGFUSE_TRACING_ENVIRONMENT", os.getenv("APP_MODE", "development")),
    }


def get_langfuse_client():
    if not configure_langfuse() or _get_langfuse_client is None:
        return None
    return _get_langfuse_client()


def update_current_span(*, input: Any = None, output: Any = None, metadata: dict[str, Any] | None = None) -> None:
    client = get_langfuse_client()
    if client is None:
        return

    update_kwargs: dict[str, Any] = {}
    if input is not None:
        update_kwargs["input"] = input
    if output is not None:
        update_kwargs["output"] = output
    if metadata:
        update_kwargs["metadata"] = metadata
    if update_kwargs:
        client.update_current_span(**update_kwargs)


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
) -> Iterator[Any | None]:
    client = get_langfuse_client()
    if client is None:
        yield None
        return

    start_kwargs: dict[str, Any] = {"as_type": "span", "name": name}
    if trace_id_seed and _Langfuse is not None:
        start_kwargs["trace_context"] = {"trace_id": _Langfuse.create_trace_id(seed=trace_id_seed)}

    with client.start_as_current_observation(**start_kwargs) as span:
        if input_payload is not None or metadata:
            update_kwargs: dict[str, Any] = {}
            if input_payload is not None:
                update_kwargs["input"] = input_payload
            if metadata:
                update_kwargs["metadata"] = metadata
            span.update(**update_kwargs)

        with propagate_attributes(
            trace_name=name,
            session_id=session_id,
            user_id=user_id,
            tags=tags,
            metadata=metadata,
        ):
            yield span


def build_langchain_config(
    *,
    session_id: str | None = None,
    user_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
    run_name: str | None = None,
) -> dict[str, Any]:
    if not configure_langfuse() or _CallbackHandler is None:
        return {}

    config: dict[str, Any] = {"callbacks": [_CallbackHandler()]}
    merged_metadata = dict(metadata or {})
    if user_id:
        merged_metadata["langfuse_user_id"] = user_id
    if session_id:
        merged_metadata["langfuse_session_id"] = session_id
    if tags:
        merged_metadata["langfuse_tags"] = tags
    if merged_metadata:
        config["metadata"] = merged_metadata
    if run_name:
        config["run_name"] = run_name
    return config


@observe(name="langchain-runnable", capture_input=False, capture_output=False)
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
    update_current_span(metadata={"run_name": run_name, **(metadata or {})})
    config = build_langchain_config(
        session_id=session_id,
        user_id=user_id,
        tags=tags,
        metadata=metadata,
        run_name=run_name,
    )
    return runnable.invoke(inputs, config=config or None)


def shutdown_langfuse() -> None:
    client = get_langfuse_client()
    if client is None:
        return
    try:
        client.shutdown()
    except Exception as exc:
        logger.warning("Langfuse shutdown failed: %s", exc)
