"""FastAPI application for WebWeaver."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from google import genai

from src.browser.controller import BrowserController
from src.server.routes import router as api_router
from src.server.ws import router as ws_router
from src.server.task_manager import TaskManager

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    headless = os.environ.get("HEADLESS", "true").lower() == "true"
    app.state.browser = BrowserController(headless=headless)
    await app.state.browser.launch()

    api_key = os.environ.get("GEMINI_API_KEY", "")
    app.state.genai_client = genai.Client(api_key=api_key)
    app.state.task_manager = TaskManager()

    yield

    # Shutdown
    await app.state.browser.close()


app = FastAPI(title="WebWeaver", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# API and WebSocket routes
app.include_router(api_router)
app.include_router(ws_router)

# Static files (frontend) — mounted last as catch-all
frontend_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
