"""PaperMiner HTTP API Server.

独立 Web 服务入口，不修改 Paper_RAG/ 内部模块。

开发时可通过 python server.py 或 uvicorn server:app --reload --port 8000 启动。
"""

import asyncio
import json
import logging
import sys
import os
import socket
import shutil
import tempfile
import threading
import queue
import uuid
from dataclasses import dataclass
from datetime import datetime
from hashlib import md5
from pathlib import Path
from time import perf_counter
from typing import Any, Literal, Optional

os.environ['NO_PROXY'] = '*' 

# 鈹€鈹€ 璺緞鍒濆鍖栵紙蹇呴』浼樺厛锛夆攢鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
sys.path.insert(0, os.path.dirname(__file__))

from paperminer_runtime import (
    APP_VERSION,
    ensure_runtime_environment,
    get_api_key_status,
    get_migration_status,
    import_legacy_state,
    is_configuration_complete,
)
from paperminer_observability import invoke_langchain_runnable, shutdown_observability, start_observation

RUNTIME_PATHS = ensure_runtime_environment()

# 鈹€鈹€ FastAPI 妗嗘灦鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
from fastapi import FastAPI, HTTPException, Query, UploadFile, File, Body, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import requests

# 鈹€鈹€ Paper_RAG 鏍稿績妯″潡瀵煎叆鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
from Paper_RAG.core.main import answer_question, get_retriever, COLLECTION_NAME
from Paper_RAG.registry.paper_registry import (
    load_registry,
    save_registry,
    get_folder_tree,
    create_folder,
    rename_folder,
    delete_folder,
    move_paper_to_folder,
    update_paper_status,
    delete_single_paper,
)
from Paper_RAG.registry.paper_locks import get_paper_lock
from Paper_RAG.pipeline.vector_store import get_vector_store, add_chunks_to_vector_store
from Paper_RAG.pipeline.pdf_parser import parse_pdf
from Paper_RAG.pipeline.text_cleaner import clean_markdown
from Paper_RAG.pipeline.chunk_splitter import split_chunks
from Paper_RAG.pipeline.embedding import embed_documents_batch, compute_md5
from Paper_RAG.utils.progress import progress_log

# 鈹€鈹€ 椤圭洰璺緞甯搁噺鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
DATA_DIR = str(RUNTIME_PATHS.data_dir)
PIPELINE_MAX_WORKERS = 4
UPLOAD_QUEUE_MAXSIZE = 20

# 鈹€鈹€ 鏃ュ織閰嶇疆鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# 鈹€鈹€ 鏃ュ織宸ュ叿甯搁噺 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
LOG_PREFIX = "PROGRESS"

# 闃舵鍚嶇О甯搁噺
S_REQUEST_START = "request_start"
S_REQUEST_DONE = "request_done"
S_RETRIEVE = "retrieve"
S_RETRIEVE_START = "retrieve_start"
S_RETRIEVE_DONE = "retrieve_done"
S_LLM_ANALYSIS = "llm_analysis"
S_LLM_ANALYSIS_START = "llm_analysis_start"
S_LLM_ANALYSIS_DONE = "llm_analysis_done"
S_JSON_PARSE = "json_parse"
S_JSON_PARSE_DONE = "json_parse_done"
S_JSON_PARSE_FAIL = "json_parse_fail"
S_GENERATE = "generate"
S_GENERATE_START = "generate_start"
S_GENERATE_DONE = "generate_done"
S_QA_GENERATE = "qa_generate"
S_QA_GENERATE_START = "qa_generate_start"
S_QA_GENERATE_DONE = "qa_generate_done"
S_OPINION_GENERATE = "opinion_generate"
S_OPINION_GENERATE_START = "opinion_generate_start"
S_OPINION_GENERATE_DONE = "opinion_generate_done"
S_JSON_PARSE_START = "json_parse_start"
S_EMPTY_RETURN = "empty_return"
S_NO_QUALITY_DOCS = "no_quality_docs"

# 鈹€鈹€ 鏃ュ織杈呭姪鍑芥暟 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€


def _gen_request_id() -> str:
    """Endpoint handler."""
    return uuid.uuid4().hex[:16]


def _log(module: str, api: str, request_id: str, stage: str, status: str,
        elapsed_ms: float = 0, **kwargs):
    """缁熶竴鏃ュ織杈撳嚭"""
    base = {
        "module": module,
        "api": api,
        "request_id": request_id,
        "stage": stage,
        "status": status,
        "elapsed_ms": round(elapsed_ms, 2) if elapsed_ms else 0,
    }
    base.update(kwargs)
    progress_log(**base)


def _exc_summary(e: Exception, max_len: int = 80) -> str:
    """Endpoint handler."""
    msg = f"{type(e).__name__}: {str(e)}"
    return msg[:max_len] if len(msg) > max_len else msg

# 鈹€鈹€ FastAPI 搴旂敤鍒濆鍖栤攢鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
@dataclass(frozen=True)
class UploadJob:
    paper_id: str
    source_pdf_path: str
    original_filename: str
    task_token: str
    request_id: str
    queued_at: float


def _utc_now_iso() -> str:
    return datetime.utcnow().isoformat()


def _parse_chunk_count(paper_id: str, full_md5: str | None = None) -> int:
    chunks_json_path = RUNTIME_PATHS.papers_dir / paper_id / "chunks.json"
    if chunks_json_path.exists():
        try:
            with open(chunks_json_path, "r", encoding="utf-8") as f:
                chunks = json.load(f)
            if isinstance(chunks, list):
                return len(chunks)
        except Exception:
            logger.warning("[%s] failed to read chunks.json for chunk_count", paper_id, exc_info=True)

    try:
        from Paper_RAG.registry.md5_records import load_md5_records

        md5_records = load_md5_records()
        if full_md5 and full_md5 in md5_records:
            return int(md5_records[full_md5].get("chunk_count", 0) or 0)
        for recorded_md5, meta in md5_records.items():
            if recorded_md5.startswith(paper_id):
                return int(meta.get("chunk_count", 0) or 0)
    except Exception:
        logger.warning("[%s] failed to read md5_records for chunk_count", paper_id, exc_info=True)
    return 0


class UploadQueueFullError(RuntimeError):
    pass


class UploadJobManager:
    def __init__(self, max_workers: int, max_unfinished: int):
        self.max_workers = max_workers
        self.max_unfinished = max_unfinished
        self.queue: queue.Queue[UploadJob] = queue.Queue(maxsize=max_unfinished)
        self.lock = threading.RLock()
        self._started = False
        self._workers: list[threading.Thread] = []
        self._active: dict[str, str] = {}
        self._submitted: dict[str, str] = {}

    def start(self) -> None:
        with self.lock:
            if self._started:
                return
            self._started = True
            for index in range(self.max_workers):
                worker = threading.Thread(
                    target=self._worker_loop,
                    name=f"upload-pipeline-worker-{index + 1}",
                    daemon=True,
                )
                worker.start()
                self._workers.append(worker)
            logger.info(
                "[upload-queue] started workers=%s max_unfinished=%s",
                self.max_workers,
                self.max_unfinished,
            )

    def status(self) -> dict:
        with self.lock:
            return {
                "queue_size": self.queue.qsize(),
                "active_workers": len(self._active),
                "max_workers": self.max_workers,
                "max_unfinished": self.max_unfinished,
                "submitted_jobs": len(self._submitted),
            }

    def count_unfinished_locked(self, registry: dict) -> int:
        return sum(
            1
            for paper in registry.get("papers", {}).values()
            if paper.get("status") in ("queued", "processing")
        )

    def has_capacity_locked(self, registry: dict) -> bool:
        return self.count_unfinished_locked(registry) < self.max_unfinished

    def submit_locked(self, job: UploadJob) -> None:
        existing_token = self._submitted.get(job.paper_id)
        if existing_token == job.task_token:
            logger.info("[upload-queue] duplicate submit skipped paper_id=%s", job.paper_id)
            return
        try:
            self.queue.put_nowait(job)
        except queue.Full as exc:
            raise UploadQueueFullError("upload queue is full") from exc
        self._submitted[job.paper_id] = job.task_token
        logger.info(
            "[upload-queue] submitted paper_id=%s qsize=%s active=%s",
            job.paper_id,
            self.queue.qsize(),
            len(self._active),
        )

    def submit_existing(self, job: UploadJob) -> None:
        with self.lock:
            self.submit_locked(job)

    def restore_unfinished_jobs(self) -> int:
        restored = 0
        with self.lock:
            registry = load_registry()
            papers = registry.get("papers", {})
            changed = False
            for paper_id, paper in papers.items():
                status = paper.get("status")
                if status not in ("queued", "processing"):
                    continue
                if restored >= self.max_unfinished:
                    paper["status"] = "failed"
                    paper["error_msg"] = "Upload queue capacity exceeded during startup restore; please retry"
                    changed = True
                    continue
                source_pdf_path = paper.get("pdf_path") or str(RUNTIME_PATHS.papers_dir / paper_id / "source.pdf")
                if not os.path.exists(source_pdf_path):
                    paper["status"] = "failed"
                    paper["error_msg"] = "source.pdf missing during startup restore"
                    changed = True
                    continue
                if status == "processing":
                    paper["status"] = "queued"
                    paper["error_msg"] = "Recovered after service restart"
                    changed = True
                task_token = paper.get("task_token") or str(uuid.uuid4())
                if paper.get("task_token") != task_token:
                    paper["task_token"] = task_token
                    changed = True
                self.submit_locked(
                    UploadJob(
                        paper_id=paper_id,
                        source_pdf_path=source_pdf_path,
                        original_filename=paper.get("original_filename", paper_id),
                        task_token=task_token,
                        request_id="startup-restore",
                        queued_at=perf_counter(),
                    )
                )
                restored += 1
            if changed:
                save_registry(registry)
        if restored:
            logger.info("[upload-queue] restored unfinished jobs count=%s", restored)
        return restored

    def _worker_loop(self) -> None:
        while True:
            job = self.queue.get()
            try:
                self._run_job(job)
            finally:
                with self.lock:
                    if self._submitted.get(job.paper_id) == job.task_token:
                        self._submitted.pop(job.paper_id, None)
                    self._active.pop(job.paper_id, None)
                self.queue.task_done()

    def _transition_to_processing(self, job: UploadJob) -> bool:
        with get_paper_lock(job.paper_id):
            with self.lock:
                registry = load_registry()
                paper = registry.get("papers", {}).get(job.paper_id)
                if not paper:
                    logger.info("[%s] worker skip: registry record missing", job.paper_id)
                    return False
                if paper.get("task_token") != job.task_token:
                    logger.info("[%s] worker skip: stale task_token", job.paper_id)
                    return False
                if paper.get("status") != "queued":
                    logger.info("[%s] worker skip: status=%s", job.paper_id, paper.get("status"))
                    return False
                paper["status"] = "processing"
                paper["error_msg"] = None
                paper["processing_started_at"] = _utc_now_iso()
                save_registry(registry)
                self._active[job.paper_id] = job.task_token
                logger.info(
                    "[upload-queue] start paper_id=%s wait_ms=%.2f qsize=%s active=%s",
                    job.paper_id,
                    (perf_counter() - job.queued_at) * 1000,
                    self.queue.qsize(),
                    len(self._active),
                )
                return True

    def _should_abort(self, job: UploadJob) -> bool:
        try:
            registry = load_registry()
            paper = registry.get("papers", {}).get(job.paper_id)
            if not paper:
                logger.info("[%s] abort: registry record missing", job.paper_id)
                return True
            if paper.get("task_token") != job.task_token:
                logger.info("[%s] abort: task_token changed", job.paper_id)
                return True
            if paper.get("status") == "deleting":
                logger.info("[%s] abort: status=deleting", job.paper_id)
                return True
            return False
        except Exception:
            return False

    def _finish_success(self, job: UploadJob, chunk_count: int) -> None:
        with get_paper_lock(job.paper_id):
            with self.lock:
                registry = load_registry()
                paper = registry.get("papers", {}).get(job.paper_id)
                if not paper:
                    logger.info("[%s] completed write skipped: registry record missing", job.paper_id)
                    return
                if paper.get("task_token") != job.task_token:
                    logger.info("[%s] completed write skipped: stale task_token", job.paper_id)
                    return
                if paper.get("status") == "deleting":
                    logger.info("[%s] completed write skipped: status=deleting", job.paper_id)
                    return
                paper["status"] = "completed"
                paper["chunk_count"] = chunk_count
                paper["completed_at"] = _utc_now_iso()
                paper["error_msg"] = None
                save_registry(registry)

    def _finish_failed(self, job: UploadJob, error: BaseException) -> None:
        with get_paper_lock(job.paper_id):
            with self.lock:
                registry = load_registry()
                paper = registry.get("papers", {}).get(job.paper_id)
                if not paper:
                    logger.info("[%s] failed write skipped: registry record missing", job.paper_id)
                    return
                if paper.get("task_token") != job.task_token:
                    logger.info("[%s] failed write skipped: stale task_token", job.paper_id)
                    return
                if paper.get("status") == "deleting":
                    logger.info("[%s] failed write skipped: status=deleting", job.paper_id)
                    return
                paper["status"] = "failed"
                paper["error_msg"] = str(error)
                save_registry(registry)

    def _run_job(self, job: UploadJob) -> None:
        if not self._transition_to_processing(job):
            return

        t0 = perf_counter()
        try:
            from Paper_RAG.core.main import PipelineAbortedError, process_pdf_pipeline

            _log(
                "1",
                "/api/upload-worker",
                job.request_id,
                "pipeline_start",
                "start",
                paper_id=job.paper_id,
                filename=job.original_filename,
                queue_status=self.status(),
            )
            result = process_pdf_pipeline(
                job.source_pdf_path,
                job.original_filename,
                should_abort=lambda: self._should_abort(job),
            )
            full_md5 = compute_md5(job.source_pdf_path) if os.path.exists(job.source_pdf_path) else None
            chunk_count = _parse_chunk_count(job.paper_id, full_md5)
            self._finish_success(job, chunk_count)
            _log(
                "1",
                "/api/upload-worker",
                job.request_id,
                "pipeline_done",
                "done",
                elapsed_ms=(perf_counter() - t0) * 1000,
                paper_id=job.paper_id,
                chunk_count=chunk_count,
            )
            logger.info("[%s] pipeline completed chunk_count=%s result=%s", job.paper_id, chunk_count, result)
        except PipelineAbortedError as exc:
            logger.info("[%s] pipeline aborted: %s", job.paper_id, exc)
        except BaseException as exc:
            logger.exception("[PIPELINE] processing failed paper_id=%s: %s", job.paper_id, exc)
            _log(
                "1",
                "/api/upload-worker",
                job.request_id,
                "pipeline_fail",
                "fail",
                elapsed_ms=(perf_counter() - t0) * 1000,
                paper_id=job.paper_id,
                error_type=type(exc).__name__,
                error_msg=str(exc),
            )
            self._finish_failed(job, exc)


