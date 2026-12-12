"""整理功能 API：标签、文件夹、收藏、备注与消息详情。

主代理只需 ``from tgvault.web.org_routes import router as org_router`` 并在
SPA 兜底路由之前 ``router.include_router(org_router)``。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from tgvault.access import pending as pending_mod
from tgvault.db import org_repo
from tgvault.web.auth import require_user
from tgvault.web.serialize import message_dict

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])


def _bad_request(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _not_found(exc: LookupError) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


def _clamp_limit(limit: int) -> int:
    return max(1, min(limit, 200))


@router.get("/tags")
def list_tags() -> dict:
    return {"items": org_repo.list_tags()}


@router.post("/tags")
def create_tag(body: dict) -> dict:
    try:
        return org_repo.create_tag(body.get("name"), body.get("color"))
    except ValueError as exc:
        raise _bad_request(exc) from exc


@router.post("/messages/{message_id}/tags")
def set_message_tags(message_id: int, body: dict) -> dict:
    try:
        tags = org_repo.set_message_tags(message_id, body.get("tags"))
    except ValueError as exc:
        raise _bad_request(exc) from exc
    except LookupError as exc:
        raise _not_found(exc) from exc
    return {"message_id": message_id, "tags": tags}


@router.post("/messages/{message_id}/favorite")
def toggle_favorite(message_id: int) -> dict:
    try:
        is_favorite = org_repo.toggle_favorite(message_id)
    except LookupError as exc:
        raise _not_found(exc) from exc
    return {"message_id": message_id, "is_favorite": is_favorite}


@router.get("/tags/{tag_id}/messages")
def list_messages_by_tag(tag_id: int, limit: int = 50) -> dict:
    if org_repo.get_tag(tag_id) is None:
        raise HTTPException(status_code=404, detail="标签不存在")
    items = org_repo.list_messages_by_tag(tag_id, _clamp_limit(limit))
    return {"items": [message_dict(m) for m in items]}


@router.get("/favorites")
def list_favorites() -> dict:
    return {"items": [message_dict(m) for m in org_repo.list_favorites()]}


@router.put("/messages/{message_id}/note")
def upsert_note(message_id: int, body: dict) -> dict:
    if "body" not in body:
        raise HTTPException(status_code=400, detail="缺少 body 字段")
    try:
        note = org_repo.upsert_note(message_id, body.get("body"))
    except ValueError as exc:
        raise _bad_request(exc) from exc
    except LookupError as exc:
        raise _not_found(exc) from exc
    return {"message_id": message_id, "note": note}


@router.get("/folders")
def list_folders() -> dict:
    return {"items": org_repo.list_folders()}


@router.get("/folders/{folder_id}/messages")
def list_messages_by_folder(folder_id: int, limit: int = 50) -> dict:
    if org_repo.get_folder(folder_id) is None:
        raise HTTPException(status_code=404, detail="文件夹不存在")
    items = org_repo.list_messages_by_folder(folder_id, _clamp_limit(limit))
    return {"items": [message_dict(m) for m in items]}


@router.post("/folders")
def create_folder(body: dict) -> dict:
    try:
        return org_repo.create_folder(body.get("name"), body.get("parent_id"))
    except ValueError as exc:
        raise _bad_request(exc) from exc
    except LookupError as exc:
        raise _not_found(exc) from exc


@router.post("/folders/{folder_id}/messages")
def add_messages_to_folder(folder_id: int, body: dict) -> dict:
    try:
        added = org_repo.add_messages_to_folder(folder_id, body.get("message_ids"))
    except ValueError as exc:
        raise _bad_request(exc) from exc
    except LookupError as exc:
        raise _not_found(exc) from exc
    return {"folder_id": folder_id, "added": added}


@router.patch("/folders/{folder_id}")
def update_folder(folder_id: int, body: dict) -> dict:
    kwargs: dict = {}
    if "name" in body:
        kwargs["name"] = body.get("name")
    if "parent_id" in body:
        kwargs["parent_id"] = body.get("parent_id")
    try:
        return org_repo.update_folder(folder_id, **kwargs)
    except ValueError as exc:
        raise _bad_request(exc) from exc
    except LookupError as exc:
        raise _not_found(exc) from exc


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: int) -> dict:
    try:
        org_repo.delete_folder(folder_id)
    except LookupError as exc:
        raise _not_found(exc) from exc
    return {"ok": True}


@router.get("/messages/lookup")
def lookup_message(chat_id: int, tg_id: int) -> dict:
    from tgvault.db.repository import lookup_message_id

    local_id = lookup_message_id(chat_id, tg_id)
    if local_id is None:
        raise HTTPException(status_code=404, detail="关联消息未归档")
    return {"id": local_id}


@router.delete("/messages/{message_id}")
def delete_message(message_id: int, user: str = Depends(require_user)) -> dict:
    from tgvault.db.repository import delete_message as _delete

    result = _delete(message_id)
    if result is None:
        raise HTTPException(status_code=404, detail="消息不存在")
    removed = 0
    for raw in result["blob_paths"] + result["thumb_paths"]:
        path = Path(raw)
        try:
            path.unlink(missing_ok=True)
            removed += 1
        except OSError:
            continue
    pending_mod.audit(
        "message.delete",
        actor=user,
        target=f"message:{message_id}",
        detail=f"files={removed} shares={result['share_links']}",
    )
    return {"ok": True, "deleted_files": removed, "share_links": result["share_links"]}


@router.get("/messages/{message_id}/revisions")
def list_revisions(message_id: int) -> dict:
    from tgvault.db import repository

    if repository.get_message(message_id) is None:
        raise HTTPException(status_code=404, detail="消息不存在")
    rows = repository.list_message_revisions(message_id)
    return {
        "items": [
            {
                "id": row.id,
                "text": row.text,
                "caption": row.caption,
                "entities": row.entities_json or [],
                "caption_entities": row.caption_entities_json or [],
                "quote_text": row.quote_text,
                "edit_date": row.edit_date.isoformat() if row.edit_date else None,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]
    }


@router.get("/messages/{message_id}")
def get_message_detail(message_id: int) -> dict:
    detail = org_repo.get_message_detail(message_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="消息不存在")
    return {
        **message_dict(detail["message"]),
        "tags": detail["tags"],
        "is_favorite": detail["is_favorite"],
        "note": detail["note"],
    }
