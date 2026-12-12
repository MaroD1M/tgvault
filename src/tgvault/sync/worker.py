"""后台 worker：领取 jobs 表任务，执行下载 / 缩略图 / 贴纸转码。"""

from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import time
import weakref
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

from tgvault.config import get_settings
from tgvault.logging import get_logger
from tgvault.media import dedup, stickers, thumbs
from tgvault.sync import queue

log = get_logger(__name__)

BATCH_LIMIT = 20
TMP_CLEANUP_INTERVAL = 600.0
_USAGE_TTL = 60.0

# 每个事件循环持有自己的并发闸门，避免测试/多循环之间互相绑定。
_SEMAPHORES: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_usage_cache: dict[str, object] = {"path": None, "bytes": 0, "ts": 0.0}
_last_tmp_cleanup = 0.0


def _setting_int(key: str, fallback: int) -> int:
    """数据库设置为准，缺失/非法时回退到 Settings 默认值。"""
    try:
        from tgvault.settings.service import get_settings_service

        raw = get_settings_service().get_plain(key)
    except Exception:  # noqa: BLE001 - 数据库不可用时用配置默认值
        return fallback
    if raw is None or raw == "":
        return fallback
    try:
        return int(raw)
    except (TypeError, ValueError):
        return fallback


def _setting_str(key: str, fallback: str) -> str:
    try:
        from tgvault.settings.service import get_settings_service

        raw = get_settings_service().get_plain(key)
    except Exception:  # noqa: BLE001
        return fallback
    return str(raw) if raw else fallback


def _concurrency(key: str, fallback: int) -> int:
    return max(1, _setting_int(key, fallback))


def _semaphore(name: str, limit: int) -> asyncio.Semaphore:
    limit = max(1, int(limit))
    loop = asyncio.get_running_loop()
    per_loop = _SEMAPHORES.setdefault(loop, {})
    entry = per_loop.get(name)
    if entry is None or entry[0] != limit:
        entry = (limit, asyncio.Semaphore(limit))
        per_loop[name] = entry
    return entry[1]


def _transcode_semaphore() -> asyncio.Semaphore:
    settings = get_settings()
    return _semaphore(
        "transcode",
        _concurrency("transcode_concurrency", settings.transcode_concurrency),
    )


def _max_disk_mb() -> int:
    return max(0, _setting_int("max_disk_mb", get_settings().max_disk_mb))


def _tmp_ttl_hours() -> float:
    return float(max(0, _setting_int("tmp_ttl_hours", get_settings().tmp_ttl_hours)))


