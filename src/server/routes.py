"""API routes for WebWeaver."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api")


class TaskRequest(BaseModel):
    goal: str


class TaskResponse(BaseModel):
    task_id: str


class TaskStatusResponse(BaseModel):
    id: str
    goal: str
    status: str
    summary: str | None = None


@router.post("/task", response_model=TaskResponse)
async def create_task(req: TaskRequest, request: Request):
    task_manager = request.app.state.task_manager
    browser = request.app.state.browser
    genai_client = request.app.state.genai_client

    task_id = task_manager.create_task(req.goal)

    # Start execution in background
    asyncio.create_task(
        task_manager.execute_task(task_id, req.goal, browser, genai_client)
    )

    return TaskResponse(task_id=task_id)


@router.get("/task/{task_id}", response_model=TaskStatusResponse)
async def get_task(task_id: str, request: Request):
    task_manager = request.app.state.task_manager
    record = task_manager.get_task(task_id)
    if not record:
        return TaskStatusResponse(id=task_id, goal="", status="not_found")
    return TaskStatusResponse(
        id=record.id,
        goal=record.goal,
        status=record.status.value,
        summary=record.summary,
    )
