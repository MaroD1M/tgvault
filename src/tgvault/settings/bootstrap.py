"""首启引导：一次性安装令牌与引导完成逻辑。"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from tgvault.config import get_settings
from tgvault.logging import get_logger
from tgvault.settings.service import get_settings_service

log = get_logger(__name__)


def import_env_if_possible() -> bool:
    """未引导时用环境变量一次性完成初始化；不满足条件则回退 /setup。

    - 必须同时提供 bot_token / api_id / api_hash / web_password（用户名默认 admin）。
    - 已引导直接返回 False；已存在的单项设置不覆盖。
    - 成功后写入管理员 scrypt 哈希、bot/api 机密与可选语言/访问模式，并删除 SETUP_TOKEN。
    """
    svc = get_settings_service()
    if svc.is_onboarded():
        return False

    app = get_settings()
    bot_token = (app.bot_token or "").strip()
    api_id = app.api_id
    api_hash = (app.api_hash or "").strip()
    web_password = (app.web_password or "").strip()
    username = (app.web_username or "").strip() or "admin"

    if not (bot_token and api_id and api_hash and web_password):
        log.info(
            "env_import_skipped",
            has_bot_token=bool(bot_token),
            has_api_id=bool(api_id),
            has_api_hash=bool(api_hash),
            has_web_password=bool(web_password),
            hint="环境变量不完整，回退 /setup 引导",
        )
        return False

    from tgvault.web.auth import hash_password

    if not svc.get_secret("admin_username"):
        svc.set_secret("admin_username", username)
    if not svc.get_secret("admin_password_hash"):
        svc.set_secret("admin_password_hash", hash_password(web_password))

    for key, value in (("bot_token", bot_token), ("api_id", str(api_id)), ("api_hash", api_hash)):
        if not svc.get_secret(key):
            svc.set_secret(key, value)

    access_mode = os.environ.get("TGV_ACCESS_MODE", "").strip()
    if access_mode:
        try:
            if not svc.get_plain("access_mode"):
                svc.set_access_mode(access_mode)
        except ValueError:
            log.warning("env_import_invalid_access_mode", value=access_mode)

    language = os.environ.get("TGV_LANGUAGE", "").strip()
    if language in ("zh", "en") and not svc.get_plain("language"):
        svc.set_plain("language", language)

    admin_tg_id = os.environ.get("TGV_ADMIN_TG_ID", "").strip()
    if admin_tg_id and not svc.get_plain("admin_tg_id"):
        try:
            svc.set_admin_tg_id(int(admin_tg_id))
        except (TypeError, ValueError):
            log.warning("env_import_invalid_admin_tg_id", value=admin_tg_id)

    svc.set_onboarded()
    clear_setup_token()
    log.info(
        "env_import_completed",
        admin=username,
        access_mode=svc.get_access_mode(),
        language=svc.get_language(),
    )
    return True


def _token_file() -> Path:
    return get_settings().data_dir / "SETUP_TOKEN"


def _announce(token: str, path: Path) -> None:
    # setup_token 不在日志脱敏字段中：仅在未引导阶段输出一次，完成后文件被删除。
    log.warning(
        "setup_token_ready",
        setup_token=token,
        path=str(path),
        hint="用于 /setup 首次初始化；完成后自动删除。不要在公开日志中长期暴露。",
    )


def ensure_setup_token() -> str | None:
    """未完成引导时确保存在一次性令牌，并输出到日志 + /data/SETUP_TOKEN。"""
    svc = get_settings_service()
    if svc.is_onboarded():
        return None
    path = _token_file()
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        _announce(token, path)
        return token
    token = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    _announce(token, path)
    return token


def verify_setup_token(token: str) -> bool:
    path = _token_file()
    if not path.exists():
        return False
    return secrets.compare_digest(token.strip(), path.read_text(encoding="utf-8").strip())


def clear_setup_token() -> None:
    _token_file().unlink(missing_ok=True)