UPLOAD_JOB_MANAGER = UploadJobManager(
    max_workers=PIPELINE_MAX_WORKERS,
    max_unfinished=UPLOAD_QUEUE_MAXSIZE,
)

app = FastAPI(title="PaperMiner API")

if RUNTIME_PATHS.mode == "development":
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


# 鈹€鈹€ 鍚姩鎸囩汗鏃ュ織 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
@app.on_event("startup")
async def _boot_log():
    import platform
    import datetime
    progress_log(
        module="boot",
        api="server",
        stage="server_start",
        status="start",
        elapsed_ms=0,
        pid=os.getpid(),
        hostname=platform.node(),
        timestamp=datetime.datetime.now().isoformat(),
        python_version=platform.python_version(),
    )

    UPLOAD_JOB_MANAGER.start()
    restored = UPLOAD_JOB_MANAGER.restore_unfinished_jobs()
    logger.info("[startup] upload workers ready; restored_jobs=%s", restored)


@app.on_event("shutdown")
async def _shutdown_observability():
    shutdown_observability()


# 鈹€鈹€ 妫€绱㈠巻鍙叉寔涔呭寲 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
HISTORY_DIR = RUNTIME_PATHS.history_dir
HISTORY_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/api/history/opinion")
def get_opinion_history():
    path = HISTORY_DIR / "opinion.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@app.post("/api/history/opinion")
def save_opinion_history(body: list = Body(...)):
    path = HISTORY_DIR / "opinion.json"
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True}


@app.get("/api/history/qa")
def get_qa_history():
    path = HISTORY_DIR / "qa.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@app.post("/api/history/qa")
def save_qa_history(body: list = Body(...)):
    path = HISTORY_DIR / "qa.json"
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True}


@app.get("/api/history/qa/current")
def get_qa_current():
    path = HISTORY_DIR / "qa_current.json"
    if not path.exists():
        return {"id": None}
    return json.loads(path.read_text(encoding="utf-8"))


@app.post("/api/history/qa/current")
def save_qa_current(body: dict = Body(...)):
    path = HISTORY_DIR / "qa_current.json"
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True}


# 鈹€鈹€ 鍏ㄥ眬鍗曚緥鍒濆鍖栤攢鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
_searcher = None
_qa_chain = None
_qa_stream_chain = None
_opinion_stream_chain = None


def get_searcher():
    """Return the shared retriever instance."""
    global _searcher
    if _searcher is None:
        _searcher = get_retriever(
            collection_name=COLLECTION_NAME,
            retrieval_mode="demo",
            data_dir=DATA_DIR,
        )
    return _searcher


def get_qa_chain():
    """Return the shared QA chain instance."""
    global _qa_chain
    if _qa_chain is None:
        from Paper_RAG.generation.generation import create_qa_chain
        _qa_chain = create_qa_chain()
    return _qa_chain


def get_qa_stream_chain():
    """Return the shared streaming QA chain instance."""
    global _qa_stream_chain
    if _qa_stream_chain is None:
        from Paper_RAG.generation.generation import create_qa_stream_chain
        _qa_stream_chain = create_qa_stream_chain()
    return _qa_stream_chain


def get_opinion_stream_chain():
    """Return the shared streaming opinion-analysis chain instance."""
    global _opinion_stream_chain
    if _opinion_stream_chain is None:
        from Paper_RAG.generation.generation import create_generation_stream_chain
        _opinion_stream_chain = create_generation_stream_chain()
    return _opinion_stream_chain


# 鈹€鈹€ Pydantic 璇锋眰/鍝嶅簲妯″瀷鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1, description="检索文本")
    top_k: int = Field(default=5, ge=3, le=20, description="返回结果数量")
    paper_ids: list[str] = Field(default_factory=list, description="限定检索范围的文档 ID 列表")


class RetrieveResultItem(BaseModel):
    id: str
    source: str
    similarity: float
    text: str
    path: str


class RetrieveResponse(BaseModel):
    results: list[RetrieveResultItem]
    analysis: Optional[str] = None
    analysis_sources: Optional[list[dict]] = None


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, description="历史消息内容")


class AnswerRequest(BaseModel):
    question: str = Field(..., min_length=1, description="问题文本")
    paper_ids: list[str] = Field(default_factory=list, description="限定检索范围的 paper_id 列表（MD5 前 8 位）")
    mode: str = Field(default="qa", description="生成模式：qa=知识问答，opinion=观点搜索引用")
    history: list[HistoryMessage] = Field(default_factory=list, description="最近会话历史，仅供模块三 QA 使用")


class SourceItem(BaseModel):
    file: str
    path: str
    excerpt: str


class AnswerResponse(BaseModel):
    answer: str
    sources: list[SourceItem]


class HealthResponse(BaseModel):
    status: str


class DocumentRecord(BaseModel):
    id: str
    title: str
    addedDate: str
    status: str
    folder_id: str


class FolderNode(BaseModel):
    id: str
    name: str
    parent_id: Optional[str] = None
    is_system: bool = False
    children: Optional[list["FolderNode"]] = None


class DocumentLibraryResponse(BaseModel):
    folders: list[FolderNode]
    documents: list[DocumentRecord]


class UploadResponse(BaseModel):
    status: str
    paper_id: str


class CreateFolderRequest(BaseModel):
    name: str
    parent_id: Optional[str] = None


class RenameFolderRequest(BaseModel):
    name: str


class MovePaperRequest(BaseModel):
    folder_id: str


class DeleteFolderResponse(BaseModel):
    deleted_folders: list[str]
    moved_papers: list[str]


class DeleteDocumentResponse(BaseModel):
    status: str  # "deleted" | "failed" | "partial"
    delete_status: str  # "completed" | "partial" | "failed"
    detail: str
    paper_id: str | None = None
    filename: str | None = None
    vectors_before: int | None = None
    vectors_after: int | None = None
    local_deleted: bool | None = None


class BootstrapDirectories(BaseModel):
    root: str
    data: str
    config: str
    logs: str
    frontend_dist: str


class SettingsProviderStatus(BaseModel):
    env_name: str
    configured: bool
    masked: str | None = None


class BootstrapResponse(BaseModel):
    version: str
    mode: str
    configuration_complete: bool
    frontend_ready: bool
    migration: dict
    settings_status: dict[str, SettingsProviderStatus]
    directories: BootstrapDirectories


