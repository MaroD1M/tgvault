"""后台 worker：领取 jobs 表任务，执行下载 / 缩略图 / 贴纸转码。"""

from __future__ import annotations

import asyncio
import hashlib
import shutil
from pathlib import Path

from tgvault.config import get_settings
from tgvault.logging import get_logger
from tgvault.media import dedup, stickers, thumbs
from tgvault.sync import queue

log = get_logger(__name__)


async def run_worker(poll_interval: float = 2.0) -> None:
    log.info("media_worker_started")
    while True:
        try:
            jobs = queue.claim(limit=5)
        except Exception as exc:  # noqa: BLE001
            log.warning("queue_claim_failed", error=str(exc))
            await asyncio.sleep(poll_interval)
            continue
        if not jobs:
            await asyncio.sleep(poll_interval)
            continue
        for job in jobs:
            try:
                await _handle(job.type, job.payload_json)
                queue.finish(job.id)
            except Exception as exc:  # noqa: BLE001
                log.warning("job_failed", job_id=job.id, type=job.type, error=str(exc))
                queue.fail(job.id, str(exc), retry_after=getattr(exc, "retry_after", None))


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
    tmp_dir = settings.media_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    repository.mark_media_downloading(media_id)

    try:
        tmp_path, size = await _fetch(payload, media, tmp_dir)

        limit_mb = _max_file_size_mb()
        if limit_mb > 0 and size > limit_mb * 1024 * 1024:
            tmp_path.unlink(missing_ok=True)
            error = f"文件过大: {size} 字节 > {limit_mb} MB"
            repository.mark_media_failed(media_id, error)
            log.warning("media_too_large", media_id=media_id, size=size, limit_mb=limit_mb)
            return

        digest, blob = dedup.put_blob(tmp_path, settings.media_dir / "blobs")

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
                settings.thumb_max_px,
                settings.sticker_format,
                settings.media_dir,
            )

        repository.mark_media_ready(
            media_id,
            sha256=digest,
            blob_path=str(blob),
            thumb_path=str(thumb_path) if thumb_path else None,
        )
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
            thumbs.image_thumb, tmp_path, dest, settings.thumb_max_px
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
    max_px: int,
    sticker_target: str,
    media_dir: Path,
) -> Path | None:
    try:
        if kind == "sticker" and sticker_format == "tgs":
            return stickers.normalize_sticker(
                blob, media_dir / "stickers", media_id, "tgs", sticker_target
            )
        if kind in ("photo", "sticker"):
            return thumbs.image_thumb(
                blob, media_dir / "thumbs" / f"{media_id}.webp", max_px=max_px
            )
        if kind in ("video", "animation", "video_note"):
            return thumbs.video_thumb(
                blob, media_dir / "thumbs" / f"{media_id}.webp", max_px=max_px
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
        settings.sticker_format,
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
            return thumbs.video_thumb(blob, dest, max_px=max_px)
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
            settings.thumb_max_px,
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
