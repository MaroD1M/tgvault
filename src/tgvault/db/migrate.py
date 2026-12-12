"""数据库迁移封装。生产用 Alembic；无迁移脚本时以 create_all 兜底（仅开发）。"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, inspect, text

from tgvault.db.models import Base
from tgvault.db.session import get_engine
from tgvault.logging import get_logger

log = get_logger(__name__)

ALEMBIC_INI = Path("alembic.ini")

# 旧库补列定义：仅登记 create_all 无法补上的新增列，按 SQLite 渲染 SQL。
_COLUMN_UPGRADES: dict[str, dict[str, dict]] = {
    "messages": {
        "caption_entities_json": {"type": "json"},
        "media_group_id": {"type": "string", "length": 64},
        "reply_to_message_id": {"type": "bigint"},
        "quote_text": {"type": "text"},
        "message_thread_id": {"type": "bigint"},
        "is_topic_message": {"type": "boolean"},
    },
    "media": {
        "has_spoiler": {"type": "boolean"},
        "telegram_thumb_file_id": {"type": "text"},
    },
    "custom_emojis": {
        "blob_path": {"type": "text"},
        "thumb_path": {"type": "text"},
        "mime": {"type": "string", "length": 255},
        "status": {"type": "string", "length": 16},
        "error": {"type": "text"},
        "created_at": {"type": "text"},
    },
    "share_links": {
        "password_hash": {"type": "text"},
        "view_count": {"type": "integer"},
        "last_viewed_at": {"type": "text"},
    },
}

_MEDIA_GROUP_INDEX = (
    "ix_messages_media_group",
    "messages",
    "account_id, tg_chat_id, media_group_id",
)


def _column_type_sql(spec: dict) -> str:
    """把列定义渲染为 SQLite 的宽松类型。"""
    kind = spec["type"]
    if kind == "json":
        return "TEXT"
    if kind == "integer":
        return "INTEGER NOT NULL DEFAULT 0"
    if kind == "bigint":
        return "INTEGER"
    if kind == "text":
        return "TEXT"
    if kind == "string":
        return f"VARCHAR({spec['length']})"
    if kind == "boolean":
        return "INTEGER NOT NULL DEFAULT 0"
    raise ValueError(f"unsupported column type: {kind}")


def _ensure_columns(engine: Engine) -> None:
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    preparer = engine.dialect.identifier_preparer

    for table, columns in _COLUMN_UPGRADES.items():
        if table not in table_names:
            continue
        existing = {col["name"] for col in inspector.get_columns(table)}
        for name, spec in columns.items():
            if name in existing:
                continue
            ddl = (
                f"ALTER TABLE {preparer.quote(table)} "
                f"ADD COLUMN {preparer.quote(name)} {_column_type_sql(spec)}"
            )
            with engine.begin() as conn:
                conn.execute(text(ddl))
            log.info("schema_add_column", table=table, column=name)


def _ensure_indexes(engine: Engine) -> None:
    inspector = inspect(engine)
    if "messages" not in set(inspector.get_table_names()):
        return
    name, table, columns = _MEDIA_GROUP_INDEX
    existing = {idx["name"] for idx in inspector.get_indexes(table)}
    if name in existing:
        return

    preparer = engine.dialect.identifier_preparer
    quoted_columns = ", ".join(preparer.quote(col.strip()) for col in columns.split(","))
    ddl = (
        f"CREATE INDEX IF NOT EXISTS {preparer.quote(name)} "
        f"ON {preparer.quote(table)} ({quoted_columns})"
    )
    with engine.begin() as conn:
        conn.execute(text(ddl))
    log.info("schema_add_index", index=name)


def _ensure_schema(engine: Engine) -> None:
    _ensure_columns(engine)
    _ensure_indexes(engine)


def _alembic_config():
    from alembic.config import Config

    return Config(str(ALEMBIC_INI))


def _existing_tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _upgrade_with_alembic(engine: Engine) -> None:
    """按库现状选择升级路径，兼容全新库、无版本的旧库与已纳管库。"""
    from alembic import command
    from tgvault.db import search

    cfg = _alembic_config()
    tables = _existing_tables(engine)
    has_version = "alembic_version" in tables

    if not tables:
        # 全新空库：直接跑初始迁移建表。
        log.info("alembic_upgrade_fresh")
        command.upgrade(cfg, "head")
    elif not has_version:
        # 旧库（create_all 时代，无 alembic_version）：
        # 先补齐 ORM 表与已知补列/索引，再 stamp 到 head 表示已对齐。
        log.info("alembic_stamp_legacy", tables=len(tables))
        Base.metadata.create_all(engine)
        _ensure_schema(engine)
        command.stamp(cfg, "head")
    else:
        # 已纳管库：正常按版本升级，并幂等补列以防人工改动。
        log.info("alembic_upgrade_existing")
        command.upgrade(cfg, "head")
        _ensure_schema(engine)

    # FTS 由 ensure_index 统一管理（幂等，避免重复创建）。
    search.ensure_index(engine)
    log.info(
        "alembic_upgrade_done",
        fresh=not tables,
        legacy=bool(tables) and not has_version,
    )


def upgrade() -> None:
    from tgvault.db import search

    engine = get_engine()
    if not ALEMBIC_INI.exists():
        log.warning("alembic_missing_using_create_all")
        Base.metadata.create_all(engine)
        _ensure_schema(engine)
        search.ensure_index(engine)
        return

    try:
        _upgrade_with_alembic(engine)
    except Exception:
        log.exception(
            "alembic_upgrade_failed",
            dialect=engine.dialect.name,
            ini=str(ALEMBIC_INI),
        )
        raise
