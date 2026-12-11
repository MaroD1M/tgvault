"""Web Push API 与发送辅助。

主代理只需 ``from tgvault.web.push_routes import router as push_router``，并在 SPA
兜底路由之前 ``router.include_router(push_router)``。

VAPID 私钥首次使用时生成，并以 Fernet 加密存入 ``secrets``；公钥以 base64url
（浏览器 applicationServerKey）返回。浏览器推送要求 HTTPS 或 localhost。
"""

from __future__ import annotations

import base64
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from tgvault.db import push_repo
from tgvault.logging import get_logger
from tgvault.settings.service import get_settings_service
from tgvault.web.auth import require_user

log = get_logger(__name__)

router = APIRouter(prefix="/api/push", dependencies=[Depends(require_user)])

VAPID_SECRET_KEY = "vapid_private_pem"
DEFAULT_VAPID_SUBJECT = "mailto:admin@localhost"
_PAYLOAD_SUMMARY_LIMIT = 100


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def get_vapid_private_pem() -> str:
    """返回（必要时生成并加密保存）VAPID 私钥 PEM。"""
    svc = get_settings_service()
    pem = svc.get_secret(VAPID_SECRET_KEY)
    if pem:
        return pem

    try:
        from py_vapid import Vapid
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("VAPID 依赖不可用：请安装 py-vapid/pywebpush") from exc

    try:
        vapid = Vapid()
        vapid.generate_keys()
        pem = vapid.private_pem().decode("utf-8")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"VAPID 密钥生成失败: {exc}") from exc
    if not pem:
        raise RuntimeError("VAPID 密钥生成失败：私钥为空")

    svc.set_secret(VAPID_SECRET_KEY, pem)
    return pem


def public_key_from_pem(pem: str) -> str:
    """把 PEM 私钥转为 base64url 未压缩 EC 公钥。"""
    try:
        from cryptography.hazmat.primitives import serialization
        from py_vapid import Vapid
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("VAPID 依赖不可用：请安装 py-vapid/pywebpush") from exc

    try:
        vapid = Vapid.from_pem(pem.encode("utf-8"))
        raw = vapid.public_key.public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint,
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"VAPID 公钥加载失败: {exc}") from exc
    return _b64url(raw)


def get_vapid_public_key() -> str:
    return public_key_from_pem(get_vapid_private_pem())


def _vapid_subject() -> str:
    raw = get_settings_service().get_plain("web_push_vapid_sub")
    return (raw or "").strip() or DEFAULT_VAPID_SUBJECT


def _mask_endpoint(endpoint: str) -> str:
    text = str(endpoint or "")
    if len(text) <= 32:
        return text
    return f"{text[:20]}…{text[-8:]}"


def _subscription_info(sub: Any) -> dict[str, Any]:
    return {
        "endpoint": sub.endpoint,
        "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
    }


def send_to_subscription(
    sub: Any,
    payload: dict[str, Any],
    *,
    private_pem: str | None = None,
    subject: str | None = None,
) -> tuple[bool, int | None, str | None]:
    """向单个订阅发送 JSON；返回 (成功, HTTP 状态, 错误)。"""
    try:
        from py_vapid import Vapid
        from pywebpush import WebPushException, webpush
    except Exception as exc:  # noqa: BLE001
        return False, None, f"pywebpush 不可用: {exc}"

    try:
        if private_pem is None:
            private_pem = get_vapid_private_pem()
        vapid = Vapid.from_pem(private_pem.encode("utf-8"))
        webpush(
            subscription_info=_subscription_info(sub),
            data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            vapid_private_key=vapid,
            vapid_claims={"sub": subject or _vapid_subject()},
        )
    except WebPushException as exc:  # type: ignore[possibly-undefined]
        status = getattr(exc, "status_code", None)
        if status in (404, 410):
            push_repo.delete_by_endpoint(sub.endpoint)
        return False, status, str(exc)[:500]
    except Exception as exc:  # noqa: BLE001
        return False, None, str(exc)[:500]

    push_repo.mark_success(sub.endpoint)
    return True, None, None


