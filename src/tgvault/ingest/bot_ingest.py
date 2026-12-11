"""Bot 接入：接收转发/直发，走 Local Bot API，归一化后入库并入队下载。"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from tgvault.access.rate_limit import RateLimiter, rate_limit_key
from tgvault.config import get_settings
from tgvault.logging import get_logger

log = get_logger(__name__)

COMMAND_RE = re.compile(r"^/[A-Za-z_][A-Za-z0-9_]*(@\w+)?(\s|$)")
GROUP_DELAY = 0.8

_bot: Any = None
_bot_token: str | None = None
_task: asyncio.Task | None = None
_account_id: int | None = None
_group_buffers: dict[str, list[Any]] = {}
_group_tasks: dict[str, asyncio.Task] = {}
_rate_limiter = RateLimiter()
_notified_message_ids: set[int] = set()
_pushed_message_ids: set[int] = set()


async def get_bot() -> Any:
    """按数据库中的 token 构造（缓存）aiogram Bot，指向 Local Bot API。"""
    global _bot, _bot_token
    from tgvault.settings.service import get_settings_service

    creds = get_settings_service().get_bot_credentials()
    token = creds.get("bot_token")
    if not token:
        return None
    if _bot is not None and _bot_token == token:
        return _bot
    if _bot is not None:
        try:
            await _bot.session.close()
        except Exception:  # noqa: BLE001
            pass
        _bot = None

    from aiogram import Bot
    from aiogram.client.session.aiohttp import AiohttpSession
    from aiogram.client.telegram import TelegramAPIServer

    settings = get_settings()
    session = AiohttpSession(api=TelegramAPIServer.from_base(settings.bot_api_base, is_local=True))
    _bot = Bot(token=token, session=session)
    _bot_token = token
    log.info("bot_built", api_base=settings.bot_api_base)
    return _bot


async def close_bot() -> None:
    global _bot, _bot_token
    if _bot is not None:
        try:
            await _bot.session.close()
        except Exception:  # noqa: BLE001
            pass
    _bot = None
    _bot_token = None


def _default_account_id() -> int:
    global _account_id
    if _account_id is None:
        from tgvault.db import repository

        _account_id = repository.ensure_account("bot", 0, display_name="Bot")
    return _account_id


def _access_target(message: Any) -> tuple[str, int | None, str | None, str | None]:
    chat = getattr(message, "chat", None)
    ctype = getattr(chat, "type", "private")
    sender = getattr(message, "from_user", None)
    if ctype == "channel":
        return "channel", getattr(chat, "id", None), getattr(chat, "username", None), getattr(chat, "title", None)
    if ctype in ("group", "supergroup"):
        return "group", getattr(chat, "id", None), getattr(chat, "username", None), getattr(chat, "title", None)
    uid = getattr(sender, "id", None) or getattr(chat, "id", None)
    title = getattr(chat, "title", None) or getattr(sender, "full_name", None)
    return "user", uid, getattr(sender, "username", None), title


def _sender_id(message: Any) -> int | None:
    return getattr(getattr(message, "from_user", None), "id", None)


def _is_admin(message: Any) -> bool:
    from tgvault.settings.service import get_settings_service

    admin_id = get_settings_service().get_admin_tg_id()
    return admin_id is not None and _sender_id(message) == admin_id


def _is_command(message: Any) -> bool:
    text = getattr(message, "text", None)
    return bool(text and COMMAND_RE.match(text))


def _retry_after(exc: Exception) -> float | None:
    value = getattr(exc, "retry_after", None)
    if value is None:
        value = getattr(exc.__cause__, "retry_after", None)
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


async def _reply(message: Any, text: str) -> None:
    try:
        await message.answer(text)
    except Exception:  # noqa: BLE001
        pass


def _notification_text(full: Any, media_count: int, lang: str) -> str:
    """构造归档成功后的管理员通知文案（中/英）。"""
    kind = getattr(full, "forward_kind", None) or "chat"
    if kind == "none":
        kind = "chat"
    name = getattr(full, "forward_name", None)
    chat_id = getattr(full, "tg_chat_id", None)
    source = f"{kind}:{name}" if name else f"{kind}:{chat_id}"
    sender = getattr(full, "sender_name", None) or getattr(full, "sender_id", None)
    body = getattr(full, "text", None) or getattr(full, "caption", None) or ""
    summary = " ".join(str(body).split())
    if len(summary) > 120:
        summary = summary[:117] + "..."
    link = getattr(full, "message_link", None)
    if lang == "zh":
        lines = ["新消息已归档", f"来源: {source}"]
        if sender:
            lines.append(f"发送者: {sender}")
        if summary:
            lines.append(f"摘要: {summary}")
        lines.append(f"媒体: {media_count}")
        if link:
            lines.append(f"链接: {link}")
    else:
        lines = ["New message archived", f"Source: {source}"]
        if sender:
            lines.append(f"Sender: {sender}")
        if summary:
            lines.append(f"Summary: {summary}")
        lines.append(f"Media: {media_count}")
        if link:
            lines.append(f"Link: {link}")
    return "\n".join(lines)


async def _notify_admin_message(full: Any, media_count: int) -> None:
    """归档成功后可选给管理员发一条摘要；best-effort，任何异常都不影响入库。"""
    if full is None:
        return
    msg_id = getattr(full, "id", None)
    if msg_id is not None and msg_id in _notified_message_ids:
        return
    try:
        from tgvault.settings.service import get_settings_service

        svc = get_settings_service()
        if not svc.get_notify_admin_on_ingest():
            return
        admin_id = svc.get_admin_tg_id()
        if admin_id is None:
            return
        bot = await get_bot()
        if bot is None:
            return
        text = _notification_text(full, media_count, svc.get_language())
        await bot.send_message(admin_id, text)
        if msg_id is not None:
            _notified_message_ids.add(msg_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("notify_admin_failed", error=str(exc), message_id=msg_id)


async def _notify_web_push(full: Any, media_count: int) -> None:
    """归档成功后按开关向 Web Push 订阅推送；best-effort，且按 message id 去重。"""
    if full is None:
        return
    msg_id = getattr(full, "id", None)
    if msg_id is not None and msg_id in _pushed_message_ids:
        return
    try:
        from tgvault.db import push_repo
        from tgvault.settings.service import get_settings_service
        from tgvault.web import push_routes

        svc = get_settings_service()
        if not svc.get_web_push_on_ingest():
            return
        if not push_repo.list_subscriptions():
            return
        payload = push_routes.build_message_payload(full, media_count, svc.get_language())
        if msg_id is not None:
            _pushed_message_ids.add(msg_id)
        await asyncio.to_thread(push_routes.send_to_all, payload)
    except Exception as exc:  # noqa: BLE001
        log.warning("web_push_failed", error=str(exc), message_id=msg_id)


def _enforce_rate_limit(message: Any) -> dict | None:
    """按发送者/聊天做每分钟入库计数；超限写审计并返回丢弃结果。"""
    from tgvault.access import pending as pending_mod
    from tgvault.settings.service import get_settings_service

    kind, tg_id, username, title = _access_target(message)
    key = rate_limit_key(kind, tg_id, _sender_id(message))
    limit = get_settings_service().get_ingest_rate_per_min()
    if _rate_limiter.allow(key, limit):
        return None
    pending_mod.audit(
        "ingest.rate_limited",
        actor=str(_sender_id(message) or tg_id or ""),
        target=f"{kind}:{tg_id}",
        detail=f"limit={limit}/min key={key}",
    )
    log.warning("ingest_rate_limited", key=key, limit=limit, kind=kind, tg_id=tg_id)
    return {"decision": "rate_limited"}


async def _notify_admin_pending(
    message: Any, pending_id: int, *, kind: str, tg_id: int | None,
    username: str | None, title: str, lang: str,
) -> None:
    """尽力给管理员发送带内联审批按钮的通知；任何异常都不影响入库。"""
    try:
        from tgvault.settings.service import get_settings_service

        admin_id = get_settings_service().get_admin_tg_id()
        if admin_id is None:
            return
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

        from tgvault.access.commands import APPROVE_PREFIX, DENY_PREFIX

        markup = InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(
                    text="允许" if lang == "zh" else "Allow",
                    callback_data=f"{APPROVE_PREFIX}{pending_id}",
                ),
                InlineKeyboardButton(
                    text="拒绝" if lang == "zh" else "Deny",
                    callback_data=f"{DENY_PREFIX}{pending_id}",
                ),
            ]]
        )
        label = f"{kind}:{tg_id}" if tg_id is not None else f"{kind}:@{username}"
        if title:
            label += f" ({title})"
        if lang == "zh":
            text = f"新的待审批来源\n{label}\n请选择允许或拒绝。"
        else:
            text = f"New pending source\n{label}\nPlease allow or deny."
        bot = await get_bot()
        if bot is None:
            return
        await bot.send_message(admin_id, text, reply_markup=markup)
    except Exception as exc:  # noqa: BLE001
        log.warning("pending_notify_failed", error=str(exc), pending_id=pending_id)


async def _check_access(message: Any, *, reply: bool = True) -> dict:
    from tgvault.access import pending as pending_mod
    from tgvault.access.policy import AccessService
    from tgvault.settings.service import get_settings_service

    kind, tg_id, username, title = _access_target(message)
    decision = AccessService().evaluate(
        kind, tg_id, is_admin=_is_admin(message), username=username
    )

    if decision == "deny":
        log.info("ingest_denied", kind=kind, tg_id=tg_id)
        return {"decision": "deny"}

    if decision == "pending":
        pid, created = pending_mod.observe_ex(
            kind, tg_id, username=username, title=title,
            sample_message_id=getattr(message, "message_id", None),
        )
        lang = get_settings_service().get_language()
        if reply:
            await _reply(
                message,
                "该来源尚未授权，已提交审批。" if lang == "zh" else
                "This source is not approved yet; a request was submitted.",
            )
        if created:
            await _notify_admin_pending(
                message, pid, kind=kind, tg_id=tg_id,
                username=username, title=title or "", lang=lang,
            )
        log.info("ingest_pending", kind=kind, tg_id=tg_id, pending_id=pid)
        return {"decision": "pending", "pending_id": pid}

    return {"decision": "allow"}


async def _archive(data: Any) -> tuple[int, int, Any]:
    from tgvault.db import repository
    from tgvault.sync import queue
    from tgvault.web.serialize import message_dict
    from tgvault.web.ws import get_hub

    msg_id = repository.upsert_message(data)
    media_rows = repository.media_for_message(msg_id)
    for media in media_rows:
        if not media.telegram_file_id:
            continue
        queue.enqueue(
            "download",
            {
                "media_id": media.id,
                "source": "bot",
                "file_id": media.telegram_file_id,
                "file_unique_id": media.telegram_file_unique_id,
                "kind": media.kind,
                "sticker_format": media.sticker_format,
            },
            dedup_key=f"download:{media.id}",
        )

    full = repository.get_message(msg_id)
    if full is not None:
        await get_hub().broadcast({"type": "message", "item": message_dict(full)})
    return msg_id, len(media_rows), full


def _entity_custom_emoji_id(entity: Any) -> str | None:
    if isinstance(entity, dict):
        value = entity.get("custom_emoji_id")
    else:
        value = getattr(entity, "custom_emoji_id", None)
    return str(value) if value else None


def _custom_emoji_ids(data: Any) -> list[str]:
    """从正文/说明实体中提取去重后的 custom_emoji_id，保持出现顺序。"""
    ids: list[str] = []
    seen: set[str] = set()
    for attr in ("entities", "caption_entities"):
        for entity in getattr(data, attr, None) or []:
            cid = _entity_custom_emoji_id(entity)
            if cid and cid not in seen:
                seen.add(cid)
                ids.append(cid)
    return ids


def _enqueue_custom_emojis(data: Any) -> None:
    from tgvault.db import custom_emojis
    from tgvault.sync import queue

    for cid in _custom_emoji_ids(data):
        custom_emojis.ensure_job(cid)
        queue.enqueue(
            "custom_emoji",
            {"custom_emoji_id": cid},
            dedup_key=f"custom_emoji:{cid}",
        )


async def process_message(message: Any, *, account_id: int | None = None) -> dict:
    """处理一条单条消息：访问控制 → 归一化 → 入库 → 入队下载 → 广播。"""
    from tgvault.ingest.normalize import from_aiogram

    check = await _check_access(message)
    if check["decision"] != "allow":
        return check

    limited = _enforce_rate_limit(message)
    if limited is not None:
        return limited

    account = account_id or _default_account_id()
    data = from_aiogram(message, account_id=account, source="forward")
    if data.content_type == "text" and not (data.text or data.caption) and not data.media:
        log.info("ingest_ignored_type", chat=getattr(getattr(message, "chat", None), "type", None))
        return {"decision": "ignored"}

    msg_id, media_count, full = await _archive(data)
    _enqueue_custom_emojis(data)
    log.info("ingest_stored", message_id=msg_id, media=media_count)
    await _notify_admin_message(full, media_count)
    await _notify_web_push(full, media_count)
    return {"decision": "allow", "message_id": msg_id, "media": media_count}


async def process_media_group(messages: list[Any], *, account_id: int | None = None) -> dict:
    """把同一 media_group 的多条消息合并为一条多媒体消息入库。"""
    from tgvault.ingest.normalize import from_aiogram

    messages = sorted(messages, key=lambda m: getattr(m, "message_id", 0) or 0)
    if not messages:
        return {"decision": "ignored"}

    check = await _check_access(messages[0])
    if check["decision"] != "allow":
        return check

    limited = _enforce_rate_limit(messages[0])
    if limited is not None:
        return limited

    account = account_id or _default_account_id()
    base = from_aiogram(messages[0], account_id=account, source="forward")
    for extra_msg in messages[1:]:
        extra = from_aiogram(extra_msg, account_id=account, source="forward")
        base.media.extend(extra.media)
        if not base.caption and extra.caption:
            base.caption = extra.caption
            base.caption_entities = extra.caption_entities
        if not base.text and extra.text:
            base.text = extra.text
            base.entities = extra.entities
        if base.reply_to_message_id is None and extra.reply_to_message_id is not None:
            base.reply_to_message_id = extra.reply_to_message_id
            base.quote_text = extra.quote_text

    base.media_group_id = base.media_group_id or str(
        getattr(messages[0], "media_group_id", "") or ""
    ) or None

    msg_id, media_count, full = await _archive(base)
    _enqueue_custom_emojis(base)
    log.info("ingest_album_stored", message_id=msg_id, media=media_count, parts=len(messages))
    await _notify_admin_message(full, media_count)
    await _notify_web_push(full, media_count)
    return {"decision": "allow", "message_id": msg_id, "media": media_count, "parts": len(messages)}


async def process_edit(message: Any, *, account_id: int | None = None) -> dict:
    """应用编辑更新（不新增消息、不重复入队下载）。"""
    from tgvault.db import repository
    from tgvault.ingest.normalize import from_aiogram
    from tgvault.web.serialize import message_dict
    from tgvault.web.ws import get_hub

    if _is_command(message):
        return {"decision": "ignored"}

    account = account_id or _default_account_id()
    data = from_aiogram(message, account_id=account, source="forward")
    if data.content_type == "text" and not (data.text or data.caption) and not data.media:
        return {"decision": "ignored"}

    msg_id = repository.update_message_content(data)
    if msg_id is None:
        log.info("edit_unknown_ignored", message_id=getattr(message, "message_id", None))
        return {"decision": "ignored"}

    full = repository.get_message(msg_id)
    if full is not None:
        await get_hub().broadcast({"type": "message", "item": message_dict(full)})
    log.info("message_edited", message_id=msg_id)
    return {"decision": "edited", "message_id": msg_id}


async def _handle_command(message: Any) -> None:
    """处理私聊管理命令；群聊一律不回复。"""
    from tgvault.access.commands import execute_admin_command
    from tgvault.settings.service import get_settings_service

    chat = getattr(message, "chat", None)
    if getattr(chat, "type", "private") != "private":
        return
    svc = get_settings_service()
    lang = svc.get_language()
    text = (getattr(message, "text", None) or "").strip()
    name = text[1:].split()[0].split("@", 1)[0].lower() if text else ""
    is_admin = _is_admin(message)

    if name == "start":
        if is_admin:
            await _reply(message, "管理员已绑定。" if lang == "zh" else "Admin bound.")
        elif svc.get_admin_tg_id() is None:
            await _reply(
                message,
                "请在 Web「设置 → 访问控制」绑定管理员 Telegram ID。"
                if lang == "zh" else
                "Bind an admin Telegram ID in Web Settings → Access.",
            )
        else:
            await _reply(message, "该 bot 为私有归档服务。" if lang == "zh" else "This is a private archive bot.")
        return

    result = execute_admin_command(
        text, actor=_sender_id(message), is_admin=is_admin, lang=lang
    )
    if result is not None:
        await _reply(message, result.text)


async def _answer_callback(callback: Any, text: str) -> None:
    try:
        await callback.answer(text)
    except Exception:  # noqa: BLE001
        pass


async def _on_callback(callback: Any) -> None:
    """处理内联审批按钮；校验点击者为管理员，异常不影响入库。"""
    try:
        from tgvault.access import pending as pending_mod
        from tgvault.access.commands import parse_approval_callback
        from tgvault.settings.service import get_settings_service

        svc = get_settings_service()
        lang = svc.get_language()
        admin_id = svc.get_admin_tg_id()
        clicker = getattr(getattr(callback, "from_user", None), "id", None)
        if admin_id is None or clicker != admin_id:
            await _answer_callback(callback, "无权限。" if lang == "zh" else "Not authorized.")
            return

        parsed = parse_approval_callback(getattr(callback, "data", "") or "")
        if parsed is None:
            await _answer_callback(callback, "无效操作。" if lang == "zh" else "Invalid action.")
            return

        action, pending_id = parsed
        actor = str(clicker)
        if action == "approve":
            ok = pending_mod.approve(pending_id, actor=actor)
        else:
            ok = pending_mod.deny(pending_id, actor=actor)

        if ok:
            result = (
                ("已允许。" if action == "approve" else "已拒绝。")
                if lang == "zh" else
                ("Approved." if action == "approve" else "Denied.")
            )
        else:
            result = (
                "该请求已处理或不存在。"
                if lang == "zh" else
                "Request already handled or missing."
            )
        await _answer_callback(callback, result)

        msg = getattr(callback, "message", None)
        if msg is not None:
            original = getattr(msg, "text", None)
            new_text = f"{original}\n\n{result}" if original else result
            try:
                await msg.edit_text(new_text, reply_markup=None)
            except Exception:  # noqa: BLE001
                try:
                    await msg.edit_reply_markup(reply_markup=None)
                except Exception:  # noqa: BLE001
                    pass
    except Exception as exc:  # noqa: BLE001
        log.warning("callback_failed", error=str(exc))


async def _process_with_retry(func, message: Any) -> None:
    for attempt in range(2):
        try:
            await func(message)
            return
        except Exception as exc:  # noqa: BLE001
            delay = _retry_after(exc)
            if delay is not None and attempt == 0:
                log.warning("ingest_retry_after", delay=delay)
                await asyncio.sleep(min(delay, 30))
                continue
            log.warning("ingest_failed", error=str(exc))
            return


def _buffer_group(group_id: str, message: Any) -> None:
    _group_buffers.setdefault(group_id, []).append(message)
    task = _group_tasks.get(group_id)
    if task is None or task.done():
        _group_tasks[group_id] = asyncio.create_task(_flush_group(group_id))


async def _flush_group(group_id: str) -> None:
    try:
        await asyncio.sleep(GROUP_DELAY)
        messages = _group_buffers.pop(group_id, [])
        _group_tasks.pop(group_id, None)
        if messages:
            await process_media_group(messages)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.warning("album_flush_failed", error=str(exc))


async def _on_message(message: Any) -> None:
    if _is_command(message):
        await _handle_command(message)
        return
    group_id = getattr(message, "media_group_id", None)
    if group_id is not None:
        _buffer_group(str(group_id), message)
        return
    await _process_with_retry(process_message, message)


async def _on_edited(message: Any) -> None:
    await _process_with_retry(process_edit, message)


async def start() -> None:
    """启动长轮询，直到被取消。"""
    bot = await get_bot()
    if bot is None:
        log.warning("bot_token_missing_skip_bot_ingest")
        return

    from aiogram import Dispatcher

    dp = Dispatcher()
    dp.message.register(_on_message)
    dp.edited_message.register(_on_edited)
    dp.channel_post.register(_on_message)
    dp.edited_channel_post.register(_on_edited)
    dp.callback_query.register(_on_callback)
    log.info("bot_polling_started", api_base=get_settings().bot_api_base)
    await dp.start_polling(bot, handle_signals=False)


async def ensure_running() -> bool:
    """在已引导、Local Bot API 运行且有 token 时确保轮询任务存在。"""
    global _task
    from tgvault.settings.botapi_manager import get_manager
    from tgvault.settings.service import get_settings_service

    if _task is not None and not _task.done():
        return True
    if not get_settings_service().is_onboarded():
        return False
    if not get_manager().is_running():
        log.info("bot_ingest_skip_botapi_not_running")
        return False
    if await get_bot() is None:
        return False
    _task = asyncio.create_task(_poll_forever())
    return True


async def _poll_forever() -> None:
    while True:
        try:
            await start()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("bot_polling_stopped", error=str(exc))
        await asyncio.sleep(30)


async def stop() -> None:
    global _task
    task = _task
    _task = None
    for group_task in list(_group_tasks.values()):
        if not group_task.done():
            group_task.cancel()
    _group_tasks.clear()
    _group_buffers.clear()
    _rate_limiter.clear()
    _notified_message_ids.clear()
    _pushed_message_ids.clear()
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
    await close_bot()
