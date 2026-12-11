"""导出 / 备份 / 媒体孤儿清理行为测试。"""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import tarfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tgvault import main as cli_main
from tgvault.config import get_settings
from tgvault.db.models import Account, Favorite, Media, Message, MessageTag, Note, Tag
from tgvault.db.session import session_scope
from tgvault.export import backup as backup_mod
from tgvault.export.exporter import (
    ExportError,
    _guess_extension,
    export_html,
    export_json,
    export_package,
)


def _seed() -> dict[str, object]:
    settings = get_settings()
    blobs = settings.media_dir / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    blob_bytes = b"abc-media-bytes"
    sha = hashlib.sha256(blob_bytes).hexdigest()
    (blobs / sha).write_bytes(blob_bytes)

    data_dir = settings.data_dir
    (data_dir / "encryption.key").write_text("test-fernet-key", encoding="utf-8")
    (settings.media_dir / "tmp").mkdir(parents=True, exist_ok=True)

    with session_scope() as db:
        account = Account(kind="bot", telegram_id=1, username="bot", display_name="Bot")
        db.add(account)
        db.flush()

        message = Message(
            account_id=account.id,
            tg_chat_id=-100123,
            tg_message_id=42,
            source="forward",
            sender_id=777,
            sender_name="Alice",
            forward_kind="channel",
            forward_name="Source Channel",
            forward_message_id=9,
            message_link="https://t.me/source/9",
            content_type="photo",
            text='hello <script>alert("x")</script>',
            caption="caption & <b>bold</b>",
            date=datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
        )
        db.add(message)
        db.flush()

        media = Media(
            message_id=message.id,
            kind="photo",
            mime="image/jpeg",
            size_bytes=len(blob_bytes),
            width=10,
            height=20,
            sha256=sha,
            blob_path=str(blobs / sha),
            status="ready",
        )
        db.add(media)

        tag = Tag(name="important")
        db.add(tag)
        db.flush()
        db.add(MessageTag(message_id=message.id, tag_id=tag.id))
        db.add(Favorite(message_id=message.id))
        db.add(Note(message_id=message.id, body="备注 <x>"))

        db.flush()
        return {
            "message_id": message.id,
            "media_id": media.id,
            "sha": sha,
            "blob": blobs / sha,
        }


def test_export_json_contains_messages_metadata_and_extras(tmp_path):
    seed = _seed()
    dest = tmp_path / "out" / "export.json"

    result = export_json(dest)

    assert result == dest
    assert dest.is_file()
    raw = dest.read_text(encoding="utf-8")
    assert "Alice" in raw and "<script>" in raw  # JSON 不做 HTML 转义
    payload = json.loads(raw)
    assert payload["format"] == "tgvault-export"
    assert payload["scope"] == "all"
    assert payload["message_count"] == 1

    message = payload["messages"][0]
    assert message["id"] == seed["message_id"]
    assert message["source"] == "forward"
    assert message["forward"]["kind"] == "channel"
    assert message["forward"]["name"] == "Source Channel"
    assert message["text"].startswith("hello")
    assert message["caption"]
    assert message["date"].startswith("2024-01-02T")
    assert message["tags"] == ["important"]
    assert message["favorite"] is True
    assert message["note"] == "备注 <x>"

    media = message["media"][0]
    assert media["id"] == seed["media_id"]
    assert media["sha256"] == seed["sha"]
    assert media["url"] == f"/media/{seed['media_id']}"
    assert media["status"] == "ready"


def test_export_html_escapes_text_and_lists_media(tmp_path):
    seed = _seed()
    dest = tmp_path / "export.html"

    result = export_html(dest)

    assert result == dest
    html = dest.read_text(encoding="utf-8")
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in html
    assert "caption &amp; &lt;b&gt;bold&lt;/b&gt;" in html
    assert "备注 &lt;x&gt;" in html
    assert f"/media/{seed['media_id']}" in html
    assert "未打包" in html or "未包含" in html


