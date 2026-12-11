"""config.yaml 嵌套映射、优先级与示例配置解析。"""

from __future__ import annotations

from pathlib import Path

from tgvault.config import get_settings

_ENV_KEYS = (
    "TGV_TZ",
    "TGV_DATA_DIR",
    "TGV_SECRET_KEY",
    "TGV_DB_PATH",
    "TGV_BOT_TOKEN",
    "TGV_BOT_API_BASE",
    "TGV_API_ID",
    "TGV_API_HASH",
    "TGV_MAX_FILE_SIZE_MB",
    "TGV_THUMB_MAX_PX",
    "TGV_STICKER_FORMAT",
    "TGV_LOG_LEVEL",
)


def _clear_env(monkeypatch, *, keep_data_dir: bool = True) -> None:
    for key in _ENV_KEYS:
        if keep_data_dir and key == "TGV_DATA_DIR":
            continue
        monkeypatch.delenv(key, raising=False)


def test_nested_yaml_maps_to_settings(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        """
app:
  timezone: Asia/Shanghai
database:
  sqlite_path: /tmp/custom.db
bot:
  token: yaml-token
  api_base: http://example.test:9999
bot_api:
  api_id: 123
  api_hash: yaml-hash
media:
  max_file_size_mb: 50
  thumb_max_px: 256
  sticker_format: gif
logging:
  level: DEBUG
""",
        encoding="utf-8",
    )
    _clear_env(monkeypatch)
    monkeypatch.setenv("TGV_CONFIG", str(cfg))
    get_settings.cache_clear()

    s = get_settings()
    assert s.tz == "Asia/Shanghai"
    assert s.db_path == Path("/tmp/custom.db")
    assert s.bot_token == "yaml-token"
    assert s.bot_api_base == "http://example.test:9999"
    assert s.api_id == 123
    assert s.api_hash == "yaml-hash"
    assert s.max_file_size_mb == 50
    assert s.thumb_max_px == 256
    assert s.sticker_format == "gif"
    assert s.log_level == "DEBUG"


def test_env_overrides_yaml(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        """
app:
  timezone: Asia/Shanghai
media:
  max_file_size_mb: 50
  thumb_max_px: 256
logging:
  level: DEBUG
""",
        encoding="utf-8",
    )
    _clear_env(monkeypatch)
    monkeypatch.setenv("TGV_CONFIG", str(cfg))
    monkeypatch.setenv("TGV_TZ", "UTC")
    monkeypatch.setenv("TGV_MAX_FILE_SIZE_MB", "7")
    get_settings.cache_clear()

    s = get_settings()
    assert s.tz == "UTC"
    assert s.max_file_size_mb == 7
    # 未被环境变量覆盖的 YAML 值仍然生效
    assert s.thumb_max_px == 256
    assert s.log_level == "DEBUG"


def test_defaults_without_yaml(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("TGV_CONFIG", str(tmp_path / "missing.yaml"))
    get_settings.cache_clear()

    s = get_settings()
    assert s.tz == "UTC"
    assert s.max_file_size_mb == 0
    assert s.thumb_max_px == 512
    assert s.sticker_format == "webp"
    assert s.log_level == "INFO"
    assert s.api_id is None


def test_example_config_parses(monkeypatch):
    example = Path(__file__).resolve().parents[1] / "config" / "config.example.yaml"
    _clear_env(monkeypatch)
    monkeypatch.setenv("TGV_CONFIG", str(example))
    get_settings.cache_clear()

    s = get_settings()
    assert s.tz == "Asia/Shanghai"
    assert s.db_path == Path("/data/db/tgvault.db")
    assert s.bot_api_base == "http://127.0.0.1:8081"
    assert s.max_file_size_mb == 0
    assert s.thumb_max_px == 512
    assert s.sticker_format == "webp"
    assert s.log_level == "INFO"