def _dir_size(root: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                continue
    return total


def _media_usage(media_dir: Path, *, force: bool = False) -> int:
    """缓存 media 目录占用（默认 60s 刷新一次），避免每个 job 全量 walk。"""
    now = time.monotonic()
    if (
        not force
        and _usage_cache["path"] == str(media_dir)
        and now - cast(float, _usage_cache["ts"]) < _USAGE_TTL
    ):
        return cast(int, _usage_cache["bytes"])
    size = _dir_size(media_dir) if media_dir.exists() else 0
    _usage_cache.update(path=str(media_dir), bytes=size, ts=now)
    return size


def _adjust_usage(delta: int) -> None:
    if _usage_cache["path"] is not None and delta:
        _usage_cache["bytes"] = max(0, cast(int, _usage_cache["bytes"]) + int(delta))


def _reset_usage_cache() -> None:
    _usage_cache.update(path=None, bytes=0, ts=0.0)


def _expected_size(payload: dict, media) -> int:
    local_path = payload.get("local_path")
    if local_path:
        try:
            path = Path(local_path)
            if path.is_file():
                return path.stat().st_size
        except OSError:
            pass
    try:
        return int(getattr(media, "size_bytes", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _disk_quota_error(media_dir: Path, incoming: int) -> str | None:
    """max_disk_mb>0 时返回配额错误文案；仅阻止新下载，不删除已有文件。"""
    limit_mb = _max_disk_mb()
    if limit_mb <= 0:
        return None
    limit = limit_mb * 1024 * 1024
    current = _media_usage(media_dir)
    if current >= limit or current + max(0, int(incoming or 0)) > limit:
        return "磁盘配额已满"
    return None


def _resolve_tmp_dir(path: Path) -> Path | None:
    path = Path(path)
    if path.name == "tmp":
        return path
    candidate = path / "tmp"
    if candidate.is_dir():
        return candidate
    return None


def _cleanup_tmp(
    path: Path, ttl_hours: float | None = None, now: float | None = None
) -> int:
    """删除 tmp 目录中 mtime 超过 ttl 的普通文件；单个失败不影响其它文件。"""
    root = _resolve_tmp_dir(path)
    if root is None:
        return 0
    if ttl_hours is None:
        ttl_hours = _tmp_ttl_hours()
    current = time.time() if now is None else float(now)
    cutoff = current - max(0.0, float(ttl_hours)) * 3600
    removed = 0
    try:
        entries = list(root.rglob("*"))
    except OSError as exc:
        log.warning("tmp_cleanup_scan_failed", path=str(root), error=str(exc))
        return 0
    for entry in entries:
        try:
            if not entry.is_file():
                continue
            if entry.stat().st_mtime < cutoff:
                entry.unlink()
                removed += 1
        except OSError as exc:
            log.warning("tmp_cleanup_file_failed", path=str(entry), error=str(exc))
    if removed:
        log.info("tmp_cleanup_done", path=str(root), removed=removed)
    return removed


def _maybe_cleanup_tmp(
    media_dir: Path, *, force: bool = False, now: float | None = None
) -> int:
    global _last_tmp_cleanup
    current = time.monotonic() if now is None else float(now)
    if (
        not force
        and _last_tmp_cleanup
        and current - _last_tmp_cleanup < TMP_CLEANUP_INTERVAL
    ):
        return 0
    _last_tmp_cleanup = current
    return _cleanup_tmp(Path(media_dir) / "tmp")


async def _process_jobs(jobs: list) -> None:
    settings = get_settings()
    download_sem = _semaphore(
        "download",
        _concurrency("download_concurrency", settings.download_concurrency),
    )
    transcode_sem = _semaphore(
        "transcode",
        _concurrency("transcode_concurrency", settings.transcode_concurrency),
    )

    async def run_one(job) -> None:
        sem = download_sem if job.type in ("download", "custom_emoji") else transcode_sem
        async with sem:
            try:
                await _handle(job.type, job.payload_json)
                queue.finish(job.id)
            except Exception as exc:  # noqa: BLE001
                log.warning("job_failed", job_id=job.id, type=job.type, error=str(exc))
                queue.fail(
                    job.id, str(exc), retry_after=getattr(exc, "retry_after", None)
                )

    await asyncio.gather(*(run_one(job) for job in jobs))


async def run_worker(poll_interval: float = 2.0) -> None:
    log.info("media_worker_started")
    settings = get_settings()
    last_heartbeat = 0.0
    while True:
        now = time.monotonic()
        if now - last_heartbeat >= 30.0:
            last_heartbeat = now
            try:
                from tgvault.settings.service import get_settings_service

                get_settings_service().set_state(
                    "worker_heartbeat", datetime.now(timezone.utc).isoformat()
                )
            except Exception as exc:  # noqa: BLE001 - 心跳失败不影响任务
                log.warning("worker_heartbeat_failed", error=str(exc))
        try:
            _maybe_cleanup_tmp(settings.media_dir)
        except Exception as exc:  # noqa: BLE001 - 清理失败不退出 worker
            log.warning("tmp_cleanup_failed", error=str(exc))

        try:
            jobs = queue.claim(limit=BATCH_LIMIT)
        except Exception as exc:  # noqa: BLE001
            log.warning("queue_claim_failed", error=str(exc))
            await asyncio.sleep(poll_interval)
            continue
        if not jobs:
            await asyncio.sleep(poll_interval)
            continue
        await _process_jobs(jobs)


async def _handle(job_type: str, payload: dict) -> None:
    if job_type == "download":
        await _download(payload)
        return
    if job_type == "transcode":
        await _transcode(payload)
        return
    if job_type == "custom_emoji":
        await _custom_emoji(payload)
        return
    raise ValueError(f"未知任务类型: {job_type}")


async def _download(payload: dict) -> None:
    from tgvault.db import repository

    media_id = int(payload["media_id"])
    media = repository.get_media(media_id)
    if media is None or media.status == "ready":
        return

    settings = get_settings()
    media_dir = settings.media_dir
    expected = _expected_size(payload, media)
    quota_error = _disk_quota_error(media_dir, expected)
    if quota_error:
        repository.mark_media_failed(media_id, quota_error)
        log.warning("media_disk_quota", media_id=media_id, size=expected)
        return

    tmp_dir = media_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    existing = repository.find_ready_media_by_unique_id(
        media.telegram_file_unique_id, media_id
    )
    if existing is not None and existing.blob_path and Path(existing.blob_path).is_file():
        repository.mark_media_ready(
            media_id,
            sha256=existing.sha256 or "",
            blob_path=existing.blob_path,
            thumb_path=existing.thumb_path,
        )
        log.info("media_reused", media_id=media_id, source_media_id=existing.id)
        await _notify(repository.get_message(media.message_id))
        return

    repository.mark_media_downloading(media_id)

    try:
        tmp_path, size = await _fetch(payload, media, tmp_dir)

        quota_error = _disk_quota_error(media_dir, size)
        if quota_error:
            tmp_path.unlink(missing_ok=True)
            repository.mark_media_failed(media_id, quota_error)
            log.warning("media_disk_quota", media_id=media_id, size=size)
            return

        limit_mb = _max_file_size_mb()
        if limit_mb > 0 and size > limit_mb * 1024 * 1024:
            tmp_path.unlink(missing_ok=True)
            error = f"文件过大: {size} 字节 > {limit_mb} MB"
            repository.mark_media_failed(media_id, error)
            log.warning("media_too_large", media_id=media_id, size=size, limit_mb=limit_mb)
            return

        digest = dedup.sha256_of(tmp_path)
        new_blob = not (media_dir / "blobs" / digest).exists()
        digest, blob = dedup.put_blob(tmp_path, media_dir / "blobs", digest=digest)

        async with _transcode_semaphore():
            thumb_path = None
            if getattr(media, "telegram_thumb_file_id", None) and payload.get("source", "bot") == "bot":
                thumb_path = await _telegram_thumb(media, tmp_dir, settings)
            if thumb_path is None:
                thumb_path = await asyncio.to_thread(
                    _make_thumb,
                    blob,
                    media_id,
                    media.kind,
                    media.sticker_format,
                    media.mime,
                    _setting_int("thumb_max_px", settings.thumb_max_px),
                    _setting_int("ffmpeg_threads", settings.ffmpeg_threads),
                    _setting_str("sticker_format", settings.sticker_format),
                    media_dir,
                )

        repository.mark_media_ready(
            media_id,
            sha256=digest,
            blob_path=str(blob),
            thumb_path=str(thumb_path) if thumb_path else None,
        )
        if new_blob:
            _adjust_usage(size)
        log.info("media_ready", media_id=media_id, size=size, sha256=digest[:12])
        await _notify(repository.get_message(media.message_id))
    except Exception:
        repository.mark_media_failed(media_id, "download failed")
        raise


async def _fetch(payload: dict, media, tmp_dir: Path) -> tuple[Path, int]:
    from tgvault.media.downloader import download_from_local_path

    media_id = media.id
    local_path = payload.get("local_path")
    if local_path:
        res = await download_from_local_path(
            local_path, tmp_dir, name=f"{media_id}{Path(local_path).suffix or '.bin'}"
        )
        return res.tmp_path, res.size

    source = payload.get("source", "bot")
    if source == "bot":
        from tgvault.ingest.bot_ingest import get_bot

        bot = await get_bot()
        if bot is None:
            raise RuntimeError("bot 未就绪（缺少 token）")
        file = await bot.get_file(payload["file_id"])
        file_path = getattr(file, "file_path", None)
        if file_path and Path(file_path).is_file():
            res = await download_from_local_path(
                file_path, tmp_dir, name=f"{media_id}{Path(file_path).suffix or '.bin'}"
            )
            return res.tmp_path, res.size
        dest = tmp_dir / f"{media_id}.bin"
        await bot.download_file(file_path, destination=dest)
        return dest, dest.stat().st_size

    raise NotImplementedError(f"下载来源未实现: {source}")


async def _telegram_thumb(media, tmp_dir: Path, settings) -> Path | None:
    """优先用 Bot API 提供的缩略图生成 webp；任何失败返回 None 以便本地回退。"""
    media_id = media.id
    file_id = getattr(media, "telegram_thumb_file_id", None)
    if not file_id:
        return None
    tmp_path: Path | None = None
    try:
        from tgvault.ingest.bot_ingest import get_bot

        bot = await get_bot()
        if bot is None:
            log.debug("telegram_thumb_bot_missing", media_id=media_id)
            return None

        file = await bot.get_file(file_id)
        file_path = getattr(file, "file_path", None)
        if not file_path:
            log.debug("telegram_thumb_no_path", media_id=media_id)
            return None

        local = Path(file_path)
        if local.is_file():
            tmp_path = tmp_dir / f"{media_id}_thumb{local.suffix or '.bin'}"
            await asyncio.to_thread(shutil.copyfile, local, tmp_path)
        else:
            tmp_path = tmp_dir / f"{media_id}_thumb.bin"
            await bot.download_file(file_path, destination=tmp_path)

        dest = settings.media_dir / "thumbs" / f"{media_id}.webp"
        return await asyncio.to_thread(
            thumbs.image_thumb,
            tmp_path,
            dest,
            _setting_int("thumb_max_px", settings.thumb_max_px),
        )
    except Exception as exc:  # noqa: BLE001 - 缩略图失败不应影响下载任务
        log.warning("telegram_thumb_failed", media_id=media_id, error=str(exc))
        return None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _max_file_size_mb() -> int:
    """读取实际生效的单文件大小上限（数据库设置优先，回退到 Settings）。"""
    fallback = get_settings().max_file_size_mb
    try:
        from tgvault.settings.service import get_settings_service

        raw = get_settings_service().get_plain("max_file_size_mb")
    except Exception:  # noqa: BLE001 - 数据库不可用时用配置默认值
        return fallback
    if raw is None:
        return fallback
    try:
        return int(raw)
    except (TypeError, ValueError):
        return fallback


def _make_thumb(
    blob: Path,
    media_id: int,
    kind: str,
    sticker_format: str | None,
    mime: str | None,
    max_px: int,
    ffmpeg_threads: int,
    sticker_target: str,
    media_dir: Path,
) -> Path | None:
    try:
        if kind == "sticker" and sticker_format == "tgs":
            dest = media_dir / "stickers" / f"{media_id}.{sticker_target}"
            try:
                return stickers.normalize_sticker(
                    blob, media_dir / "stickers", media_id, "tgs", sticker_target
                )
            except Exception as exc:  # noqa: BLE001 - 主目标失败时尝试 GIF 首帧
                log.warning("tgs_primary_failed", media_id=media_id, error=str(exc))
                art = dest.with_suffix(".gif")
                try:
                    stickers.tgs_to_image(blob, art, "gif")
                    return thumbs.image_thumb(art, dest, max_px=max_px)
                finally:
                    art.unlink(missing_ok=True)
        if kind in ("photo", "sticker"):
            return thumbs.image_thumb(
                blob, media_dir / "thumbs" / f"{media_id}.webp", max_px=max_px
            )
        if kind == "document" and (mime or "").lower() == "application/pdf":
            return thumbs.pdf_thumb(
                blob, media_dir / "thumbs" / f"{media_id}.webp", max_px=max_px
            )
        if kind in ("video", "animation", "video_note"):
            return thumbs.video_thumb(
                blob,
                media_dir / "thumbs" / f"{media_id}.webp",
                max_px=max_px,
                threads=ffmpeg_threads,
            )
    except Exception as exc:  # noqa: BLE001
        log.warning("thumb_failed", media_id=media_id, kind=kind, error=str(exc))
    return None


async def _transcode(payload: dict) -> None:
    from tgvault.db import repository

    media = repository.get_media(int(payload["media_id"]))
    if media is None or not media.blob_path or not media.sticker_format:
        return
    settings = get_settings()
    path = await asyncio.to_thread(
        stickers.normalize_sticker,
        Path(media.blob_path),
        settings.media_dir / "stickers",
        media.id,
        media.sticker_format,
        _setting_str("sticker_format", settings.sticker_format),
    )
    repository.mark_media_ready(
        media.id,
        sha256=media.sha256 or "",
        blob_path=media.blob_path,
        thumb_path=str(path) if path != Path(media.blob_path) else media.thumb_path,
    )


def _sticker_format_mime(sticker) -> tuple[str, str]:
    """从 sticker 推断容器格式与 mime；不同 aiogram 版本字段可能缺失。"""
    explicit = getattr(sticker, "mime_type", None) or getattr(sticker, "mime", None)
    if getattr(sticker, "is_animated", False):
        return "tgs", explicit or "application/x-tgsticker"
    if getattr(sticker, "is_video", False):
        return "webm", explicit or "video/webm"
    return "static", explicit or "image/webp"


async def _fetch_custom_emoji_file(
    bot, file_id: str, tmp_dir: Path, safe_id: str
) -> Path:
    """下载自定义表情原文件到临时目录（Local Bot API 直接复制）。"""
    from tgvault.media.downloader import download_from_local_path

    file = await bot.get_file(file_id)
    file_path = getattr(file, "file_path", None)
    if file_path:
        local = Path(file_path)
        if local.is_file():
            suffix = local.suffix or ".bin"
            res = await download_from_local_path(
                file_path, tmp_dir, name=f"ce_{safe_id}{suffix}"
            )
            return res.tmp_path
        dest = tmp_dir / f"ce_{safe_id}.bin"
        await bot.download_file(file_path, destination=dest)
        return dest

    download = getattr(bot, "download", None)
    if download is None:
        raise RuntimeError("Bot API 未返回 file_path")
    dest = tmp_dir / f"ce_{safe_id}.bin"
    await download(file_id, destination=dest)
    return dest


def _make_custom_emoji_thumb(
    blob: Path,
    fmt: str,
    mime: str | None,
    dest: Path,
    max_px: int,
) -> Path | None:
    """生成静态 WebP 缩略图；TGS 渲染失败时降级，最终失败返回 None。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    art: Path | None = None
    try:
        if fmt == "tgs":
            try:
                return stickers.tgs_to_image(blob, dest, "webp")
            except Exception as exc:  # noqa: BLE001 - 渲染器缺失/失败时降级
                log.warning("custom_emoji_tgs_failed", error=str(exc))
                art = dest.with_suffix(".gif")
                try:
                    stickers.tgs_to_image(blob, art, "gif")
                    return thumbs.image_thumb(art, dest, max_px=max_px)
                except Exception as fallback_exc:  # noqa: BLE001
                    log.warning("custom_emoji_tgs_fallback_failed", error=str(fallback_exc))
                    return None
        if fmt == "webm" or (mime or "").startswith("video/"):
            return thumbs.video_thumb(
                blob,
                dest,
                max_px=max_px,
                threads=_setting_int("ffmpeg_threads", get_settings().ffmpeg_threads),
            )
        return thumbs.image_thumb(blob, dest, max_px=max_px)
    except Exception as exc:  # noqa: BLE001
        log.warning("custom_emoji_thumb_failed", fmt=fmt, error=str(exc))
        return None
    finally:
        if art is not None:
            try:
                art.unlink(missing_ok=True)
            except OSError:
                pass


async def _custom_emoji(payload: dict) -> None:
    """下载并转码一个自定义表情；失败记录状态后抛出以触发队列重试。"""
    from tgvault.db import custom_emojis

    cid = str(payload["custom_emoji_id"])
    row = custom_emojis.get(cid)
    if row is not None and row.status == "ready":
        return

    custom_emojis.ensure_job(cid)
    settings = get_settings()
    safe_id = hashlib.sha256(cid.encode("utf-8")).hexdigest()
    tmp_dir = settings.media_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    from tgvault.ingest.bot_ingest import get_bot

    bot = await get_bot()
    if bot is None:
        msg = "bot 未就绪（缺少 token）"
        custom_emojis.mark_failed(cid, msg)
        raise RuntimeError(msg)

    fetcher = getattr(bot, "get_custom_emoji_stickers", None) or getattr(
        bot, "getCustomEmojiStickers", None
    )
    if fetcher is None:
        msg = "Bot 不支持 get_custom_emoji_stickers"
        custom_emojis.mark_failed(cid, msg)
        raise RuntimeError(msg)

    custom_emojis.mark_downloading(cid)
    tmp_path: Path | None = None
    try:
        stickers = await fetcher([cid])
        sticker = stickers[0] if stickers else None
        if sticker is None:
            raise RuntimeError("自定义表情不存在或返回为空")
        file_id = getattr(sticker, "file_id", None)
        if not file_id:
            raise RuntimeError("自定义表情缺少 file_id")

        fmt, mime = _sticker_format_mime(sticker)
        tmp_path = await _fetch_custom_emoji_file(bot, file_id, tmp_dir, safe_id)
        digest, blob = dedup.put_blob(tmp_path, settings.media_dir / "blobs")
        tmp_path = None

        thumb = await asyncio.to_thread(
            _make_custom_emoji_thumb,
            blob,
            fmt,
            mime,
            settings.media_dir / "custom_emojis" / f"{safe_id}.webp",
            _setting_int("thumb_max_px", settings.thumb_max_px),
        )
        custom_emojis.mark_ready(
            cid, str(blob), str(thumb) if thumb else None, mime
        )
        log.info("custom_emoji_ready", custom_emoji_id=cid, sha256=digest[:12])
    except Exception as exc:
        custom_emojis.mark_failed(cid, str(exc) or exc.__class__.__name__)
        raise
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


async def _notify(message) -> None:
    if message is None:
        return
    try:
        from tgvault.web.serialize import message_dict
        from tgvault.web.ws import get_hub

        await get_hub().broadcast({"type": "message", "item": message_dict(message)})
    except Exception as exc:  # noqa: BLE001
        log.debug("ws_broadcast_failed", error=str(exc))