def test_export_rejects_unknown_scope(tmp_path):
    _seed()
    with pytest.raises(ExportError):
        export_json(tmp_path / "bad.json", scope="unknown")


def test_backup_create_restore_roundtrip(tmp_path):
    seed = _seed()
    archive = tmp_path / "backup" / "tgvault.tar.gz"

    created = backup_mod.create_backup(archive)

    assert created == archive and archive.is_file()
    with tarfile.open(archive, "r:gz") as tar:
        names = set(tar.getnames())
        snap_member = tar.extractfile("db/tgvault.db")
        assert snap_member is not None
        snap_bytes = snap_member.read()
    assert "db/tgvault.db" in names
    assert "encryption.key" in names
    assert "manifest.json" in names
    assert any(name.startswith("media/blobs/") for name in names)

    snap_path = tmp_path / "snapshot.db"
    snap_path.write_bytes(snap_bytes)
    with sqlite3.connect(snap_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    assert count == 1

    restored = tmp_path / "restored"
    target = backup_mod.restore_backup(archive, target=restored)

    assert target == restored
    assert (restored / "db" / "tgvault.db").is_file()
    assert (restored / "encryption.key").read_text(encoding="utf-8") == "test-fernet-key"
    assert (restored / "media" / "blobs" / seed["sha"]).read_bytes() == b"abc-media-bytes"
    with sqlite3.connect(restored / "db" / "tgvault.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 1


def test_restore_refuses_overwrite_without_force(tmp_path):
    _seed()
    archive = tmp_path / "backup.tar.gz"
    backup_mod.create_backup(archive)
    target = tmp_path / "restored"
    backup_mod.restore_backup(archive, target=target)
    original = (target / "encryption.key").read_text(encoding="utf-8")

    with pytest.raises(backup_mod.BackupError):
        backup_mod.restore_backup(archive, target=target)
    assert (target / "encryption.key").read_text(encoding="utf-8") == original

    backup_mod.restore_backup(archive, target=target, force=True)
    assert (target / "encryption.key").read_text(encoding="utf-8") == original


def test_restore_rejects_path_traversal(tmp_path):
    evil = tmp_path / "evil.tar.gz"
    payload = b"pwned"
    with tarfile.open(evil, "w:gz") as tar:
        info = tarfile.TarInfo("../evil.txt")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))

    target = tmp_path / "safe"
    with pytest.raises(backup_mod.BackupError):
        backup_mod.restore_backup(evil, target=target)

    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path.parent / "evil.txt").exists()


def test_media_gc_orphans_dry_run_then_delete(tmp_path):
    seed = _seed()
    blobs = get_settings().media_dir / "blobs"
    orphan = blobs / ("b" * 64)
    orphan.write_bytes(b"orphan")
    referenced = blobs / seed["sha"]

    dry = backup_mod.gc_media_orphans(dry_run=True)
    assert dry["total"] == 2
    assert dry["referenced"] == 1
    assert dry["orphan"] == 1
    assert dry["deleted"] == 0
    assert orphan.exists() and referenced.exists()

    applied = backup_mod.gc_media_orphans(dry_run=False)
    assert applied["deleted"] == 1
    assert applied["freed_bytes"] == len(b"orphan")
    assert not orphan.exists()
    assert referenced.exists()


