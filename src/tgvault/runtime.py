"""运行期后台任务：媒体 worker、提醒循环与 Bot 轮询的生命周期管理。"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from tgvault.logging import get_logger

log = get_logger(__name__)

_worker_task: asyncio.Task | None = None
_reminder_task: asyncio.Task | None = None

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
    admin_id = service.get_admin_tg_id()
    if admin_id is None:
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
        try:
            await sender(admin_id, text)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 单条失败不影响其它提醒
            log.warning("reminder_send_failed", reminder_id=reminder["id"], error=str(exc))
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


async def start_background() -> None:
    global _worker_task, _reminder_task
    if _worker_task is None or _worker_task.done():
        from tgvault.sync.worker import run_worker

        _worker_task = asyncio.create_task(run_worker())
        log.info("worker_scheduled")
    if _reminder_task is None or _reminder_task.done():
        _reminder_task = asyncio.create_task(run_reminders())
        log.info("reminder_scheduled")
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
    global _worker_task, _reminder_task
    from tgvault.ingest import bot_ingest

    await bot_ingest.stop()
    worker, reminder = _worker_task, _reminder_task
    _worker_task = None
    _reminder_task = None
    await _cancel(reminder)
    await _cancel(worker)
