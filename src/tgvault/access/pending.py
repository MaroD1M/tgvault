"""未知来源登记、审批与审计。审计写入同一事务，避免 SQLite 嵌套锁。"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from tgvault.db.models import AccessRule, AuditLog, PendingRequest
from tgvault.db.session import session_scope
from tgvault.logging import get_logger

log = get_logger(__name__)


def _audit_row(db: Session, action: str, *, actor: str | None = None,
               target: str | None = None, detail: str | None = None) -> None:
    db.add(AuditLog(actor=actor, action=action, target=target, detail=detail))


def audit(action: str, *, actor: str | None = None, target: str | None = None, detail: str | None = None) -> None:
    with session_scope() as db:
        _audit_row(db, action, actor=actor, target=target, detail=detail)


def observe(
    kind: str, tg_id: int | None, *, username: str | None = None,
    title: str | None = None, sample_message_id: int | None = None,
) -> int:
    return observe_ex(
        kind, tg_id, username=username, title=title,
        sample_message_id=sample_message_id,
    )[0]


def observe_ex(
    kind: str, tg_id: int | None, *, username: str | None = None,
    title: str | None = None, sample_message_id: int | None = None,
) -> tuple[int, bool]:
    """登记待审批来源，返回 ``(pending_id, created)``。"""
    now = datetime.now(timezone.utc)
    with session_scope() as db:
        row = db.scalar(
            select(PendingRequest).where(
                PendingRequest.kind == kind,
                PendingRequest.tg_id == tg_id,
                PendingRequest.status == "pending",
            )
        )
        created = row is None
        if row is None:
            row = PendingRequest(
                kind=kind, tg_id=tg_id, username=username, title=title,
                sample_message_id=sample_message_id, first_seen=now, last_seen=now,
            )
            db.add(row)
            db.flush()
        else:
            row.last_seen = now
            if username:
                row.username = username
            if title:
                row.title = title
            if sample_message_id:
                row.sample_message_id = sample_message_id
        return row.id, created


def list_pending(limit: int = 100) -> list[PendingRequest]:
    with session_scope() as db:
        stmt = (
            select(PendingRequest)
            .where(PendingRequest.status == "pending")
            .order_by(PendingRequest.last_seen.desc())
            .limit(limit)
        )
        return list(db.scalars(stmt))


def approve(pending_id: int, *, actor: str | None = None, scope: str = "ingest") -> bool:
    with session_scope() as db:
        req = db.get(PendingRequest, pending_id)
        if req is None or req.status != "pending":
            return False
        req.status = "approved"
        req.handled_at = datetime.now(timezone.utc)
        exists = db.scalar(
            select(AccessRule).where(
                AccessRule.kind == req.kind,
                AccessRule.tg_id == req.tg_id,
                AccessRule.scope == scope,
            )
        )
        if exists is None:
            db.add(AccessRule(
                kind=req.kind, tg_id=req.tg_id, username=req.username,
                action="allow", scope=scope, title=req.title,
            ))
        _audit_row(db, "access.approve", actor=actor,
                   target=f"{req.kind}:{req.tg_id}", detail=req.title)
        log.info("pending_approved", kind=req.kind, tg_id=req.tg_id)
        return True


def deny(pending_id: int, *, actor: str | None = None) -> bool:
    with session_scope() as db:
        req = db.get(PendingRequest, pending_id)
        if req is None or req.status != "pending":
            return False
        req.status = "denied"
        req.handled_at = datetime.now(timezone.utc)
        exists = db.scalar(
            select(AccessRule).where(
                AccessRule.kind == req.kind,
                AccessRule.tg_id == req.tg_id,
                AccessRule.scope == "ingest",
            )
        )
        if exists is None:
            db.add(AccessRule(
                kind=req.kind, tg_id=req.tg_id, username=req.username,
                action="deny", scope="ingest", title=req.title,
            ))
        _audit_row(db, "access.deny", actor=actor, target=f"{req.kind}:{req.tg_id}", detail=req.title)
        return True


def add_rule(
    kind: str, tg_id: int | None, action: str, *, scope: str = "ingest",
    username: str | None = None, title: str | None = None, actor: str | None = None,
) -> int:
    with session_scope() as db:
        row = db.scalar(
            select(AccessRule).where(
                AccessRule.kind == kind, AccessRule.tg_id == tg_id, AccessRule.scope == scope
            )
        )
        if row is None:
            row = AccessRule(kind=kind, tg_id=tg_id, username=username, action=action,
                             scope=scope, title=title)
            db.add(row)
            db.flush()
        else:
            row.action = action
        _audit_row(db, f"access.rule.{action}", actor=actor,
                   target=f"{kind}:{tg_id}", detail=title)
        return row.id


def delete_rule(rule_id: int, *, actor: str | None = None) -> bool:
    with session_scope() as db:
        row = db.get(AccessRule, rule_id)
        if row is None:
            return False
        _audit_row(db, "access.rule.delete", actor=actor, target=f"{row.kind}:{row.tg_id}")
        db.delete(row)
        return True


def list_rules() -> list[AccessRule]:
    with session_scope() as db:
        return list(db.scalars(select(AccessRule).order_by(AccessRule.id.desc())))


def list_audit(limit: int = 200) -> list[AuditLog]:
    with session_scope() as db:
        return list(db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)))