def test_export_package_includes_metadata_media_and_manifest(tmp_path):
    seed = _seed()
    missing_blob = tmp_path / "missing.mp4"
    pending_blob = tmp_path / "pending.bin"
    pending_blob.write_bytes(b"pending-bytes")

    with session_scope() as db:
        missing = Media(
            message_id=seed["message_id"],
            kind="video",
            mime="video/mp4",
            blob_path=str(missing_blob),
            status="ready",
        )
        pending = Media(
            message_id=seed["message_id"],
            kind="document",
            mime="application/octet-stream",
            blob_path=str(pending_blob),
            status="pending",
        )
        db.add_all([missing, pending])
        db.flush()
        missing_id = missing.id
        pending_id = pending.id

    dest = tmp_path / "pkg" / "out.zip"
    result = export_package(dest)

    assert result == dest and dest.is_file()
    with zipfile.ZipFile(dest) as archive:
        names = set(archive.namelist())
        assert {"export.json", "export.html", "manifest.json"} <= names
        media_names = {name for name in names if name.startswith("media/")}
        blob_name = f"media/{seed['media_id']}.jpg"
        assert blob_name in media_names
        assert archive.read(blob_name) == b"abc-media-bytes"
        assert f"media/{pending_id}.bin" not in media_names

        html_text = archive.read("export.html").decode("utf-8")
        assert "<script>alert" not in html_text
        assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in html_text
        assert "caption &amp; &lt;b&gt;bold&lt;/b&gt;" in html_text
        assert f'src="media/{seed["media_id"]}.jpg"' in html_text
        assert "/media/" not in html_text
        assert "媒体缺失" in html_text

        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == "tgvault-export-package"
        assert manifest["message_count"] == 1
        assert manifest["media_referenced"] == 3
        assert manifest["media_packaged"] == 1
        assert manifest["media_missing"] == 2
        assert manifest["skipped_not_ready"] == 1
        missing_ids = {item["id"] for item in manifest["missing_media"]}
        assert missing_ids == {missing_id, pending_id}

        payload = json.loads(archive.read("export.json"))
        assert payload["message_count"] == 1
        assert payload["messages"][0]["text"].startswith("hello")


@pytest.mark.parametrize(
    ("mime", "sticker_format", "expected"),
    [
        ("image/jpeg", None, ".jpg"),
        ("video/mp4", None, ".mp4"),
        ("application/x-tgsticker", None, ".tgs"),
        ("application/unknown", None, ".bin"),
        (None, "tgs", ".tgs"),
        (None, "webm", ".webm"),
    ],
)
def test_guess_extension_mapping(mime, sticker_format, expected):
    assert _guess_extension(mime, sticker_format) == expected


def test_cli_db_export_package_alongside_json_html(tmp_path):
    _seed()
    package = tmp_path / "cli.zip"
    json_out = tmp_path / "cli.json"
    html_out = tmp_path / "cli.html"

    assert cli_main.cli(["db", "export", "--package", str(package)]) == 0
    assert package.is_file()

    assert (
        cli_main.cli(
            [
                "db",
                "export",
                "--json",
                str(json_out),
                "--html",
                str(html_out),
                "--package",
                str(package),
                "--scope",
                "all",
            ]
        )
        == 0
    )
    assert json_out.is_file() and html_out.is_file() and package.is_file()


def test_cli_db_export_import_and_media_gc(tmp_path, capsys):
    seed = _seed()
    json_out = tmp_path / "cli.json"
    html_out = tmp_path / "cli.html"

    assert cli_main.cli(["db", "export", "--json", str(json_out), "--html", str(html_out)]) == 0
    assert json_out.is_file() and html_out.is_file()

    rc = cli_main.cli(["db", "import"])
    assert rc != 0
    assert "计划" in capsys.readouterr().out

    orphan = get_settings().media_dir / "blobs" / ("c" * 64)
    orphan.write_bytes(b"x")
    assert cli_main.cli(["media", "gc", "--orphans", "--dry-run"]) == 0
    assert orphan.exists()
    out = capsys.readouterr().out
    assert "dry-run" in out and "orphan=1" in out

    assert cli_main.cli(["media", "gc", "--orphans"]) == 0
    assert not orphan.exists()
    assert (get_settings().media_dir / "blobs" / seed["sha"]).exists()


def _add_stickers(seed: dict[str, object], items: list[dict[str, object]]) -> list[int]:
    with session_scope() as db:
        records = [
            Media(
                message_id=seed["message_id"],
                kind="sticker",
                mime=item.get("mime"),
                sticker_format=item.get("sticker_format"),
                blob_path=item.get("blob_path"),
                status=item.get("status", "ready"),
            )
            for item in items
        ]
        db.add_all(records)
        db.flush()
        return [record.id for record in records]


