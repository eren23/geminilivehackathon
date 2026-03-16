"""Navigator agent: executes browser subtasks via Computer Use."""

from __future__ import annotations

import base64
import logging
from typing import AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.genai import types

from src.browser.computer_use import run_computer_use_loop
from src.config import MAX_STEPS_PER_SUBTASK
from src.server.context import get_context

logger = logging.getLogger(__name__)


class NavigatorAgent(BaseAgent):
    """Executes browser subtasks directly via Computer Use loop."""

    model_config = {"arbitrary_types_allowed": True}

    def __init__(self):
        super().__init__(name="navigator")

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        task = ctx.session.state.get("current_subtask_action", "")
        goal = ctx.session.state.get("goal", "")
        success_criteria = ctx.session.state.get("current_success_criteria", "")
        dom_snapshot = ctx.session.state.get("dom_snapshot", "")

        enriched_task = (
            f"Overall goal: {goal}\n\n"
            f"Current subtask: {task}\n\n"
            f"Success criteria: {success_criteria}\n\n"
            f"Current page structure:\n{dom_snapshot}\n\n"
            f"Execute the current subtask. Use the page structure to identify the correct elements. "
            f"Stay focused on the overall goal — do not deviate from the intended values."
        )
        logger.info(f"Navigator executing: {task!r}")

        ctx_data = get_context(ctx.session.state["_ctx_key"])
        browser = ctx_data["browser"]
        client = ctx_data["genai_client"]
        event_queue = ctx_data.get("event_queue")

        async def on_step(step_data: dict) -> None:
            if event_queue:
                await event_queue.put({"type": "action_executed", "data": step_data})

        result = await run_computer_use_loop(
            client=client,
            browser=browser,
            task=enriched_task,
            max_steps=MAX_STEPS_PER_SUBTASK,
            on_step=on_step,
        )

        logger.info(f"Navigator done: success={result['success']}, steps={result['steps_taken']}")

        # Store results for verifier
        ctx.session.state["last_screenshot"] = base64.b64encode(
            result["screenshot_bytes"]
        ).decode()
        ctx.session.state["last_url"] = result["final_url"]
        ctx.session.state["nav_result"] = {
            "success": result["success"],
            "steps": result["steps_taken"],
            "url": result["final_url"],
            "text": result["result_text"],
        }

        yield Event(
            author=self.name,
            content=types.Content(
                role="model",
                parts=[types.Part(text=f"Navigation complete: success={result['success']}, steps={result['steps_taken']}")],
            ),
        )


navigator_agent = NavigatorAgent()
