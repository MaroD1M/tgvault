"""系统设置导出/导入、存储/关于/备份 API 与定时备份测试。"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import tgvault
from tgvault.config import get_settings
from tgvault.export import backup as backup_mod
from tgvault.runtime import _prune_backups, backup_tick
from tgvault.settings.service import get_settings_service
from tgvault.web.auth import require_user
from tgvault.web.system_routes import router


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_user] = lambda: "tester"
    return TestClient(app)


def test_export_plain_excludes_secrets_and_includes_media_keys():
    svc = get_settings_service()
    svc.set_secret("bot_token", "secret-token")
    svc.set_secret("api_hash", "secret-hash")
    svc.set_secret("proxy_url", "socks5://user:pass@host:1080")
    svc.set_secret("admin_password_hash", "scrypt$salt$hash")
    svc.set_plain("download_concurrency", "5")
    svc.set_plain("sticker_format", "gif")
    svc.set_plain("backup_interval_hours", "12")

    data = svc.export_plain()

    assert data["download_concurrency"] == 5
    assert data["sticker_format"] == "gif"
    assert data["backup_interval_hours"] == 12
    assert data["backup_keep"] == 7
    assert data["max_disk_mb"] == 0
    assert data["tmp_ttl_hours"] == 24
    assert data["thumb_max_px"] == 512
    for key in ("bot_token", "api_hash", "proxy_url", "admin_password_hash"):
        assert key not in data


def test_import_plain_validates_types_ranges_and_whitelist():
    svc = get_settings_service()
    result = svc.import_plain(
        {
            "download_concurrency": "4",
            "thumb_max_px": 99999,
            "sticker_format": "png",
            "backup_keep": 0,
            "max_disk_mb": "0",
            "language": "en",
            "notify_admin_on_ingest": "true",
            "bot_token": "should-not-import",
            "unknown_key": 1,
        }
    )

    assert set(result["applied"]) == {
        "download_concurrency",
        "max_disk_mb",
        "language",
        "notify_admin_on_ingest",
    }
    assert {"thumb_max_px", "sticker_format", "backup_keep", "bot_token", "unknown_key"} <= set(
        result["skipped"]
    )
    assert svc.get_int("download_concurrency", 3) == 4
    assert svc.get_int("max_disk_mb", 0) == 0
    assert svc.get_sticker_format() == "webp"
    assert svc.get_int("backup_keep", 7) == 7
    assert svc.get_language() == "en"
    assert svc.get_notify_admin_on_ingest() is True
    assert svc.get_secret("bot_token") is None


def test_settings_export_import_api(client: TestClient):
    svc = get_settings_service()
    svc.set_secret("bot_token", "secret-token")

    exported = client.get("/api/settings/export")
    assert exported.status_code == 200
    body = exported.json()
    assert body["version"] == 1
    assert body["exported_at"]
    assert isinstance(body["settings"], dict)
    assert "bot_token" not in body["settings"]

    response = client.post(
        "/api/settings/import",
        json={
            "version": body["version"],
            "exported_at": body["exported_at"],
            "settings": {"page_size": 33, "language": "en", "backup_keep": "5"},
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert set(payload["applied"]) == {"page_size", "language", "backup_keep"}
    assert payload["skipped"] == []
    assert svc.get_int("page_size", 50) == 33
    assert svc.get_language() == "en"
    assert svc.get_int("backup_keep", 7) == 5

    bare = client.post("/api/settings/import", json={"page_size": 44})
    assert bare.status_code == 200
    assert bare.json()["applied"] == ["page_size"]
    assert svc.get_int("page_size", 50) == 44


def test_storage_api_reports_disk_and_media_sizes(client: TestClient):
    settings = get_settings()
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    (settings.media_dir / "blob.bin").write_bytes(b"x" * 10)
    backups = settings.data_dir / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    (backups / "tgvault-old.tar.gz").write_bytes(b"y" * 20)

    body = client.get("/api/storage").json()

    assert body["data_dir"] == str(settings.data_dir)
    assert body["db_bytes"] > 0
    assert body["media_bytes"] == 10
    assert body["media_count"] == 1
    assert body["backups_count"] == 1
    assert body["backups_bytes"] == 20
    assert body["disk"]["total"] > 0
    assert body["disk"]["free"] >= 0
    assert body["quota"]["max_disk_mb"] == 0
    assert body["quota"]["backup_keep"] == 7


def test_about_api_shape(client: TestClient):
    body = client.get("/api/about").json()

    assert body["version"] == tgvault.__version__
    assert body["license"] == "MIT"
    assert body["python"]
    assert body["sqlite"]
    assert body["db_path"] == str(get_settings().resolved_db_path)
    assert isinstance(body["bot_api_binary"], bool)
    assert "frontend_version" in body


def test_backups_list_sorted_newest_first(client: TestClient):
    directory = get_settings().data_dir / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    older = directory / "tgvault-old.tar.gz"
    newer = directory / "tgvault-new.tar.gz"
    older.write_bytes(b"old")
    newer.write_bytes(b"newer")
    base = datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp()
    os.utime(older, (base, base))
    os.utime(newer, (base + 60, base + 60))

    items = client.get("/api/backups").json()["items"]

    assert [item["name"] for item in items] == ["tgvault-new.tar.gz", "tgvault-old.tar.gz"]
    assert items[0]["size"] == 5
    assert items[0]["mtime"] == int(base + 60)


def test_backup_api_creates_and_reports_size(client: TestClient, monkeypatch, tmp_path):
    target = get_settings().data_dir / "backups" / "tgvault-fake.tar.gz"

    def fake_create():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"backup-bytes")
        return target

    monkeypatch.setattr(backup_mod, "create_backup", fake_create)

    response = client.post("/api/backup")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["path"] == str(target)
    assert body["name"] == target.name
    assert body["size"] == len(b"backup-bytes")


def test_backup_api_failure_returns_500(client: TestClient, monkeypatch):
    def broken_create():
        raise backup_mod.BackupError("disk full")

    monkeypatch.setattr(backup_mod, "create_backup", broken_create)

    response = client.post("/api/backup")

    assert response.status_code == 500
    assert "disk full" in response.json()["detail"]


async def test_backup_tick_disabled_does_not_create(monkeypatch):
    svc = get_settings_service()
    svc.set_plain("backup_interval_hours", "0")
    calls: list[int] = []

    result = await backup_tick(create=lambda: calls.append(1))

    assert result is None
    assert calls == []


async def test_backup_tick_due_creates_and_prunes():
    svc = get_settings_service()
    svc.set_plain("backup_interval_hours", "1")
    svc.set_plain("backup_keep", "2")
    now = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)
    svc.set_state("last_backup_at", (now - timedelta(hours=2)).isoformat())

    directory = get_settings().data_dir / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    base = now.timestamp()
    for index in range(4):
        path = directory / f"tgvault-old-{index}.tar.gz"
        path.write_bytes(b"old")
        os.utime(path, (base - 100 + index, base - 100 + index))
    created = directory / "tgvault-new.tar.gz"
    created.write_bytes(b"new")
    os.utime(created, (base, base))
    calls: list[int] = []

    def fake_create():
        calls.append(1)
        return created

    result = await backup_tick(now=lambda: now, create=fake_create)

    assert result == created
    assert calls == [1]
    assert svc.get_state("last_backup_at") == now.isoformat()
    remaining = sorted(path.name for path in directory.glob("*.tar.gz"))
    assert remaining == ["tgvault-new.tar.gz", "tgvault-old-3.tar.gz"]


async def test_backup_tick_not_due_skips():
    svc = get_settings_service()
    svc.set_plain("backup_interval_hours", "24")
    now = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)
    svc.set_state("last_backup_at", now.isoformat())
    calls: list[int] = []

    result = await backup_tick(
        now=lambda: now + timedelta(hours=1), create=lambda: calls.append(1)
    )

    assert result is None
    assert calls == []


async def test_backup_tick_failure_keeps_last_backup_at():
    svc = get_settings_service()
    svc.set_plain("backup_interval_hours", "1")
    now = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)
    last = (now - timedelta(hours=3)).isoformat()
    svc.set_state("last_backup_at", last)

    def broken_create():
        raise RuntimeError("boom")

    result = await backup_tick(now=lambda: now, create=broken_create)

    assert result is None
    assert svc.get_state("last_backup_at") == last


def test_prune_backups_keeps_newest(tmp_path):
    base = datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp()
    for index in range(3):
        path = tmp_path / f"tgvault-{index}.tar.gz"
        path.write_bytes(b"x")
        os.utime(path, (base + index, base + index))

    removed = _prune_backups(tmp_path, keep=1)

    assert len(removed) == 2
    assert [path.name for path in tmp_path.glob("*.tar.gz")] == ["tgvault-2.tar.gz"]