def test_export_stickers_empty_still_writes_valid_zip(tmp_path):
    from tgvault.export.exporter import export_stickers

    dest = tmp_path / "out" / "stickers.zip"
    result = export_stickers(dest)

    assert result == dest and dest.is_file()
    with zipfile.ZipFile(dest) as archive:
        assert archive.namelist() == ["manifest.json"]
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["format"] == "tgvault-sticker-export"
    assert manifest["gif_requested"] is False
    assert manifest["total_stickers"] == 0
    assert manifest["sticker_count"] == 0
    assert manifest["skipped_not_ready"] == 0
    assert manifest["missing_files"] == 0
    assert manifest["format_stats"] == {}
    assert manifest["gif_converted"] == 0
    assert manifest["gif_failed"] == 0


def test_export_stickers_members_and_manifest(tmp_path):
    from tgvault.export.exporter import export_stickers

    seed = _seed()
    webp = tmp_path / "a.webp"
    webm = tmp_path / "b.webm"
    tgs = tmp_path / "c.tgs"
    webp.write_bytes(b"webp-bytes")
    webm.write_bytes(b"webm-bytes")
    tgs.write_bytes(b"tgs-bytes")
    ids = _add_stickers(
        seed,
        [
            {"mime": "image/webp", "sticker_format": "static", "blob_path": str(webp)},
            {"mime": "video/webm", "sticker_format": "webm", "blob_path": str(webm)},
            {
                "mime": "application/x-tgsticker",
                "sticker_format": "tgs",
                "blob_path": str(tgs),
            },
        ],
    )

    dest = tmp_path / "pkg" / "stickers.zip"
    result = export_stickers(dest)

    assert result == dest and dest.is_file()
    with zipfile.ZipFile(dest) as archive:
        names = set(archive.namelist())
        assert f"stickers/{ids[0]}.webp" in names
        assert f"stickers/{ids[1]}.webm" in names
        assert f"stickers/{ids[2]}.tgs" in names
        assert archive.read(f"stickers/{ids[0]}.webp") == b"webp-bytes"
        assert archive.read(f"stickers/{ids[1]}.webm") == b"webm-bytes"
        assert archive.read(f"stickers/{ids[2]}.tgs") == b"tgs-bytes"
        manifest = json.loads(archive.read("manifest.json"))

    assert manifest["sticker_count"] == 3
    assert manifest["total_stickers"] == 3
    assert manifest["format_stats"] == {"webp": 1, "webm": 1, "tgs": 1}
    assert manifest["gif_failed"] == 0


def test_export_stickers_skips_missing_and_not_ready(tmp_path):
    from tgvault.export.exporter import export_stickers

    seed = _seed()
    pending = tmp_path / "pending.webp"
    pending.write_bytes(b"pending")
    ids = _add_stickers(
        seed,
        [
            {
                "mime": "image/webp",
                "sticker_format": "static",
                "blob_path": str(tmp_path / "missing.webp"),
            },
            {
                "mime": "image/webp",
                "sticker_format": "static",
                "blob_path": str(pending),
                "status": "pending",
            },
        ],
    )

    dest = tmp_path / "stickers.zip"
    export_stickers(dest)

    with zipfile.ZipFile(dest) as archive:
        assert archive.namelist() == ["manifest.json"]
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["total_stickers"] == 2
    assert manifest["sticker_count"] == 0
    assert manifest["skipped_not_ready"] == 1
    assert manifest["missing_files"] == 1
    assert manifest["missing"] == [{"id": ids[0], "reason": "file_missing"}]


