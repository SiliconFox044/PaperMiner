"""Per-paper process locks for coordinating pipeline and deletion work."""

from __future__ import annotations

import threading


_locks_guard = threading.Lock()
_paper_locks: dict[str, threading.RLock] = {}


def get_paper_lock(paper_id: str) -> threading.RLock:
    """Return the shared in-process lock for one paper id."""
    with _locks_guard:
        lock = _paper_locks.get(paper_id)
        if lock is None:
            lock = threading.RLock()
            _paper_locks[paper_id] = lock
        return lock
