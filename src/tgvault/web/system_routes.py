"""系统 API：存储用量、关于、备份与设置导出/导入。"""

from __future__ import annotations

import asyncio
import os
import platform
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from tgvault import __version__
from tgvault.config import get_settings
from tgvault.logging import get_logger
from tgvault.settings.service import get_settings_service
from tgvault.web.auth import require_user

log = get_logger(__name__)

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])

EXPORT_VERSION = 1


def _dir_stats(path: Path) -> tuple[int, int]:
    total = 0
    count = 0
    if not path.is_dir():
        return total, count
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
                count += 1
            except OSError:
                continue
    return total, count


def _db_bytes(db_path: Path) -> int:
    total = 0
    for candidate in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
        try:
            if candidate.is_file():
                total += candidate.stat().st_size
        except OSError:
            continue
    return total


def _backup_dir() -> Path:
    return get_settings().data_dir / "backups"


def _backup_items() -> list[dict[str, Any]]:
    directory = _backup_dir()
    if not directory.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for path in directory.glob("*.tar.gz"):
        try:
            stat = path.stat()
        except OSError:
            continue
        items.append(
            {
                "name": path.name,
                "size": stat.st_size,
                "mtime": int(stat.st_mtime),
                "mtime_iso": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(),
                "path": str(path),
            }
        )
    items.sort(key=lambda item: item["mtime"], reverse=True)
    return items


def _disk_usage(path: Path) -> dict[str, int] | None:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        usage = shutil.disk_usage(probe)
    except OSError:
        return None
    return {"total": usage.total, "free": usage.free, "used": usage.used}


@router.get("/storage")
def storage() -> dict[str, Any]:
    settings = get_settings()
    svc = get_settings_service()
    media_bytes, media_count = _dir_stats(settings.media_dir)
    backups = _backup_items()
    disk = _disk_usage(settings.data_dir)
    return {
        "data_dir": str(settings.data_dir),
        "db_bytes": _db_bytes(settings.resolved_db_path),
        "media_bytes": media_bytes,
        "media_count": media_count,
        "backups_count": len(backups),
        "backups_bytes": sum(item["size"] for item in backups),
        "disk": disk,
        "disk_total": disk["total"] if disk else None,
        "disk_free": disk["free"] if disk else None,
        "disk_used": disk["used"] if disk else None,
        "quota": {
            "max_disk_mb": svc.get_int("max_disk_mb", 0, minimum=0),
            "max_file_size_mb": svc.get_int(
                "max_file_size_mb", settings.max_file_size_mb, minimum=0
            ),
            "backup_keep": svc.get_int("backup_keep", 7, minimum=1),
        },
    }


@router.get("/about")
def about() -> dict[str, Any]:
    from tgvault.settings.botapi_manager import get_manager

    settings = get_settings()
    python_version = platform.python_version()
    return {
        "version": __version__,
        "license": "MIT",
        "python": python_version,
        "python_version": python_version,
        "sqlite": sqlite3.sqlite_version,
        "sqlite_version": sqlite3.sqlite_version,
        "db_path": str(settings.resolved_db_path),
        "bot_api_binary": get_manager().binary is not None,
        "bot_api_binary_present": get_manager().binary is not None,
        "frontend_version": None,
    }


@router.get("/backups")
def list_backups() -> dict[str, Any]:
    return {"items": _backup_items()}


@router.post("/backup")
async def create_backup_now() -> dict[str, Any]:
    from tgvault.export.backup import BackupError, create_backup

    try:
        path = await asyncio.to_thread(create_backup)
    except BackupError as exc:
        log.warning("backup_api_failed", error=str(exc))
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.warning("backup_api_failed", error=str(exc))
        raise HTTPException(status_code=500, detail=f"创建备份失败: {exc}") from exc
    size = path.stat().st_size if path.is_file() else 0
    return {"ok": True, "path": str(path), "name": path.name, "size": size}


@router.get("/settings/export")
def export_settings() -> dict[str, Any]:
    return {
        "version": EXPORT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "settings": get_settings_service().export_plain(),
    }


@router.post("/settings/import")
def import_settings(body: dict) -> dict[str, Any]:
    payload = body.get("settings") if isinstance(body.get("settings"), dict) else body
    try:
        result = get_settings_service().import_plain(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"applied": result["applied"], "skipped": result["skipped"]}
