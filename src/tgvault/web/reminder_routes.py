"""提醒 API。

主代理只需 ``from tgvault.web.reminder_routes import router as reminder_router``
并在 SPA 兜底路由之前 ``router.include_router(reminder_router)``。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from tgvault.db import reminders
from tgvault.web.auth import require_user

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])


@router.post("/messages/{message_id}/reminder")
def create_reminder(message_id: int, body: dict) -> dict:
    if "remind_at" not in body:
        raise HTTPException(status_code=400, detail="缺少 remind_at 字段")
    try:
        return reminders.create_reminder(message_id, body.get("remind_at"))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/reminders")
def list_reminders(status: str = "pending", limit: int = 100) -> dict:
    try:
        items = reminders.list_reminders(status=status, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"items": items}


@router.delete("/reminders/{reminder_id}")
def delete_reminder(reminder_id: int) -> dict:
    try:
        reminders.delete_reminder(reminder_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}
