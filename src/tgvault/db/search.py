"""全文检索：SQLite FTS5(trigram) 优先，不可用时回退 LIKE。

FTS 使用 external content 表（rowid = messages.id），由触发器保持增删改同步；
`ensure_index` 在首次创建索引时回填既有行。SQLite 不支持 FTS5/trigram 时自动走
可参数化、可转义的 LIKE 回退路径。
"""

from __future__ import annotations

import weakref

from sqlalchemy import Engine, or_, select, text
from sqlalchemy.exc import SQLAlchemyError

from tgvault.db.models import Message
from tgvault.db.session import get_engine, session_scope
from tgvault.logging import get_logger

log = get_logger(__name__)

_FTS_TABLE = "messages_fts"
_MIN_TRIGRAM_CHARS = 3
_ESCAPE = "\\"
_TRIGGER_NAMES = ("messages_fts_ai", "messages_fts_ad", "messages_fts_au")

_support_cache: "weakref.WeakKeyDictionary[Engine, bool]" = weakref.WeakKeyDictionary()

_CREATE_FTS = f"""
CREATE VIRTUAL TABLE IF NOT EXISTS {_FTS_TABLE} USING fts5(
    text,
    caption,
    content='messages',
    content_rowid='id',
    tokenize='trigram'
)
"""

_CREATE_TRIGGERS = (
    f"""
    CREATE TRIGGER IF NOT EXISTS messages_fts_ai AFTER INSERT ON messages BEGIN
        INSERT INTO {_FTS_TABLE}(rowid, text, caption)
        VALUES (new.id, new.text, new.caption);
    END
    """,
    f"""
    CREATE TRIGGER IF NOT EXISTS messages_fts_ad AFTER DELETE ON messages BEGIN
        INSERT INTO {_FTS_TABLE}({_FTS_TABLE}, rowid, text, caption)
        VALUES ('delete', old.id, old.text, old.caption);
    END
    """,
    f"""
    CREATE TRIGGER IF NOT EXISTS messages_fts_au AFTER UPDATE ON messages BEGIN
        INSERT INTO {_FTS_TABLE}({_FTS_TABLE}, rowid, text, caption)
        VALUES ('delete', old.id, old.text, old.caption);
        INSERT INTO {_FTS_TABLE}(rowid, text, caption)
        VALUES (new.id, new.text, new.caption);
    END
    """,
)


def _detect_fts5_trigram(engine: Engine) -> bool:
    """通过临时表试探当前 SQLite 是否启用 FTS5 且支持 trigram 分词。"""
    if engine.dialect.name != "sqlite":
        return False
    cached = _support_cache.get(engine)
    if cached is not None:
        return cached

    supported = False
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS temp._tgvault_fts_probe"))
            conn.execute(
                text(
                    "CREATE VIRTUAL TABLE temp._tgvault_fts_probe "
                    "USING fts5(x, tokenize='trigram')"
                )
            )
            conn.execute(text("DROP TABLE temp._tgvault_fts_probe"))
        supported = True
    except Exception as exc:  # noqa: BLE001 - 探测失败即走回退
        log.warning("search_fts5_trigram_unavailable", error=str(exc))
    _support_cache[engine] = supported
    return supported


def _table_exists(engine: Engine, name: str) -> bool:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = :name"),
            {"name": name},
        ).first()
    return row is not None


def _trigger_names(engine: Engine) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'messages'")
        ).all()
    return {str(row[0]) for row in rows}


def ensure_index(engine: Engine) -> bool:
    """确保 FTS 表/触发器存在并回填既有消息；返回是否启用 FTS。"""
    if not _detect_fts5_trigram(engine):
        log.warning("search_using_like_fallback", dialect=engine.dialect.name)
        return False
    if not _table_exists(engine, "messages"):
        log.warning("search_messages_table_missing")
        return False

    table_existed = _table_exists(engine, _FTS_TABLE)
    triggers_exist = set(_TRIGGER_NAMES) <= _trigger_names(engine)
    needs_backfill = not table_existed or not triggers_exist

    with engine.begin() as conn:
        conn.execute(text(_CREATE_FTS))
        for statement in _CREATE_TRIGGERS:
            conn.execute(text(statement))
        if needs_backfill:
            conn.execute(text(f"INSERT INTO {_FTS_TABLE}({_FTS_TABLE}) VALUES('rebuild')"))

    log.info(
        "search_index_ready",
        backend="fts5",
        created=not table_existed,
        backfilled=needs_backfill,
    )
    return True


def _escape_like(value: str) -> str:
    return (
        value.replace(_ESCAPE, _ESCAPE * 2)
        .replace("%", _ESCAPE + "%")
        .replace("_", _ESCAPE + "_")
    )


def _search_fts(
    engine: Engine,
    query: str,
    limit: int,
    offset: int = 0,
    content_type: str | None = None,
    chat_id: int | None = None,
) -> list[int] | None:
    phrase = '"' + query.replace('"', '""') + '"'
    clauses = [f"{_FTS_TABLE} MATCH :match"]
    params: dict[str, object] = {"match": phrase, "limit": limit, "offset": offset}
    if content_type is not None:
        clauses.append("m.content_type = :content_type")
        params["content_type"] = content_type
    if chat_id is not None:
        clauses.append("m.tg_chat_id = :chat_id")
        params["chat_id"] = chat_id
    stmt = text(
        f"SELECT m.id FROM {_FTS_TABLE} "
        f"JOIN messages m ON m.id = {_FTS_TABLE}.rowid "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY m.date DESC, m.id DESC LIMIT :limit OFFSET :offset"
    )
    try:
        with engine.connect() as conn:
            rows = conn.execute(stmt, params).all()
        return [int(row[0]) for row in rows]
    except SQLAlchemyError as exc:
        log.warning("search_fts_query_failed", error=str(exc))
        return None


def _search_like(
    engine: Engine,
    query: str,
    limit: int,
    offset: int = 0,
    content_type: str | None = None,
    chat_id: int | None = None,
) -> list[int]:
    pattern = f"%{_escape_like(query)}%"
    with session_scope() as db:
        conditions = [
            Message.text.like(pattern, escape=_ESCAPE),
            Message.caption.like(pattern, escape=_ESCAPE),
        ]
        filters = [or_(*conditions)]
        if content_type is not None:
            filters.append(Message.content_type == content_type)
        if chat_id is not None:
            filters.append(Message.tg_chat_id == chat_id)
        stmt = (
            select(Message.id)
            .where(*filters)
            .order_by(Message.date.desc(), Message.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return [int(row) for row in db.scalars(stmt)]


def _should_use_fts(engine: Engine, query: str) -> bool:
    if len(query) < _MIN_TRIGRAM_CHARS:
        return False
    if not _detect_fts5_trigram(engine):
        return False
    return _table_exists(engine, _FTS_TABLE)


def search_messages(
    query: str,
    limit: int = 50,
    offset: int = 0,
    content_type: str | None = None,
    chat_id: int | None = None,
) -> list[int]:
    """返回匹配的消息 id，按日期倒序。空查询返回空列表。

    ``offset`` 从 0 开始；``content_type``/``chat_id`` 为空时不做过滤。
    """
    q = (query or "").strip()
    if not q or limit <= 0:
        return []
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))

    engine = get_engine()
    if _should_use_fts(engine, q):
        ids = _search_fts(engine, q, limit, offset, content_type, chat_id)
        if ids is not None:
            return ids
    else:
        log.debug("search_using_like_fallback", query_len=len(q), dialect=engine.dialect.name)
    return _search_like(engine, q, limit, offset, content_type, chat_id)
