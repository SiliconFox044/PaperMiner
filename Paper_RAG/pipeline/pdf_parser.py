"""PDF 解析模块 - 使用 MinerU 解析 PDF 文件。"""

import os
import threading
from pathlib import Path
from typing import List

try:
    from langchain_mineru import MinerULoader
    from langchain_core.documents import Document
    from pypdf import PdfReader
except ImportError as e:
    print("\033[91m[ERROR] Failed to import MinerU. Please install: pip install langchain-mineru\033[0m")
    raise RuntimeError("Failed to import MinerU. Please install: pip install langchain-mineru") from e


# MinerU API 解析模式："flash"（快速）或 "precision"（高精度）
# 当前默认使用 precision 模式以优先保证解析精度
MINERU_MODE = os.getenv("MINERU_MODE", "precision")
MINERU_MAX_CONCURRENCY = max(1, int(os.getenv("MINERU_MAX_CONCURRENCY", "5")))
MINERU_PAGE_LIMIT = max(1, int(os.getenv("MINERU_PAGE_LIMIT", "20")))

# MinerU API token（从 .env 读取）
MINERU_TOKEN = os.getenv("MINERU_API_KEY")
if MINERU_TOKEN:
    os.environ["MINERU_TOKEN"] = MINERU_TOKEN


_mineru_upload_semaphore = threading.Semaphore(MINERU_MAX_CONCURRENCY)


def _get_pdf_page_count(file_path: str) -> int:
    """Return the total page count for a local PDF file."""
    reader = PdfReader(str(Path(file_path)))
    return len(reader.pages)


def _build_loader(file_path: str, mode: str, pages: str | None = None) -> MinerULoader:
    loader_kwargs = {
        "source": file_path,
        "mode": mode,
        "language": "ch",
        "table": True,
        "formula": True,
    }
    if pages:
        loader_kwargs["pages"] = pages
    if MINERU_TOKEN:
        loader_kwargs["token"] = MINERU_TOKEN
    return MinerULoader(**loader_kwargs)


def _load_markdown_batch(file_path: str, mode: str, pages: str | None = None) -> List[Document]:
    loader = _build_loader(file_path, mode, pages=pages)
    with _mineru_upload_semaphore:
        return loader.load()


def _iter_page_ranges(total_pages: int, batch_size: int) -> list[str]:
    """Split total pages into 1-based inclusive ranges like '1-20'."""
    ranges: list[str] = []
    for start in range(1, total_pages + 1, batch_size):
        end = min(start + batch_size - 1, total_pages)
        ranges.append(f"{start}-{end}" if start != end else str(start))
    return ranges


def _combine_markdown_docs(docs: List[Document]) -> str:
    """Merge MinerU results into one Markdown string for the downstream pipeline.

    The entire RAG pipeline expects one Markdown document per uploaded PDF.
    Even when MinerU is called multiple times for a long PDF, we must stitch the
    returned Markdown back into a single text before cleaning, heading-aware
    splitting, and embedding.
    """
    parts = [doc.page_content.strip() for doc in docs if doc.page_content and doc.page_content.strip()]
    return "\n\n".join(parts)


def parse_pdf(file_path: str, mode: str = MINERU_MODE) -> str:
    """使用 MinerU 解析 PDF 文件，返回 Markdown 字符串。

    Args:
        file_path: PDF 文件路径
        mode: MinerU 解析模式 - "flash"（快速）或 "precision"（精准）
              默认取环境变量 MINERU_MODE，或回退为 "precision"

    Returns:
        将所有文档以双换行符拼接而成的 Markdown 字符串

    Raises:
        RuntimeError: 若 MinerU 解析失败
    """
    try:
        total_pages = _get_pdf_page_count(file_path)
        if total_pages <= MINERU_PAGE_LIMIT:
            docs = _load_markdown_batch(file_path, mode)
        else:
            print(
                f"[INFO] PDF has {total_pages} pages; splitting MinerU parse into "
                f"{MINERU_PAGE_LIMIT}-page batches."
            )
            docs = []
            for page_range in _iter_page_ranges(total_pages, MINERU_PAGE_LIMIT):
                print(f"[INFO] Parsing PDF batch pages={page_range}")
                docs.extend(_load_markdown_batch(file_path, mode, pages=page_range))
    except Exception as e:
        print(f"\033[91m[ERROR] Failed to parse PDF with MinerU ({mode} mode): {e}\033[0m")
        raise RuntimeError(f"Failed to parse PDF with MinerU ({mode} mode): {e}") from e

    # 将所有批次重新拼接成一份完整 Markdown，避免下游把长文误认为多篇文档。
    markdown_text = _combine_markdown_docs(docs)
    return markdown_text