class SaveApiKeysRequest(BaseModel):
    deepseek: str | None = None
    zhipu: str | None = None
    siliconflow: str | None = None
    mineru: str | None = None


class ValidateApiKeysRequest(BaseModel):
    deepseek: str | None = None
    zhipu: str | None = None
    siliconflow: str | None = None
    mineru: str | None = None


class ValidateProviderResult(BaseModel):
    configured: bool
    valid: bool | None = None
    message: str


class ValidateApiKeysResponse(BaseModel):
    results: dict[str, ValidateProviderResult]


class MigrateLegacyRequest(BaseModel):
    overwrite: bool = False


# 鈹€鈹€ 杈呭姪鍑芥暟鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

def _doc_metadata_value(doc, key: str, default=None):
    value = doc.metadata.get(key)
    if value is not None:
        return value
    nested = doc.metadata.get("metadata")
    if isinstance(nested, dict):
        return nested.get(key, default)
    return default


def _source_from_registry(paper_id: str | None) -> str | None:
    if not paper_id:
        return None
    try:
        paper = load_registry().get("papers", {}).get(paper_id)
    except Exception:
        return None
    if not paper:
        return None
    return paper.get("original_filename")


def _doc_to_result_item(doc) -> RetrieveResultItem:
    """Convert a retrieved Document into the frontend response shape."""
    headings = _doc_metadata_value(doc, "headings", [])
    if isinstance(headings, list):
        path_str = " > ".join(headings)
    else:
        path_str = str(headings)
    doc_id = md5(doc.page_content[:100].encode()).hexdigest()[:16]
    similarity = float(_doc_metadata_value(doc, "relevance_score", 0.0))
    paper_id = _doc_metadata_value(doc, "paper_id")
    source = (
        _doc_metadata_value(doc, "source_file")
        or _source_from_registry(paper_id)
        or "未知来源"
    )
    return RetrieveResultItem(
        id=doc_id,
        source=source,
        similarity=round(similarity, 4),
        text=doc.page_content,
        path=path_str,
    )


def _doc_to_source_item(doc) -> SourceItem:
    """Convert a retrieved Document into the frontend source panel shape."""
    headings = _doc_metadata_value(doc, "headings", [])
    if isinstance(headings, list):
        path_str = " > ".join(headings)
    else:
        path_str = str(headings)
    paper_id = _doc_metadata_value(doc, "paper_id")
    source = (
        _doc_metadata_value(doc, "source_file")
        or _source_from_registry(paper_id)
        or "未知来源"
    )
    excerpt = " ".join(doc.page_content.strip().split())
    if len(excerpt) > 180:
        excerpt = f"{excerpt[:177].rstrip()}..."
    return SourceItem(file=source, path=path_str, excerpt=excerpt)


def _build_sources_from_docs(docs: list, limit: int = 6) -> list[SourceItem]:
    """Build a stable list of source items directly from retrieved documents."""
    items: list[SourceItem] = []
    seen: set[tuple[str, str, str]] = set()
    for doc in docs:
        source_item = _doc_to_source_item(doc)
        key = (source_item.file, source_item.path, source_item.excerpt)
        if key in seen:
            continue
        seen.add(key)
        items.append(source_item)
        if len(items) >= limit:
            break
    return items


def _select_retrieve_docs_for_llm(docs: list, *, used_fallback: bool) -> list:
    """Select the subset of retrieval docs that should be sent to the module-2 LLM."""
    if used_fallback:
        return docs[:5]

    similarity_threshold = 0.7
    high_quality_docs = [
        doc for doc in docs
        if float(_doc_metadata_value(doc, "relevance_score", 0.0) or 0.0) > similarity_threshold
    ]
    return high_quality_docs[:5]


