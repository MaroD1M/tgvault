"""缩略图与视频封面。"""

from __future__ import annotations

import subprocess
from pathlib import Path

from tgvault.logging import get_logger

log = get_logger(__name__)

try:  # 可选：安装 pillow-heif 时才启用 HEIC 读取
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIF_AVAILABLE = True
except Exception:  # noqa: BLE001 - 未安装或注册失败都不影响其它格式
    HEIF_AVAILABLE = False


def image_thumb(src: Path, dest: Path, max_px: int = 512) -> Path:
    from PIL import Image

    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im = im.convert("RGBA") if im.mode in ("P", "RGBA", "LA") else im.convert("RGB")
        im.thumbnail((max_px, max_px))
        im.save(dest, format="WEBP", quality=82)
    return dest


def video_thumb(src: Path, dest: Path, at_sec: int = 1, max_px: int = 512) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-ss", str(at_sec), "-i", str(src),
        "-frames:v", "1", "-vf", f"scale={max_px}:-1", str(dest),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return dest
