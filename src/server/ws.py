"""WebSocket endpoint for live task streaming."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()


@router.websocket("/ws/{task_id}")
async def websocket_endpoint(websocket: WebSocket, task_id: str):
    await websocket.accept()
    task_manager = websocket.app.state.task_manager
    queue: asyncio.Queue = asyncio.Queue()
    task_manager.subscribe(task_id, queue)
    try:
        while True:
            event = await asyncio.wait_for(queue.get(), timeout=300)
            await websocket.send_json(event)
            if event.get("type") in ("task_completed", "error"):
                break
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        task_manager.unsubscribe(task_id, queue)