def _stream_event(payload: dict[str, Any]) -> bytes:
    """Encode one NDJSON event for the frontend stream reader."""
    return (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")


def _stream_accepts_ndjson(http_request: Request) -> bool:
    accept = http_request.headers.get("accept", "")
    response_mode = http_request.headers.get("x-response-mode", "")
    return (
        "application/x-ndjson" in accept
        or response_mode.lower() == "stream"
    )


MAX_HISTORY_TURNS = 5
MAX_HISTORY_MESSAGES = MAX_HISTORY_TURNS * 2
MAX_HISTORY_MESSAGE_CHARS = 1200
MAX_HISTORY_TOTAL_CHARS = 8000


def _trim_history_content(content: str, limit: int = MAX_HISTORY_MESSAGE_CHARS) -> str:
    trimmed = content.strip()
    if len(trimmed) <= limit:
        return trimmed
    return f"{trimmed[:limit - 3].rstrip()}..."


def _sanitize_history_messages(history: list[HistoryMessage]) -> list[HistoryMessage]:
    if not history:
        return []

    turns: list[tuple[HistoryMessage, HistoryMessage]] = []
    pending_user: HistoryMessage | None = None

    for message in history:
        content = _trim_history_content(message.content)
        if not content:
            continue

        cleaned = HistoryMessage(role=message.role, content=content)
        if cleaned.role == "user":
            pending_user = cleaned
            continue
        if pending_user is None:
            continue
        turns.append((pending_user, cleaned))
        pending_user = None

    selected_turns: list[tuple[HistoryMessage, HistoryMessage]] = []
    total_chars = 0

    for turn in reversed(turns):
        turn_chars = len(turn[0].content) + len(turn[1].content)
        if selected_turns and (
            len(selected_turns) >= MAX_HISTORY_TURNS
            or total_chars + turn_chars > MAX_HISTORY_TOTAL_CHARS
        ):
            break
        selected_turns.append(turn)
        total_chars += turn_chars

    selected_turns.reverse()
    flattened = [message for turn in selected_turns for message in turn]
    return flattened[:MAX_HISTORY_MESSAGES]


def _sync_answer_search(
    request: AnswerRequest,
    *,
    request_id: str,
    session_id: str | None,
    user_id: str | None,
    trace_metadata: dict[str, Any],
    paper_ids_count: int,
) -> dict[str, Any]:
    """Run retrieval and rerank synchronously for /api/answer callers."""
    with start_observation(
        "api.answer.worker",
        metadata=trace_metadata,
        trace_id_seed=request_id,
        session_id=session_id,
        user_id=user_id,
        tags=["api", "answer", "worker"],
    ):
        searcher = get_searcher()
        used_fallback = False
        fallback_reason = None

        if not request.paper_ids:
            try:
                docs = searcher.retrieve_and_rerank(request.question)
            except Exception as rerank_err:
                used_fallback = True
                fallback_reason = _exc_summary(rerank_err)
                logger.warning(f"Reranker 失败，降级到纯向量检索: {rerank_err}")
                with start_observation(
                    "api.answer.vector-fallback",
                    metadata={"request_id": request_id, "paper_ids_count": paper_ids_count},
                ):
                    docs = searcher.get_retriever().invoke(request.question)
                docs = searcher.hydrate_documents(docs)
        else:
            try:
                docs = searcher.retrieve_and_rerank(request.question, request.paper_ids)
            except Exception as rerank_err:
                used_fallback = True
                fallback_reason = _exc_summary(rerank_err)
                logger.warning(f"Reranker 失败，降级到纯向量检索: {rerank_err}")
                with start_observation(
                    "api.answer.vector-fallback",
                    metadata={"request_id": request_id, "paper_ids_count": paper_ids_count},
                ):
                    all_docs = searcher.get_retriever().invoke(request.question)
                all_docs = searcher.hydrate_documents(all_docs)
                docs = [
                    doc for doc in all_docs
                    if doc.metadata.get("paper_id") in request.paper_ids
                    or doc.metadata.get("metadata.paper_id") in request.paper_ids
                ]

        return {
            "docs": docs,
            "used_fallback": used_fallback,
            "fallback_reason": fallback_reason,
        }


def _sync_retrieve_search(
    request: RetrieveRequest,
    *,
    request_id: str,
    session_id: str | None,
    user_id: str | None,
    trace_metadata: dict[str, Any],
    paper_ids_count: int,
) -> dict[str, Any]:
    """Run retrieval and ranking synchronously for /api/retrieve callers."""
    with start_observation(
        "api.retrieve.worker",
        metadata=trace_metadata,
        trace_id_seed=request_id,
        session_id=session_id,
        user_id=user_id,
        tags=["api", "retrieve", "worker"],
    ):
        searcher = get_searcher()
        used_fallback = False
        fallback_reason = None

        try:
            docs = searcher.retrieve_and_rerank(
                request.query,
                request.paper_ids if request.paper_ids else None,
                rerank_top_n=request.top_k
            )
        except Exception as rerank_err:
            used_fallback = True
            fallback_reason = _exc_summary(rerank_err)
            logger.warning(f"Reranker 失败，降级到纯向量检索: {rerank_err}")
            with start_observation(
                "api.retrieve.vector-fallback",
                metadata={"request_id": request_id, "paper_ids_count": paper_ids_count},
            ):
                docs = searcher.get_retriever().invoke(request.query)
            docs = searcher.hydrate_documents(docs)
            if request.paper_ids:
                docs = [
                    doc for doc in docs
                    if doc.metadata.get("paper_id") in request.paper_ids
                    or doc.metadata.get("metadata.paper_id") in request.paper_ids
                ]
            docs = docs[:request.top_k]

        docs_for_llm = _select_retrieve_docs_for_llm(docs, used_fallback=used_fallback)
        return {
            "docs": docs,
            "docs_for_llm": docs_for_llm,
            "used_fallback": used_fallback,
            "fallback_reason": fallback_reason,
        }


def _frontend_ready() -> bool:
    return (RUNTIME_PATHS.frontend_dist_dir / "index.html").exists()


def _bootstrap_payload() -> BootstrapResponse:
    settings_status = {
        provider: SettingsProviderStatus(**details)
        for provider, details in get_api_key_status().items()
    }
    return BootstrapResponse(
        version=APP_VERSION,
        mode=RUNTIME_PATHS.mode,
        configuration_complete=is_configuration_complete(),
        frontend_ready=_frontend_ready(),
        migration=get_migration_status(RUNTIME_PATHS),
        settings_status=settings_status,
        directories=BootstrapDirectories(
            root=str(RUNTIME_PATHS.root_dir),
            data=str(RUNTIME_PATHS.data_dir),
            config=str(RUNTIME_PATHS.config_dir),
            logs=str(RUNTIME_PATHS.log_dir),
            frontend_dist=str(RUNTIME_PATHS.frontend_dist_dir),
        ),
    )


def _ensure_runtime_ready(require_api_keys: bool = False) -> None:
    ensure_runtime_environment()
    if require_api_keys and not is_configuration_complete():
        raise HTTPException(
            status_code=409,
            detail="Please configure API keys before using this feature.",
        )


def _request_identity(http_request: Request) -> tuple[str | None, str | None]:
    session_id = http_request.headers.get("X-Session-Id")
    user_id = http_request.headers.get("X-User-Id")
    return session_id, user_id


def _write_env_file(values: dict[str, str | None]) -> None:
    env_map = {
        "deepseek": "DEEPSEEK_API_KEY",
        "zhipu": "ZHIPU_API_KEY",
        "siliconflow": "SILICONFLOW_API_KEY",
        "mineru": "MINERU_API_KEY",
    }
    existing: dict[str, str] = {}
    if RUNTIME_PATHS.env_path.exists():
        for line in RUNTIME_PATHS.env_path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                existing[key.strip()] = value

    for field_name, env_name in env_map.items():
        raw_value = values.get(field_name)
        if raw_value is None:
            continue
        value = raw_value.strip()
        if value:
            existing[env_name] = value
            os.environ[env_name] = value

    lines = [f"{key}={value}" for key, value in sorted(existing.items())]
    RUNTIME_PATHS.env_path.parent.mkdir(parents=True, exist_ok=True)
    RUNTIME_PATHS.env_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _validate_deepseek(api_key: str) -> ValidateProviderResult:
    response = requests.get(
        "https://api.deepseek.com/models",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=(10, 20),
    )
    if response.ok:
        return ValidateProviderResult(configured=True, valid=True, message="DeepSeek API is available")
    return ValidateProviderResult(
        configured=True,
        valid=False,
        message=f"DeepSeek validation failed (HTTP {response.status_code})",
    )


def _validate_zhipu(api_key: str) -> ValidateProviderResult:
    response = requests.post(
        "https://open.bigmodel.cn/api/paas/v4/embeddings",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": "embedding-3", "input": "PaperMiner connectivity test"},
        timeout=(10, 30),
    )
    if response.ok:
        return ValidateProviderResult(configured=True, valid=True, message="Zhipu Embedding API is available")
    return ValidateProviderResult(
        configured=True,
        valid=False,
        message=f"Zhipu validation failed (HTTP {response.status_code})",
    )


def _validate_siliconflow(api_key: str) -> ValidateProviderResult:
    response = requests.get(
        "https://api.siliconflow.cn/v1/models",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=(10, 20),
    )
    if response.ok:
        return ValidateProviderResult(configured=True, valid=True, message="SiliconFlow API is available")
    return ValidateProviderResult(
        configured=True,
        valid=False,
        message=f"SiliconFlow validation failed (HTTP {response.status_code})",
    )


def _validate_mineru(api_key: str) -> ValidateProviderResult:
    if not api_key.strip():
        return ValidateProviderResult(configured=False, valid=None, message="MinerU API key is not configured")
    return ValidateProviderResult(
        configured=True,
        valid=None,
        message="MinerU API key is saved and will be validated during PDF parsing.",
    )


def _run_api_key_validation(values: ValidateApiKeysRequest) -> ValidateApiKeysResponse:
    raw = values.model_dump()
    defaults = {
        "deepseek": os.getenv("DEEPSEEK_API_KEY", ""),
        "zhipu": os.getenv("ZHIPU_API_KEY", ""),
        "siliconflow": os.getenv("SILICONFLOW_API_KEY", ""),
        "mineru": os.getenv("MINERU_API_KEY", ""),
    }
    merged = {key: (raw.get(key) if raw.get(key) is not None else defaults[key]) for key in defaults}

    validators = {
        "deepseek": _validate_deepseek,
        "zhipu": _validate_zhipu,
        "siliconflow": _validate_siliconflow,
        "mineru": _validate_mineru,
    }

    results: dict[str, ValidateProviderResult] = {}
    for provider, validator in validators.items():
        candidate = (merged.get(provider) or "").strip()
        if not candidate:
            results[provider] = ValidateProviderResult(
                configured=False,
                valid=False,
                message="Not configured",
            )
            continue
        try:
            results[provider] = validator(candidate)
        except requests.RequestException as exc:
            results[provider] = ValidateProviderResult(
                configured=True,
                valid=False,
                message=f"Network validation failed: {type(exc).__name__}",
            )
        except Exception as exc:
            results[provider] = ValidateProviderResult(
                configured=True,
                valid=False,
                message=f"Validation error: {type(exc).__name__}",
            )

    return ValidateApiKeysResponse(results=results)


# 鈹€鈹€ 鎺ュ彛瀹炵幇鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

@app.get("/api/health", response_model=HealthResponse)
async def health_check():
    """Return service health."""
    return HealthResponse(status="ok")


@app.get("/api/app/bootstrap", response_model=BootstrapResponse)
async def app_bootstrap():
    """Return app bootstrap data."""
    return _bootstrap_payload()


@app.post("/api/app/migrate")
async def migrate_legacy_state(request: MigrateLegacyRequest):
    """Endpoint handler."""
    result = import_legacy_state(RUNTIME_PATHS, overwrite=request.overwrite)
    return {
        **result,
        "migration": get_migration_status(RUNTIME_PATHS),
        "configuration_complete": is_configuration_complete(),
    }


@app.get("/api/settings/status")
async def settings_status():
    """Endpoint handler."""
    return {
        "configuration_complete": is_configuration_complete(),
        "providers": get_api_key_status(),
        "env_path": str(RUNTIME_PATHS.env_path),
    }


@app.post("/api/settings/api-keys")
async def save_api_keys(request: SaveApiKeysRequest):
    """Endpoint handler."""
    _write_env_file(request.model_dump())
    ensure_runtime_environment()
    return {
        "ok": True,
        "configuration_complete": is_configuration_complete(),
        "providers": get_api_key_status(),
        "env_path": str(RUNTIME_PATHS.env_path),
    }


@app.post("/api/settings/validate", response_model=ValidateApiKeysResponse)
async def validate_api_keys(request: ValidateApiKeysRequest):
    """Endpoint handler."""
    return _run_api_key_validation(request)


@app.post("/api/retrieve", response_model=RetrieveResponse)
async def retrieve(request: RetrieveRequest, http_request: Request):
    """Endpoint handler."""
    _ensure_runtime_ready(require_api_keys=True)
    if not request.query.strip():
        raise HTTPException(status_code=422, detail="query 不能为空")

    request_id = _gen_request_id()
    t0 = perf_counter()
    query_len = len(request.query)
    paper_ids_count = len(request.paper_ids) if request.paper_ids else 0
    _log("2", "/api/retrieve", request_id, S_REQUEST_START, "start",
         elapsed_ms=0, query_len=query_len, top_k=request.top_k, paper_ids_count=paper_ids_count)

    session_id, user_id = _request_identity(http_request)
    trace_metadata = {
        "request_id": request_id,
        "route": "/api/retrieve",
        "top_k": request.top_k,
        "paper_ids_count": paper_ids_count,
    }

    if _stream_accepts_ndjson(http_request):
        async def stream_retrieve_events():
            analysis_text = ""
            analysis_sources: list[SourceItem] = []
            docs: list = []
            docs_for_llm: list = []

            with start_observation(
                "api.retrieve",
                input_payload={
                    "query": request.query,
                    "top_k": request.top_k,
                    "paper_ids": request.paper_ids,
                },
                metadata=trace_metadata,
                trace_id_seed=request_id,
                session_id=session_id,
                user_id=user_id,
                tags=["api", "retrieve", "rag", "stream"],
            ) as trace_span:
                try:
                    yield _stream_event({
                        "type": "start",
                        "request_id": request_id,
                    })

                    _log("2", "/api/retrieve", request_id, S_RETRIEVE_START, "start", elapsed_ms=0)
                    t_retrieve = perf_counter()
                    loop = asyncio.get_running_loop()
                    result = await loop.run_in_executor(
                        None,
                        lambda: _sync_retrieve_search(
                            request,
                            request_id=request_id,
                            session_id=session_id,
                            user_id=user_id,
                            trace_metadata=trace_metadata,
                            paper_ids_count=paper_ids_count,
                        ),
                    )

                    docs = result["docs"]
                    docs_for_llm = result["docs_for_llm"]
                    used_fallback = result["used_fallback"]
                    fallback_reason = result["fallback_reason"]

                    retrieve_elapsed = (perf_counter() - t_retrieve) * 1000
                    _log("2", "/api/retrieve", request_id, S_RETRIEVE_DONE, "done",
                         elapsed_ms=retrieve_elapsed, docs_count=len(docs),
                         used_fallback=used_fallback,
                         fallback_reason=fallback_reason if used_fallback else None)

                    results = [_doc_to_result_item(doc) for doc in docs[: request.top_k]]
                    yield _stream_event({
                        "type": "retrieval",
                        "results": [item.model_dump() for item in results],
                        "used_fallback": used_fallback,
                    })

                    if used_fallback and fallback_reason:
                        yield _stream_event({
                            "type": "warning",
                            "message": f"重排序失败，已自动降级为纯向量检索：{fallback_reason}",
                        })

                    _log("2", "/api/retrieve", request_id, S_LLM_ANALYSIS_START, "start", elapsed_ms=0)

                    if not docs_for_llm:
                        analysis_text = (
                            "### 1. 判定结论\n"
                            "- ⚪ 缺乏支撑\n\n"
                            "### 2. 逻辑比对分析\n"
                            "目前文献库中缺乏与该论点相似的高质量文献片段。"
                            "接下来展示的文献片段与原论点相似系数 < 0.7，仅供参考。\n\n"
                            "### 3. 核心证据提取\n"
                            "- 无"
                        )
                        analysis_sources = _build_sources_from_docs(docs[: min(len(docs), max(request.top_k, 1))])
                        _log("2", "/api/retrieve", request_id, S_NO_QUALITY_DOCS, "done",
                             elapsed_ms=0, analysis_len=len(analysis_text))
                        yield _stream_event({
                            "type": "warning",
                            "message": "当前没有达到阈值的高质量文献片段，以下分析仅作参考。",
                        })
                        yield _stream_event({"type": "content_delta", "delta": analysis_text})
                        yield _stream_event({
                            "type": "sources",
                            "sources": [item.model_dump() for item in analysis_sources],
                        })
                    else:
                        chain = get_opinion_stream_chain()
                        t_generate = perf_counter()

                        if hasattr(chain, "astream"):
                            async for chunk in chain.astream({"documents": docs_for_llm, "question": request.query}):
                                chunk_text = str(chunk)
                                if not chunk_text:
                                    continue
                                analysis_text += chunk_text
                                yield _stream_event({"type": "content_delta", "delta": chunk_text})
                        else:
                            raw_analysis = await loop.run_in_executor(
                                None,
                                lambda: invoke_langchain_runnable(
                                    chain,
                                    {"documents": docs_for_llm, "question": request.query},
                                    run_name="legal-rag-opinion-generation",
                                    session_id=session_id,
                                    user_id=user_id,
                                    tags=["rag", "generation", "opinion"],
                                    metadata={
                                        "request_id": request_id,
                                        "documents_count": len(docs_for_llm),
                                        "top_k": request.top_k,
                                    },
                                ),
                            )
                            analysis_text = raw_analysis or ""
                            if analysis_text:
                                yield _stream_event({"type": "content_delta", "delta": analysis_text})

                        llm_elapsed_ms = (perf_counter() - t_generate) * 1000
                        _log("2", "/api/retrieve", request_id, S_LLM_ANALYSIS_DONE, "done",
                             elapsed_ms=llm_elapsed_ms, analysis_len=len(analysis_text))

                        analysis_sources = _build_sources_from_docs(docs_for_llm)
                        yield _stream_event({
                            "type": "sources",
                            "sources": [item.model_dump() for item in analysis_sources],
                        })

                    total_elapsed = (perf_counter() - t0) * 1000
                    _log("2", "/api/retrieve", request_id, S_REQUEST_DONE, "done",
                         elapsed_ms=total_elapsed,
                         results_count=len(results),
                         has_analysis=bool(analysis_text),
                         analysis_sources_count=len(analysis_sources))
                    if trace_span is not None:
                        trace_span.update(
                            output={
                                "results_count": len(results),
                                "docs_for_llm_count": len(docs_for_llm),
                                "has_analysis": bool(analysis_text),
                                "analysis_sources_count": len(analysis_sources),
                            }
                        )
                    yield _stream_event({"type": "done"})
                except Exception as e:
                    total_elapsed = (perf_counter() - t0) * 1000
                    logger.exception(f"[/api/retrieve] 流式检索异常: {e}")
                    _log("2", "/api/retrieve", request_id, S_REQUEST_DONE, "fail",
                         elapsed_ms=total_elapsed, error_type=type(e).__name__,
                         error_msg=_exc_summary(e))
                    if trace_span is not None:
                        trace_span.update(
                            output={"status": "failed", "error_type": type(e).__name__},
                            metadata={**trace_metadata, "error_message": _exc_summary(e, max_len=200)},
                        )
                    yield _stream_event({
                        "type": "error",
                        "message": f"检索分析中断：{_exc_summary(e, max_len=200)}",
                    })
                    yield _stream_event({"type": "done"})

        return StreamingResponse(
            stream_retrieve_events(),
            media_type="application/x-ndjson",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    with start_observation(
        "api.retrieve",
        input_payload={
            "query": request.query,
            "top_k": request.top_k,
            "paper_ids": request.paper_ids,
        },
        metadata=trace_metadata,
        trace_id_seed=request_id,
        session_id=session_id,
        user_id=user_id,
        tags=["api", "retrieve", "rag"],
    ) as trace_span:
        try:
            # 鈹€鈹€ 鍦ㄧ嚎绋嬫睜涓墽琛屽悓姝ユ绱?+ LLM 鍒嗘瀽锛堥伩鍏嶉樆濉炰簨浠跺惊鐜級鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
            _log("2", "/api/retrieve", request_id, S_RETRIEVE_START, "start", elapsed_ms=0)
            t_retrieve = perf_counter()

            def _sync_retrieve_and_analyze():
                result = _sync_retrieve_search(
                    request,
                    request_id=request_id,
                    session_id=session_id,
                    user_id=user_id,
                    trace_metadata=trace_metadata,
                    paper_ids_count=paper_ids_count,
                )

                docs = result["docs"]
                used_fallback = result["used_fallback"]
                fallback_reason = result["fallback_reason"]
                docs_for_llm = result["docs_for_llm"]

                t_llm = perf_counter()
                if not docs_for_llm:
                    raw_analysis = None
                    llm_status = "no_quality_docs"
                else:
                    try:
                        raw_analysis = answer_question(
                            question=request.query,
                            pre_retrieved_docs=docs_for_llm
                        )
                        if raw_analysis and raw_analysis.strip():
                            llm_status = "done"
                        else:
                            llm_status = "empty"
                    except Exception:
                        raw_analysis = None
                        llm_status = "fail"
                llm_elapsed_ms = (perf_counter() - t_llm) * 1000

                return {
                    "docs": docs,
                    "used_fallback": used_fallback,
                    "fallback_reason": fallback_reason,
                    "docs_for_llm": docs_for_llm,
                    "raw_analysis": raw_analysis,
                    "llm_status": llm_status,
                    "llm_elapsed_ms": llm_elapsed_ms,
                }

            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(None, _sync_retrieve_and_analyze)

            docs = result["docs"]
            used_fallback = result["used_fallback"]
            fallback_reason = result["fallback_reason"]
            docs_for_llm = result["docs_for_llm"]
            raw_analysis = result["raw_analysis"]
            llm_status = result["llm_status"]
            llm_elapsed_ms = result["llm_elapsed_ms"]

            docs_count = len(docs)
            retrieve_elapsed = (perf_counter() - t_retrieve) * 1000
            _log("2", "/api/retrieve", request_id, S_RETRIEVE_DONE, "done",
                 elapsed_ms=retrieve_elapsed, docs_count=docs_count,
                 used_fallback=used_fallback,
                 fallback_reason=fallback_reason if used_fallback else None)

            results = [_doc_to_result_item(doc) for doc in docs[: request.top_k]]

            # 鈹€鈹€ LLM 鍝嶅簲瑙ｆ瀽 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
            _log("2", "/api/retrieve", request_id, S_LLM_ANALYSIS_START, "start", elapsed_ms=0)
            analysis: Optional[str] = None
            analysis_sources: Optional[list[dict]] = None

            if llm_status == "no_quality_docs":
                analysis = (
                    "⚪ 缺乏支撑\n\n"
                    "目前文献库中缺乏与该论点相似的文献片段。"
                    "接下来展示的文献片段与原论点相似系数<0.7，仅供参考。"
                )
                _log("2", "/api/retrieve", request_id, S_NO_QUALITY_DOCS, "done",
                     elapsed_ms=0, analysis_len=len(analysis))
            elif llm_status == "done":
                _log("2", "/api/retrieve", request_id, S_JSON_PARSE_START, "start", elapsed_ms=0)
                t_parse = perf_counter()
                try:
                    parsed = json.loads(raw_analysis)
                    analysis = parsed.get("answer", None)
                    analysis_sources = parsed.get("sources", None)
                    parse_elapsed = (perf_counter() - t_parse) * 1000
                    _log("2", "/api/retrieve", request_id, S_JSON_PARSE_DONE, "done",
                         elapsed_ms=parse_elapsed,
                         has_analysis=bool(analysis),
                         analysis_sources_count=len(analysis_sources) if analysis_sources else 0)
                    _log("2", "/api/retrieve", request_id, S_LLM_ANALYSIS_DONE, "done",
                         elapsed_ms=llm_elapsed_ms, analysis_len=len(raw_analysis))
                except json.JSONDecodeError as je:
                    parse_elapsed = (perf_counter() - t_parse) * 1000
                    llm_status = "parse_fail"
                    logger.warning(f"[/api/retrieve] LLM 返回非 JSON 结果，跳过解析: {je}")
                    _log("2", "/api/retrieve", request_id, S_JSON_PARSE_FAIL, "fail",
                         elapsed_ms=parse_elapsed, error_type="JSONDecodeError",
                         error_msg=_exc_summary(je))
            elif llm_status == "empty":
                logger.warning("[/api/retrieve] LLM 返回空内容，跳过解析")
                _log("2", "/api/retrieve", request_id, S_LLM_ANALYSIS_DONE, "empty",
                     elapsed_ms=llm_elapsed_ms, analysis_len=0)
            else:  # llm_status == "fail"
                logger.warning("[/api/retrieve] LLM analysis failed; returning retrieval results")
                _log("2", "/api/retrieve", request_id, S_LLM_ANALYSIS_DONE, "fail",
                     elapsed_ms=llm_elapsed_ms)

            total_elapsed = (perf_counter() - t0) * 1000
            _log("2", "/api/retrieve", request_id, S_REQUEST_DONE, "done",
                 elapsed_ms=total_elapsed,
                 results_count=len(results),
                 has_analysis=bool(analysis),
                 analysis_sources_count=len(analysis_sources) if analysis_sources else 0)

            if trace_span is not None:
                trace_span.update(
                    output={
                        "results_count": len(results),
                        "docs_for_llm_count": len(docs_for_llm),
                        "has_analysis": bool(analysis),
                        "analysis_sources_count": len(analysis_sources) if analysis_sources else 0,
                        "used_fallback": used_fallback,
                        "llm_status": llm_status,
                    }
                )

            return RetrieveResponse(
                results=results,
                analysis=analysis,
                analysis_sources=analysis_sources,
            )
        except Exception as e:
            total_elapsed = (perf_counter() - t0) * 1000
            logger.exception(f"[/api/retrieve] 检索异常: {e}")
            _log("2", "/api/retrieve", request_id, S_REQUEST_DONE, "fail",
                 elapsed_ms=total_elapsed, error_type=type(e).__name__,
                 error_msg=_exc_summary(e))
            if trace_span is not None:
                trace_span.update(
                    output={"status": "failed", "error_type": type(e).__name__},
                    metadata={**trace_metadata, "error_message": _exc_summary(e, max_len=200)},
                )
            raise HTTPException(status_code=500, detail=f"检索失败: {str(e)}")


@app.post("/api/answer", response_model=AnswerResponse)
async def answer(request: AnswerRequest, http_request: Request):
    """Endpoint handler."""
    _ensure_runtime_ready(require_api_keys=True)
    if not request.question.strip():
        raise HTTPException(status_code=422, detail="question 不能为空")

    request_id = _gen_request_id()
    t0 = perf_counter()
    question_len = len(request.question)
    paper_ids_count = len(request.paper_ids) if request.paper_ids else 0
    mode = request.mode
    history = _sanitize_history_messages(request.history) if request.mode == "qa" else []
    history_payload = [message.model_dump() for message in history]
    _log("3", "/api/answer", request_id, S_REQUEST_START, "start",
         elapsed_ms=0, mode=mode, question_len=question_len, paper_ids_count=paper_ids_count)

    session_id, user_id = _request_identity(http_request)
    trace_metadata = {
        "request_id": request_id,
        "route": "/api/answer",
        "mode": mode,
        "paper_ids_count": paper_ids_count,
        "history_messages_count": len(history),
    }

    if request.mode == "qa" and _stream_accepts_ndjson(http_request):
        async def stream_qa_events():
            answer_text = ""
            sources: list[SourceItem] = []
            docs: list = []

            with start_observation(
                "api.answer",
                input_payload={
                    "question": request.question,
                    "mode": request.mode,
                    "paper_ids": request.paper_ids,
                    "history": history_payload,
                },
                metadata=trace_metadata,
                trace_id_seed=request_id,
                session_id=session_id,
                user_id=user_id,
                tags=["api", "answer", "rag", request.mode, "stream"],
            ) as trace_span:
                try:
                    yield _stream_event({
                        "type": "start",
                        "request_id": request_id,
                        "mode": request.mode,
                    })

                    _log("3", "/api/answer", request_id, S_RETRIEVE_START, "start", elapsed_ms=0)
                    t_retrieve = perf_counter()
                    loop = asyncio.get_running_loop()
                    result = await loop.run_in_executor(
                        None,
                        lambda: _sync_answer_search(
                            request,
                            request_id=request_id,
                            session_id=session_id,
                            user_id=user_id,
                            trace_metadata=trace_metadata,
                            paper_ids_count=paper_ids_count,
                        ),
                    )

                    docs = result["docs"]
                    used_fallback = result["used_fallback"]
                    fallback_reason = result["fallback_reason"]
                    retrieve_elapsed = (perf_counter() - t_retrieve) * 1000
                    _log("3", "/api/answer", request_id, S_RETRIEVE_DONE, "done",
                         elapsed_ms=retrieve_elapsed, docs_count=len(docs),
                         used_fallback=used_fallback,
                         fallback_reason=fallback_reason if used_fallback else None)

                    yield _stream_event({
                        "type": "retrieval",
                        "docs_count": len(docs),
                        "used_fallback": used_fallback,
                    })

                    if used_fallback and fallback_reason:
                        yield _stream_event({
                            "type": "warning",
                            "message": f"重排序失败，已自动降级为纯向量检索：{fallback_reason}",
                        })

                    if not docs:
                        answer_text = "The current document library does not contain enough relevant content to answer this question."
                        yield _stream_event({"type": "content_delta", "delta": answer_text})
                        yield _stream_event({"type": "sources", "sources": []})
                        total_elapsed = (perf_counter() - t0) * 1000
                        _log("3", "/api/answer", request_id, S_EMPTY_RETURN, "done",
                             elapsed_ms=total_elapsed, reason="no_docs")
                        _log("3", "/api/answer", request_id, S_REQUEST_DONE, "done",
                             elapsed_ms=total_elapsed, answer_len=len(answer_text), sources_count=0)
                        if trace_span is not None:
                            trace_span.update(output={"status": "empty", "docs_count": 0})
                        yield _stream_event({"type": "done"})
                        return

                    chain = get_qa_stream_chain()
                    _log("3", "/api/answer", request_id, S_QA_GENERATE_START, "start", elapsed_ms=0)
                    t_generate = perf_counter()

                    if hasattr(chain, "astream"):
                        async for chunk in chain.astream({
                            "documents": docs,
                            "question": request.question,
                            "history": history_payload,
                        }):
                            chunk_text = str(chunk)
                            if not chunk_text:
                                continue
                            answer_text += chunk_text
                            yield _stream_event({"type": "content_delta", "delta": chunk_text})
                    else:
                        raw_answer = await loop.run_in_executor(
                            None,
                            lambda: invoke_langchain_runnable(
                                chain,
                                {
                                    "documents": docs,
                                    "question": request.question,
                                    "history": history_payload,
                                },
                                run_name="legal-rag-qa-generation",
                                session_id=session_id,
                                user_id=user_id,
                                tags=["rag", "generation", "qa"],
                                metadata={
                                    "request_id": request_id,
                                    "documents_count": len(docs),
                                    "mode": request.mode,
                                },
                            ),
                        )
                        answer_text = raw_answer or ""
                        if answer_text:
                            yield _stream_event({"type": "content_delta", "delta": answer_text})

                    generate_elapsed_ms = (perf_counter() - t_generate) * 1000
                    _log("3", "/api/answer", request_id, S_QA_GENERATE_DONE, "done",
                         elapsed_ms=generate_elapsed_ms, raw_answer_len=len(answer_text))

                    sources = _build_sources_from_docs(docs)
                    yield _stream_event({
                        "type": "sources",
                        "sources": [source.model_dump() for source in sources],
                    })

                    total_elapsed = (perf_counter() - t0) * 1000
                    _log("3", "/api/answer", request_id, S_REQUEST_DONE, "done",
                         elapsed_ms=total_elapsed,
                         answer_len=len(answer_text),
                         sources_count=len(sources))
                    if trace_span is not None:
                        trace_span.update(
                            output={
                                "status": "completed",
                                "docs_count": len(docs),
                                "answer_length": len(answer_text),
                                "sources_count": len(sources),
                            }
                        )
                    yield _stream_event({"type": "done"})
                except Exception as e:
                    total_elapsed = (perf_counter() - t0) * 1000
                    logger.exception(f"[/api/answer] 流式生成异常: {e}")
                    _log("3", "/api/answer", request_id, S_REQUEST_DONE, "fail",
                         elapsed_ms=total_elapsed, error_type=type(e).__name__,
                         error_msg=_exc_summary(e))
                    if trace_span is not None:
                        trace_span.update(
                            output={"status": "failed", "error_type": type(e).__name__},
                            metadata={**trace_metadata, "error_message": _exc_summary(e, max_len=200)},
                        )
                    yield _stream_event({
                        "type": "error",
                        "message": f"生成中断：{_exc_summary(e, max_len=200)}",
                    })
                    yield _stream_event({"type": "done"})

        return StreamingResponse(
            stream_qa_events(),
            media_type="application/x-ndjson",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    with start_observation(
        "api.answer",
        input_payload={
            "question": request.question,
            "mode": request.mode,
            "paper_ids": request.paper_ids,
            "history": history_payload,
        },
        metadata=trace_metadata,
        trace_id_seed=request_id,
        session_id=session_id,
        user_id=user_id,
        tags=["api", "answer", "rag", request.mode],
    ) as trace_span:
        try:
            # 鈹€鈹€ 鍦ㄧ嚎绋嬫睜涓墽琛屽悓姝ユ绱?+ 鐢熸垚锛堥伩鍏嶉樆濉炰簨浠跺惊鐜級鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
            _log("3", "/api/answer", request_id, S_RETRIEVE_START, "start", elapsed_ms=0)
            t_retrieve = perf_counter()

            def _sync_search_and_generate():
                with start_observation(
                    "api.answer.worker",
                    metadata=trace_metadata,
                    trace_id_seed=request_id,
                    session_id=session_id,
                    user_id=user_id,
                    tags=["api", "answer", "worker"],
                ):
                    searcher = get_searcher()
                    used_fallback = False
                    fallback_reason = None

                    # 鈹€鈹€ 妫€绱㈡枃妗?鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
                    if not request.paper_ids:
                        try:
                            docs = searcher.retrieve_and_rerank(request.question)
                        except Exception as rerank_err:
                            used_fallback = True
                            fallback_reason = _exc_summary(rerank_err)
                            logger.warning(f"Reranker 失败，降级到纯向量检索: {rerank_err}")
                            with start_observation(
                                "api.answer.vector-fallback",
                                metadata={"request_id": request_id, "paper_ids_count": paper_ids_count},
                            ):
                                docs = searcher.get_retriever().invoke(request.question)
                            docs = searcher.hydrate_documents(docs)
                    else:
                        try:
                            docs = searcher.retrieve_and_rerank(request.question, request.paper_ids)
                        except Exception as rerank_err:
                            used_fallback = True
                            fallback_reason = _exc_summary(rerank_err)
                            logger.warning(f"Reranker 失败，降级到纯向量检索: {rerank_err}")
                            with start_observation(
                                "api.answer.vector-fallback",
                                metadata={"request_id": request_id, "paper_ids_count": paper_ids_count},
                            ):
                                all_docs = searcher.get_retriever().invoke(request.question)
                            all_docs = searcher.hydrate_documents(all_docs)
                            docs = [
                                doc for doc in all_docs
                                if doc.metadata.get("paper_id") in request.paper_ids
                                or doc.metadata.get("metadata.paper_id") in request.paper_ids
                            ]

                    if not docs:
                        return {
                            "docs": [],
                            "used_fallback": used_fallback,
                            "fallback_reason": fallback_reason,
                            "raw_answer": None,
                            "generate_elapsed_ms": 0,
                        }

                    # 鈹€鈹€ 鐢熸垚绛旀 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
                    t_generate = perf_counter()
                    if request.mode == "qa":
                        chain = get_qa_chain()
                        raw_answer = invoke_langchain_runnable(
                            chain,
                            {
                                "documents": docs,
                                "question": request.question,
                                "history": history_payload,
                            },
                            run_name="legal-rag-qa-generation",
                            session_id=session_id,
                            user_id=user_id,
                            tags=["rag", "generation", "qa"],
                            metadata={
                                "request_id": request_id,
                                "documents_count": len(docs),
                                "mode": request.mode,
                            },
                        )
                    else:
                        raw_answer = answer_question(request.question, pre_retrieved_docs=docs)
                    generate_elapsed_ms = (perf_counter() - t_generate) * 1000

                    return {
                        "docs": docs,
                        "used_fallback": used_fallback,
                        "fallback_reason": fallback_reason,
                        "raw_answer": raw_answer,
                        "generate_elapsed_ms": generate_elapsed_ms,
                    }

            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(None, _sync_search_and_generate)

            docs = result["docs"]
            used_fallback = result["used_fallback"]
            fallback_reason = result["fallback_reason"]
            raw_answer = result["raw_answer"]
            generate_elapsed_ms = result["generate_elapsed_ms"]

            docs_count = len(docs)
            retrieve_elapsed = (perf_counter() - t_retrieve) * 1000
            _log("3", "/api/answer", request_id, S_RETRIEVE_DONE, "done",
                 elapsed_ms=retrieve_elapsed, docs_count=docs_count,
                 used_fallback=used_fallback,
                 fallback_reason=fallback_reason if used_fallback else None)

            if not docs:
                total_elapsed = (perf_counter() - t0) * 1000
                _log("3", "/api/answer", request_id, S_EMPTY_RETURN, "done",
                     elapsed_ms=total_elapsed, reason="no_docs")
                _log("3", "/api/answer", request_id, S_REQUEST_DONE, "done",
                     elapsed_ms=total_elapsed, answer_len=0, sources_count=0)
                if trace_span is not None:
                    trace_span.update(output={"status": "empty", "docs_count": 0})
                return AnswerResponse(
                    answer="The current document library does not contain enough relevant content to answer this question.",
                    sources=[],
                )

            # 鈹€鈹€ 鐢熸垚鍚庢棩蹇?鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
            generate_stage_start = S_QA_GENERATE_START if request.mode == "qa" else S_OPINION_GENERATE_START
            generate_stage_done = S_QA_GENERATE_DONE if request.mode == "qa" else S_OPINION_GENERATE_DONE
            _log("3", "/api/answer", request_id, generate_stage_start, "start", elapsed_ms=0)
            _log("3", "/api/answer", request_id, generate_stage_done, "done",
                 elapsed_ms=generate_elapsed_ms,
                 raw_answer_len=len(raw_answer) if raw_answer else 0)

            # 鈹€鈹€ 瑙ｆ瀽 LLM 杩斿洖鐨?JSON 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
            _log("3", "/api/answer", request_id, S_JSON_PARSE_START, "start", elapsed_ms=0)
            t_parse = perf_counter()
            answer_text = raw_answer
            sources: list[SourceItem] = []
            try:
                parsed = json.loads(raw_answer)
                answer_text = parsed.get("answer", raw_answer)
                sources = [
                    SourceItem(
                        file=s.get("file", ""),
                        path=s.get("path", ""),
                        excerpt=s.get("excerpt", ""),
                    )
                    for s in parsed.get("sources", [])
                ]
                parse_elapsed = (perf_counter() - t_parse) * 1000
                _log("3", "/api/answer", request_id, S_JSON_PARSE_DONE, "done",
                     elapsed_ms=parse_elapsed,
                     answer_len=len(answer_text),
                     sources_count=len(sources))
            except json.JSONDecodeError as je:
                parse_elapsed = (perf_counter() - t_parse) * 1000
                logger.warning(f"[/api/answer] JSON 解析失败，原始输出: {raw_answer[:500]}")
                _log("3", "/api/answer", request_id, S_JSON_PARSE_FAIL, "fail",
                     elapsed_ms=parse_elapsed, error_type="JSONDecodeError",
                     error_msg=_exc_summary(je))
                answer_text = raw_answer
                sources = []

            total_elapsed = (perf_counter() - t0) * 1000
            _log("3", "/api/answer", request_id, S_REQUEST_DONE, "done",
                 elapsed_ms=total_elapsed,
                 answer_len=len(answer_text),
                 sources_count=len(sources))

            if trace_span is not None:
                trace_span.update(
                    output={
                        "status": "completed",
                        "docs_count": len(docs),
                        "used_fallback": used_fallback,
                        "answer_length": len(answer_text),
                        "sources_count": len(sources),
                    }
                )

            return AnswerResponse(answer=answer_text, sources=sources)

        except Exception as e:
            total_elapsed = (perf_counter() - t0) * 1000
            logger.exception(f"[/api/answer] 生成异常: {e}")
            _log("3", "/api/answer", request_id, S_REQUEST_DONE, "fail",
                 elapsed_ms=total_elapsed, error_type=type(e).__name__,
                 error_msg=_exc_summary(e))
            if trace_span is not None:
                trace_span.update(
                    output={"status": "failed", "error_type": type(e).__name__},
                    metadata={**trace_metadata, "error_message": _exc_summary(e, max_len=200)},
                )
            raise HTTPException(status_code=500, detail=f"生成失败: {str(e)}")


# 鈹€鈹€ 鏂囨。搴撴帴鍙?鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

@app.get("/api/documents", response_model=DocumentLibraryResponse)
async def list_documents():
    """Endpoint handler."""
    try:
        registry = load_registry()
        folders = get_folder_tree()

        documents = []
        papers = registry.get("papers", {})
        for paper_id, info in papers.items():
            if info.get("status") in ("deleted",):
                continue
            reg_status = info.get("status", "unknown")
            # 鐘舵€佹槧灏勶細registry 鐘舵€?鈫?鍓嶇鐘舵€?
            if reg_status == "completed":
                status = "ready"
            elif reg_status == "queued":
                status = "queued"
            elif reg_status in ("pending", "processing"):
                status = "processing"
            elif reg_status == "failed":
                status = "failed"
            else:
                status = reg_status

            # 鏃堕棿鏍煎紡鍖栦负 YYYY-MM-DD
            registered_at = info.get("registered_at", "")
            if registered_at:
                try:
                    from datetime import datetime
                    dt = datetime.fromisoformat(registered_at)
                    added_date = dt.strftime("%Y-%m-%d")
                except Exception:
                    added_date = registered_at[:10] if len(registered_at) >= 10 else registered_at
            else:
                added_date = ""

            # 鍘绘帀 .pdf 鍚庣紑浣滀负鏍囬
            title = info.get("original_filename", "未知文件")
            if title.lower().endswith(".pdf"):
                title = title[:-4]

            documents.append(
                DocumentRecord(
                    id=paper_id,
                    title=title,
                    addedDate=added_date,
                    status=status,
                    folder_id=info.get("folder_id", "uncategorized"),
                )
            )

        return DocumentLibraryResponse(folders=folders, documents=documents)

    except Exception as e:
        logger.exception(f"[/api/documents] 获取文档列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取文档列表失败: {str(e)}")


@app.post("/api/upload", response_model=UploadResponse)
async def upload_pdf(file: UploadFile = File(...)):
    """Accept a PDF upload, persist it, register it as queued, and enqueue it."""
    _ensure_runtime_ready(require_api_keys=True)
    request_id = _gen_request_id()
    t0 = perf_counter()
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=422, detail="Only PDF files are supported")

    tmp_path = None
    try:
        _log(
            "1",
            "/api/upload",
            request_id,
            "upload_request_start",
            "start",
            elapsed_ms=0,
            filename=file.filename,
        )
        tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        tmp_path = tmp.name
        content = await file.read()
        tmp.write(content)
        tmp.close()

        full_md5 = compute_md5(tmp_path)
        paper_id = full_md5[:8]
        source_pdf_path = str(RUNTIME_PATHS.papers_dir / paper_id / "source.pdf")
        _log(
            "1",
            "/api/upload",
            request_id,
            "upload_received",
            "done",
            elapsed_ms=(perf_counter() - t0) * 1000,
            paper_id=paper_id,
            filename=file.filename,
            size_bytes=len(content),
        )

        from Paper_RAG.registry.md5_records import load_md5_records

        with UPLOAD_JOB_MANAGER.lock:
            registry = load_registry()
            papers = registry.setdefault("papers", {})
            existing = papers.get(paper_id)
            existing_status = existing.get("status") if existing else None

            if existing_status == "completed":
                logger.info("[%s] upload skipped: already completed", paper_id)
                return UploadResponse(status="ready", paper_id=paper_id)

            if existing_status in ("queued", "processing"):
                logger.info("[%s] upload skipped: already %s", paper_id, existing_status)
                return UploadResponse(status=existing_status, paper_id=paper_id)

            md5_records = load_md5_records()
            if full_md5 in md5_records:
                folder_id = existing.get("folder_id", "uncategorized") if existing else "uncategorized"
                papers[paper_id] = {
                    "paper_id": paper_id,
                    "original_filename": file.filename,
                    "pdf_path": source_pdf_path,
                    "local_dir": str(RUNTIME_PATHS.papers_dir / paper_id),
                    "status": "completed",
                    "chunk_count": md5_records[full_md5].get("chunk_count", 0),
                    "registered_at": existing.get("registered_at", _utc_now_iso()) if existing else _utc_now_iso(),
                    "completed_at": _utc_now_iso(),
                    "error_msg": None,
                    "folder_id": folder_id,
                }
                save_registry(registry)
                logger.info("[%s] upload matched md5_records; marked completed", paper_id)
                return UploadResponse(status="ready", paper_id=paper_id)

            if not UPLOAD_JOB_MANAGER.has_capacity_locked(registry):
                status = UPLOAD_JOB_MANAGER.status()
                logger.warning("[upload-queue] full; rejecting paper_id=%s status=%s", paper_id, status)
                raise HTTPException(
                    status_code=429,
                    detail="Upload queue is full. Please retry later.",
                )

            os.makedirs(os.path.dirname(source_pdf_path), exist_ok=True)
            shutil.copy2(tmp_path, source_pdf_path)

            folder_id = existing.get("folder_id", "uncategorized") if existing else "uncategorized"
            task_token = str(uuid.uuid4())
            papers[paper_id] = {
                "paper_id": paper_id,
                "original_filename": file.filename,
                "pdf_path": source_pdf_path,
                "local_dir": str(RUNTIME_PATHS.papers_dir / paper_id),
                "status": "queued",
                "chunk_count": 0,
                "registered_at": existing.get("registered_at", _utc_now_iso()) if existing else _utc_now_iso(),
                "completed_at": None,
                "error_msg": None,
                "folder_id": folder_id,
                "task_token": task_token,
                "queued_at": _utc_now_iso(),
            }
            UPLOAD_JOB_MANAGER.submit_locked(
                UploadJob(
                    paper_id=paper_id,
                    source_pdf_path=source_pdf_path,
                    original_filename=file.filename,
                    task_token=task_token,
                    request_id=request_id,
                    queued_at=perf_counter(),
                )
            )
            save_registry(registry)

        _log(
            "1",
            "/api/upload",
            request_id,
            "upload_queued",
            "done",
            elapsed_ms=(perf_counter() - t0) * 1000,
            paper_id=paper_id,
            queue_status=UPLOAD_JOB_MANAGER.status(),
        )
        logger.info("[%s] upload queued filename=%s size=%s", paper_id, file.filename, len(content))
        return UploadResponse(status="queued", paper_id=paper_id)

    except HTTPException:
        raise
    except Exception as e:
        _log(
            "1",
            "/api/upload",
            request_id,
            "upload_request_fail",
            "fail",
            elapsed_ms=(perf_counter() - t0) * 1000,
            error_type=type(e).__name__,
            error_msg=str(e),
        )
        logger.exception("[/api/upload] failed: %s", e)
        raise HTTPException(status_code=500, detail=f"PDF processing failed: {str(e)}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


# 鈹€鈹€ 鏂囦欢澶圭鐞嗘帴鍙?鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

@app.post("/api/folders", response_model=FolderNode)
async def api_create_folder(request: CreateFolderRequest):
    """Endpoint handler."""
    try:
        folder = create_folder(request.name, request.parent_id)
        return FolderNode(
            id=folder["id"],
            name=folder["name"],
            parent_id=folder.get("parent_id"),
            is_system=folder.get("is_system", False),
            children=[],
        )
    except Exception as e:
        logger.exception(f"[/api/folders POST] 创建文件夹异常: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/api/folders/{folder_id}", response_model=FolderNode)
async def api_rename_folder(folder_id: str, request: RenameFolderRequest):
    """重命名文件夹。

    Args:
        folder_id: 文件夹 ID
        request.name: 新名称

    Returns:
        更新后的 folder 对象

    Raises:
        400: 尝试重命名系统文件夹
        404: 文件夹不存在
    """
    try:
        folder = rename_folder(folder_id, request.name)
        return FolderNode(
            id=folder["id"],
            name=folder["name"],
            parent_id=folder.get("parent_id"),
            is_system=folder.get("is_system", False),
            children=[],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"[/api/folders/{folder_id} PATCH] 重命名异常: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/folders/{folder_id}", response_model=DeleteFolderResponse)
async def api_delete_folder(folder_id: str):
    """Endpoint handler."""
    try:
        result = delete_folder(folder_id)
        return DeleteFolderResponse(
            deleted_folders=result["deleted_folders"],
            moved_papers=result["moved_papers"],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception(f"[/api/folders/{folder_id} DELETE] 删除异常: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# 鈹€鈹€ 鏂囨。绠＄悊鎺ュ彛 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

@app.patch("/api/documents/{paper_id}/folder")
async def api_move_paper(paper_id: str, request: MovePaperRequest):
    """将文档移动到指定文件夹。

    Args:
        paper_id: 文档 ID
        request.folder_id: 目标文件夹 ID

    Returns:
        更新后的 paper 对象

    Raises:
        404: paper_id 或 folder_id 不存在
    """
    try:
        paper = move_paper_to_folder(paper_id, request.folder_id)
        return paper
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"[/api/documents/{paper_id}/folder PATCH] 移动文档异常: {e}")
        raise HTTPException(status_code=500, detail=str(e))


from pydantic import BaseModel as PydanticBaseModel

class BatchDeleteRequest(PydanticBaseModel):
    paper_ids: list[str]


@app.delete("/api/documents/batch")
async def api_delete_documents_batch(request: BatchDeleteRequest):
    """鎵归噺鍒犻櫎鏂囨。銆?

    Args:
        paper_ids: 瑕佸垹闄ょ殑鏂囨。 ID 鍒楄〃

    Returns:
        {"deleted": [...], "failed": [...]}
    """
    deleted: list[str] = []
    failed: list[dict] = []
    for paper_id in request.paper_ids:
        try:
            with get_paper_lock(paper_id):
                registry = load_registry()
                papers = registry.get("papers", {})
                if paper_id not in papers:
                    failed.append({"paper_id": paper_id, "reason": "not found"})
                    continue
                current_status = papers[paper_id].get("status", "")
                if current_status in ("queued", "processing"):
                    papers[paper_id]["status"] = "deleting"
                    save_registry(registry)
                result = delete_single_paper(paper_id, registry)
                if result["status"] == "completed":
                    if paper_id in registry.get("papers", {}):
                        del registry["papers"][paper_id]
                        save_registry(registry)
                    deleted.append(paper_id)
                else:
                    failed.append({"paper_id": paper_id, "reason": result.get("detail", result["status"])})
        except Exception as e:
            failed.append({"paper_id": paper_id, "reason": str(e)})
    return {"deleted": deleted, "failed": failed}


@app.delete("/api/documents/{paper_id}", response_model=DeleteDocumentResponse)
async def api_delete_document(paper_id: str):
    """鍒犻櫎鏂囨。銆?

    Args:
        paper_id: 鏂囨。 ID

    Returns:
        DeleteDocumentResponse with real cleanup status
    """
    try:
        with get_paper_lock(paper_id):
            registry = load_registry()

            # 妫€鏌?paper 鏄惁瀛樺湪
            papers = registry.get("papers", {})
            if paper_id not in papers:
                raise HTTPException(
                    status_code=404,
                    detail=f"Document {paper_id} not found",
                )

            # 鑻ュ綋鍓嶇姸鎬佷负 processing锛屽厛缃负 deleting锛岄€氱煡鍚庡彴绾跨▼鍋滄
            current_status = papers[paper_id].get("status", "")
            if current_status in ("queued", "processing"):
                papers[paper_id]["status"] = "deleting"
                save_registry(registry)
                logger.info("[%s] delete requested: status %s -> deleting", paper_id, current_status)

            result = delete_single_paper(paper_id, registry)

            # 浠呭湪 completed 鏃舵墠浠?registry 纭垹闄?
            if result["status"] == "completed":
                if paper_id in registry.get("papers", {}):
                    del registry["papers"][paper_id]
                    save_registry(registry)
                return DeleteDocumentResponse(
                    status="deleted",
                    delete_status="completed",
                    detail=result.get("detail", ""),
                    paper_id=result.get("paper_id"),
                    filename=result.get("filename"),
                    vectors_before=result.get("vectors_before"),
                    vectors_after=result.get("vectors_after"),
                    local_deleted=result.get("local_deleted"),
                )

        # partial 鎴?failed锛氫笉纭垹闄わ紝杩斿洖澶辫触璇箟
        if result["status"] == "partial":
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Partial delete failed: {result.get('detail', '')}; "
                    f"paper_id={paper_id}, vectors_before={result.get('vectors_before')}, "
                    f"vectors_after={result.get('vectors_after')}, local_deleted={result.get('local_deleted')}"
                ),
            )

        # failed
        raise HTTPException(
            status_code=500,
            detail=(
                f"Delete failed: {result.get('detail', '')}; "
                f"paper_id={paper_id}, error={result.get('error_msg', 'unknown')}"
            ),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("[/api/documents/%s DELETE] failed: %s", paper_id, e)
        raise HTTPException(status_code=500, detail=f"Delete failed: {str(e)}")


@app.post("/api/documents/{paper_id}/retry")
async def retry_document(paper_id: str):
    """Retry a failed document by cleaning partial data and enqueueing a new job."""
    request_id = _gen_request_id()
    t0 = perf_counter()
    try:
        _log(
            "1",
            "/api/documents/retry",
            request_id,
            "retry_request_start",
            "start",
            elapsed_ms=0,
            paper_id=paper_id,
        )

        with UPLOAD_JOB_MANAGER.lock:
            registry = load_registry()
            papers = registry.get("papers", {})
            if paper_id not in papers:
                raise HTTPException(status_code=404, detail=f"Document {paper_id} not found")
            paper = papers[paper_id]
            if paper.get("status") != "failed":
                raise HTTPException(status_code=409, detail="Only failed documents can be retried")
            if not UPLOAD_JOB_MANAGER.has_capacity_locked(registry):
                raise HTTPException(status_code=429, detail="Upload queue is full. Please retry later.")
            source_pdf_path = paper.get("pdf_path") or str(RUNTIME_PATHS.papers_dir / paper_id / "source.pdf")
            original_filename = paper.get("original_filename", paper_id)

        if not os.path.exists(source_pdf_path):
            raise HTTPException(status_code=400, detail="Source PDF is missing; please upload again")

        from Paper_RAG.core.retry_utils import cleanup_for_retry

        cleanup_result = cleanup_for_retry(paper_id)
        if not cleanup_result.get("success"):
            logger.error("[%s] retry cleanup failed: %s", paper_id, cleanup_result)
            _log(
                "1",
                "/api/documents/retry",
                request_id,
                "retry_cleanup_fail",
                "fail",
                elapsed_ms=(perf_counter() - t0) * 1000,
                paper_id=paper_id,
                cleanup_result=cleanup_result,
            )
            raise HTTPException(status_code=500, detail="Retry cleanup failed; please try again")

        _log(
            "1",
            "/api/documents/retry",
            request_id,
            "retry_cleanup_done",
            "done",
            elapsed_ms=(perf_counter() - t0) * 1000,
            paper_id=paper_id,
            cleanup_result=cleanup_result,
        )

        task_token = str(uuid.uuid4())
        with UPLOAD_JOB_MANAGER.lock:
            registry = load_registry()
            papers = registry.get("papers", {})
            if paper_id not in papers:
                raise HTTPException(status_code=404, detail=f"Document {paper_id} not found")
            paper = papers[paper_id]
            if paper.get("status") != "failed":
                raise HTTPException(status_code=409, detail="Document state changed; retry was not queued")
            if not UPLOAD_JOB_MANAGER.has_capacity_locked(registry):
                raise HTTPException(status_code=429, detail="Upload queue is full. Please retry later.")

            paper["status"] = "queued"
            paper["error_msg"] = None
            paper["completed_at"] = None
            paper["task_token"] = task_token
            paper["queued_at"] = _utc_now_iso()
            paper["pdf_path"] = source_pdf_path
            UPLOAD_JOB_MANAGER.submit_locked(
                UploadJob(
                    paper_id=paper_id,
                    source_pdf_path=source_pdf_path,
                    original_filename=original_filename,
                    task_token=task_token,
                    request_id=request_id,
                    queued_at=perf_counter(),
                )
            )
            save_registry(registry)

        _log(
            "1",
            "/api/documents/retry",
            request_id,
            "retry_queued",
            "done",
            elapsed_ms=(perf_counter() - t0) * 1000,
            paper_id=paper_id,
            queue_status=UPLOAD_JOB_MANAGER.status(),
        )
        logger.info("[%s] retry queued task_token=%s", paper_id, task_token)
        return {"paper_id": paper_id, "status": "queued"}

    except HTTPException:
        raise
    except Exception as e:
        _log(
            "1",
            "/api/documents/retry",
            request_id,
            "retry_request_fail",
            "fail",
            elapsed_ms=(perf_counter() - t0) * 1000,
            paper_id=paper_id,
            error_type=type(e).__name__,
            error_msg=str(e),
        )
        logger.exception("[/api/documents/%s/retry] failed: %s", paper_id, e)
        raise HTTPException(status_code=500, detail=f"Retry failed: {str(e)}")



def _register_static_frontend() -> None:
    if not _frontend_ready():
        return
    if getattr(app.state, "static_frontend_registered", False):
        return

    dist_dir = RUNTIME_PATHS.frontend_dist_dir
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/", include_in_schema=False)
    async def serve_index():
        return FileResponse(dist_dir / "index.html")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str, request: Request):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = dist_dir / full_path
        if candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(dist_dir / "index.html")

    app.state.static_frontend_registered = True


if os.getenv("SERVE_FRONTEND_STATIC", "0") == "1" or RUNTIME_PATHS.mode != "development":
    _register_static_frontend()


def create_app() -> FastAPI:
    return app


if __name__ == "__main__":
    from dev_runner import main

    main()
