"""运行期后台任务：媒体 worker、提醒循环与 Bot 轮询的生命周期管理。"""

from __future__ import annotations

import asyncio
import inspect
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from tgvault.logging import get_logger

log = get_logger(__name__)

_worker_task: asyncio.Task | None = None
_reminder_task: asyncio.Task | None = None
_backup_task: asyncio.Task | None = None

Sender = Callable[[int, str], Awaitable[Any]]


def _reminder_text(reminder: dict, lang: str = "zh") -> str:
    message = reminder.get("message") or {}
    message_id = reminder.get("message_id") or message.get("id")
    summary = message.get("text") or message.get("caption")
    if summary is None:
        summary = "（无文本）" if lang == "zh" else "(no text)"
    if lang == "zh":
        lines = [f"提醒 · 消息 #{message_id}", summary]
    else:
        lines = [f"Reminder · message #{message_id}", summary]
    link = message.get("message_link")
    if link:
        lines.append(link)
    return "\n".join(lines)


async def reminder_tick(
    *,
    sender: Sender | None = None,
    now: Any = None,
    limit: int = 50,
) -> int:
    """处理一批到期提醒，返回成功发送数量。

    - 无 admin 或 bot 时直接跳过（debug 日志，不刷屏）。
    - 发送失败保持 pending，等待下一轮重试。
    """
    from tgvault.db import reminders as reminder_repo
    from tgvault.settings.service import get_settings_service

    service = get_settings_service()
    admin_ids = service.get_admin_tg_ids()
    if not admin_ids:
        log.debug("reminder_skip_no_admin")
        return 0

    if sender is None:
        from tgvault.ingest.bot_ingest import get_bot

        bot = await get_bot()
        if bot is None:
            log.debug("reminder_skip_no_bot")
            return 0

        async def sender(chat_id: int, text: str) -> None:
            await bot.send_message(chat_id, text)

    lang = service.get_language()
    sent = 0
    for reminder in reminder_repo.due_reminders(now=now, limit=limit):
        text = _reminder_text(reminder, lang)
        delivered = False
        for admin_id in admin_ids:
            try:
                await sender(admin_id, text)
                delivered = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 单个管理员失败不影响其他人
                log.warning(
                    "reminder_send_failed",
                    reminder_id=reminder["id"],
                    admin_id=admin_id,
                    error=str(exc),
                )
        if not delivered:
            continue
        reminder_repo.mark_sent(reminder["id"])
        sent += 1
    return sent


async def run_reminders(interval: float = 30.0, sender: Sender | None = None) -> None:
    log.info("reminder_loop_started")
    while True:
        try:
            await reminder_tick(sender=sender)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("reminder_loop_error", error=str(exc))
        await asyncio.sleep(interval)


def _as_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        try:
            result = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result


def _prune_backups(directory: Path, keep: int) -> list[str]:
    if keep < 1 or not directory.is_dir():
        return []

    def _mtime(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    files = sorted(directory.glob("*.tar.gz"), key=_mtime, reverse=True)
    removed: list[str] = []
    for path in files[keep:]:
        try:
            path.unlink()
            removed.append(path.name)
        except OSError as exc:  # noqa: BLE001 - 清理失败不阻断后续备份
            log.warning("backup_prune_failed", path=str(path), error=str(exc))
    return removed


async def backup_tick(
    *,
    now: Callable[[], Any] | None = None,
    create: Callable[[], Any] | None = None,
) -> Any | None:
    """检查备份间隔，到期则创建备份并按保留数清理旧归档。失败仅记录日志。"""
    from tgvault.config import get_settings
    from tgvault.settings.service import get_settings_service

    service = get_settings_service()
    interval_hours = service.get_int("backup_interval_hours", 0, minimum=0)
    if interval_hours <= 0:
        return None

    current = _as_datetime(now() if now is not None else datetime.now(timezone.utc))
    if current is None:
        return None
    last = _as_datetime(service.get_state("last_backup_at"))
    if last is not None and current < last + timedelta(hours=interval_hours):
        return None

    try:
        if create is None:
            from tgvault.export.backup import create_backup

            result = await asyncio.to_thread(create_backup)
        else:
            result = create()
            if inspect.isawaitable(result):
                result = await result
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - 定时任务不能因单次失败退出
        log.warning("backup_failed", error=str(exc))
        return None

    service.set_state("last_backup_at", current.astimezone(timezone.utc).isoformat())
    keep = service.get_int("backup_keep", 7, minimum=1)
    removed = await asyncio.to_thread(_prune_backups, get_settings().data_dir / "backups", keep)
    log.info("backup_completed", path=str(result), keep=keep, pruned=removed)
    return result


async def run_backups(interval: float = 60.0) -> None:
    log.info("backup_loop_started")
    while True:
        try:
            await backup_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("backup_loop_error", error=str(exc))
        await asyncio.sleep(interval)


async def start_background() -> None:
    global _worker_task, _reminder_task, _backup_task
    if _worker_task is None or _worker_task.done():
        from tgvault.sync.worker import run_worker

        _worker_task = asyncio.create_task(run_worker())
        log.info("worker_scheduled")
    if _reminder_task is None or _reminder_task.done():
        _reminder_task = asyncio.create_task(run_reminders())
        log.info("reminder_scheduled")
    if _backup_task is None or _backup_task.done():
        _backup_task = asyncio.create_task(run_backups())
        log.info("backup_scheduled")
    from tgvault.ingest import bot_ingest

    await bot_ingest.ensure_running()


async def _cancel(task: asyncio.Task | None) -> None:
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass


async def stop_background() -> None:
    global _worker_task, _reminder_task, _backup_task
    from tgvault.ingest import bot_ingest

    await bot_ingest.stop()
    worker, reminder, backup = _worker_task, _reminder_task, _backup_task
    _worker_task = None
    _reminder_task = None
    _backup_task = None
    await _cancel(backup)
    await _cancel(reminder)
    await _cancel(worker)
