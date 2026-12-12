"""只读分享链接 API。

``router`` 为需登录的分享管理路由（挂在 ``/api``）；``public_router`` 为无需
鉴权的只读公开路由（挂在 ``/api/public``），仅提供 GET，不暴露任何写操作。
主代理在 SPA 兜底路由之前分别 include 这两个 router 即可。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse

from tgvault.db import share_repo
from tgvault.web.auth import require_user

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
public_router = APIRouter(prefix="/api/public", tags=["public"])


@router.post("/share")
def create_share(body: dict[str, Any]) -> dict:
    try:
        return share_repo.create_share(
            body.get("scope_type"),
            body.get("scope_id"),
            body.get("expires_in"),
            body.get("password"),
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
def public_share(
    token: str,
    response: Response,
    x_share_password: str | None = Header(None, alias="X-Share-Password"),
) -> dict:
    try:
        data = share_repo.resolve_share(token, x_share_password)
    except share_repo.ShareLocked as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="分享不存在或已过期")
    share_repo.record_view(token)
    cookie = share_repo.access_cookie_for(token)
    if cookie:
        response.set_cookie(
            share_repo.share_cookie_name(token),
            cookie,
            max_age=24 * 3600,
            httponly=True,
            samesite="lax",
            path=f"/api/public/share/{token}",
        )
    return data


@public_router.get("/share/{token}/media/{media_id}")
def public_share_media(
    token: str, media_id: int, request: Request, thumb: bool = False
) -> Response:
    cookie = request.cookies.get(share_repo.share_cookie_name(token))
    try:
        row = share_repo.share_media(token, media_id, cookie)
    except share_repo.ShareLocked as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail="媒体不存在")
    use_thumb = bool(thumb and row.thumb_path)
    path = row.thumb_path if use_thumb else row.blob_path
    if not path or not Path(path).is_file():
        raise HTTPException(status_code=404, detail="媒体不存在")
    media_type = "image/webp" if use_thumb else (row.mime or "application/octet-stream")
    return FileResponse(path, media_type=media_type)
