"""主路由：健康检查、消息 API、子路由装配、SPA 静态托管。"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response

from tgvault.web.access_routes import router as access_router
from tgvault.web.auth import require_user
from tgvault.web.auth_routes import router as auth_router
from tgvault.web.bulk_routes import router as bulk_router
from tgvault.web.custom_emoji_routes import router as custom_emoji_router
from tgvault.web.org_routes import router as org_router
from tgvault.web.reminder_routes import router as reminder_router
from tgvault.web.saved_search_routes import router as saved_search_router
from tgvault.web.search_routes import router as search_router
from tgvault.web.serialize import job_dict, message_dict
from tgvault.web.settings_routes import router as settings_router
from tgvault.web.setup import router as setup_router
from tgvault.web.share_routes import public_router as share_public_router
from tgvault.web.share_routes import router as share_router
from tgvault.web.system_routes import router as system_router
from tgvault.web.views import index_html
from tgvault.web.ws import router as ws_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(setup_router)
router.include_router(settings_router)
router.include_router(access_router)
router.include_router(bulk_router)
router.include_router(search_router)
router.include_router(saved_search_router)
router.include_router(org_router)
router.include_router(custom_emoji_router)
router.include_router(reminder_router)
router.include_router(share_router)
router.include_router(share_public_router)
router.include_router(system_router)
router.include_router(ws_router)

_FRONTEND_DIST = Path(os.environ.get("TGV_FRONTEND_DIST", "frontend/dist"))


@router.get("/healthz")
def healthz() -> dict:
    db_ok = True
    worker_last_seen: str | None = None
    disk: dict[str, int] | None = None
    try:
        from sqlalchemy import text

        from tgvault.db.session import get_engine

        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    try:
        from tgvault.config import get_settings
        from tgvault.settings.service import get_settings_service

        worker_last_seen = get_settings_service().get_state("worker_heartbeat")
        usage = shutil.disk_usage(get_settings().data_dir)
        disk = {"total": usage.total, "free": usage.free}
    except Exception:  # noqa: BLE001 - 可观测字段失败不影响探活
        pass
    try:
        from tgvault.settings.botapi_manager import get_manager

        bot_api = get_manager().is_running()
    except Exception:  # noqa: BLE001
        bot_api = False
    return {
        "status": "ok",
        "db": db_ok,
        "bot_api": bot_api,
        "worker_last_seen": worker_last_seen,
        "disk": disk,
    }


@router.get("/api/messages")
def list_messages(
    limit: int = 50,
    chat_id: int | None = None,
    type: str | None = None,
    thread_id: int | None = None,
    cursor: int | None = None,
    _: str = Depends(require_user),
) -> dict:
    from tgvault.db.repository import list_messages as _list

    safe_limit = max(1, min(limit, 200))
    rows = _list(
        limit=safe_limit + 1,
        chat_id=chat_id,
        content_type=type,
        thread_id=thread_id,
        cursor=cursor,
    )
    has_more = len(rows) > safe_limit
    rows = rows[:safe_limit]
    next_cursor = rows[-1].id if has_more and rows else None
    return {
        "items": [message_dict(m) for m in rows],
        "next_cursor": next_cursor,
    }


@router.get("/api/chats")
def list_chats(limit: int = 100, _: str = Depends(require_user)) -> dict:
    from tgvault.db.repository import list_source_chats

    return {"items": list_source_chats(max(1, min(limit, 200)))}


@router.get("/api/jobs")
def list_jobs(status: str | None = None, limit: int = 100, _: str = Depends(require_user)) -> dict:
    from tgvault.sync import queue

    return {
        "items": [job_dict(j) for j in queue.list_jobs(status=status, limit=limit)],
        "stats": queue.stats(),
    }


@router.post("/api/jobs/{job_id}/retry")
def retry_job(job_id: int, _: str = Depends(require_user)) -> dict:
    from tgvault.sync import queue

    if not queue.retry(job_id):
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"ok": True}


@router.get("/media/{media_id}")
def media_file(
    media_id: int,
    thumb: bool = False,
    format: str | None = None,
    _: str = Depends(require_user),
) -> Response:
    from tgvault.config import get_settings
    from tgvault.db.repository import get_media
    from tgvault.media import stickers, thumbs

    row = get_media(media_id)
    if row is None:
        raise HTTPException(status_code=404, detail="媒体不存在")
    if format == "gif":
        if row.kind != "sticker" or not row.blob_path or not Path(row.blob_path).is_file():
            raise HTTPException(status_code=404, detail="GIF 仅支持已就绪贴纸")
        dest = get_settings().media_dir / "stickers" / f"{media_id}.gif"
        if not dest.is_file():
            try:
                if row.sticker_format == "tgs":
                    stickers.tgs_to_image(Path(row.blob_path), dest, "gif")
                elif row.sticker_format == "webm":
                    thumbs.video_gif(Path(row.blob_path), dest)
                else:
                    thumbs.image_gif(Path(row.blob_path), dest)
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(status_code=500, detail=f"GIF 转码失败: {exc}") from exc
        return FileResponse(dest, media_type="image/gif")
    path = row.thumb_path if thumb and row.thumb_path else row.blob_path
    if not path or not Path(path).is_file():
        raise HTTPException(status_code=404, detail="媒体尚未就绪")
    return FileResponse(path, media_type="image/webp" if thumb else (row.mime or "application/octet-stream"))


# 仅 Bot 身份：不支持通过用户号抓取 t.me 链接/历史（避免账号风险）。


@router.get("/{full_path:path}", response_class=HTMLResponse, response_model=None)
def spa(full_path: str) -> Response:
    if full_path.startswith(("api/", "healthz", "media/", "ws")):
        raise HTTPException(status_code=404, detail="Not Found")
    candidate = _FRONTEND_DIST / full_path
    if full_path and candidate.is_file():
        return FileResponse(candidate)
    index = _FRONTEND_DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return HTMLResponse(index_html())
