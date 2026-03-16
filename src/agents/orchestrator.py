"""Orchestrator: custom BaseAgent that sequences the full WebWeaver pipeline."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types

from src.agents.planner import planner_agent
from src.agents.navigator import navigator_agent
from src.agents.verifier import verifier_agent
from src.agents.error_recovery import error_recovery_agent
from src.agents.summarizer import summarizer_agent
from src.browser.dom_compressor import get_compressed_dom, get_compressed_dom_full
from src.config import VERIFICATION_THRESHOLD, MAX_RETRIES, SUB_AGENT_TIMEOUT, NAV_AGENT_TIMEOUT
from src.server.context import get_context

logger = logging.getLogger(__name__)


def _extract_text(events: list) -> str:
    """Extract user text from the last event."""
    for event in reversed(events):
        if event.content and event.content.role == "user":
            for part in event.content.parts:
                if part.text:
                    return part.text
    return ""


class WebWeaverOrchestrator(BaseAgent):
    """Root agent: Plan → Execute(loop per subtask) → Summarize"""

    model_config = {"arbitrary_types_allowed": True}

    def __init__(self):
        super().__init__(
            name="webweaver",
            sub_agents=[
                planner_agent,
                navigator_agent,
                verifier_agent,
                error_recovery_agent,
                summarizer_agent,
            ],
        )

    def _make_event(self, event_type: str, data: str) -> Event:
        """Create an Event for streaming to the UI."""
        return Event(
            author=self.name,
            content=types.Content(
                role="model",
                parts=[types.Part(text=json.dumps({"type": event_type, "data": data}))],
            ),
            actions=EventActions(state_delta={"last_event_type": event_type}),
        )

    async def _collect_events(self, agent, ctx, timeout=SUB_AGENT_TIMEOUT) -> list[Event]:
        """Run a sub-agent and collect events, with timeout protection."""
        events = []
        try:
            async with asyncio.timeout(timeout):
                async for event in agent.run_async(ctx):
                    events.append(event)
        except TimeoutError:
            logger.error(f"Sub-agent '{agent.name}' timed out after {timeout}s")
            events.append(self._make_event(
                "error",
                json.dumps({"agent": agent.name, "error": f"Timed out after {timeout}s"}),
            ))
        except Exception as e:
            logger.exception(f"Sub-agent '{agent.name}' raised an exception")
            events.append(self._make_event(
                "error",
                json.dumps({"agent": agent.name, "error": str(e)}),
            ))
        return events

    async def _run_sub_agent(self, agent, ctx, timeout=SUB_AGENT_TIMEOUT):
        """Run a sub-agent with timeout, yielding events."""
        logger.info(f">>> Starting sub-agent: {agent.name}")
        events = await self._collect_events(agent, ctx, timeout)
        for event in events:
            yield event
        logger.info(f"<<< Finished sub-agent: {agent.name} ({len(events)} events)")

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        # Extract goal from the last user message
        goal = _extract_text(ctx.session.events)
        ctx.session.state["goal"] = goal
        logger.info(f"Pipeline started — goal: {goal!r}")

        ctx_data = get_context(ctx.session.id)
        browser = ctx_data["browser"]

        # --- Phase 1: Compress DOM + Plan ---
        logger.info("Phase 1: Compressing DOM + Planning")
        yield self._make_event("thinking", "Analyzing page structure...")

        dom_tree, dom_text = await get_compressed_dom_full(browser)
        ctx.session.state["dom_snapshot"] = dom_text
        yield self._make_event("dom_snapshot", json.dumps({
            "tree": dom_tree,
            "text": dom_text,
            "source": "planning",
            "subtask_index": None,
            "timestamp": time.time(),
        }))

        yield self._make_event("thinking", "Decomposing goal into subtasks...")

        logger.info("Calling planner agent...")
        async for event in self._run_sub_agent(planner_agent, ctx):
            yield event
        logger.info("Planner agent done")

        plan = ctx.session.state.get("plan", {})
        subtasks = plan.get("subtasks", [])
        logger.info(f"Plan created with {len(subtasks)} subtasks")
        yield self._make_event("plan_created", json.dumps(plan))

        # --- Phase 2: Execute each subtask ---
        for i, subtask in enumerate(subtasks):
            logger.info(f"Phase 2: Subtask {i+1}/{len(subtasks)} — {subtask.get('action', '?')}")
            subtask["status"] = "running"
            ctx.session.state["current_subtask"] = subtask
            ctx.session.state["current_subtask_action"] = subtask["action"]

            yield self._make_event(
                "subtask_started",
                json.dumps({"index": i, "action": subtask["action"]}),
            )

            # Set success criteria BEFORE navigator so it can self-validate
            ctx.session.state["current_success_criteria"] = subtask["success_criteria"]

            # Navigate (uses longer timeout for multi-step CU loops)
            logger.info(f"Subtask {i+1}: calling navigator...")
            async for event in self._run_sub_agent(navigator_agent, ctx, timeout=NAV_AGENT_TIMEOUT):
                yield event
            logger.info(f"Subtask {i+1}: navigator done")

            # Capture DOM FIRST, then run verifier with fresh DOM
            dom_tree, dom_text = await get_compressed_dom_full(browser)
            ctx.session.state["dom_snapshot"] = dom_text

            yield self._make_event("dom_snapshot", json.dumps({
                "tree": dom_tree,
                "text": dom_text,
                "source": "post_navigation",
                "subtask_index": i,
                "timestamp": time.time(),
            }))

            # NOW run verifier — it will see current DOM + current screenshot
            logger.info(f"Subtask {i+1}: calling verifier...")
            verifier_events = await self._collect_events(verifier_agent, ctx)
            logger.info(f"Subtask {i+1}: verifier done")

            for event in verifier_events:
                yield event

            verification = ctx.session.state.get("verification", {})
            verified = verification.get("verified", False)
            confidence = verification.get("confidence", 0.0)
            reason = verification.get("reason", "unknown")
            logger.info(f"Subtask {i+1}: verified={verified}, confidence={confidence}, reason={reason}")

            if verified and confidence >= VERIFICATION_THRESHOLD:
                subtask["status"] = "completed"
                yield self._make_event(
                    "subtask_verified",
                    json.dumps({"index": i, "success": True, "reason": reason}),
                )
            else:
                # --- Intelligent Error Recovery ---
                error_history = subtask.get("error_history", [])
                error_history.append(reason)
                subtask["error_history"] = error_history

                max_retries = subtask.get("max_retries", MAX_RETRIES)
                for retry in range(max_retries):
                    logger.info(f"Subtask {i+1}: recovery attempt {retry+1}/{max_retries}")
                    yield self._make_event(
                        "recovery_started",
                        json.dumps({"index": i, "attempt": retry + 1}),
                    )

                    # Get fresh DOM for recovery analysis
                    dom_tree, dom_text = await get_compressed_dom_full(browser)
                    ctx.session.state["dom_snapshot"] = dom_text
                    yield self._make_event("dom_snapshot", json.dumps({
                        "tree": dom_tree,
                        "text": dom_text,
                        "source": "recovery",
                        "subtask_index": i,
                        "timestamp": time.time(),
                    }))
                    ctx.session.state["failed_action"] = subtask["action"]
                    ctx.session.state["failure_reason"] = reason
                    ctx.session.state["error_history"] = json.dumps(error_history)

                    # Error Recovery Agent
                    logger.info(f"Subtask {i+1}: calling error_recovery agent...")
                    async for event in self._run_sub_agent(error_recovery_agent, ctx):
                        yield event
                    logger.info(f"Subtask {i+1}: error_recovery agent done")

                    recovery = ctx.session.state.get("recovery_strategy", {})
                    yield self._make_event(
                        "recovery_strategy", json.dumps(recovery)
                    )

                    # Navigate with modified action
                    modified_action = recovery.get("modified_action", subtask["action"])
                    ctx.session.state["current_subtask_action"] = modified_action

                    logger.info(f"Subtask {i+1}: retrying navigator with modified action...")
                    async for event in self._run_sub_agent(navigator_agent, ctx, timeout=NAV_AGENT_TIMEOUT):
                        yield event
                    logger.info(f"Subtask {i+1}: retry navigator done")

                    # Capture DOM FIRST, then run verifier with fresh DOM (retry)
                    dom_tree, dom_text = await get_compressed_dom_full(browser)
                    ctx.session.state["dom_snapshot"] = dom_text

                    yield self._make_event("dom_snapshot", json.dumps({
                        "tree": dom_tree,
                        "text": dom_text,
                        "source": "post_retry",
                        "subtask_index": i,
                        "timestamp": time.time(),
                    }))

                    # NOW run verifier with fresh DOM (retry)
                    logger.info(f"Subtask {i+1}: calling verifier (retry)...")
                    verifier_events = await self._collect_events(verifier_agent, ctx)
                    logger.info(f"Subtask {i+1}: verifier (retry) done")

                    for event in verifier_events:
                        yield event

                    verification = ctx.session.state.get("verification", {})
                    verified = verification.get("verified", False)
                    confidence = verification.get("confidence", 0.0)
                    reason = verification.get("reason", "unknown")
                    logger.info(f"Subtask {i+1} retry {retry+1}: verified={verified}, confidence={confidence}")

                    if verified and confidence >= VERIFICATION_THRESHOLD:
                        subtask["status"] = "completed"
                        yield self._make_event(
                            "subtask_verified",
                            json.dumps({"index": i, "success": True, "reason": reason}),
                        )
                        break
                    else:
                        error_history.append(reason)

                if subtask["status"] != "completed":
                    subtask["status"] = "failed"
                    logger.warning(f"Subtask {i+1} failed after {max_retries} retries")
                    yield self._make_event(
                        "subtask_verified",
                        json.dumps({"index": i, "success": False, "reason": reason}),
                    )

        # --- Phase 3: Summarize ---
        logger.info("Phase 3: Summarizing results")
        completed = [s for s in subtasks if s.get("status") == "completed"]
        ctx.session.state["completed_subtasks"] = json.dumps(completed)
        ctx.session.state["final_url"] = await browser.get_url()

        async for event in self._run_sub_agent(summarizer_agent, ctx):
            yield event
        logger.info("Pipeline complete")


# Singleton
orchestrator = WebWeaverOrchestrator()
