"""数据访问层。业务层只通过本模块访问数据库（全文检索经 SearchBackend）。"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from tgvault.db.models import Account, Media, Message, utcnow
from tgvault.db.session import session_scope
from tgvault.dto import MessageData


def ensure_account(
    kind: str = "bot",
    telegram_id: int = 0,
    *,
    username: str | None = None,
    display_name: str | None = None,
) -> int:
    """确保存在一个账号行（消息外键依赖），返回主键。"""
    with session_scope() as db:
        row = db.scalar(
            select(Account).where(Account.kind == kind, Account.telegram_id == telegram_id)
        )
        if row is None:
            row = Account(
                kind=kind, telegram_id=telegram_id, username=username, display_name=display_name
            )
            db.add(row)
            db.flush()
        return row.id


def media_for_message(message_id: int) -> list[Media]:
    with session_scope() as db:
        return list(
            db.scalars(select(Media).where(Media.message_id == message_id).order_by(Media.id))
        )


def get_message(message_id: int) -> Message | None:
    with session_scope() as db:
        return db.scalar(
            select(Message).options(selectinload(Message.media)).where(Message.id == message_id)
        )


def mark_media_downloading(media_id: int) -> None:
    with session_scope() as db:
        media = db.get(Media, media_id)
        if media is not None and media.status != "ready":
            media.status = "downloading"


def upsert_message(data: MessageData) -> int:
    """按 (account, chat, message_id) 幂等写入消息及其媒体，返回消息主键。

    TODO(M1): 实现完整 upsert（先查后写或 on_conflict），并触发 FTS 索引同步。
    """
    with session_scope() as db:
        existing = db.scalar(
            select(Message).where(
                Message.account_id == data.account_id,
                Message.tg_chat_id == data.tg_chat_id,
                Message.tg_message_id == data.tg_message_id,
            )
        )
        if existing is None:
            msg = Message(
                account_id=data.account_id,
                tg_chat_id=data.tg_chat_id,
                tg_message_id=data.tg_message_id,
                source=data.source,
                sender_id=data.sender_id,
                sender_name=data.sender_name,
                forward_kind=data.forward_kind,
                forward_id=data.forward_id,
                forward_name=data.forward_name,
                forward_message_id=data.forward_message_id,
                message_link=data.message_link,
                content_type=data.content_type,
                text=data.text,
                caption=data.caption,
                entities_json=data.entities or None,
                caption_entities_json=data.caption_entities or None,
                media_group_id=data.media_group_id,
                reply_to_message_id=data.reply_to_message_id,
                quote_text=data.quote_text,
                message_thread_id=data.message_thread_id,
                is_topic_message=data.is_topic_message,
                date=data.date or utcnow(),
                edit_date=data.edit_date,
                is_deleted=data.is_deleted,
                raw_json=data.raw,
            )
            db.add(msg)
            db.flush()
            for ref in data.media:
                db.add(
                    Media(
                        message_id=msg.id,
                        kind=ref.kind,
                        telegram_file_id=ref.file_id,
                        telegram_thumb_file_id=ref.thumb_file_id,
                        telegram_file_unique_id=ref.file_unique_id,
                        file_name=ref.file_name,
                        mime=ref.mime,
                        size_bytes=ref.size,
                        width=ref.width,
                        height=ref.height,
                        duration=ref.duration,
                        sticker_format=ref.sticker_format,
                        sticker_emoji=ref.sticker_emoji,
                        has_spoiler=ref.has_spoiler,
                    )
                )
            return msg.id
        return existing.id


def update_message_content(data: MessageData) -> int | None:
    """应用一次编辑：更新可编辑的文本/说明/实体/引用与 edit_date。

    相册可能只存首条消息，若按 message_id 找不到，则回退按 media_group_id 定位。
    """
    with session_scope() as db:
        msg = db.scalar(
            select(Message).where(
                Message.account_id == data.account_id,
                Message.tg_chat_id == data.tg_chat_id,
                Message.tg_message_id == data.tg_message_id,
            )
        )
        if msg is None and data.media_group_id:
            msg = db.scalar(
                select(Message)
                .where(
                    Message.account_id == data.account_id,
                    Message.tg_chat_id == data.tg_chat_id,
                    Message.media_group_id == data.media_group_id,
                )
                .order_by(Message.id)
            )
        if msg is None:
            return None

        if data.text is not None:
            msg.text = data.text
            msg.entities_json = data.entities or None
        if data.caption is not None:
            msg.caption = data.caption
            msg.caption_entities_json = data.caption_entities or None
        if data.quote_text is not None:
            msg.quote_text = data.quote_text
        msg.edit_date = data.edit_date or utcnow()
        return msg.id


def list_messages(
    *,
    account_id: int | None = None,
    chat_id: int | None = None,
    content_type: str | None = None,
    limit: int = 50,
    cursor: int | None = None,
) -> list[Message]:
    """按 id 倒序分页（cursor=上一页最后一条 id，返回更早的消息）。"""
    with session_scope() as db:
        stmt = (
            select(Message)
            .options(selectinload(Message.media))
            .order_by(Message.id.desc())
            .limit(limit)
        )
        if account_id is not None:
            stmt = stmt.where(Message.account_id == account_id)
        if chat_id is not None:
            stmt = stmt.where(Message.tg_chat_id == chat_id)
        if content_type is not None:
            stmt = stmt.where(Message.content_type == content_type)
        if cursor is not None:
            stmt = stmt.where(Message.id < cursor)
        return list(db.scalars(stmt))


def mark_media_ready(media_id: int, *, sha256: str, blob_path: str, thumb_path: str | None) -> None:
    with session_scope() as db:
        media = db.get(Media, media_id)
        if media is None:
            return
        media.sha256 = sha256
        media.blob_path = blob_path
        media.thumb_path = thumb_path
        media.status = "ready"
        media.error = None


def mark_media_failed(media_id: int, error: str) -> None:
    with session_scope() as db:
        media = db.get(Media, media_id)
        if media is not None:
            media.status = "failed"
            media.error = error


def get_media(media_id: int) -> Media | None:
    with session_scope() as db:
        return db.get(Media, media_id)
