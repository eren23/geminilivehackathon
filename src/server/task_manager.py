"""Task manager: bridges ADK orchestrator with WebSocket broadcasting."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from enum import Enum

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from src.agents.orchestrator import orchestrator
from src.server.context import set_context, clear_context

logger = logging.getLogger(__name__)


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class TaskRecord:
    id: str
    goal: str
    status: TaskStatus = TaskStatus.PENDING
    summary: str | None = None


class TaskManager:
    def __init__(self):
        self.tasks: dict[str, TaskRecord] = {}
        self.subscribers: dict[str, list[asyncio.Queue]] = {}

    def create_task(self, goal: str) -> str:
        task_id = str(uuid.uuid4())[:8]
        self.tasks[task_id] = TaskRecord(id=task_id, goal=goal)
        return task_id

    def get_task(self, task_id: str) -> TaskRecord | None:
        return self.tasks.get(task_id)

    async def execute_task(self, task_id: str, goal: str, browser, genai_client):
        """Run ADK orchestrator and broadcast events via WebSocket."""
        record = self.tasks[task_id]
        record.status = TaskStatus.RUNNING

        session_service = InMemorySessionService()
        runner = Runner(
            agent=orchestrator,
            app_name="agents",
            session_service=session_service,
        )

        session_id = task_id
        event_queue = asyncio.Queue()
        set_context(
            session_id,
            browser=browser,
            genai_client=genai_client,
            event_queue=event_queue,
        )

        session = await session_service.create_session(
            app_name="agents",
            user_id="user",
            session_id=session_id,
            state={"_ctx_key": session_id},
        )

        # Start a background task to forward event_queue to subscribers
        forward_task = asyncio.create_task(
            self._forward_events(task_id, event_queue)
        )

        message = types.Content(
            role="user",
            parts=[types.Part(text=goal)],
        )

        try:
            async for event in runner.run_async(
                user_id="user",
                session_id=session.id,
                new_message=message,
            ):
                # Translate ADK events to WebSocket events
                ws_event = self._translate_event(event)
                if ws_event:
                    await self.broadcast(task_id, ws_event)

            record.status = TaskStatus.COMPLETED
            record.summary = session.state.get("summary", "Task completed")
            headline = session.state.get("summary_headline", record.summary)
            await self.broadcast(
                task_id,
                {"type": "task_completed", "data": {"summary": record.summary, "headline": headline}},
            )
        except Exception as e:
            logger.exception("Task execution failed")
            record.status = TaskStatus.FAILED
            await self.broadcast(
                task_id, {"type": "error", "data": {"message": str(e)}}
            )
        finally:
            forward_task.cancel()
            clear_context(session_id)

    def _translate_event(self, event) -> dict | None:
        """Parse our custom event format from _make_event."""
        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    try:
                        parsed = json.loads(part.text)
                        if "type" in parsed:
                            return parsed
                    except json.JSONDecodeError:
                        return {
                            "type": "agent_message",
                            "data": {
                                "author": event.author,
                                "text": part.text,
                            },
                        }
        return None

    async def _forward_events(self, task_id: str, event_queue: asyncio.Queue):
        """Forward events from the event_queue (Computer Use steps) to subscribers."""
        try:
            while True:
                event = await event_queue.get()
                await self.broadcast(task_id, event)
        except asyncio.CancelledError:
            pass

    async def broadcast(self, task_id: str, event: dict):
        for queue in self.subscribers.get(task_id, []):
            await queue.put(event)

    def subscribe(self, task_id: str, queue: asyncio.Queue):
        if task_id not in self.subscribers:
            self.subscribers[task_id] = []
        self.subscribers[task_id].append(queue)

    def unsubscribe(self, task_id: str, queue: asyncio.Queue):
        if task_id in self.subscribers:
            self.subscribers[task_id].remove(queue)
            if not self.subscribers[task_id]:
                del self.subscribers[task_id]
