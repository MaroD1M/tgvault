"""托管 Local Bot API Server 子进程：凭据来自数据库，可热重启（改设置无需重启容器）。"""

from __future__ import annotations

import asyncio
import shutil
from typing import Any

from tgvault.config import get_settings
from tgvault.logging import get_logger
from tgvault.settings.proxy import ProxyError, proxychains_binary, wrap_botapi_command
from tgvault.settings.service import get_settings_service

log = get_logger(__name__)
BIN = "telegram-bot-api"


def get_manager() -> "BotApiManager":
    global _manager
    if _manager is None:
        _manager = BotApiManager()
    return _manager


_manager: "BotApiManager | None" = None


class BotApiManager:
    def __init__(self) -> None:
        self._app = get_settings()
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

    @property
    def binary(self) -> str | None:
        return shutil.which(BIN)

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def start(self) -> bool:
        async with self._lock:
            if self.is_running():
                return True
            creds = get_settings_service().get_bot_credentials()
            if not (creds["api_id"] and creds["api_hash"]):
                log.info("bot_api_skip_no_credentials")
                return False
            binary = self.binary
            if binary is None:
                log.warning("bot_api_binary_missing", hint="镜像运行期应包含 telegram-bot-api")
                return False
            workdir = self._app.data_dir / "bot-api"
            workdir.mkdir(parents=True, exist_ok=True)
            proxy_url = get_settings_service().get_secret("proxy_url")
            proxy_conf = workdir / "proxychains.conf"
            botapi_args = [
                f"--api-id={creds['api_id']}",
                f"--api-hash={creds['api_hash']}",
                "--local",
                "--http-address=127.0.0.1",
                "--http-port=8081",
                f"--dir={workdir}",
                f"--temp-dir={workdir / 'tmp'}",
            ]
            try:
                cmd = wrap_botapi_command(binary, botapi_args, proxy_url, proxy_conf)
            except ProxyError as exc:
                log.error("bot_api_proxy_invalid", error=str(exc))
                return False
            if not proxy_url:
                proxy_conf.unlink(missing_ok=True)
            self._proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            log.info(
                "bot_api_started",
                pid=self._proc.pid,
                proxy=bool(proxy_url),
                proxychains=proxychains_binary() is not None if proxy_url else None,
            )
            return True

    async def stop(self) -> None:
        async with self._lock:
            proc = self._proc
            self._proc = None
            if proc is not None and proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=5)
                except asyncio.TimeoutError:  # pragma: no cover
                    proc.kill()

    async def restart(self) -> bool:
        await self.stop()
        return await self.start()
