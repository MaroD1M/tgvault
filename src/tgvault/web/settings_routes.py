"""设置 API：明文设置、机密（加密入库）、连接测试。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException

from tgvault.settings.botapi_manager import get_manager
from tgvault.settings.proxy import ProxyError, parse_proxy_url, proxychains_binary
from tgvault.settings.service import coerce_bool, get_settings_service
from tgvault.web.auth import require_user

router = APIRouter(prefix="/api/settings", dependencies=[Depends(require_user)])

PLAIN_KEYS = {
    "language", "timezone", "theme", "page_size",
    "max_file_size_mb", "access_mode", "admin_tg_id", "ingest_rate_per_min",
    "notify_admin_on_ingest",
}


@router.get("")
def read_settings() -> dict:
    return get_settings_service().masked_settings()


@router.put("")
def update_settings(body: dict) -> dict:
    svc = get_settings_service()
    for key, value in body.items():
        if key not in PLAIN_KEYS:
            continue
        if key == "language":
            value = str(value) if str(value) in ("zh", "en") else "zh"
        if key == "admin_tg_id":
            if str(value).strip() == "":
                svc.set_plain("admin_tg_id", "")
                continue
            try:
                int(value)
            except (TypeError, ValueError):
                continue
        if key == "notify_admin_on_ingest":
            parsed = coerce_bool(value)
            if parsed is None:
                continue
            value = "1" if parsed else "0"
        if key == "ingest_rate_per_min":
            try:
                parsed = int(value)
            except (TypeError, ValueError):
                continue
            if parsed < 1:
                continue
            value = parsed
        svc.set_plain(key, str(value))
    return svc.masked_settings()


async def _restart_after_change() -> None:
    # 凭据/代理变更 -> 重建 Bot 会话 + 热重启 Local Bot API 子进程
    from tgvault.ingest import bot_ingest
    from tgvault.runtime import start_background

    await bot_ingest.stop()
    try:
        await get_manager().restart()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"bot-api 重启失败: {exc}") from exc
    await start_background()


@router.put("/secrets")
async def update_secrets(body: dict) -> dict:
    svc = get_settings_service()
    for key in ("bot_token", "api_id", "api_hash"):
        value = body.get(key)
        if value:
            svc.set_secret(key, str(value))
    await _restart_after_change()
    return svc.masked_settings()


@router.put("/proxy")
async def update_proxy(body: dict) -> dict:
    svc = get_settings_service()
    url = str(body.get("url") or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="代理 URL 为空")
    try:
        parse_proxy_url(url)
    except ProxyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if proxychains_binary() is None:
        raise HTTPException(status_code=400, detail="镜像未安装 proxychains4，无法启用代理")
    svc.set_secret("proxy_url", url)
    await _restart_after_change()
    return svc.masked_settings()


@router.delete("/proxy")
async def clear_proxy() -> dict:
    svc = get_settings_service()
    svc.delete_secret("proxy_url")
    await _restart_after_change()
    return svc.masked_settings()


@router.post("/test")
async def test_connection() -> dict:
    svc = get_settings_service()
    creds = svc.get_bot_credentials()
    has_bot = bool(creds["bot_token"])
    has_api = bool(creds["api_id"] and creds["api_hash"])
    manager = get_manager()
    await asyncio.to_thread(lambda: None)
    return {
        "bot_token": has_bot,
        "api_credentials": has_api,
        "bot_api_running": manager.is_running(),
        "binary_present": manager.binary is not None,
        "proxy_configured": bool(svc.get_secret("proxy_url")),
        "proxychains_present": proxychains_binary() is not None,
    }
