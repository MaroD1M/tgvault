"""端到端纵切：Bot 消息 → 访问控制 → 入库 → 队列 → 下载/去重/缩略图。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from tgvault.db import repository
from tgvault.dto import MediaRef, MessageData
from tgvault.ingest import bot_ingest
from tgvault.sync import queue, worker


def _png(path: Path) -> None:
    Image.new("RGB", (40, 30), (200, 30, 40)).save(path)


async def _answer(*_args, **_kwargs):
    return None


def test_local_download_pipeline_and_content_dedup(tmp_path):
    src = tmp_path / "pic.png"
    _png(src)
    account = repository.ensure_account("bot", 0)

    first = MessageData(
        account_id=account,
        source="forward",
        tg_chat_id=1,
        tg_message_id=1,
        content_type="photo",
        media=[MediaRef(kind="photo", file_id="f1", file_unique_id="u1", has_spoiler=True)],
    )
    msg_id = repository.upsert_message(first)
    media = repository.media_for_message(msg_id)[0]
    assert media.has_spoiler is True

    asyncio.run(
        worker._handle(
            "download",
            {"media_id": media.id, "source": "local", "local_path": str(src)},
        )
    )
    ready = repository.get_media(media.id)
    assert ready.status == "ready"
    assert ready.sha256
    assert Path(ready.blob_path).is_file()
    assert ready.thumb_path and Path(ready.thumb_path).is_file()

    # 同内容、不同 file_unique_id 的第二条消息应复用同一 blob（内容寻址去重）
    second = MessageData(
        account_id=account,
        source="forward",
        tg_chat_id=1,
        tg_message_id=2,
        content_type="photo",
        media=[MediaRef(kind="photo", file_id="f2", file_unique_id="u2")],
    )
    msg2 = repository.upsert_message(second)
    media2 = repository.media_for_message(msg2)[0]
    asyncio.run(
        worker._handle(
            "download",
            {"media_id": media2.id, "source": "local", "local_path": str(src)},
        )
    )
    ready2 = repository.get_media(media2.id)
    assert ready2.blob_path == ready.blob_path
    blobs = list((Path(ready.blob_path).parent).glob("*"))
    assert len(blobs) == 1


def test_process_message_open_mode_enqueues_download():
    from tgvault.settings.service import get_settings_service

    get_settings_service().set_access_mode("open")

    photo = [SimpleNamespace(file_id="f", file_unique_id="u", width=40, height=30, file_size=100)]
    message = SimpleNamespace(
        chat=SimpleNamespace(id=1, type="private", username=None, title=None),
        message_id=10,
        from_user=SimpleNamespace(id=7, full_name="Alice", username="alice"),
        date=None,
        text=None,
        caption="hi",
        forward_origin=None,
        photo=photo,
        has_media_spoiler=True,
        answer=_answer,
    )

    result = asyncio.run(bot_ingest.process_message(message))
    assert result["decision"] == "allow"
    assert result["message_id"]

    stored = repository.get_message(result["message_id"])
    assert stored is not None
    assert stored.caption == "hi"
    assert stored.media[0].has_spoiler is True

    jobs = queue.list_jobs()
    assert any(j.type == "download" and j.status == "pending" for j in jobs)


def _base_message(**overrides):
    base = dict(
        chat=SimpleNamespace(id=2, type="private", username=None, title=None),
        message_id=1,
        from_user=SimpleNamespace(id=7, full_name="A", username="a"),
        date=None,
        text=None,
        caption=None,
        entities=None,
        caption_entities=None,
        forward_origin=None,
        media_group_id=None,
        reply_to_message=None,
        message_thread_id=None,
        is_topic_message=False,
        has_media_spoiler=False,
        answer=_answer,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _photo(file_id: str, unique: str):
    return [SimpleNamespace(file_id=file_id, file_unique_id=unique, width=10, height=10, file_size=1)]


def test_process_media_group_merges_into_one_message():
    from tgvault.settings.service import get_settings_service

    get_settings_service().set_access_mode("open")

    first = _base_message(message_id=1, media_group_id="g1", photo=_photo("f1", "u1"))
    second = _base_message(message_id=2, media_group_id="g1", photo=_photo("f2", "u2"), caption="cap")

    result = asyncio.run(bot_ingest.process_media_group([second, first]))
    assert result["decision"] == "allow"
    assert result["media"] == 2

    rows = repository.list_messages()
    assert len(rows) == 1
    stored = repository.get_message(rows[0].id)
    assert stored.media_group_id == "g1"
    assert len(stored.media) == 2
    assert stored.caption == "cap"
    assert len([j for j in queue.list_jobs() if j.type == "download"]) == 2


def test_edit_updates_without_duplicate():
    from datetime import datetime, timezone

    from tgvault.settings.service import get_settings_service

    get_settings_service().set_access_mode("open")

    original = _base_message(message_id=5, text="v1")
    assert asyncio.run(bot_ingest.process_message(original))["decision"] == "allow"

    edited = _base_message(
        message_id=5,
        text="v2",
        entity=None,
        entities=None,
        edit_date=datetime.now(timezone.utc),
    )
    result = asyncio.run(bot_ingest.process_edit(edited))
    assert result["decision"] == "edited"

    rows = repository.list_messages()
    assert len(rows) == 1
    stored = repository.get_message(rows[0].id)
    assert stored.text == "v2"
    assert stored.edit_date is not None


def test_admin_bypasses_personal_mode():
    from tgvault.settings.service import get_settings_service

    svc = get_settings_service()
    svc.set_access_mode("personal")
    svc.set_admin_tg_id(7)

    admin_msg = _base_message(message_id=1, text="admin")
    assert asyncio.run(bot_ingest.process_message(admin_msg))["decision"] == "allow"

    other = _base_message(message_id=2, text="other")
    other.from_user = SimpleNamespace(id=8, full_name="B", username="b")
    assert asyncio.run(bot_ingest.process_message(other))["decision"] == "deny"


def test_process_message_pending_when_allowlist(tmp_path):
    from tgvault.settings.service import get_settings_service

    get_settings_service().set_access_mode("allowlist")

    message = SimpleNamespace(
        chat=SimpleNamespace(id=99, type="private", username="bob", title=None),
        message_id=11,
        from_user=SimpleNamespace(id=99, full_name="Bob", username="bob"),
        date=None,
        text="hello",
        caption=None,
        forward_origin=None,
        answer=_answer,
    )
    result = asyncio.run(bot_ingest.process_message(message))
    assert result["decision"] == "pending"
    assert result["pending_id"]
