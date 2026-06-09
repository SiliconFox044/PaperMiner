"""Embedding helpers with process-wide batch concurrency control."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
import hashlib
import json
import logging
import os
import threading
import time
import traceback
from typing import Callable, List, Optional

import requests
from langchain_core.embeddings import Embeddings

from paperminer_observability import observe, update_current_span
from paperminer_runtime import ensure_runtime_environment

logger = logging.getLogger(__name__)
RUNTIME_PATHS = ensure_runtime_environment()

EMBEDDING_GLOBAL_MAX_CONCURRENCY = max(
    1,
    int(os.getenv("EMBEDDING_GLOBAL_MAX_CONCURRENCY", os.getenv("EMBEDDING_MAX_CONCURRENCY", "4"))),
)
_embedding_executor = ThreadPoolExecutor(
    max_workers=EMBEDDING_GLOBAL_MAX_CONCURRENCY,
    thread_name_prefix="embedding-global",
)
_failed_batches_write_lock = threading.Lock()
_embedding_counter_lock = threading.Lock()
_embedding_active_batches = 0
_RETRY_ATTEMPTS = 3
_RETRY_BACKOFF_SECONDS = (1.0, 2.0)


class EmbeddingAbortedError(RuntimeError):
    """Raised when embedding is cancelled by document state changes."""
    pass


class _RetryPause:
    """Tracks whether any running batch is waiting for a retry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._count = 0

    def begin(self) -> None:
        with self._lock:
            self._count += 1

    def end(self) -> None:
        with self._lock:
            self._count = max(0, self._count - 1)

    def is_paused(self) -> bool:
        with self._lock:
            return self._count > 0

try:
    from langchain_zhipu import ZhipuAIEmbeddings

    HAS_LANGCHAIN_ZHIPU = True
except ImportError:
    HAS_LANGCHAIN_ZHIPU = False


