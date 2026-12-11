"""备份 / 恢复 / 媒体孤儿清理。

备份归档结构（.tar.gz）::

    db/tgvault.db        SQLite 一致性快照（VACUUM INTO）
    media/...            媒体目录（blobs/thumbs/stickers 等）
    encryption.key       若存在则包含
    config/sanitized.json  脱敏后的配置（仅参考，不含机密）
    manifest.json        备份元数据
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import select

from tgvault import __version__
from tgvault.config import get_settings
from tgvault.db.models import Media
from tgvault.db.session import session_scope
from tgvault.logging import get_logger

log = get_logger(__name__)

SENSITIVE_FIELDS = {"bot_token", "api_hash", "web_password", "secret_key"}


class BackupError(RuntimeError):
    """备份、恢复或清理失败。"""


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _sanitized_config() -> dict[str, Any]:
    data = get_settings().model_dump()
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key in SENSITIVE_FIELDS and value:
            out[key] = "***"
        elif isinstance(value, Path):
            out[key] = str(value)
        else:
            out[key] = value
    return out


def _vacuum_into(db_path: Path, snapshot: Path) -> None:
    """使用 SQLite VACUUM INTO 生成一致快照（含 WAL 中已提交数据）。"""
    if snapshot.exists():
        raise BackupError(f"快照目标已存在: {snapshot}")
    escaped = str(snapshot).replace("'", "''")
    try:
        conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None)
        try:
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute(f"VACUUM INTO '{escaped}'")
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise BackupError(f"SQLite 快照失败: {exc}") from exc
    if not snapshot.is_file():
        raise BackupError("SQLite 快照未生成")


def _redact(text: str) -> str:
    """隐去文本中数据库 URL 的密码，避免写入日志或异常。"""
    return re.sub(r"(://[^:/@\s]+:)[^@\s]+@", r"\1***@", text)


def _safe_parts(name: str) -> tuple[str, ...]:
    """把 tar 成员名转换为安全的相对路径片段；拒绝绝对路径与 .. 穿越。"""
    normalized = name.replace("\\", "/")
    if not normalized or normalized in (".", "./"):
        return ()
    if normalized.startswith("/"):
        raise BackupError(f"不安全的备份成员路径（绝对路径）: {name!r}")
    if len(normalized) > 1 and normalized[1] == ":":
        raise BackupError(f"不安全的备份成员路径（盘符）: {name!r}")
    path = PurePosixPath(normalized)
    if path.is_absolute() or any(part == ".." for part in path.parts):
        raise BackupError(f"不安全的备份成员路径（路径穿越）: {name!r}")
    return tuple(part for part in path.parts if part not in ("", "."))


def _list_members(archive: Path) -> list[tuple[tuple[str, ...], bool]]:
    """校验归档并返回 (相对路径片段, 是否目录) 列表。"""
    members: list[tuple[tuple[str, ...], bool]] = []
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for info in tar.getmembers():
                parts = _safe_parts(info.name)
                if not parts:
                    continue
                if info.issym() or info.islnk():
                    raise BackupError(f"备份包含不支持的链接成员: {info.name!r}")
                if not (info.isfile() or info.isdir()):
                    raise BackupError(f"备份包含不支持的成员类型: {info.name!r}")
                members.append((parts, info.isdir()))
    except tarfile.TarError as exc:
        raise BackupError(f"无效的备份归档: {archive}: {exc}") from exc
    if not members:
        raise BackupError(f"备份归档为空: {archive}")
    return members


def _verify_archive(archive: Path) -> list[tuple[tuple[str, ...], bool]]:
    members = _list_members(archive)
    names = {"/".join(parts) for parts, _ in members}
    if "db/tgvault.db" not in names:
        raise BackupError("备份缺少数据库快照 db/tgvault.db")
    return members


def _extract_validated(archive: Path, dest: Path) -> None:
    dest = dest.resolve()
    with tarfile.open(archive, "r:gz") as tar:
        for info in tar.getmembers():
            parts = _safe_parts(info.name)
            if not parts:
                continue
            if info.issym() or info.islnk():
                raise BackupError(f"备份包含不支持的链接成员: {info.name!r}")
            if not (info.isfile() or info.isdir()):
                raise BackupError(f"备份包含不支持的成员类型: {info.name!r}")
            target = dest.joinpath(*parts)
            if not target.resolve().is_relative_to(dest):
                raise BackupError(f"备份成员逃逸目标目录: {info.name!r}")
            if info.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tar.extractfile(info)
            if src is None:
                raise BackupError(f"无法读取备份成员: {info.name!r}")
            with src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            try:
                os.chmod(target, info.mode & 0o777)
            except OSError:
                pass


def create_backup(dest: Path | None = None) -> Path:
    """创建 .tar.gz 备份，返回产物路径。失败时清理临时文件。"""
    settings = get_settings()
    db_path = settings.resolved_db_path
    if not db_path.is_file():
        raise BackupError(f"数据库文件不存在: {db_path}")

    target = Path(dest) if dest is not None else settings.data_dir / "backups" / f"tgvault-{_timestamp()}.tar.gz"
    if target.exists() and target.is_dir():
        raise BackupError(f"备份目标是一个目录: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)

    db_member = "db/tgvault.db"
    tmp_archive = target.with_name(f"{target.name}.tmp")
    try:
        with tempfile.TemporaryDirectory(prefix="tgvault-backup-") as td:
            work = Path(td)
            snapshot = work / "tgvault.db"
            _vacuum_into(db_path, snapshot)

            manifest = {
                "format": "tgvault-backup",
                "format_version": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "app_version": __version__,
                "db_member": db_member,
                "includes": [db_member, "media/", "encryption.key?", "config/sanitized.json"],
            }
            manifest_path = work / "manifest.json"
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            sanitized_path = work / "sanitized.json"
            sanitized_path.write_text(
                json.dumps(_sanitized_config(), ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )

            media_dir = settings.media_dir
            key_path = settings.data_dir / "encryption.key"

            with tarfile.open(tmp_archive, "w:gz", dereference=True) as tar:
                tar.add(snapshot, arcname=db_member)
                if media_dir.is_dir():
                    tar.add(media_dir, arcname="media")
                if key_path.is_file():
                    tar.add(key_path, arcname="encryption.key")
                tar.add(manifest_path, arcname="manifest.json")
                tar.add(sanitized_path, arcname="config/sanitized.json")

        _verify_archive(tmp_archive)
        os.replace(tmp_archive, target)
    except BackupError:
        tmp_archive.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001 - 统一为清晰异常并清理半成品
        tmp_archive.unlink(missing_ok=True)
        raise BackupError(f"创建备份失败: {_redact(str(exc))}") from exc

    log.info("backup_created", path=str(target))
    return target


def restore_backup(
    archive: Path, target: Path | None = None, *, force: bool = False
) -> Path:
    """安全解包归档到 target（默认 /data）。不删除目标中未涉及的文件。

    默认拒绝覆盖已存在的同名文件；确认覆盖时需 force=True。
    """
    archive = Path(archive)
    if not archive.is_file():
        raise BackupError(f"备份文件不存在: {archive}")

    settings = get_settings()
    dest = Path(target) if target is not None else settings.data_dir
    if dest.exists() and not dest.is_dir():
        raise BackupError(f"恢复目标不是目录: {dest}")

    members = _list_members(archive)

    conflicts: list[str] = []
    for parts, is_dir in members:
        candidate = dest.joinpath(*parts)
        if is_dir:
            if candidate.exists() and not candidate.is_dir():
                conflicts.append(str(candidate))
        elif candidate.exists():
            conflicts.append(str(candidate))
    if conflicts and not force:
        preview = "\n".join(f"  - {path}" for path in conflicts[:10])
        more = "" if len(conflicts) <= 10 else f"\n  ... 另有 {len(conflicts) - 10} 项"
        raise BackupError(
            f"目标已存在 {len(conflicts)} 个将被覆盖的文件；"
            f"如确认覆盖请加 --force：\n{preview}{more}"
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="tgvault-restore-", dir=str(dest.parent)) as td:
            stage = Path(td)
            _extract_validated(archive, stage)
            dest.mkdir(parents=True, exist_ok=True)
            for child in stage.iterdir():
                out = dest / child.name
                if child.is_dir():
                    shutil.copytree(child, out, dirs_exist_ok=True)
                else:
                    shutil.copy2(child, out)
    except BackupError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BackupError(f"恢复备份失败: {exc}") from exc

    log.info("backup_restored", archive=str(archive), target=str(dest))
    return dest


def gc_media_orphans(*, dry_run: bool = False) -> dict[str, int]:
    """删除 media/blobs 中未被任何 media.sha256 引用的文件。"""
    settings = get_settings()
    blobs_dir = settings.media_dir / "blobs"
    stats = {"total": 0, "referenced": 0, "orphan": 0, "deleted": 0, "freed_bytes": 0}
    if not blobs_dir.is_dir():
        return stats

    try:
        with session_scope() as db:
            referenced = {sha for sha in db.scalars(select(Media.sha256)) if sha}
    except Exception as exc:  # noqa: BLE001 - 读取失败时绝不能误删
        raise BackupError(f"读取媒体引用失败，已中止清理: {exc}") from exc

    for path in sorted(p for p in blobs_dir.iterdir() if p.is_file()):
        stats["total"] += 1
        if path.name in referenced:
            stats["referenced"] += 1
            continue
        stats["orphan"] += 1
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        if dry_run:
            print(f"[dry-run] 孤儿 blob: {path} ({size} B)")
            continue
        try:
            path.unlink()
        except OSError as exc:
            print(f"删除失败 {path}: {exc}", file=sys.stderr)
            continue
        stats["deleted"] += 1
        stats["freed_bytes"] += size

    return stats
