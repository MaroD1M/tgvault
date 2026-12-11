"""只读分享链接 API。

``router`` 为需登录的分享管理路由（挂在 ``/api``）；``public_router`` 为无需
鉴权的只读公开路由（挂在 ``/api/public``），仅提供 GET，不暴露任何写操作。
主代理在 SPA 兜底路由之前分别 include 这两个 router 即可。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response

from tgvault.db import share_repo
from tgvault.web.auth import require_user

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
public_router = APIRouter(prefix="/api/public", tags=["public"])


@router.post("/share")
def create_share(body: dict[str, Any]) -> dict:
    try:
        return share_repo.create_share(
            body.get("scope_type"), body.get("scope_id"), body.get("expires_in")
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/share")
def list_shares() -> dict:
    return {"items": share_repo.list_shares()}


@router.delete("/share/{token}")
def revoke_share(token: str) -> dict:
    if not share_repo.revoke_share(token):
        raise HTTPException(status_code=404, detail="分享不存在")
    return {"ok": True}


@public_router.get("/share/{token}")
def public_share(token: str) -> dict:
    data = share_repo.resolve_share(token)
    if data is None:
        raise HTTPException(status_code=404, detail="分享不存在或已过期")
    return data


@public_router.get("/share/{token}/media/{media_id}")
def public_share_media(token: str, media_id: int, thumb: bool = False) -> Response:
    row = share_repo.share_media(token, media_id)
    if row is None:
        raise HTTPException(status_code=404, detail="媒体不存在")
    use_thumb = bool(thumb and row.thumb_path)
    path = row.thumb_path if use_thumb else row.blob_path
    if not path or not Path(path).is_file():
        raise HTTPException(status_code=404, detail="媒体不存在")
    media_type = "image/webp" if use_thumb else (row.mime or "application/octet-stream")
    return FileResponse(path, media_type=media_type)
