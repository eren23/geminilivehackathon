"""Error recovery agent: analyzes failures and suggests modified strategies."""

from __future__ import annotations

import base64
import logging
from typing import AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.genai import types

from src.agents.model_utils import call_model_with_tool
from src.config import RECOVERY_MODEL, MODEL_CALL_TIMEOUT
from src.server.context import get_context

logger = logging.getLogger(__name__)

RECOVERY_FUNCTION = {
    "name": "suggest_recovery",
    "description": "Suggest a modified approach to complete the failed subtask.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "modified_action": {"type": "STRING", "description": "Rewritten subtask instruction for the navigator"},
            "reasoning": {"type": "STRING", "description": "Why this new approach should work"},
            "alternative_approach": {"type": "BOOLEAN", "description": "True if fundamentally different from original"},
        },
        "required": ["modified_action", "reasoning", "alternative_approach"],
    },
}

RECOVERY_PROMPT = """You are an error recovery specialist for browser automation.

A subtask has FAILED verification. Analyze what went wrong and suggest a modified approach.

You also see a screenshot showing the current state of the page after the failed action.

ORIGINAL USER GOAL: {goal}
Failed subtask: {failed_action}
Failure reason: {failure_reason}
Previous attempts: {error_history}
Current page DOM: {dom_snapshot}

CRITICAL: Your modified action MUST stay faithful to the original goal. Do NOT substitute different values, cities, names, or destinations. If the goal says "Istanbul", your recovery must use "Istanbul" — never guess a different value.

Consider:
1. Was the element not found? → Suggest scrolling, waiting, or alternative selector
2. Was the wrong element clicked? → Suggest more precise targeting using DOM labels
3. Did the page change unexpectedly? → Suggest navigating back or adapting to new state
4. Is there a completely different approach to achieve the same goal?
5. Did the page already auto-complete the action (common in SPAs)? → The subtask may already be done

Call suggest_recovery with your analysis."""


class ErrorRecoveryAgent(BaseAgent):
    """Analyzes failures and suggests recovery strategies."""

    model_config = {"arbitrary_types_allowed": True}

    def __init__(self):
        super().__init__(name="error_recovery")

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        failed_action = ctx.session.state.get("failed_action", "")
        failure_reason = ctx.session.state.get("failure_reason", "")
        error_history = ctx.session.state.get("error_history", "[]")
        dom_snapshot = ctx.session.state.get("dom_snapshot", "")

        screenshot_b64 = ctx.session.state.get("last_screenshot", "")

        goal = ctx.session.state.get("goal", "")

        prompt = RECOVERY_PROMPT.format(
            goal=goal,
            failed_action=failed_action,
            failure_reason=failure_reason,
            error_history=error_history,
            dom_snapshot=dom_snapshot,
        )
        parts = [types.Part(text=prompt)]
        if screenshot_b64:
            screenshot_bytes = base64.b64decode(screenshot_b64)
            parts.append(types.Part.from_bytes(data=screenshot_bytes, mime_type="image/png"))
        contents = [types.Content(role="user", parts=parts)]

        ctx_data = get_context(ctx.session.state["_ctx_key"])
        client = ctx_data["genai_client"]

        result = await call_model_with_tool(
            client=client,
            model=RECOVERY_MODEL,
            contents=contents,
            function_declaration=RECOVERY_FUNCTION,
            timeout=MODEL_CALL_TIMEOUT,
        )

        if result["success"] and result["function_call"]:
            args = result["function_call"]["args"]
            recovery = {
                "modified_action": str(args.get("modified_action", failed_action)),
                "reasoning": str(args.get("reasoning", "")),
                "alternative_approach": bool(args.get("alternative_approach", False)),
            }
        else:
            logger.warning(f"ErrorRecovery: no function_call returned: {result.get('error', result.get('text', ''))}")
            recovery = {
                "modified_action": failed_action,
                "reasoning": f"Recovery failed: {result.get('error', 'no function_call')}",
                "alternative_approach": False,
            }

        ctx.session.state["recovery_strategy"] = recovery
        logger.info(f"Recovery strategy: {recovery['modified_action']}")

        yield Event(
            author=self.name,
            content=types.Content(
                role="model",
                parts=[types.Part(text=f"Recovery strategy: {recovery['modified_action']}")],
            ),
        )


error_recovery_agent = ErrorRecoveryAgent()
