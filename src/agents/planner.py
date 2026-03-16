"""Planner agent: decomposes user goal into browser subtasks."""

from __future__ import annotations

import base64
import logging
from typing import AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.genai import types

from src.agents.model_utils import call_model_with_tool
from src.config import PLANNER_MODEL, MODEL_CALL_TIMEOUT
from src.server.context import get_context

logger = logging.getLogger(__name__)

PLAN_FUNCTION = {
    "name": "create_plan",
    "description": "Create a structured plan of browser subtasks to achieve the user's goal.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "subtasks": {
                "type": "ARRAY",
                "description": "List of sequential browser subtasks",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "id": {"type": "STRING", "description": "Step ID like 'step_1', 'step_2'"},
                        "action": {"type": "STRING", "description": "Specific browser instruction"},
                        "success_criteria": {"type": "STRING", "description": "What the page should look like after"},
                        "depends_on": {
                            "type": "ARRAY",
                            "description": "List of step IDs this depends on",
                            "items": {"type": "STRING"},
                        },
                    },
                    "required": ["id", "action", "success_criteria", "depends_on"],
                },
            },
        },
        "required": ["subtasks"],
    },
}

PLANNER_PROMPT = """You are a browser automation planner with structural page understanding.

You receive:
- A user's goal
- The current page's semantic DOM tree (structural map showing interactive elements)
- A screenshot of the current page state

Decompose the goal into 3-8 sequential, atomic browser subtasks.

Each subtask must be:
- Self-contained (one focused browser interaction)
- Specific ("Type 'Berlin' into the departure city field", not "Fill the form")
- Verifiable (observable visual outcome)
- Ordered with depends_on for any dependencies

IMPORTANT SPA/Modern Web Rules:
- Many sites (Google Flights, Booking.com, etc.) auto-submit when fields are filled — do NOT add a separate "Click Search" step unless the DOM clearly shows search hasn't happened yet.
- If a combobox requires selecting from a dropdown, include "and select the matching suggestion" in the same subtask.
- Check the screenshot for loading states, overlays, or cookie banners that need dismissing first.
- Do NOT create subtasks for actions the page has already completed.
- Prefer fewer, more robust subtasks over many fragile ones.
- Reference specific DOM element roles and names when describing which element to interact with (e.g., "Type into the combobox labeled 'Where to?'" rather than "Type into the destination field")
- For combobox/dropdown fields, ALWAYS include "wait for suggestions to appear and select the matching option" in the same subtask
- After filling form fields, verify the field still shows the correct value before proceeding to the next subtask

The DOM tree shows you WHAT elements exist on the page. The screenshot shows you the VISUAL state. Use both to create precise subtasks that reference actual UI elements.

Call create_plan with your subtask list. Each subtask is a dict with:
- id: string like "step_1", "step_2", etc.
- action: specific browser instruction
- success_criteria: what the page should look like after
- depends_on: list of step IDs this depends on (empty list if none)

Current page DOM tree:
{dom_snapshot}

User's goal:
{goal}"""


class PlannerAgent(BaseAgent):
    """Decomposes user goal into browser subtasks via a single model call."""

    model_config = {"arbitrary_types_allowed": True}

    def __init__(self):
        super().__init__(name="planner")

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        goal = ctx.session.state.get("goal", "")
        dom_snapshot = ctx.session.state.get("dom_snapshot", "")
        screenshot_b64 = ctx.session.state.get("last_screenshot", "")

        prompt = PLANNER_PROMPT.format(goal=goal, dom_snapshot=dom_snapshot)
        parts = [types.Part(text=prompt)]
        if screenshot_b64:
            screenshot_bytes = base64.b64decode(screenshot_b64)
            parts.append(types.Part.from_bytes(data=screenshot_bytes, mime_type="image/png"))
        contents = [types.Content(role="user", parts=parts)]

        ctx_data = get_context(ctx.session.state["_ctx_key"])
        client = ctx_data["genai_client"]

        result = await call_model_with_tool(
            client=client,
            model=PLANNER_MODEL,
            contents=contents,
            function_declaration=PLAN_FUNCTION,
            timeout=MODEL_CALL_TIMEOUT,
        )

        if result["success"] and result["function_call"]:
            args = result["function_call"]["args"]
            subtasks = args.get("subtasks", [])
        else:
            logger.warning(f"Planner: no function_call returned: {result.get('error', result.get('text', ''))}")
            subtasks = []

        plan = {
            "goal": goal,
            "subtasks": subtasks,
            "dom_snapshot": dom_snapshot,
        }
        ctx.session.state["plan"] = plan
        logger.info(f"Planner created plan with {len(subtasks)} subtasks")

        yield Event(
            author=self.name,
            content=types.Content(
                role="model",
                parts=[types.Part(text=f"Plan created with {len(subtasks)} subtasks")],
            ),
        )


planner_agent = PlannerAgent()
