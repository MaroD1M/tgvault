"""Web Push：订阅模型/迁移/仓库、VAPID、API 与入库触发。"""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pywebpush import WebPushException

from tgvault.db import push_repo, repository
from tgvault.db.models import Secret
from tgvault.db.session import session_scope
from tgvault.dto import MessageData
from tgvault.ingest import bot_ingest
from tgvault.settings.service import get_settings_service
from tgvault.web import push_routes
from tgvault.web.auth import require_user
from tgvault.web.push_routes import router


def _info(endpoint: str = "https://push.example/abc", p256dh: str = "p1", auth: str = "a1"):
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}


def _decode_b64url(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_user] = lambda: "tester"
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_push_dedup():
    bot_ingest._pushed_message_ids.clear()
    yield
    bot_ingest._pushed_message_ids.clear()


def test_alembic_0004_creates_push_table(tmp_path, monkeypatch):
    data_dir = tmp_path / "push_alembic"
    monkeypatch.setenv("TGV_DATA_DIR", str(data_dir))

    from tgvault.config import get_settings
    from tgvault.db import session as session_mod
    from tgvault.settings import service as service_mod

    get_settings.cache_clear()
    service_mod.get_settings_service.cache_clear()
    if session_mod._engine is not None:
        session_mod._engine.dispose()
    session_mod._engine = None
    session_mod._SessionLocal = None

    from tgvault.db.migrate import upgrade

    upgrade()

    db_path = data_dir / "db" / "tgvault.db"
    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        version = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        columns = {row[1] for row in conn.execute("PRAGMA table_info(push_subscriptions)")}
    assert "push_subscriptions" in tables
    assert version == "0004"
    assert {
        "id",
        "endpoint",
        "p256dh",
        "auth",
        "user_agent",
        "created_at",
        "last_success_at",
    } <= columns


def test_repo_crud_and_endpoint_upsert():
    row = push_repo.upsert_subscription(_info(), "UA/1")
    assert row.id
    assert row.user_agent == "UA/1"

    rows = push_repo.list_subscriptions()
    assert len(rows) == 1
    first_id = rows[0].id

    updated = push_repo.upsert_subscription(_info(p256dh="p2", auth="a2"), "UA/2")
    assert updated.id == first_id
    rows = push_repo.list_subscriptions()
    assert len(rows) == 1
    assert rows[0].p256dh == "p2"
    assert rows[0].auth == "a2"
    assert rows[0].user_agent == "UA/2"

    push_repo.mark_success(rows[0].endpoint)
    rows = push_repo.list_subscriptions()
    assert rows[0].last_success_at is not None

    assert push_repo.delete_by_endpoint(rows[0].endpoint) is True
    assert push_repo.delete_by_endpoint(rows[0].endpoint) is False
    assert push_repo.list_subscriptions() == []

    with pytest.raises(ValueError):
        push_repo.upsert_subscription({"endpoint": "https://x", "keys": {}})


def test_web_push_setting_masked_and_importable():
    svc = get_settings_service()
    assert svc.get_web_push_on_ingest() is False
    assert svc.masked_settings()["web_push_on_ingest"] is False

    result = svc.import_plain({"web_push_on_ingest": "true"})
    assert "web_push_on_ingest" in result["applied"]
    assert svc.get_web_push_on_ingest() is True
    assert svc.masked_settings()["web_push_on_ingest"] is True

    svc.set_web_push_on_ingest(False)
    assert svc.get_web_push_on_ingest() is False
    with pytest.raises(ValueError):
        svc.set_web_push_on_ingest("maybe")


def test_vapid_generation_failure_is_clear(monkeypatch):
    def broken(self):
        raise RuntimeError("no entropy")

    monkeypatch.setattr("py_vapid.Vapid.generate_keys", broken)
    with pytest.raises(RuntimeError, match="VAPID 密钥生成失败"):
        push_routes.get_vapid_private_pem()


