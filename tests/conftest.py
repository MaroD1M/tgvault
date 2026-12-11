"""每个测试使用独立的 /data 目录与全新数据库引擎，避免相互污染。"""

from __future__ import annotations

import pytest

from tgvault.config import get_settings


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    monkeypatch.setenv("TGV_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()

    from tgvault.db import session as session_mod
    from tgvault.db.models import Base
    from tgvault.settings import service as service_mod

    service_mod.get_settings_service.cache_clear()
    if session_mod._engine is not None:
        session_mod._engine.dispose()
    session_mod._engine = None
    session_mod._SessionLocal = None
    Base.metadata.create_all(session_mod.get_engine())

    from tgvault.ingest import bot_ingest

    bot_ingest._account_id = None
    bot_ingest._group_buffers.clear()
    bot_ingest._group_tasks.clear()
    bot_ingest._rate_limiter.clear()

    yield

    bot_ingest._group_buffers.clear()
    for task in list(bot_ingest._group_tasks.values()):
        task.cancel()
    bot_ingest._group_tasks.clear()

    if session_mod._engine is not None:
        session_mod._engine.dispose()
    session_mod._engine = None
    session_mod._SessionLocal = None
    get_settings.cache_clear()
    service_mod.get_settings_service.cache_clear()
