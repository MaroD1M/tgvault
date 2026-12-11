"""Alembic 初始迁移与启动桥接：全新库、旧库 stamp、幂等。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

pytest.importorskip("alembic")

from tgvault.db import migrate
from tgvault.db.models import Base

_KEY_TABLES = {
    "accounts",
    "chats",
    "messages",
    "media",
    "tags",
    "message_tags",
    "folders",
    "message_folders",
    "favorites",
    "notes",
    "reminders",
    "jobs",
    "sync_state",
    "share_links",
    "settings",
    "secrets",
    "app_state",
    "access_rules",
    "pending_requests",
    "audit_log",
}


def _reset_db(monkeypatch, data_dir: Path) -> Path:
    """切换到全新的数据目录并丢弃 conftest 已缓存的引擎。"""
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

    db_path = data_dir / "db" / "tgvault.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


def _table_names(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows}


def _version(db_path: Path) -> str | None:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    return None if row is None else row[0]


_HEAD = "0003"


def test_fresh_database_uses_alembic_and_is_idempotent(tmp_path, monkeypatch):
    db_path = _reset_db(monkeypatch, tmp_path / "fresh")
    assert not db_path.exists()

    migrate.upgrade()

    tables = _table_names(db_path)
    assert _KEY_TABLES <= tables
    assert set(Base.metadata.tables) <= tables
    assert "alembic_version" in tables
    assert _version(db_path) == _HEAD

    # 二次调用不应报错，也不应重复建表/破坏数据。
    migrate.upgrade()
    assert _version(db_path) == _HEAD
    assert _KEY_TABLES <= _table_names(db_path)

    with sqlite3.connect(db_path) as conn:
        message_cols = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
    assert {"caption_entities_json", "media_group_id", "is_topic_message"} <= message_cols


def test_legacy_database_is_stamped_and_keeps_data(tmp_path, monkeypatch):
    db_path = _reset_db(monkeypatch, tmp_path / "legacy")

    from tgvault.db.models import Account, Message, Setting
    from tgvault.db.session import get_engine, session_scope

    engine = get_engine()
    # 模拟旧库：只有 create_all 建出的表，没有 alembic_version。
    Base.metadata.create_all(engine)
    assert "alembic_version" not in _table_names(db_path)

    with session_scope() as db:
        db.add(Account(id=1, kind="bot", telegram_id=100, username="legacy"))
        db.add(
            Message(
                id=1,
                account_id=1,
                tg_chat_id=-100,
                tg_message_id=42,
                source="bot",
                content_type="text",
                text="legacy hello",
            )
        )
        db.add(Setting(key="language", value="zh"))

    migrate.upgrade()

    tables = _table_names(db_path)
    assert "alembic_version" in tables
    assert _version(db_path) == _HEAD
    assert _KEY_TABLES <= tables

    with sqlite3.connect(db_path) as conn:
        message = conn.execute("SELECT text FROM messages WHERE id = 1").fetchone()
        setting = conn.execute("SELECT value FROM settings WHERE key = 'language'").fetchone()
    assert message == ("legacy hello",)
    assert setting == ("zh",)

    # 再次运行走“已纳管”分支，应保持幂等。
    migrate.upgrade()
    assert _version(db_path) == _HEAD
    with sqlite3.connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    assert count == 1