def test_vapid_public_key_and_encrypted_private_key():
    pem = push_routes.get_vapid_private_pem()
    assert "BEGIN PRIVATE KEY" in pem

    public_key = push_routes.get_vapid_public_key()
    raw = _decode_b64url(public_key)
    assert len(raw) == 65
    assert raw[0] == 4
    assert push_routes.get_vapid_public_key() == public_key

    with session_scope() as db:
        secret = db.get(Secret, push_routes.VAPID_SECRET_KEY)
        assert secret is not None
        assert secret.ciphertext != pem.encode("utf-8")
    assert get_settings_service().get_secret(push_routes.VAPID_SECRET_KEY) == pem


def test_api_config_returns_public_key_and_enabled(client: TestClient):
    svc = get_settings_service()
    assert svc.get_web_push_on_ingest() is False
    response = client.get("/api/push/config")
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert len(_decode_b64url(body["public_key"])) == 65

    svc.set_web_push_on_ingest(True)
    body = client.get("/api/push/config").json()
    assert body["enabled"] is True


def test_api_subscribe_unsubscribe_and_validation(client: TestClient):
    response = client.post(
        "/api/push/subscribe",
        json={
            "endpoint": "https://push.example/one",
            "keys": {"p256dh": "p1", "auth": "a1"},
            "user_agent": "UA",
        },
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert len(push_repo.list_subscriptions()) == 1

    response = client.post(
        "/api/push/subscribe",
        json={
            "endpoint": "https://push.example/one",
            "keys": {"p256dh": "p2", "auth": "a2"},
        },
    )
    assert response.status_code == 200
    rows = push_repo.list_subscriptions()
    assert len(rows) == 1
    assert rows[0].p256dh == "p2"

    assert client.post("/api/push/subscribe", json={"endpoint": ""}).status_code == 400
    assert (
        client.post(
            "/api/push/subscribe",
            json={"endpoint": "https://x", "keys": {"p256dh": "p"}},
        ).status_code
        == 400
    )

    response = client.post(
        "/api/push/unsubscribe", json={"endpoint": "https://push.example/one"}
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert push_repo.list_subscriptions() == []
    assert client.post("/api/push/unsubscribe", json={}).status_code == 400


def test_api_test_requires_subscription(client: TestClient):
    response = client.post("/api/push/test")
    assert response.status_code == 404


def test_api_test_reports_success_and_failure(client: TestClient, monkeypatch):
    push_repo.upsert_subscription(_info("https://push.example/ok"), "ua")
    push_repo.upsert_subscription(_info("https://push.example/gone"), "ua")
    calls: list[dict] = []

    def fake_webpush(**kwargs):
        calls.append(kwargs)
        if "gone" in kwargs["subscription_info"]["endpoint"]:
            raise WebPushException(
                "gone", response=SimpleNamespace(status_code=410, text="gone")
            )
        return SimpleNamespace(status_code=201)

    monkeypatch.setattr("pywebpush.webpush", fake_webpush)

    response = client.post("/api/push/test")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["sent"] == 1
    assert body["failed"] == 1
    assert body["errors"][0]["status"] == 410
    assert len(calls) == 2

    payload = json.loads(calls[0]["data"])
    assert payload["title"]
    assert payload["url"] == "/"
    assert calls[0]["vapid_claims"]["sub"] == push_routes.DEFAULT_VAPID_SUBJECT

    remaining = push_repo.list_subscriptions()
    assert len(remaining) == 1
    assert remaining[0].endpoint.endswith("/ok")


def _answer(*_args, **_kwargs):
    return None


def _base_message(**overrides):
    base = dict(
        chat=SimpleNamespace(id=2, type="private", username=None, title=None),
        message_id=1,
        from_user=SimpleNamespace(id=7, full_name="A", username="a"),
        date=None,
        text="hi",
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
    return [
        SimpleNamespace(
            file_id=file_id, file_unique_id=unique, width=10, height=10, file_size=1
        )
    ]


def _enable(svc, on: bool = True) -> None:
    svc.set_access_mode("open")
    svc.set_web_push_on_ingest(on)


def test_ingest_push_when_enabled_once(monkeypatch):
    svc = get_settings_service()
    _enable(svc, True)
    push_repo.upsert_subscription(_info(), "ua")
    calls: list[dict] = []

    def fake_send(payload):
        calls.append(payload)
        return {"total": 1, "sent": 1, "failed": 0, "errors": []}

    monkeypatch.setattr(push_routes, "send_to_all", fake_send)

    result = asyncio.run(bot_ingest.process_message(_base_message(message_id=1)))
    assert result["decision"] == "allow"
    assert len(calls) == 1
    assert calls[0]["url"]

    full = repository.get_message(result["message_id"])
    asyncio.run(bot_ingest._notify_web_push(full, 0))
    assert len(calls) == 1


def test_ingest_push_disabled_does_not_send(monkeypatch):
    svc = get_settings_service()
    _enable(svc, False)
    push_repo.upsert_subscription(_info(), "ua")
    calls: list[dict] = []
    monkeypatch.setattr(push_routes, "send_to_all", lambda payload: calls.append(payload))

    result = asyncio.run(bot_ingest.process_message(_base_message(message_id=2)))
    assert result["decision"] == "allow"
    assert calls == []


def test_ingest_push_without_subscriptions_skips(monkeypatch):
    svc = get_settings_service()
    _enable(svc, True)
    calls: list[dict] = []
    monkeypatch.setattr(push_routes, "send_to_all", lambda payload: calls.append(payload))

    result = asyncio.run(bot_ingest.process_message(_base_message(message_id=3)))
    assert result["decision"] == "allow"
    assert calls == []


def test_ingest_push_failure_does_not_block_archive(monkeypatch):
    svc = get_settings_service()
    _enable(svc, True)
    push_repo.upsert_subscription(_info(), "ua")

    def fake_send(_payload):
        raise RuntimeError("push down")

    monkeypatch.setattr(push_routes, "send_to_all", fake_send)

    result = asyncio.run(bot_ingest.process_message(_base_message(message_id=4)))
    assert result["decision"] == "allow"
    assert repository.get_message(result["message_id"]) is not None


def test_edit_does_not_push(monkeypatch):
    svc = get_settings_service()
    _enable(svc, True)
    push_repo.upsert_subscription(_info(), "ua")
    calls: list[dict] = []
    monkeypatch.setattr(push_routes, "send_to_all", lambda payload: calls.append(payload))

    asyncio.run(bot_ingest.process_message(_base_message(message_id=5)))
    assert len(calls) == 1

    edited = _base_message(message_id=5, text="edited")
    result = asyncio.run(bot_ingest.process_edit(edited))
    assert result["decision"] == "edited"
    assert len(calls) == 1


def test_album_pushes_once(monkeypatch):
    svc = get_settings_service()
    _enable(svc, True)
    push_repo.upsert_subscription(_info(), "ua")
    calls: list[dict] = []
    monkeypatch.setattr(push_routes, "send_to_all", lambda payload: calls.append(payload))

    first = _base_message(
        message_id=10, media_group_id="g1", text=None, photo=_photo("f1", "u1")
    )
    second = _base_message(
        message_id=11,
        media_group_id="g1",
        text=None,
        caption="cap",
        photo=_photo("f2", "u2"),
    )
    result = asyncio.run(bot_ingest.process_media_group([first, second]))
    assert result["decision"] == "allow"
    assert result["media"] == 2
    assert len(calls) == 1


def test_build_payload_contains_source_summary_and_media():
    account = repository.ensure_account("bot", 0)
    data = MessageData(
        account_id=account,
        source="forward",
        tg_chat_id=-1001,
        tg_message_id=99,
        forward_kind="channel",
        forward_name="News",
        message_link="https://t.me/news/99",
        content_type="photo",
        caption="hello world",
    )
    full = repository.get_message(repository.upsert_message(data))
    payload = push_routes.build_message_payload(full, 2, "en")
    assert payload["title"] == "New message archived"
    assert "channel:News" in payload["body"]
    assert "hello world" in payload["body"]
    assert "Media: 2" in payload["body"]
    assert payload["url"] == "https://t.me/news/99"
