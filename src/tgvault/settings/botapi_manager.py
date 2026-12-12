"""托管 Local Bot API Server 子进程：凭据来自数据库，可热重启（改设置无需重启容器）。"""

from __future__ import annotations

import asyncio
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from tgvault.config import get_settings
from tgvault.logging import get_logger
from tgvault.settings.proxy import ProxyError, proxychains_binary, wrap_botapi_command
from tgvault.settings.service import get_settings_service

log = get_logger(__name__)
BIN = "telegram-bot-api"
_LOG_MAX_BYTES = 5 * 1024 * 1024
_ERROR_TAIL_BYTES = 8192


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
        self._watch_task: asyncio.Task | None = None
        self._last_error: str | None = None
        self._stopping = False
        self._retry_delay = 5.0

    @property
    def binary(self) -> str | None:
        return shutil.which(BIN)

    @property
    def log_path(self) -> Path:
        return self._app.data_dir / "logs" / "bot-api.log"

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    def _set_error(self, message: str) -> None:
        self._last_error = message

    def _open_log(self) -> tuple[Path, BinaryIO]:
        path = self.log_path
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.exists() and path.stat().st_size > _LOG_MAX_BYTES:
                backup = path.with_name(path.name + ".1")
                backup.unlink(missing_ok=True)
                path.replace(backup)
        except OSError:
            pass
        handle = path.open("ab", buffering=0)
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return path, handle

    def _redact(self, text: str) -> str:
        creds = get_settings_service().get_bot_credentials()
        for value in (creds.get("api_hash"), creds.get("bot_token")):
            if value:
                text = text.replace(str(value), "***")
        return re.sub(r"(api[_-]?hash\s*[=:]\s*)\S+", r"\1***", text, flags=re.I)

    def last_error(self) -> str | None:
        """返回 bot-api 最近的错误文本（已裁剪/脱敏），供设置页展示。"""
        if self._last_error:
            return self._redact(self._last_error)
        path = self.log_path
        try:
            with path.open("rb") as fh:
                fh.seek(0, 2)
                size = fh.tell()
                fh.seek(max(0, size - _ERROR_TAIL_BYTES))
                raw = fh.read()
        except OSError:
            return None
        text = raw.decode("utf-8", errors="replace")
        text = self._redact(text).strip()
        if not text:
            return None
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        tail = "\n".join(lines[-6:])
        return tail[-1200:]

    def _friendly_error(self, text: str | None) -> str | None:
        if not text:
            return None
        lower = text.lower()
        if "address already in use" in lower or "bind failed" in lower:
            return "端口 8081 被占用；请重启容器或停止占用该端口的进程。"
        if "api_id" in lower or "api_hash" in lower or "api-hash" in lower:
            return "Telegram API ID/Hash 无效；请到 my.telegram.org 重新确认并保存。"
        if "can't create files" in lower or "can't create directories" in lower:
            return "数据目录不可写；检查 /data/bot-api 的权限。"
        if "unrecognized" in lower or "usage:" in lower:
            return "telegram-bot-api 与当前启动参数不兼容（版本差异）；请升级/重建镜像。"
        if "connection" in lower or "timed out" in lower or "timeout" in lower:
            return "bot-api 无法连接 Telegram；检查容器外网、代理和 DNS。"
        return None

    def _retryable(self, error: str | None) -> bool:
        if not error:
            return True
        lower = error.lower()
        permanent = (
            "api_id 不是",
            "api_id 必须",
            "api_hash 格式",
            "api_id/api_hash",
            "invalid api",
            "wrong api",
            "缺少 api",
            "无效",
            "代理配置无效",
            "缺少 telegram-bot-api",
        )
        return not any(item in lower for item in permanent)

    async def _watch(self, proc: asyncio.subprocess.Process) -> None:
        try:
            code = await proc.wait()
        except asyncio.CancelledError:
            return
        if self._proc is not proc or self._stopping:
            return
        self._proc = None
        self._watch_task = None
        error = self.last_error()
        hint = self._friendly_error(error)
        if hint:
            self._set_error(f"{hint}\n{error}" if error else hint)
        else:
            self._set_error(error or f"bot-api 已退出（code={code}）")
        log.error(
            "bot_api_exited",
            returncode=code,
            error=self._last_error,
            log=str(self.log_path),
        )
        if not self._retryable(error):
            return
        delay = self._retry_delay
        self._retry_delay = min(self._retry_delay * 2, 60.0)
        log.warning("bot_api_restart_scheduled", delay_seconds=delay)
        await asyncio.sleep(delay)
        if self._stopping or self._proc is not None:
            return
        log.info("bot_api_restarting")
        await self.start()

    async def start(self) -> bool:
        async with self._lock:
            if self.is_running():
                return True
            self._stopping = False
            self._last_error = None
            creds = get_settings_service().get_bot_credentials()
            api_id = creds.get("api_id")
            api_hash = str(creds.get("api_hash") or "").strip()
            if not (api_id and api_hash):
                message = "缺少 api_id 或 api_hash，bot-api 未启动。"
                self._set_error(message)
                log.warning("bot_api_skip_no_credentials", error=message)
                return False
            try:
                api_id_int = int(api_id)
            except (TypeError, ValueError):
                message = f"api_id 不是有效数字：{api_id!r}"
                self._set_error(message)
                log.error("bot_api_invalid_api_id")
                return False
            if api_id_int <= 0:
                message = "api_id 必须为正整数。"
                self._set_error(message)
                return False
            if not re.fullmatch(r"[0-9a-fA-F]{32}", api_hash):
                message = "api_hash 格式不正确：应为 32 位十六进制；请到 my.telegram.org 重新复制。"
                self._set_error(message)
                log.error("bot_api_invalid_api_hash_format")
                return False

            binary = self.binary
            if binary is None:
                message = "镜像中缺少 telegram-bot-api 可执行文件。"
                self._set_error(message)
                log.warning("bot_api_binary_missing", hint=message)
                return False

            workdir = self._app.data_dir / "bot-api"
            workdir.mkdir(parents=True, exist_ok=True)
            (workdir / "tmp").mkdir(parents=True, exist_ok=True)
            proxy_url = get_settings_service().get_secret("proxy_url")
            proxy_conf = workdir / "proxychains.conf"
            botapi_args = [
                f"--api-id={api_id_int}",
                f"--api-hash={api_hash}",
                "--local",
                "--http-ip-address=127.0.0.1",
                "--http-port=8081",
                f"--dir={workdir}",
                f"--temp-dir={workdir / 'tmp'}",
            ]
            try:
                cmd = wrap_botapi_command(binary, botapi_args, proxy_url, proxy_conf)
            except ProxyError as exc:
                self._set_error(f"代理配置无效：{exc}")
                log.error("bot_api_proxy_invalid", error=str(exc))
                return False
            if not proxy_url:
                proxy_conf.unlink(missing_ok=True)

            try:
                _, log_file = self._open_log()
                log_file.write(
                    f"\n=== {datetime.now(timezone.utc).isoformat()} bot-api start proxy={bool(proxy_url)} ===\n".encode()
                )
                try:
                    self._proc = await asyncio.create_subprocess_exec(
                        *cmd,
                        stdout=log_file,
                        stderr=asyncio.subprocess.STDOUT,
                    )
                finally:
                    log_file.close()
            except Exception as exc:  # noqa: BLE001 - 启动失败要保留可读原因
                message = f"bot-api 启动失败：{exc}"
                self._set_error(message)
                log.error("bot_api_spawn_failed", error=str(exc))
                return False

            self._watch_task = asyncio.create_task(self._watch(self._proc))
            log.info(
                "bot_api_started",
                pid=self._proc.pid,
                proxy=bool(proxy_url),
                proxychains=proxychains_binary() is not None if proxy_url else None,
                log=str(self.log_path),
            )
            return True

    async def stop(self) -> None:
        async with self._lock:
            self._stopping = True
            proc = self._proc
            self._proc = None
            watch = self._watch_task
            self._watch_task = None
            if watch is not None and not watch.done():
                watch.cancel()
            if proc is not None and proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=5)
                except asyncio.TimeoutError:  # pragma: no cover
                    proc.kill()

    async def restart(self) -> bool:
        await self.stop()
        self._retry_delay = 5.0
        return await self.start()
