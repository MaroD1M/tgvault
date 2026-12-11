"""登录 / 登出 / 当前用户。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from tgvault.settings.service import get_settings_service
from tgvault.web.auth import (
    COOKIE_NAME,
    SESSION_TTL,
    create_session,
    optional_user,
    verify_password,
)

router = APIRouter(prefix="/api")


@router.post("/login")
def login(body: dict, response: Response) -> dict:
    svc = get_settings_service()
    if not svc.is_onboarded():
        raise HTTPException(status_code=409, detail="尚未完成引导，请先访问 /setup")
    username, password_hash = svc.get_admin()
    if body.get("username") != username or not verify_password(body.get("password", ""), password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = create_session(str(username))
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_TTL, httponly=True, samesite="lax")
    return {"ok": True, "username": username}


@router.post("/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/me")
def me(user: str | None = Depends(optional_user)) -> dict:
    svc = get_settings_service()
    return {"onboarded": svc.is_onboarded(), "username": user}
