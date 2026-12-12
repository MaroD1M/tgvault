"""登录 / 登出 / 当前用户。"""

from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from tgvault.access.rate_limit import RateLimiter
from tgvault.settings.service import get_settings_service
from tgvault.web.auth import (
    COOKIE_NAME,
    SESSION_TTL,
    create_session,
    optional_user,
    verify_password,
)

router = APIRouter(prefix="/api")
_LOGIN_LIMIT = 5
_LOGIN_WINDOW = 60.0
_login_limiter = RateLimiter()
_login_lock = threading.Lock()


def _login_keys(request: Request, username: str) -> tuple[str, str]:
    ip = request.client.host if request.client else "unknown"
    return f"login-ip:{ip}", f"login-user:{username.strip().lower() or 'blank'}"


@router.post("/login")
def login(body: dict, response: Response, request: Request) -> dict:
    svc = get_settings_service()
    if not svc.is_onboarded():
        raise HTTPException(status_code=409, detail="尚未完成引导，请先访问 /setup")
    username, password_hash = svc.get_admin()
    ip_key, user_key = _login_keys(request, str(body.get("username") or ""))
    with _login_lock:
        allowed = _login_limiter.allow(ip_key, _LOGIN_LIMIT, _LOGIN_WINDOW)
        allowed = _login_limiter.allow(user_key, _LOGIN_LIMIT, _LOGIN_WINDOW) and allowed
    if not allowed:
        raise HTTPException(status_code=429, detail="登录尝试过多，请稍后再试")
    if body.get("username") != username or not verify_password(body.get("password", ""), password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    with _login_lock:
        _login_limiter.reset(ip_key)
        _login_limiter.reset(user_key)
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
