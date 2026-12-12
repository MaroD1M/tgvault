"""访问控制 API：模式、规则、待审批、审计。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from tgvault.access import pending as pending_mod
from tgvault.db.models import Chat, Message
from tgvault.db.session import session_scope
from tgvault.settings.service import get_settings_service
from tgvault.web.auth import require_user

router = APIRouter(prefix="/api/access", dependencies=[Depends(require_user)])


def _req(r) -> dict:
    return {
        "id": r.id, "kind": r.kind, "tg_id": r.tg_id, "username": r.username,
        "title": r.title, "sample_message_id": r.sample_message_id,
        "first_seen": r.first_seen, "last_seen": r.last_seen, "status": r.status,
    }


def _rule(r) -> dict:
    return {
        "id": r.id, "kind": r.kind, "tg_id": r.tg_id, "username": r.username,
        "action": r.action, "scope": r.scope, "title": r.title,
        "created_at": r.created_at,
    }


@router.get("/mode")
def get_mode() -> dict:
    return {"mode": get_settings_service().get_access_mode()}


@router.put("/mode")
def set_mode(body: dict) -> dict:
    try:
        get_settings_service().set_access_mode(body.get("mode", ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"mode": get_settings_service().get_access_mode()}


@router.get("/rules")
def rules() -> dict:
    return {"items": [_rule(r) for r in pending_mod.list_rules()]}


@router.post("/rules")
def add_rule(body: dict, user: str = Depends(require_user)) -> dict:
    if not body.get("kind") or body.get("action") not in ("allow", "deny"):
        raise HTTPException(status_code=400, detail="kind/action 非法")
    rid = pending_mod.add_rule(
        body["kind"], body.get("tg_id"), body["action"],
        scope=body.get("scope", "ingest"), username=body.get("username"),
        title=body.get("title"), actor=user,
    )
    return {"id": rid}


@router.post("/rules/from-message/{message_id}")
def allow_message_source(message_id: int, user: str = Depends(require_user)) -> dict:
    """把某条已归档消息的来源聊天加入 allowlist。"""
    with session_scope() as db:
        message = db.get(Message, message_id)
        if message is None:
            raise HTTPException(status_code=404, detail="消息不存在")
        chat = db.scalar(
            select(Chat).where(
                Chat.account_id == message.account_id,
                Chat.tg_chat_id == message.tg_chat_id,
            )
        )
        if chat is not None and chat.type in ("channel", "group", "supergroup"):
            kind = "channel" if chat.type == "channel" else "group"
        else:
            kind = "user"
        tg_id = message.tg_chat_id
        username = chat.username if chat is not None else None
        title = chat.title if chat is not None else None
    rule_id = pending_mod.add_rule(
        kind, tg_id, "allow", username=username, title=title, actor=user
    )
    return {"id": rule_id, "kind": kind, "tg_id": tg_id, "title": title}


@router.delete("/rules/{rule_id}")
def remove_rule(rule_id: int, user: str = Depends(require_user)) -> dict:
    if not pending_mod.delete_rule(rule_id, actor=user):
        raise HTTPException(status_code=404, detail="规则不存在")
    return {"ok": True}


@router.get("/pending")
def pending_list() -> dict:
    return {"items": [_req(r) for r in pending_mod.list_pending()]}


@router.post("/pending/{pending_id}/approve")
def approve(pending_id: int, user: str = Depends(require_user)) -> dict:
    if not pending_mod.approve(pending_id, actor=user):
        raise HTTPException(status_code=404, detail="待审批项不存在")
    return {"ok": True}


@router.post("/pending/{pending_id}/deny")
def deny(pending_id: int, user: str = Depends(require_user)) -> dict:
    if not pending_mod.deny(pending_id, actor=user):
        raise HTTPException(status_code=404, detail="待审批项不存在")
    return {"ok": True}


@router.get("/audit")
def audit(limit: int = 200) -> dict:
    return {"items": [
        {"action": a.action, "actor": a.actor, "target": a.target,
         "detail": a.detail, "created_at": a.created_at}
        for a in pending_mod.list_audit(limit)
    ]}
