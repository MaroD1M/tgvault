"""来源聊天聚合：chats 表写入与 /api/chats。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tgvault.db import repository
from tgvault.dto import MessageData
from tgvault.web.auth import require_user
from tgvault.web.routes import router


def _message(
    *,
    chat_id: int,
    message_id: int,
    title: str | None,
    date: datetime,
) -> MessageData:
    return MessageData(
        account_id=repository.ensure_account("bot", 0),
        source="forward",
        tg_chat_id=chat_id,
        tg_message_id=message_id,
        content_type="text",
        text="hello",
        date=date,
        chat_type="channel",
        chat_title=title,
        chat_username="demo",
    )


def test_source_chats_aggregate_and_update_title():
    now = datetime.now(timezone.utc)
    repository.upsert_message(
        _message(chat_id=-1001, message_id=1, title="旧标题", date=now - timedelta(minutes=2))
    )
    repository.upsert_message(
        _message(chat_id=-1001, message_id=2, title="新标题", date=now)
    )
    repository.upsert_message(
        _message(chat_id=-1002, message_id=3, title="另一个", date=now - timedelta(minutes=5))
    )

    items = repository.list_source_chats()

    assert [item["tg_chat_id"] for item in items] == [-1001, -1002]
    latest = items[0]
    assert latest["message_count"] == 2
    assert latest["title"] == "新标题"
    assert latest["username"] == "demo"
    assert latest["last_date"] is not None


def test_chats_endpoint_requires_user_and_returns_items():
    repository.upsert_message(
        _message(
            chat_id=-2001,
            message_id=1,
            title="频道",
            date=datetime.now(timezone.utc),
        )
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_user] = lambda: "tester"
    client = TestClient(app)

    res = client.get("/api/chats")

    assert res.status_code == 200
    items = res.json()["items"]
    assert items[0]["tg_chat_id"] == -2001
    assert items[0]["title"] == "频道"
