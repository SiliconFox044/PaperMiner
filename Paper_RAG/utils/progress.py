"""Shared structured runtime logger.

These events are the same progress messages that used to be visible in the
development terminal. They are still written to stderr, and desktop builds also
persist them as newline-delimited JSON under the runtime log directory.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path


_write_lock = threading.Lock()


def _event_log_path() -> Path | None:
    log_dir = os.getenv("APP_LOG_DIR") or os.getenv("PAPERMINER_LOG_DIR")
    if not log_dir:
        return None
    return Path(log_dir) / "runtime-events.ndjson"


def progress_log(**kwargs) -> None:
    """Write a structured runtime event to stderr and runtime-events.ndjson."""
    payload = {"timestamp": datetime.now().isoformat(timespec="milliseconds"), **kwargs}
    line = json.dumps(payload, ensure_ascii=False)

    sys.stderr.write(line + "\n")
    sys.stderr.flush()

    path = _event_log_path()
    if path is None:
        return

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _write_lock:
            with path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:
        # Logging must never break the main request path.
        pass
