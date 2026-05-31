"""Desktop/packaged entrypoint for the PaperMiner backend."""

from __future__ import annotations

import os
import socket

import uvicorn

from paperminer_runtime import ensure_runtime_environment


def _find_available_port(start_port: int, attempts: int = 20) -> int:
    for port in range(start_port, start_port + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError(f"无法找到可用端口（起始端口 {start_port}）")


def main() -> None:
    os.environ.setdefault("APP_MODE", "desktop")
    os.environ.setdefault("SERVE_FRONTEND_STATIC", "1")
    ensure_runtime_environment()
    from server import create_app

    host = os.getenv("APP_HOST", "127.0.0.1")
    requested_port = int(os.getenv("APP_PORT", "47821"))
    port = _find_available_port(requested_port)
    os.environ["APP_PORT"] = str(port)

    uvicorn.run(
        create_app(),
        host=host,
        port=port,
        reload=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
