"""Shared utilities for direct model calls with timeout protection."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from google import genai
from google.genai import types

from src.config import MODEL_CALL_TIMEOUT

logger = logging.getLogger(__name__)


async def call_model_with_tool(
    client: genai.Client,
    model: str,
    contents: list[types.Content],
    function_declaration: dict,
    timeout: float = MODEL_CALL_TIMEOUT,
) -> dict[str, Any]:
    """Single generate_content call expecting a function_call response.

    Returns: {"success", "function_call": {"name", "args"} | None, "text", "error"}
    """
    config = types.GenerateContentConfig(
        tools=[types.Tool(function_declarations=[function_declaration])],
        temperature=0,
    )

    try:
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            ),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        logger.error(f"Model call timed out after {timeout}s")
        return {"success": False, "function_call": None, "text": "", "error": f"Timed out after {timeout}s"}
    except Exception as e:
        logger.exception("Model call failed")
        return {"success": False, "function_call": None, "text": "", "error": str(e)}

    if not response.candidates:
        return {"success": False, "function_call": None, "text": "", "error": "No candidates returned"}

    candidate = response.candidates[0]
    text_parts = []
    function_call = None

    for part in candidate.content.parts:
        if part.function_call:
            function_call = {
                "name": part.function_call.name,
                "args": dict(part.function_call.args) if part.function_call.args else {},
            }
        if part.text:
            text_parts.append(part.text)

    return {
        "success": True,
        "function_call": function_call,
        "text": "\n".join(text_parts),
        "error": "",
    }


async def call_model_text(
    client: genai.Client,
    model: str,
    contents: list[types.Content],
    timeout: float = MODEL_CALL_TIMEOUT,
) -> dict[str, Any]:
    """Single generate_content call for text output.

    Returns: {"success", "text", "error"}
    """
    config = types.GenerateContentConfig(temperature=0)

    try:
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            ),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        logger.error(f"Model call timed out after {timeout}s")
        return {"success": False, "text": "", "error": f"Timed out after {timeout}s"}
    except Exception as e:
        logger.exception("Model call failed")
        return {"success": False, "text": "", "error": str(e)}

    if not response.candidates:
        return {"success": False, "text": "", "error": "No candidates returned"}

    candidate = response.candidates[0]
    text_parts = []
    for part in candidate.content.parts:
        if part.text:
            text_parts.append(part.text)

    return {"success": True, "text": "\n".join(text_parts), "error": ""}
