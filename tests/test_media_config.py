"""媒体设置真实化：文件大小限制、缩略图尺寸、贴纸目标格式。"""

from __future__ import annotations

import asyncio
from pathlib import Path

from PIL import Image

from tgvault.config import get_settings
from tgvault.db import repository
from tgvault.dto import MediaRef, MessageData
from tgvault.media import stickers, thumbs
from tgvault.settings.service import get_settings_service
from tgvault.sync import worker


def _create_media(
    *,
    kind: str = "photo",
    sticker_format: str | None = None,
    tg_message_id: int = 1,
    file_unique_id: str = "u1",
) -> int:
    account = repository.ensure_account("bot", 0)
    data = MessageData(
        account_id=account,
        source="forward",
        tg_chat_id=1,
        tg_message_id=tg_message_id,
        content_type=kind,  # type: ignore[arg-type]
        media=[
            MediaRef(
                kind=kind,
                file_id="f1",
                file_unique_id=file_unique_id,
                sticker_format=sticker_format,
            )
        ],
    )
    msg_id = repository.upsert_message(data)
    return repository.media_for_message(msg_id)[0].id


def _png(path: Path, size: tuple[int, int] = (40, 30)) -> None:
    Image.new("RGB", size, (10, 20, 30)).save(path)


def test_download_rejects_oversized_file(tmp_path):
    src = tmp_path / "big.bin"
    src.write_bytes(b"x" * (1024 * 1024 + 128))
    get_settings_service().set_plain("max_file_size_mb", "1")
    media_id = _create_media(kind="document")

    # 超限时 _handle 正常返回（不抛异常），run_worker 会标记 job done，不会反复重试。
    asyncio.run(
        worker._handle(
            "download",
            {"media_id": media_id, "source": "local", "local_path": str(src)},
        )
    )

    media = repository.get_media(media_id)
    assert media is not None
    assert media.status == "failed"
    assert media.error and "过大" in media.error


def test_thumb_max_px_is_passed_to_image_thumb(tmp_path, monkeypatch):
    monkeypatch.setenv("TGV_THUMB_MAX_PX", "256")
    get_settings.cache_clear()

    captured: dict[str, int] = {}

    def fake_image_thumb(src: Path, dest: Path, max_px: int = 512) -> Path | None:
        captured["max_px"] = max_px
        return None

    monkeypatch.setattr(thumbs, "image_thumb", fake_image_thumb)
    src = tmp_path / "pic.png"
    _png(src)
    media_id = _create_media(kind="photo")

    asyncio.run(
        worker._handle(
            "download",
            {"media_id": media_id, "source": "local", "local_path": str(src)},
        )
    )

    assert captured["max_px"] == 256
    assert repository.get_media(media_id).status == "ready"


def test_sticker_target_uses_configured_format(tmp_path, monkeypatch):
    monkeypatch.setenv("TGV_STICKER_FORMAT", "gif")
    get_settings.cache_clear()

    captured: dict[str, str] = {}

    def fake_normalize(
        src: Path, dest_dir: Path, media_id: int, sticker_format: str, target: str = "webp"
    ) -> Path:
        captured["source_format"] = sticker_format
        captured["target"] = target
        return src

    monkeypatch.setattr(stickers, "normalize_sticker", fake_normalize)
    src = tmp_path / "sticker.tgs"
    src.write_bytes(b"fake-tgs")
    media_id = _create_media(kind="sticker", sticker_format="tgs")

    asyncio.run(
        worker._handle(
            "download",
            {"media_id": media_id, "source": "local", "local_path": str(src)},
        )
    )

    assert captured == {"source_format": "tgs", "target": "gif"}
    assert repository.get_media(media_id).status == "ready"


def test_worker_reuses_ready_media_by_file_unique_id(tmp_path, monkeypatch):
    src = tmp_path / "same.png"
    _png(src)
    first = _create_media(kind="photo", tg_message_id=1, file_unique_id="same-file")
    asyncio.run(
        worker._handle(
            "download",
            {"media_id": first, "source": "local", "local_path": str(src)},
        )
    )
    ready = repository.get_media(first)
    assert ready is not None and ready.status == "ready"

    called = {"fetch": False}

    async def fake_fetch(payload, media, tmp_dir):
        called["fetch"] = True
        return src, src.stat().st_size

    monkeypatch.setattr(worker, "_fetch", fake_fetch)
    second = _create_media(kind="photo", tg_message_id=2, file_unique_id="same-file")
    asyncio.run(
        worker._handle(
            "download",
            {"media_id": second, "source": "local", "local_path": str(src)},
        )
    )

    reused = repository.get_media(second)
    assert called["fetch"] is False
    assert reused is not None and reused.status == "ready"
    assert reused.blob_path == ready.blob_path


def test_static_sticker_gif_conversion(tmp_path):
    src = tmp_path / "sticker.webp"
    _png(src)
    out = thumbs.image_gif(src, tmp_path / "sticker.gif", max_px=32)
    assert out.is_file()
    with Image.open(out) as im:
        assert im.format == "GIF"


def test_image_thumb_respects_max_px(tmp_path):
    src = tmp_path / "large.png"
    _png(src, size=(800, 600))
    out = thumbs.image_thumb(src, tmp_path / "thumb.webp", max_px=100)

    with Image.open(out) as im:
        assert max(im.size) <= 100
