"""Web Push 订阅数据访问层。

单 Bot、单用户部署：所有订阅全局共享。每个函数仅使用一个 ``session_scope``，
业务层调用即可保证原子性。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select

from tgvault.db.models import PushSubscription, utcnow
from tgvault.db.session import session_scope


def _clean(value: Any) -> str:
    return str(value or "").strip()


def upsert_subscription(
    info: Mapping[str, Any], user_agent: str | None = None
) -> PushSubscription:
    """按 endpoint 幂等写入订阅；已存在时更新密钥与 UA。"""
    endpoint = _clean(info.get("endpoint"))
    keys = info.get("keys") or {}
    if not isinstance(keys, Mapping):
        raise ValueError("订阅密钥格式无效")
    p256dh = _clean(keys.get("p256dh"))
    auth = _clean(keys.get("auth"))
    if not endpoint or not p256dh or not auth:
        raise ValueError("订阅信息不完整")

    agent = _clean(user_agent)[:512] or None
    with session_scope() as db:
        row = db.scalar(
            select(PushSubscription).where(PushSubscription.endpoint == endpoint)
        )
        if row is None:
            row = PushSubscription(
                endpoint=endpoint,
                p256dh=p256dh,
                auth=auth,
                user_agent=agent,
            )
            db.add(row)
        else:
            row.p256dh = p256dh
            row.auth = auth
            if agent:
                row.user_agent = agent
        db.flush()
        return row


def list_subscriptions() -> list[PushSubscription]:
    """返回全部订阅，按创建时间正序。"""
    with session_scope() as db:
        return list(
            db.scalars(
                select(PushSubscription).order_by(
                    PushSubscription.created_at.asc(), PushSubscription.id.asc()
                )
            )
        )


def delete_by_endpoint(endpoint: str) -> bool:
    """删除指定 endpoint；返回是否确有删除。"""
    target = _clean(endpoint)
    if not target:
        return False
    with session_scope() as db:
        row = db.scalar(
            select(PushSubscription).where(PushSubscription.endpoint == target)
        )
        if row is None:
            return False
        db.delete(row)
        return True


def mark_success(endpoint: str) -> None:
    """记录一次成功推送时间。"""
    target = _clean(endpoint)
    if not target:
        return
    with session_scope() as db:
        row = db.scalar(
            select(PushSubscription).where(PushSubscription.endpoint == target)
        )
        if row is not None:
            row.last_success_at = utcnow()
