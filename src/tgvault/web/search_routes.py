"""全文搜索 HTTP 路由：GET /api/search?q=&limit=&offset=&type=&chat_id=。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from tgvault.db.models import Message
from tgvault.db.search import search_messages
from tgvault.db.session import session_scope
from tgvault.web.auth import require_user
from tgvault.web.serialize import message_dict

router = APIRouter()


@router.get("/api/search")
def search(
    q: str = "",
    limit: int = 50,
    offset: int = 0,
    content_type: str | None = Query(default=None, alias="type"),
    chat_id: int | None = None,
    _: str = Depends(require_user),
) -> dict:
    query = (q or "").strip()
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    type_filter = content_type.strip() if isinstance(content_type, str) else None
    if not type_filter:
        type_filter = None

    if not query:
        return {"items": [], "query": "", "next_offset": None}

    ids = search_messages(
        query,
        limit=limit + 1,
        offset=offset,
        content_type=type_filter,
        chat_id=chat_id,
    )
    has_more = len(ids) > limit
    ids = ids[:limit]
    if not ids:
        return {"items": [], "query": query, "next_offset": None}

    with session_scope() as db:
        rows = list(
            db.scalars(
                select(Message)
                .options(selectinload(Message.media))
                .where(Message.id.in_(ids))
            )
        )

    by_id = {row.id: row for row in rows}
    items = [message_dict(by_id[message_id]) for message_id in ids if message_id in by_id]
    next_offset = offset + len(items) if has_more else None
    return {"items": items, "query": query, "next_offset": next_offset}
