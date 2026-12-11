"""结构化日志配置（脱敏由调用方负责，不得记录 token/手机号/session）。"""

from __future__ import annotations

import logging as _stdlib_logging

import structlog

SENSITIVE_KEYS = {"token", "bot_token", "password", "api_hash", "phone", "session"}


def _redact(_: object, __: str, event_dict: dict) -> dict:
    for key in list(event_dict):
        if key.lower() in SENSITIVE_KEYS:
            event_dict[key] = "***"
    return event_dict


def configure_logging(level: str = "INFO", json: bool = True) -> None:
    _stdlib_logging.basicConfig(format="%(message)s", level=getattr(_stdlib_logging, level.upper(), _stdlib_logging.INFO))
    renderer = structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            _redact,  # type: ignore[list-item]
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(_stdlib_logging, level.upper(), _stdlib_logging.INFO)
        ),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = "tgvault") -> structlog.BoundLogger:
    return structlog.get_logger(name)
