"""Shared runtime settings for development and desktop distributions."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


APP_NAME = "PaperMiner"
APP_VERSION = os.getenv("PAPERMINER_VERSION", "0.2.0-beta")
PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
LEGACY_DATA_DIR = PROJECT_ROOT / "data"
LEGACY_ENV_PATH = PROJECT_ROOT / "Paper_RAG" / "config" / ".env"

DESKTOP_MODES = {"desktop", "production", "packaged"}


@dataclass(frozen=True)
class RuntimePaths:
    mode: str
    root_dir: Path
    data_dir: Path
    config_dir: Path
    log_dir: Path
    env_path: Path
    papers_dir: Path
    qdrant_dir: Path
    history_dir: Path
    checkpoints_dir: Path
    frontend_dist_dir: Path


def _default_desktop_root() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME

    local_appdata = os.getenv("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / APP_NAME

    if sys.platform.startswith("win"):
        return Path.home() / "AppData" / "Local" / APP_NAME

    xdg_data_home = os.getenv("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home) / APP_NAME

    return Path.home() / ".local" / "share" / APP_NAME


def _resolve_mode() -> str:
    return os.getenv("APP_MODE", "development").strip().lower() or "development"


def get_runtime_paths() -> RuntimePaths:
    mode = _resolve_mode()

    default_root = _default_desktop_root() if mode in DESKTOP_MODES else PROJECT_ROOT
    root_dir = Path(os.getenv("APP_ROOT_DIR", default_root)).resolve()
    data_dir = Path(os.getenv("APP_DATA_DIR", root_dir / "data")).resolve()
    config_dir = Path(os.getenv("APP_CONFIG_DIR", root_dir / "config")).resolve()
    log_dir = Path(os.getenv("APP_LOG_DIR", root_dir / "logs")).resolve()

    frontend_dist_dir = Path(
        os.getenv("APP_FRONTEND_DIST_DIR", PROJECT_ROOT / "frontend" / "dist")
    ).resolve()

    return RuntimePaths(
        mode=mode,
        root_dir=root_dir,
        data_dir=data_dir,
        config_dir=config_dir,
        log_dir=log_dir,
        env_path=(config_dir / ".env").resolve(),
        papers_dir=(data_dir / "papers").resolve(),
        qdrant_dir=(data_dir / "qdrant").resolve(),
        history_dir=(data_dir / "history").resolve(),
        checkpoints_dir=(data_dir / "checkpoints").resolve(),
        frontend_dist_dir=frontend_dist_dir,
    )


def ensure_runtime_environment(load_env_file: bool = True) -> RuntimePaths:
    paths = get_runtime_paths()

    for directory in (
        paths.root_dir,
        paths.data_dir,
        paths.config_dir,
        paths.log_dir,
        paths.papers_dir,
        paths.qdrant_dir,
        paths.history_dir,
        paths.checkpoints_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    os.environ["APP_MODE"] = paths.mode
    os.environ["APP_ROOT_DIR"] = str(paths.root_dir)
    os.environ["APP_DATA_DIR"] = str(paths.data_dir)
    os.environ["APP_CONFIG_DIR"] = str(paths.config_dir)
    os.environ["APP_LOG_DIR"] = str(paths.log_dir)
    os.environ["PAPERMINER_DATA_DIR"] = str(paths.data_dir)
    os.environ["PAPERMINER_LOG_DIR"] = str(paths.log_dir)
    os.environ["PAPERMINER_CHECKPOINT_DIR"] = str(paths.checkpoints_dir)
    os.environ["PAPERMINER_ENV_PATH"] = str(paths.env_path)

    if load_env_file and paths.env_path.exists():
        load_dotenv(paths.env_path, override=True)

    return paths


def mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}***{value[-4:]}"


def get_api_key_status() -> dict[str, dict[str, str | bool | None]]:
    ensure_runtime_environment()
    key_map = {
        "deepseek": "DEEPSEEK_API_KEY",
        "zhipu": "ZHIPU_API_KEY",
        "siliconflow": "SILICONFLOW_API_KEY",
        "mineru": "MINERU_API_KEY",
    }
    status: dict[str, dict[str, str | bool | None]] = {}
    for provider, env_name in key_map.items():
        value = os.getenv(env_name, "").strip()
        status[provider] = {
            "env_name": env_name,
            "configured": bool(value),
            "masked": mask_secret(value),
        }
    return status


def is_configuration_complete() -> bool:
    return all(item["configured"] for item in get_api_key_status().values())


def legacy_state_available(paths: RuntimePaths | None = None) -> bool:
    current = paths or get_runtime_paths()
    if current.root_dir == PROJECT_ROOT.resolve():
        return False
    has_legacy_env = LEGACY_ENV_PATH.exists() and current.env_path.resolve() != LEGACY_ENV_PATH.resolve()
    has_legacy_data = LEGACY_DATA_DIR.exists() and current.data_dir.resolve() != LEGACY_DATA_DIR.resolve()
    return has_legacy_env or has_legacy_data


def get_migration_status(paths: RuntimePaths | None = None) -> dict[str, bool]:
    current = paths or get_runtime_paths()
    return {
        "available": legacy_state_available(current),
        "has_legacy_env": LEGACY_ENV_PATH.exists(),
        "has_legacy_data": LEGACY_DATA_DIR.exists(),
        "imported_env": current.env_path.exists(),
        "imported_registry": (current.data_dir / "paper_registry.json").exists(),
    }


def import_legacy_state(paths: RuntimePaths | None = None, *, overwrite: bool = False) -> dict[str, str | bool]:
    current = ensure_runtime_environment()
    copied_env = False
    copied_data = False

    if LEGACY_ENV_PATH.exists() and (overwrite or not current.env_path.exists()):
        current.env_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LEGACY_ENV_PATH, current.env_path)
        copied_env = True

    if LEGACY_DATA_DIR.exists():
        current.data_dir.mkdir(parents=True, exist_ok=True)
        for item in LEGACY_DATA_DIR.iterdir():
            target = current.data_dir / item.name
            if target.exists() and not overwrite:
                continue
            if item.is_dir():
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(item, target)
            else:
                shutil.copy2(item, target)
            copied_data = True

    if copied_env:
        load_dotenv(current.env_path, override=True)

    return {
        "ok": copied_env or copied_data,
        "copied_env": copied_env,
        "copied_data": copied_data,
        "target_root": str(current.root_dir),
    }
