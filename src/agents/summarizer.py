"""Summarizer agent: produces final task summary for the user."""

from __future__ import annotations

import logging
from typing import AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.genai import types

from src.agents.model_utils import call_model_with_tool
from src.config import SUMMARIZER_MODEL, MODEL_CALL_TIMEOUT
from src.server.context import get_context

logger = logging.getLogger(__name__)

SUMMARY_FUNCTION = {
    "name": "deliver_summary",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "headline": {
                "type": "STRING",
                "description": "One-sentence answer to the user's goal (e.g. 'The cheapest flight is $129 on Turkish Airlines, departing March 20')",
            },
            "detail": {
                "type": "STRING",
                "description": "2-3 sentence summary with key info found",
            },
        },
        "required": ["headline", "detail"],
    },
}

SUMMARIZER_PROMPT = """Summarize the completed browser automation task.

Goal: {goal}
Completed subtasks: {completed_subtasks}
Final page URL: {final_url}

Call deliver_summary with:
- headline: A single sentence directly answering the user's goal with specific data (prices, names, dates). This is what the user sees first.
- detail: 2-3 sentences with additional context or caveats."""


class SummarizerAgent(BaseAgent):
    """Produces final task summary via a single model call."""

    model_config = {"arbitrary_types_allowed": True}

    def __init__(self):
        super().__init__(name="summarizer")

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        goal = ctx.session.state.get("goal", "")
        completed_subtasks = ctx.session.state.get("completed_subtasks", "[]")
        final_url = ctx.session.state.get("final_url", "")

        prompt = SUMMARIZER_PROMPT.format(
            goal=goal,
            completed_subtasks=completed_subtasks,
            final_url=final_url,
        )
        contents = [types.Content(role="user", parts=[types.Part(text=prompt)])]

        ctx_data = get_context(ctx.session.state["_ctx_key"])
        client = ctx_data["genai_client"]

        result = await call_model_with_tool(
            client=client,
            model=SUMMARIZER_MODEL,
            contents=contents,
            function_declaration=SUMMARY_FUNCTION,
            timeout=MODEL_CALL_TIMEOUT,
        )

        if result["success"] and result["function_call"]:
            args = result["function_call"]["args"]
            headline = args.get("headline", "Task completed")
            detail = args.get("detail", "")
        else:
            headline = "Task completed"
            detail = result.get("text") or f"Summary unavailable: {result.get('error', 'unknown')}"

        ctx.session.state["summary"] = detail
        ctx.session.state["summary_headline"] = headline
        summary_text = f"{headline}\n\n{detail}" if detail else headline
        logger.info(f"Summary generated: headline={headline!r} ({len(detail)} chars detail)")

        yield Event(
            author=self.name,
            content=types.Content(
                role="model",
                parts=[types.Part(text=summary_text)],
            ),
        )


summarizer_agent = SummarizerAgent()
