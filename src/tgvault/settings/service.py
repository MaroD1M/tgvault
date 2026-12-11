"""设置与机密的持久化服务。

- 明文配置 -> settings(key,value)
- 机密（bot_token/api_hash/session 等）-> secrets(key,ciphertext) 加密存储
- 运行期以数据库为准；环境变量仅在缺失时作为兜底/首次导入。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from tgvault.config import get_settings
from tgvault.db.models import AppState, Secret, Setting
from tgvault.db.session import session_scope
from tgvault.settings.crypto import CryptoBox

ACCESS_MODES = ("personal", "allowlist", "open")

_TRUE_VALUES = {"1", "true"}
_FALSE_VALUES = {"0", "false"}


def coerce_bool(value: Any) -> bool | None:
    """把 bool/"1"/"0"/"true"/"false" 归一化为布尔；非法值返回 None。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in _TRUE_VALUES:
            return True
        if normalized in _FALSE_VALUES:
            return False
    return None


class SettingsService:
    def __init__(self) -> None:
        self._app = get_settings()
        self._crypto = CryptoBox(self._app.data_dir / "encryption.key")

    # --- 明文配置 ---
    def get_plain(self, key: str, default: str | None = None) -> str | None:
        with session_scope() as db:
            row = db.get(Setting, key)
            return row.value if row and row.value is not None else default

    def set_plain(self, key: str, value: str) -> None:
        with session_scope() as db:
            row = db.get(Setting, key)
            if row is None:
                db.add(Setting(key=key, value=value))
            else:
                row.value = value

    def get_bool(self, key: str, default: bool = False) -> bool:
        return (self.get_plain(key, "1" if default else "0") or "0") == "1"

    # --- 机密 ---
    def get_secret(self, key: str) -> str | None:
        with session_scope() as db:
            row = db.get(Secret, key)
            if row is None:
                return None
            return self._crypto.decrypt(row.ciphertext)

    def set_secret(self, key: str, value: str) -> None:
        ciphertext = self._crypto.encrypt(value)
        with session_scope() as db:
            row = db.get(Secret, key)
            if row is None:
                db.add(Secret(key=key, ciphertext=ciphertext))
            else:
                row.ciphertext = ciphertext

    def delete_secret(self, key: str) -> None:
        with session_scope() as db:
            row = db.get(Secret, key)
            if row is not None:
                db.delete(row)

    # --- 应用状态 ---
    def get_state(self, key: str, default: str | None = None) -> str | None:
        with session_scope() as db:
            row = db.get(AppState, key)
            return row.value if row and row.value is not None else default

    def set_state(self, key: str, value: str) -> None:
        with session_scope() as db:
            row = db.get(AppState, key)
            if row is None:
                db.add(AppState(key=key, value=value))
            else:
                row.value = value

    # --- 业务封装 ---
    def is_onboarded(self) -> bool:
        return self.get_state("onboarded") == "1"

    def set_onboarded(self) -> None:
        self.set_state("onboarded", "1")

    def get_admin(self) -> tuple[str | None, str | None]:
        return self.get_secret("admin_username"), self.get_secret("admin_password_hash")

    def set_admin(self, username: str, password_hash: str) -> None:
        self.set_secret("admin_username", username)
        self.set_secret("admin_password_hash", password_hash)

    def get_admin_tg_id(self) -> int | None:
        raw = self.get_plain("admin_tg_id")
        try:
            return int(raw) if raw else None
        except (TypeError, ValueError):
            return None

    def set_admin_tg_id(self, value: int | str | None) -> None:
        if value in (None, ""):
            self.set_plain("admin_tg_id", "")
            return
        self.set_plain("admin_tg_id", str(int(value)))

    def get_language(self) -> str:
        lang = self.get_plain("language", "zh") or "zh"
        return lang if lang in ("zh", "en") else "zh"

    def get_notify_admin_on_ingest(self) -> bool:
        return coerce_bool(self.get_plain("notify_admin_on_ingest", "false")) is True

    def set_notify_admin_on_ingest(self, value: Any) -> None:
        parsed = coerce_bool(value)
        if parsed is None:
            raise ValueError(f"非法通知开关值: {value}")
        self.set_plain("notify_admin_on_ingest", "1" if parsed else "0")

    def get_ingest_rate_per_min(self) -> int:
        raw = self.get_plain("ingest_rate_per_min", "30")
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return 30
        return value if value > 0 else 30

    def set_ingest_rate_per_min(self, value: int | str) -> None:
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"非法入库限流值: {value}") from exc
        if parsed < 1:
            raise ValueError(f"非法入库限流值: {value}")
        self.set_plain("ingest_rate_per_min", str(parsed))

    def get_access_mode(self) -> str:
        mode = self.get_plain("access_mode", "personal") or "personal"
        return mode if mode in ACCESS_MODES else "personal"

    def set_access_mode(self, mode: str) -> None:
        if mode not in ACCESS_MODES:
            raise ValueError(f"非法访问模式: {mode}")
        self.set_plain("access_mode", mode)

    def get_bot_credentials(self) -> dict[str, Any]:
        """数据库优先，环境变量兜底。"""
        token = self.get_secret("bot_token") or self._app.bot_token
        api_id = self.get_secret("api_id") or (str(self._app.api_id) if self._app.api_id else None)
        api_hash = self.get_secret("api_hash") or self._app.api_hash
        return {
            "bot_token": token or None,
            "api_id": int(api_id) if api_id else None,
            "api_hash": api_hash or None,
        }

    def masked_settings(self) -> dict[str, Any]:
        return {
            "access_mode": self.get_access_mode(),
            "admin_tg_id": self.get_admin_tg_id(),
            "language": self.get_language(),
            "timezone": self.get_plain("timezone", self._app.tz),
            "theme": self.get_plain("theme", "system"),
            "page_size": int(self.get_plain("page_size", "50") or 50),
            "max_file_size_mb": int(self.get_plain("max_file_size_mb", str(self._app.max_file_size_mb)) or 0),
            "ingest_rate_per_min": self.get_ingest_rate_per_min(),
            "notify_admin_on_ingest": self.get_notify_admin_on_ingest(),
            "bot_token": "***" if self.get_secret("bot_token") else None,
            "api_id": self.get_secret("api_id") or (str(self._app.api_id) if self._app.api_id else None),
            "api_hash": "***" if (self.get_secret("api_hash") or self._app.api_hash) else None,
            "proxy_url": "***" if self.get_secret("proxy_url") else None,
        }


@lru_cache
def get_settings_service() -> SettingsService:
    return SettingsService()
