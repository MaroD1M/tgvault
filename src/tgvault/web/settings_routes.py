"""设置 API：明文设置、机密（加密入库）、连接测试。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException

from tgvault.settings.botapi_manager import get_manager
from tgvault.settings.proxy import ProxyError, parse_proxy_url, proxychains_binary
from tgvault.settings.service import PLAIN_KEYS as PLAIN_KEYS
from tgvault.settings.service import get_settings_service
from tgvault.web.auth import require_user

router = APIRouter(prefix="/api/settings", dependencies=[Depends(require_user)])


@router.get("")
def read_settings() -> dict:
    return get_settings_service().masked_settings()


@router.put("")
def update_settings(body: dict) -> dict:
    svc = get_settings_service()
    svc.import_plain(body)
    return svc.masked_settings()


async def _restart_after_change(*, verify: bool = False) -> bool:
    # 凭据/代理变更 -> 重建 Bot 会话 + 热重启 Local Bot API 子进程
    from tgvault.ingest import bot_ingest
    from tgvault.runtime import start_background

    await bot_ingest.stop()
    try:
        ok = await get_manager().restart()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"bot-api 重启失败: {exc}") from exc
    await start_background()
    if not verify:
        return ok
    # 给子进程一点启动/失败时间，避免代理配置错误时静默“已保存”
    await asyncio.sleep(1.0)
    return ok and get_manager().is_running()


@router.put("/secrets")
async def update_secrets(body: dict) -> dict:
    svc = get_settings_service()
    for key in ("bot_token", "api_id", "api_hash"):
        value = str(body.get(key) or "").strip()
        if value:
            svc.set_secret(key, value)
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
    if not await _restart_after_change(verify=True):
        raise HTTPException(
            status_code=502,
            detail="代理已保存，但 bot-api 启动失败或已退出；请检查代理可达性与容器日志",
        )
    return svc.masked_settings()


@router.delete("/proxy")
async def clear_proxy() -> dict:
    svc = get_settings_service()
    svc.delete_secret("proxy_url")
    if not await _restart_after_change(verify=True):
        raise HTTPException(
            status_code=502,
            detail="代理已清除，但 bot-api 未成功启动；请检查容器日志",
        )
    return svc.masked_settings()


@router.post("/test")
async def test_connection() -> dict:
    svc = get_settings_service()
    creds = svc.get_bot_credentials()
    has_bot = bool(creds["bot_token"])
    has_api = bool(creds["api_id"] and creds["api_hash"])
    manager = get_manager()
    running = manager.is_running()

    telegram_ok = False
    telegram_error: str | None = None
    bot_username: str | None = None
    if not running:
        telegram_error = "bot-api 未运行"
    elif not (has_bot and has_api):
        telegram_error = "Bot Token 或 API 凭据未配置"
    else:
        try:
            from tgvault.ingest.bot_ingest import get_bot

            bot = await get_bot()
            if bot is None:
                telegram_error = "Bot 未就绪"
            else:
                me = await asyncio.wait_for(bot.get_me(), timeout=10)
                telegram_ok = True
                bot_username = getattr(me, "username", None)
        except Exception as exc:  # noqa: BLE001
            telegram_error = str(exc)[:300]

    return {
        "bot_token": has_bot,
        "api_credentials": has_api,
        "bot_api_running": running,
        "binary_present": manager.binary is not None,
        "proxy_configured": bool(svc.get_secret("proxy_url")),
        "proxychains_present": proxychains_binary() is not None,
        "telegram_ok": telegram_ok,
        "telegram_error": telegram_error,
        "bot_username": bot_username,
        "bot_api_error": None if running else manager.last_error(),
        "bot_api_log": str(manager.log_path),
    }
