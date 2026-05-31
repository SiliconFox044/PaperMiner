"""Idempotent cleanup helpers used before retrying failed documents."""

from __future__ import annotations

import logging
from pathlib import Path

from Paper_RAG.pipeline.vector_store import count_paper_vectors, delete_paper_vectors
from Paper_RAG.registry.md5_records import remove_md5_by_paper_id
from Paper_RAG.registry.paper_registry import load_registry
from paperminer_runtime import ensure_runtime_environment


logger = logging.getLogger(__name__)
RUNTIME_PATHS = ensure_runtime_environment()


def cleanup_for_retry(paper_id: str) -> dict:
    """Clean partial artifacts before retrying a failed document.

    Missing artifacts are treated as already-clean. This is important for
    failures that happen early, such as MinerU parsing failures before Qdrant
    has created a collection or written any vectors.
    """
    result = {
        "success": False,
        "paper_id": paper_id,
        "steps": {},
    }

    try:
        vectors_before = count_paper_vectors(paper_id)
        if vectors_before > 0:
            delete_paper_vectors(paper_id)
            vectors_after = count_paper_vectors(paper_id)
        else:
            vectors_after = 0

        result["steps"]["qdrant"] = {
            "ok": vectors_after == 0,
            "msg": (
                f"removed vectors, before={vectors_before}, after={vectors_after}"
                if vectors_before > 0
                else "no vectors found; skipped"
            ),
            "vectors_before": vectors_before,
            "vectors_after": vectors_after,
        }
    except Exception as exc:
        logger.exception("[%s] Qdrant cleanup failed", paper_id)
        result["steps"]["qdrant"] = {"ok": False, "msg": repr(exc)}

    try:
        paper_dir = Path(RUNTIME_PATHS.papers_dir) / paper_id
        removed = []
        if paper_dir.exists():
            for entry in paper_dir.iterdir():
                if entry.name == "source.pdf":
                    continue
                if entry.is_dir():
                    # Keep this conservative: derived stage directories are safe
                    # to remove, while source.pdf remains the retry input.
                    import shutil

                    shutil.rmtree(entry)
                else:
                    entry.unlink()
                removed.append(entry.name)
        result["steps"]["files"] = {
            "ok": True,
            "msg": "derived files removed" if removed else "no derived files found; skipped",
            "removed": removed,
        }
    except Exception as exc:
        logger.exception("[%s] derived-file cleanup failed", paper_id)
        result["steps"]["files"] = {"ok": False, "msg": repr(exc)}

    try:
        ok, msg = remove_md5_by_paper_id(paper_id)
        result["steps"]["md5"] = {"ok": ok, "msg": msg}
    except Exception as exc:
        logger.exception("[%s] md5_records cleanup failed", paper_id)
        result["steps"]["md5"] = {"ok": False, "msg": repr(exc)}

    try:
        registry = load_registry()
        result["steps"]["registry"] = {
            "ok": paper_id in registry.get("papers", {}),
            "msg": "registry entry found"
            if paper_id in registry.get("papers", {})
            else "registry entry missing",
        }
    except Exception as exc:
        logger.exception("[%s] registry check failed", paper_id)
        result["steps"]["registry"] = {"ok": False, "msg": repr(exc)}

    result["success"] = all(step.get("ok", False) for step in result["steps"].values())
    return result
