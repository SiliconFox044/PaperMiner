"""Development entrypoint for the PaperMiner backend."""

from __future__ import annotations

import os

import uvicorn

from paperminer_runtime import ensure_runtime_environment


def main() -> None:
    os.environ.setdefault("APP_MODE", "development")
    ensure_runtime_environment()

    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "8000"))

    uvicorn.run(
        "server:app",
        host=host,
        port=port,
        reload=True,
        reload_dirs=["Paper_RAG", "frontend", "."],
        reload_excludes=["data/*", "*.json", "*.log"],
    )


if __name__ == "__main__":
    main()
