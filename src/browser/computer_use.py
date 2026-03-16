"""Gemini Computer Use loop for browser automation."""

from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import Awaitable, Callable

from google import genai
from google.genai import types

from src.browser.controller import BrowserController
from src.config import NAVIGATOR_MODEL, NAVIGATOR_FALLBACK_MODEL, MAX_STEPS_PER_SUBTASK, CU_STEP_TIMEOUT

logger = logging.getLogger(__name__)


async def run_computer_use_loop(
    client: genai.Client,
    browser: BrowserController,
    task: str,
    model: str = NAVIGATOR_MODEL,
    max_steps: int = MAX_STEPS_PER_SUBTASK,
    on_step: Callable[[dict], Awaitable[None]] | None = None,
) -> dict:
    """Execute a browser task using Gemini Computer Use.

    Returns dict with: success, result_text, screenshot_bytes, steps_taken, final_url, action_log
    """
    action_log: list[dict] = []
    steps_taken = 0

    # Take initial screenshot
    screenshot_bytes = await browser.screenshot()

    # Build initial contents
    contents: list[types.Content] = [
        types.Content(
            role="user",
            parts=[
                types.Part(text=task),
                types.Part.from_bytes(data=screenshot_bytes, mime_type="image/png"),
            ],
        )
    ]

    config = types.GenerateContentConfig(
        tools=[
            types.Tool(
                computer_use=types.ComputerUse(
                    environment=types.Environment.ENVIRONMENT_BROWSER,
                )
            )
        ],
    )

    try:
        for step in range(max_steps):
            # Call model with timeout
            logger.info(f"Step {step + 1}/{max_steps}: calling model ({model})...")
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=CU_STEP_TIMEOUT,
                )
            except asyncio.TimeoutError:
                logger.error(f"Step {step + 1}: model call timed out after {CU_STEP_TIMEOUT}s")
                return {
                    "success": steps_taken > 0,
                    "result_text": f"Model call timed out at step {step + 1} after {CU_STEP_TIMEOUT}s",
                    "screenshot_bytes": screenshot_bytes,
                    "steps_taken": steps_taken,
                    "final_url": await browser.get_url(),
                    "action_log": action_log,
                }
            except Exception as e:
                # Fallback model on first failure
                if model != NAVIGATOR_FALLBACK_MODEL and step == 0:
                    logger.warning(f"Primary model failed ({e}), falling back to {NAVIGATOR_FALLBACK_MODEL}")
                    model = NAVIGATOR_FALLBACK_MODEL
                    try:
                        response = await asyncio.wait_for(
                            client.aio.models.generate_content(
                                model=model,
                                contents=contents,
                                config=config,
                            ),
                            timeout=CU_STEP_TIMEOUT,
                        )
                    except asyncio.TimeoutError:
                        logger.error(f"Step {step + 1}: fallback model timed out after {CU_STEP_TIMEOUT}s")
                        return {
                            "success": False,
                            "result_text": f"Fallback model timed out at step {step + 1}",
                            "screenshot_bytes": screenshot_bytes,
                            "steps_taken": steps_taken,
                            "final_url": await browser.get_url(),
                            "action_log": action_log,
                        }
                else:
                    raise

            logger.info(f"Step {step + 1}: model returned")

            # Check for empty/blocked response
            if not response.candidates:
                logger.warning(f"Step {step + 1}: model returned no candidates (safety filter?)")
                return {
                    "success": steps_taken > 0,
                    "result_text": f"Model returned no candidates at step {step + 1} (possibly blocked by safety filter)",
                    "screenshot_bytes": screenshot_bytes,
                    "steps_taken": steps_taken,
                    "final_url": await browser.get_url(),
                    "action_log": action_log,
                }

            candidate = response.candidates[0]

            # Check for function calls
            has_function_call = False
            for part in candidate.content.parts:
                if part.function_call:
                    has_function_call = True
                    action_name = part.function_call.name
                    action_args = dict(part.function_call.args) if part.function_call.args else {}

                    logger.info(f"Step {step + 1}: executing {action_name}({action_args})")

                    # Execute action in browser
                    await browser.execute_action(action_name, action_args)
                    steps_taken += 1

                    # Take new screenshot
                    new_screenshot = await browser.screenshot()
                    current_url = await browser.get_url()

                    # Build step data for UI streaming
                    step_data = {
                        "action": action_name,
                        "args": action_args,
                        "screenshot_b64": base64.b64encode(new_screenshot).decode(),
                        "step_num": steps_taken,
                        "url": current_url,
                    }
                    action_log.append(step_data)

                    if on_step:
                        await on_step(step_data)

                    # Build function response with new screenshot
                    # Append assistant turn then user turn with function response
                    contents.append(candidate.content)
                    contents.append(
                        types.Content(
                            role="user",
                            parts=[
                                types.Part(
                                    function_response=types.FunctionResponse(
                                        name=action_name,
                                        response={"status": "ok", "url": current_url},
                                    )
                                ),
                                types.Part.from_bytes(
                                    data=new_screenshot, mime_type="image/png"
                                ),
                            ],
                        )
                    )

                    screenshot_bytes = new_screenshot
                    break  # Process one function call at a time

            if not has_function_call:
                # Model is done — extract any text response
                logger.info(f"Step {step + 1}: model returned no function call — task complete")
                result_text = ""
                for part in candidate.content.parts:
                    if part.text:
                        result_text += part.text
                return {
                    "success": True,
                    "result_text": result_text,
                    "screenshot_bytes": screenshot_bytes,
                    "steps_taken": steps_taken,
                    "final_url": await browser.get_url(),
                    "action_log": action_log,
                }

        # Max steps reached
        logger.warning(f"Max steps ({max_steps}) reached after {steps_taken} actions")
        return {
            "success": True,
            "result_text": f"Completed {steps_taken} steps (max reached)",
            "screenshot_bytes": screenshot_bytes,
            "steps_taken": steps_taken,
            "final_url": await browser.get_url(),
            "action_log": action_log,
        }

    except Exception as e:
        logger.exception("Computer Use loop error")
        return {
            "success": False,
            "result_text": f"Error: {e}",
            "screenshot_bytes": screenshot_bytes,
            "steps_taken": steps_taken,
            "final_url": await browser.get_url(),
            "action_log": action_log,
        }
