"""Verifier agent: checks if a subtask was completed successfully."""

from __future__ import annotations

import base64
import logging
from typing import AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.genai import types

from src.agents.model_utils import call_model_with_tool
from src.config import VERIFIER_MODEL, MODEL_CALL_TIMEOUT
from src.server.context import get_context

logger = logging.getLogger(__name__)

VERIFICATION_FUNCTION = {
    "name": "report_verification",
    "description": "Report whether the success criteria has been met based on the screenshot.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "verified": {"type": "BOOLEAN", "description": "True if criteria is clearly met"},
            "confidence": {"type": "NUMBER", "description": "Confidence score from 0.0 to 1.0"},
            "reason": {"type": "STRING", "description": "Brief explanation of what you see"},
        },
        "required": ["verified", "confidence", "reason"],
    },
}


class VerifierAgent(BaseAgent):
    """Verifies subtask completion via screenshot analysis."""

    model_config = {"arbitrary_types_allowed": True}

    def __init__(self):
        super().__init__(name="verifier")

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        criteria = ctx.session.state.get("current_success_criteria", "")
        screenshot_b64 = ctx.session.state.get("last_screenshot", "")
        dom_snapshot = ctx.session.state.get("dom_snapshot", "")
        goal = ctx.session.state.get("goal", "")
        action = ctx.session.state.get("current_subtask_action", "")

        prompt = f"""You are a visual verification agent. Look at the screenshot and the DOM structure to determine if the success criteria is met.

Overall goal: {goal}
Action taken: {action}
Success criteria: {criteria}

Current page DOM structure:
{dom_snapshot}

Be strict: the page must clearly show the expected state. Use both the screenshot and DOM to verify.
Verify the SPECIFIC elements mentioned in the success criteria — don't just check if values appear anywhere on the page.
Call report_verification with your assessment."""

        parts = [types.Part(text=prompt)]
        if screenshot_b64:
            screenshot_bytes = base64.b64decode(screenshot_b64)
            parts.append(types.Part.from_bytes(data=screenshot_bytes, mime_type="image/png"))

        contents = [types.Content(role="user", parts=parts)]

        ctx_data = get_context(ctx.session.state["_ctx_key"])
        client = ctx_data["genai_client"]

        result = await call_model_with_tool(
            client=client,
            model=VERIFIER_MODEL,
            contents=contents,
            function_declaration=VERIFICATION_FUNCTION,
            timeout=MODEL_CALL_TIMEOUT,
        )

        if result["success"] and result["function_call"]:
            args = result["function_call"]["args"]
            verification = {
                "verified": bool(args.get("verified", False)),
                "confidence": float(args.get("confidence", 0.0)),
                "reason": str(args.get("reason", "")),
            }
        else:
            logger.warning(f"Verifier: no function_call returned: {result.get('error', result.get('text', ''))}")
            verification = {
                "verified": False,
                "confidence": 0.0,
                "reason": f"Verification failed: {result.get('error', 'no function_call')}",
            }

        ctx.session.state["verification"] = verification
        status = "PASS" if verification["verified"] else "FAIL"
        logger.info(f"Verification: {status} ({verification['confidence']:.0%}): {verification['reason']}")

        yield Event(
            author=self.name,
            content=types.Content(
                role="model",
                parts=[types.Part(text=f"{status} ({verification['confidence']:.0%}): {verification['reason']}")],
            ),
        )


verifier_agent = VerifierAgent()
