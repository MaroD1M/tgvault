"""进程内 WebSocket 广播（实时追加新消息）。

单 uvicorn 进程内足够；若将来多进程，可替换为 DB 轮询/Redis。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from tgvault.settings.service import get_settings_service
from tgvault.web.auth import COOKIE_NAME, parse_session

router = APIRouter()


class Hub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(payload)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)


_hub = Hub()


def get_hub() -> Hub:
    return _hub


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    if not get_settings_service().is_onboarded():
        await ws.close(code=4403)
        return
    if not parse_session(ws.cookies.get(COOKIE_NAME)):
        await ws.close(code=4401)
        return
    await _hub.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        _hub.disconnect(ws)
    except Exception:  # noqa: BLE001
        _hub.disconnect(ws)