class ZhipuEmbeddings(Embeddings):
    """HTTP implementation for Zhipu AI embeddings."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("ZHIPU_API_KEY")
        if not self.api_key:
            raise ValueError("ZHIPU_API_KEY environment variable is not set")
        self.model = "embedding-3"
        self.base_url = "https://open.bigmodel.cn/api/paas/v4/embeddings"

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_single(text) for text in texts]

    def embed_query(self, text: str) -> List[float]:
        return self._embed_single(text)

    def _embed_single(self, text: str) -> List[float]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {"model": self.model, "input": text}
        response = requests.post(self.base_url, headers=headers, json=payload, timeout=30)
        response.raise_for_status()
        return response.json()["data"][0]["embedding"]


def get_embeddings() -> Embeddings:
    """Return a fresh embeddings client."""
    if HAS_LANGCHAIN_ZHIPU:
        api_key = os.getenv("ZHIPU_API_KEY")
        return ZhipuAIEmbeddings(model="embedding-3", api_key=api_key)
    return ZhipuEmbeddings()


def embed_batch_with_retry(embeddings: Embeddings, texts: List[str]) -> List[List[float]]:
    """Embed one batch with exponential-backoff retry."""
    return _embed_batch_with_retry_controlled(
        embeddings=embeddings,
        texts=texts,
        cancel_event=threading.Event(),
        should_abort=None,
        batch_index=None,
        retry_pause=None,
    )


def _build_failure_record(
    pdf_path: Optional[str],
    batch_index: int,
    batch_size: int,
    batch_start: int,
    total_documents: int,
    error: Exception,
) -> dict:
    return {
        "pdf_path": pdf_path,
        "batch_index": batch_index,
        "batch_size": batch_size,
        "error": str(error),
        "failed_at": datetime.now().isoformat(),
        "document_indices": list(range(batch_start, min(batch_start + batch_size, total_documents))),
    }


def _append_failed_batch_record(resolved_data_dir: str, failure_record: dict) -> str:
    failed_batches_path = os.path.join(resolved_data_dir, "failed_batches.jsonl")
    os.makedirs(resolved_data_dir, exist_ok=True)
    with _failed_batches_write_lock:
        with open(failed_batches_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(failure_record, ensure_ascii=False) + "\n")
    return failed_batches_path


def _should_abort_now(should_abort: Callable[[], bool] | None) -> bool:
    if should_abort is None:
        return False
    try:
        return bool(should_abort())
    except Exception:
        logger.warning("[embedding] should_abort callback failed", exc_info=True)
        return False


def _raise_if_cancelled(
    cancel_event: threading.Event,
    should_abort: Callable[[], bool] | None,
    batch_index: int | None = None,
) -> None:
    if cancel_event.is_set():
        raise EmbeddingAbortedError("Embedding batch processing was cancelled")
    if _should_abort_now(should_abort):
        cancel_event.set()
        suffix = f" before batch {batch_index}" if batch_index is not None else ""
        raise EmbeddingAbortedError(f"Embedding aborted by document state change{suffix}")


def _sleep_with_cancel(
    seconds: float,
    cancel_event: threading.Event,
    should_abort: Callable[[], bool] | None,
    batch_index: int | None,
) -> None:
    deadline = time.perf_counter() + seconds
    while True:
        _raise_if_cancelled(cancel_event, should_abort, batch_index)
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            return
        time.sleep(min(0.2, remaining))


def _embed_batch_with_retry_controlled(
    embeddings: Embeddings,
    texts: List[str],
    cancel_event: threading.Event,
    should_abort: Callable[[], bool] | None,
    batch_index: int | None,
    retry_pause: _RetryPause | None,
) -> List[List[float]]:
    retry_pause_started = False
    try:
        for attempt in range(1, _RETRY_ATTEMPTS + 1):
            _raise_if_cancelled(cancel_event, should_abort, batch_index)
            try:
                return embeddings.embed_documents(texts)
            except EmbeddingAbortedError:
                raise
            except Exception:
                if attempt >= _RETRY_ATTEMPTS:
                    raise
                if retry_pause is not None and not retry_pause_started:
                    retry_pause.begin()
                    retry_pause_started = True
                delay = _RETRY_BACKOFF_SECONDS[min(attempt - 1, len(_RETRY_BACKOFF_SECONDS) - 1)]
                logger.warning(
                    "[embedding] batch_retry index=%s attempt=%s next_delay=%.1fs",
                    batch_index,
                    attempt,
                    delay,
                    exc_info=True,
                )
                _sleep_with_cancel(delay, cancel_event, should_abort, batch_index)
    finally:
        if retry_pause is not None and retry_pause_started:
            retry_pause.end()
    raise RuntimeError("unreachable embedding retry state")


def _embed_single_batch(
    batch: List[str],
    batch_index: int,
    submitted_at: float,
    cancel_event: threading.Event,
    should_abort: Callable[[], bool] | None = None,
    retry_pause: _RetryPause | None = None,
) -> List[List[float]]:
    global _embedding_active_batches

    _raise_if_cancelled(cancel_event, should_abort, batch_index)
    started_at = time.perf_counter()
    with _embedding_counter_lock:
        _embedding_active_batches += 1
        active = _embedding_active_batches

    logger.info(
        "[embedding] batch_start index=%s wait_ms=%.2f active=%s limit=%s size=%s",
        batch_index,
        (started_at - submitted_at) * 1000,
        active,
        EMBEDDING_GLOBAL_MAX_CONCURRENCY,
        len(batch),
    )
    try:
        _raise_if_cancelled(cancel_event, should_abort, batch_index)
        return _embed_batch_with_retry_controlled(
            embeddings=get_embeddings(),
            texts=batch,
            cancel_event=cancel_event,
            should_abort=should_abort,
            batch_index=batch_index,
            retry_pause=retry_pause,
        )
    finally:
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        with _embedding_counter_lock:
            _embedding_active_batches -= 1
            active = _embedding_active_batches
        logger.info(
            "[embedding] batch_done index=%s elapsed_ms=%.2f active=%s limit=%s",
            batch_index,
            elapsed_ms,
            active,
            EMBEDDING_GLOBAL_MAX_CONCURRENCY,
        )


@observe(name="embed-documents-batch", capture_input=False, capture_output=False)
def embed_documents_batch(
    documents: List[str],
    batch_size: int = 16,
    pdf_path: Optional[str] = None,
    data_dir: str | None = None,
    should_abort: Callable[[], bool] | None = None,
) -> List[List[float]]:
    """Embed documents in batches using the process-wide shared executor."""
    resolved_data_dir = data_dir or str(RUNTIME_PATHS.data_dir)
    if batch_size <= 0:
        raise ValueError("batch_size must be greater than 0")
    if not documents:
        update_current_span(output={"embeddings_count": 0})
        return []

    cancel_event = threading.Event()
    retry_pause = _RetryPause()
    _raise_if_cancelled(cancel_event, should_abort)

    batches = [
        (batch_index, batch_start, documents[batch_start : batch_start + batch_size])
        for batch_index, batch_start in enumerate(range(0, len(documents), batch_size))
    ]
    update_current_span(
        metadata={
            "documents_count": len(documents),
            "batch_size": batch_size,
            "batches_count": len(batches),
            "embedding_global_max_concurrency": EMBEDDING_GLOBAL_MAX_CONCURRENCY,
            "pdf_path": pdf_path,
            "provider": "zhipu",
        }
    )

    results_by_index: dict[int, List[List[float]]] = {}
    future_to_batch = {}
    next_batch_to_submit = 0

    def submit_next_batch() -> bool:
        nonlocal next_batch_to_submit
        if next_batch_to_submit >= len(batches):
            return False
        _raise_if_cancelled(cancel_event, should_abort)
        batch_index, batch_start, batch = batches[next_batch_to_submit]
        submitted_at = time.perf_counter()
        future = _embedding_executor.submit(
            _embed_single_batch,
            batch,
            batch_index,
            submitted_at,
            cancel_event,
            should_abort,
            retry_pause,
        )
        future_to_batch[future] = (batch_index, batch_start, batch)
        next_batch_to_submit += 1
        return True

    for _ in range(min(EMBEDDING_GLOBAL_MAX_CONCURRENCY, len(batches))):
        submit_next_batch()

    try:
        while future_to_batch:
            done_futures, _ = wait(future_to_batch, return_when=FIRST_COMPLETED)
            for future in done_futures:
                batch_index, batch_start, batch = future_to_batch.pop(future)
                try:
                    batch_result = future.result()
                    if len(batch_result) != len(batch):
                        raise ValueError(
                            f"embedding result count mismatch for batch {batch_index}: "
                            f"expected {len(batch)}, got {len(batch_result)}"
                        )
                    results_by_index[batch_index] = batch_result
                except EmbeddingAbortedError:
                    cancel_event.set()
                    update_current_span(
                        output={"status": "aborted", "aborted_batch_index": batch_index},
                        metadata={"status": "aborted"},
                    )
                    raise
                except Exception as e:
                    cancel_event.set()
                    failure_record = _build_failure_record(
                        pdf_path=pdf_path,
                        batch_index=batch_index,
                        batch_size=len(batch),
                        batch_start=batch_start,
                        total_documents=len(documents),
                        error=e,
                    )
                    logger.error("Batch %s failed: %s", batch_index, traceback.format_exc())
                    update_current_span(
                        output={
                            "failed_batch_index": batch_index,
                            "error_type": type(e).__name__,
                            "error_message": str(e),
                        },
                        metadata={"status": "failed"},
                    )
                    failed_batches_path = _append_failed_batch_record(resolved_data_dir, failure_record)
                    for pending_future in future_to_batch:
                        pending_future.cancel()
                    raise RuntimeError(
                        f"Batch {batch_index} failed after 3 retries. "
                        f"PDF: {pdf_path}, Error: {e}. "
                        f"See {failed_batches_path} for details."
                    ) from e

                _raise_if_cancelled(cancel_event, should_abort)
                while (
                    next_batch_to_submit < len(batches)
                    and len(future_to_batch) < EMBEDDING_GLOBAL_MAX_CONCURRENCY
                    and not retry_pause.is_paused()
                ):
                    submit_next_batch()
    finally:
        for pending_future in list(future_to_batch):
            pending_future.cancel()

    all_embeddings: List[List[float]] = []
    for batch_index, _, _ in batches:
        all_embeddings.extend(results_by_index[batch_index])

    if len(all_embeddings) != len(documents):
        raise RuntimeError(
            f"embedding result count mismatch: expected {len(documents)}, got {len(all_embeddings)}"
        )

    update_current_span(output={"embeddings_count": len(all_embeddings)})
    return all_embeddings


def compute_md5(file_path: str) -> str:
    """Return the MD5 hex digest for a file."""
    hash_md5 = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest()