def send_to_all(payload: dict[str, Any]) -> dict[str, Any]:
    """向全部订阅发送，逐条记录成败；任何异常都不抛出。"""
    subscriptions = push_repo.list_subscriptions()
    total = len(subscriptions)
    if total == 0:
        return {"total": 0, "sent": 0, "failed": 0, "errors": []}

    try:
        private_pem = get_vapid_private_pem()
    except RuntimeError as exc:
        log.warning("web_push_vapid_unavailable", error=str(exc))
        return {
            "total": total,
            "sent": 0,
            "failed": total,
            "errors": [
                {"endpoint": _mask_endpoint(sub.endpoint), "error": str(exc)}
                for sub in subscriptions
            ],
        }

    subject = _vapid_subject()
    sent = 0
    failed = 0
    errors: list[dict[str, Any]] = []
    for sub in subscriptions:
        ok, status, error = send_to_subscription(
            sub, payload, private_pem=private_pem, subject=subject
        )
        if ok:
            sent += 1
            continue
        failed += 1
        log.warning(
            "web_push_send_failed",
            endpoint=_mask_endpoint(sub.endpoint),
            status=status,
            error=error,
        )
        errors.append(
            {
                "endpoint": _mask_endpoint(sub.endpoint),
                "status": status,
                "error": error,
            }
        )
    return {"total": total, "sent": sent, "failed": failed, "errors": errors}


def build_message_payload(
    full: Any, media_count: int, lang: str = "zh"
) -> dict[str, str]:
    """构造小体积新消息通知（标题/来源/摘要/媒体数/链接）。"""
    kind = getattr(full, "forward_kind", None) or "none"
    if kind == "none":
        kind = "chat"
    name = getattr(full, "forward_name", None)
    chat_id = getattr(full, "tg_chat_id", None)
    source = f"{kind}:{name}" if name else f"{kind}:{chat_id}"
    body = getattr(full, "text", None) or getattr(full, "caption", None) or ""
    summary = " ".join(str(body).split())
    if len(summary) > _PAYLOAD_SUMMARY_LIMIT:
        summary = summary[: _PAYLOAD_SUMMARY_LIMIT - 3] + "..."
    media = int(media_count or 0)

    if lang == "en":
        title = "New message archived"
        parts = [f"Source: {source}"]
        if summary:
            parts.append(f"Summary: {summary}")
        parts.append(f"Media: {media}")
    else:
        title = "新消息已归档"
        parts = [f"来源: {source}"]
        if summary:
            parts.append(f"摘要: {summary}")
        parts.append(f"媒体: {media}")

    return {
        "title": title,
        "body": "\n".join(parts),
        "url": getattr(full, "message_link", None) or "/",
    }


def _test_payload(lang: str) -> dict[str, str]:
    if lang == "en":
        return {
            "title": "TGVault test notification",
            "body": "Web Push is working on this browser.",
            "url": "/",
        }
    return {
        "title": "TGVault 测试通知",
        "body": "Web Push 在此浏览器上工作正常。",
        "url": "/",
    }


@router.get("/config")
def push_config() -> dict[str, Any]:
    try:
        public_key = get_vapid_public_key()
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {
        "public_key": public_key,
        "enabled": get_settings_service().get_web_push_on_ingest(),
    }


@router.post("/subscribe")
def subscribe(body: dict) -> dict[str, Any]:
    endpoint = str(body.get("endpoint") or "").strip()
    keys = body.get("keys")
    if not endpoint:
        raise HTTPException(status_code=400, detail="缺少 endpoint")
    if not isinstance(keys, dict) or not keys.get("p256dh") or not keys.get("auth"):
        raise HTTPException(status_code=400, detail="缺少订阅密钥 p256dh/auth")
    try:
        row = push_repo.upsert_subscription(
            {"endpoint": endpoint, "keys": keys}, body.get("user_agent")
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "id": row.id, "endpoint": row.endpoint}


@router.post("/unsubscribe")
def unsubscribe(body: dict) -> dict[str, Any]:
    endpoint = str(body.get("endpoint") or "").strip()
    if not endpoint:
        raise HTTPException(status_code=400, detail="缺少 endpoint")
    return {"ok": push_repo.delete_by_endpoint(endpoint)}


@router.post("/test")
def test_notification() -> dict[str, Any]:
    result = send_to_all(_test_payload(get_settings_service().get_language()))
    if result["total"] == 0:
        raise HTTPException(status_code=404, detail="暂无推送订阅，请先启用通知")
    return result
