"""首启引导 API（/api/setup/*）。受一次性令牌保护。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from tgvault.logging import get_logger
from tgvault.settings import bootstrap
from tgvault.settings.service import get_settings_service
from tgvault.web.auth import hash_password

log = get_logger(__name__)
router = APIRouter(prefix="/api/setup")


@router.get("/status")
def status() -> dict:
    svc = get_settings_service()
    return {"onboarded": svc.is_onboarded()}


@router.post("/verify")
def verify(body: dict) -> dict:
    if not bootstrap.verify_setup_token(body.get("token", "")):
        raise HTTPException(status_code=403, detail="安装令牌无效")
    return {"ok": True}


@router.post("/complete")
async def complete(body: dict) -> dict:
    if not bootstrap.verify_setup_token(body.get("token", "")):
        raise HTTPException(status_code=403, detail="安装令牌无效")

    username = (body.get("admin_username") or "").strip()
    password = body.get("admin_password") or ""
    if len(username) < 2 or len(password) < 8:
        raise HTTPException(status_code=400, detail="用户名至少 2 位，密码至少 8 位")

    svc = get_settings_service()
    svc.set_admin(username, hash_password(password))

    for key in ("bot_token", "api_id", "api_hash"):
        value = str(body.get(key) or "").strip()
        if value:
            svc.set_secret(key, value)

    mode = body.get("access_mode", "personal")
    try:
        svc.set_access_mode(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    language = body.get("language", "zh")
    svc.set_plain("language", language if language in ("zh", "en") else "zh")

    if body.get("admin_tg_id"):
        try:
            svc.set_admin_tg_id(int(body["admin_tg_id"]))
        except (TypeError, ValueError):
            pass

    svc.set_onboarded()
    bootstrap.clear_setup_token()

    from tgvault.runtime import start_background
    from tgvault.settings.botapi_manager import get_manager

    await get_manager().restart()
    await start_background()

    log.info("onboarding_completed", admin=username, mode=mode)
    return {"ok": True}