def test_export_stickers_gif_fallback_copies_and_counts(tmp_path, monkeypatch):
    from tgvault.export import exporter as exporter_mod
    from tgvault.export.exporter import export_stickers

    seed = _seed()
    webm = tmp_path / "a.webm"
    tgs = tmp_path / "b.tgs"
    webm.write_bytes(b"webm-bytes")
    tgs.write_bytes(b"tgs-bytes")
    ids = _add_stickers(
        seed,
        [
            {"mime": "video/webm", "sticker_format": "webm", "blob_path": str(webm)},
            {
                "mime": "application/x-tgsticker",
                "sticker_format": "tgs",
                "blob_path": str(tgs),
            },
        ],
    )

    def missing_tool(src, dest, *, sticker_format=None):
        raise RuntimeError("converter missing")

    monkeypatch.setattr(exporter_mod, "_convert_to_gif", missing_tool)

    dest = tmp_path / "stickers.zip"
    export_stickers(dest, gif=True)

    with zipfile.ZipFile(dest) as archive:
        names = set(archive.namelist())
        assert f"stickers/{ids[0]}.webm" in names
        assert f"stickers/{ids[1]}.tgs" in names
        assert not any(name.endswith(".gif") for name in names)
        assert archive.read(f"stickers/{ids[0]}.webm") == b"webm-bytes"
        manifest = json.loads(archive.read("manifest.json"))

    assert manifest["gif_requested"] is True
    assert manifest["sticker_count"] == 2
    assert manifest["gif_converted"] == 0
    assert manifest["gif_failed"] == 2
    assert {item["id"] for item in manifest["gif_failed_items"]} == set(ids)
    assert all("RuntimeError" in item["reason"] for item in manifest["gif_failed_items"])
    assert manifest["format_stats"] == {"webm": 1, "tgs": 1}


def test_export_stickers_gif_converts_when_available(tmp_path, monkeypatch):
    from tgvault.export import exporter as exporter_mod
    from tgvault.export.exporter import export_stickers

    seed = _seed()
    webm = tmp_path / "a.webm"
    webp = tmp_path / "b.webp"
    webm.write_bytes(b"webm-bytes")
    webp.write_bytes(b"webp-bytes")
    ids = _add_stickers(
        seed,
        [
            {"mime": "video/webm", "sticker_format": "webm", "blob_path": str(webm)},
            {"mime": "image/webp", "sticker_format": "static", "blob_path": str(webp)},
        ],
    )

    def fake_convert(src, dest, *, sticker_format=None):
        dest.write_bytes(b"gif:" + src.read_bytes())
        return dest

    monkeypatch.setattr(exporter_mod, "_convert_to_gif", fake_convert)

    dest = tmp_path / "stickers.zip"
    export_stickers(dest, gif=True)

    with zipfile.ZipFile(dest) as archive:
        names = set(archive.namelist())
        assert f"stickers/{ids[0]}.gif" in names
        assert f"stickers/{ids[1]}.gif" in names
        assert archive.read(f"stickers/{ids[0]}.gif") == b"gif:webm-bytes"
        manifest = json.loads(archive.read("manifest.json"))

    assert manifest["gif_converted"] == 2
    assert manifest["gif_failed"] == 0
    assert manifest["format_stats"] == {"gif": 2}


def test_cli_db_export_stickers_options(tmp_path):
    from tgvault.export.exporter import export_stickers  # noqa: F401 - 确保模块已加载

    parser = cli_main.build_parser()
    parsed = parser.parse_args(["db", "export", "--stickers", "stickers.zip"])
    assert parsed.stickers_path == "stickers.zip"
    assert parsed.gif is False

    parsed = parser.parse_args(["db", "export", "--stickers", "stickers.zip", "--gif"])
    assert parsed.stickers_path == "stickers.zip"
    assert parsed.gif is True

    seed = _seed()
    webp = tmp_path / "a.webp"
    webp.write_bytes(b"webp-bytes")
    _add_stickers(
        seed,
        [{"mime": "image/webp", "sticker_format": "static", "blob_path": str(webp)}],
    )

    dest = tmp_path / "cli-stickers.zip"
    assert cli_main.cli(["db", "export", "--stickers", str(dest)]) == 0
    assert dest.is_file()
    with zipfile.ZipFile(dest) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["sticker_count"] == 1
