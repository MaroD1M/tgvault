"""首启引导：一次性安装令牌与引导完成逻辑。"""

from __future__ import annotations

import secrets
from pathlib import Path

from tgvault.config import get_settings
from tgvault.logging import get_logger
from tgvault.settings.service import get_settings_service

log = get_logger(__name__)


def _token_file() -> Path:
    return get_settings().data_dir / "SETUP_TOKEN"


def ensure_setup_token() -> str | None:
    """未完成引导时确保存在一次性令牌并打印到日志；已引导返回 None。"""
    svc = get_settings_service()
    if svc.is_onboarded():
        return None
    path = _token_file()
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    token = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    log.warning("setup_token_created", hint="用于 /setup 首次初始化，完成后自动删除")
    return token


def verify_setup_token(token: str) -> bool:
    path = _token_file()
    if not path.exists():
        return False
    return secrets.compare_digest(token.strip(), path.read_text(encoding="utf-8").strip())


def clear_setup_token() -> None:
    _token_file().unlink(missing_ok=True)
