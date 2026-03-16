"""Playwright browser controller for WebWeaver."""

from __future__ import annotations

import asyncio
import logging

from playwright.async_api import async_playwright, Browser, BrowserContext, Page

from src.config import VIEWPORT_WIDTH, VIEWPORT_HEIGHT

logger = logging.getLogger(__name__)


class BrowserController:
    def __init__(
        self,
        headless: bool = True,
        viewport_width: int = VIEWPORT_WIDTH,
        viewport_height: int = VIEWPORT_HEIGHT,
    ):
        self.headless = headless
        self.viewport_width = viewport_width
        self.viewport_height = viewport_height
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    async def launch(self) -> None:
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.headless,
            args=["--disable-dev-shm-usage", "--no-sandbox"],
        )
        self._context = await self._browser.new_context(
            viewport={"width": self.viewport_width, "height": self.viewport_height},
        )
        self._page = await self._context.new_page()

    async def close(self) -> None:
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    @property
    def page(self) -> Page:
        assert self._page is not None, "Browser not launched"
        return self._page

    async def screenshot(self) -> bytes:
        return await self.page.screenshot(type="png")

    async def get_url(self) -> str:
        return self.page.url

    async def get_title(self) -> str:
        return await self.page.title()

    async def get_accessibility_tree(self, retries: int = 3, settle_ms: int = 500) -> dict | None:
        """Get accessibility tree via CDP with retry + wait for page readiness."""
        for attempt in range(1, retries + 1):
            try:
                try:
                    await self.page.wait_for_load_state("domcontentloaded", timeout=2000)
                except TimeoutError:
                    logger.warning("wait_for_load_state('domcontentloaded') timed out on attempt %d", attempt)

                # Use CDP to get the accessibility tree
                # (page.accessibility.snapshot() was removed in newer Playwright)
                cdp = await self.page.context.new_cdp_session(self.page)
                try:
                    result = await cdp.send("Accessibility.getFullAXTree")
                finally:
                    await cdp.detach()

                nodes = result.get("nodes", [])
                snapshot = self._cdp_nodes_to_tree(nodes) if nodes else None

                if snapshot is None or not snapshot.get("children"):
                    logger.warning(
                        "Accessibility tree empty on attempt %d/%d (url=%s)",
                        attempt, retries, self.page.url,
                    )
                    await asyncio.sleep(settle_ms / 1000)
                    settle_ms += 500
                    continue

                logger.info("Accessibility tree captured (%d children) on attempt %d", len(snapshot.get("children", [])), attempt)
                return snapshot

            except Exception:
                logger.exception("Accessibility snapshot failed on attempt %d/%d", attempt, retries)
                await asyncio.sleep(settle_ms / 1000)
                settle_ms += 500

        logger.error("Accessibility tree unavailable after %d retries (url=%s)", retries, self.page.url)
        return None

    # Non-semantic roles to flatten (promote children, like the old
    # page.accessibility.snapshot() did automatically). Only flattened
    # when the node has no name — named nodes are always kept.
    _FLATTEN_ROLES = frozenset({
        "generic", "none", "presentation", "paragraph",
        "StaticText", "LineBreak", "InlineTextBox",
    })

    @staticmethod
    def _cdp_nodes_to_tree(nodes: list[dict]) -> dict | None:
        """Convert CDP Accessibility.getFullAXTree flat node list to nested dict."""
        if not nodes:
            return None

        # Build lookup: nodeId -> processed entry
        by_id: dict[str, dict] = {}
        for n in nodes:
            nid = n.get("nodeId", "")
            ignored = n.get("ignored", False)
            child_ids = n.get("childIds", [])

            if ignored:
                by_id[nid] = {"_ignored": True, "_childIds": child_ids}
                continue

            role_raw = n.get("role", {})
            role = role_raw.get("value", "") if isinstance(role_raw, dict) else str(role_raw)

            name_raw = n.get("name", {})
            name = name_raw.get("value", "") if isinstance(name_raw, dict) else str(name_raw)

            value_raw = n.get("value", {})
            value = value_raw.get("value", "") if isinstance(value_raw, dict) else str(value_raw)

            entry: dict = {"role": role, "_childIds": child_ids}
            if name:
                entry["name"] = name
            if value:
                entry["value"] = value
            by_id[nid] = entry

        def _should_flatten(node: dict) -> bool:
            """Whether to skip a node and promote its children."""
            if node.get("_ignored"):
                return True
            # Flatten non-semantic roles that have no name
            role = node.get("role", "")
            if role in BrowserController._FLATTEN_ROLES and not node.get("name"):
                return True
            return False

        def resolve_children(nid: str) -> list[str]:
            """Get effective child IDs, flattening ignored and non-semantic nodes."""
            node = by_id.get(nid)
            if node is None:
                return []
            result = []
            for cid in node.get("_childIds", []):
                child = by_id.get(cid)
                if child is None:
                    continue
                if _should_flatten(child):
                    result.extend(resolve_children(cid))
                else:
                    result.append(cid)
            return result

        def build(nid: str) -> dict | None:
            node = by_id.get(nid)
            if node is None or node.get("_ignored"):
                return None
            result = {k: v for k, v in node.items() if not k.startswith("_")}
            children = []
            for cid in resolve_children(nid):
                child = build(cid)
                if child:
                    children.append(child)
            if children:
                result["children"] = children
            return result

        root_id = nodes[0].get("nodeId", "")
        return build(root_id)

    async def wait_for_stable(self, timeout_ms: int = 5000) -> None:
        """Wait for page to settle after a navigation or interaction."""
        try:
            await self.page.wait_for_load_state("networkidle", timeout=timeout_ms)
        except TimeoutError:
            logger.debug("networkidle not reached within %dms (SPA likely), continuing", timeout_ms)
        await asyncio.sleep(0.2)

    def denormalize(self, x: int, y: int) -> tuple[int, int]:
        """Convert 0-999 normalized coordinates to actual viewport pixels."""
        return (
            int(x / 999 * self.viewport_width),
            int(y / 999 * self.viewport_height),
        )

    async def execute_action(self, name: str, args: dict) -> dict:
        """Dispatch Computer Use actions to Playwright calls."""
        result = {"action": name, "args": args}

        if name == "click_at":
            dx, dy = self.denormalize(args["x"], args["y"])
            await self.page.mouse.click(dx, dy)

        elif name == "type_text_at":
            dx, dy = self.denormalize(args["x"], args["y"])
            await self.page.mouse.click(dx, dy)
            # Select all existing text then type
            await self.page.keyboard.press("Control+a")
            await self.page.keyboard.type(args["text"], delay=30)
            if args.get("press_enter"):
                await self.page.keyboard.press("Enter")

        elif name == "scroll_document":
            direction = args.get("direction", "down")
            amount = 500 if direction == "down" else -500
            await self.page.mouse.wheel(0, amount)

        elif name == "scroll_at":
            dx, dy = self.denormalize(args["x"], args["y"])
            await self.page.mouse.move(dx, dy)
            direction = args.get("direction", "down")
            magnitude = args.get("magnitude", 500)
            amount = magnitude if direction == "down" else -magnitude
            await self.page.mouse.wheel(0, amount)

        elif name == "navigate":
            await self.page.goto(args["url"], wait_until="domcontentloaded", timeout=15000)

        elif name == "key_combination":
            keys = args["keys"]
            await self.page.keyboard.press(keys)

        elif name == "go_back":
            await self.page.go_back(wait_until="domcontentloaded", timeout=10000)

        elif name == "go_forward":
            await self.page.go_forward(wait_until="domcontentloaded", timeout=10000)

        elif name == "hover_at":
            dx, dy = self.denormalize(args["x"], args["y"])
            await self.page.mouse.move(dx, dy)

        elif name == "wait_5_seconds":
            await asyncio.sleep(5)

        elif name == "drag_and_drop":
            sx, sy = self.denormalize(args["start_x"], args["start_y"])
            ex, ey = self.denormalize(args["end_x"], args["end_y"])
            await self.page.mouse.move(sx, sy)
            await self.page.mouse.down()
            await self.page.mouse.move(ex, ey, steps=10)
            await self.page.mouse.up()

        elif name == "open_web_browser":
            pass  # Browser already open via Playwright

        else:
            result["error"] = f"Unknown action: {name}"
            return result

        # Action-aware page settle
        if name in ("navigate", "click_at", "go_back", "go_forward"):
            await self.wait_for_stable(timeout_ms=5000)
        elif name == "type_text_at" and args.get("press_enter"):
            await self.wait_for_stable(timeout_ms=5000)
        else:
            await asyncio.sleep(0.3)

        result["success"] = True
        return result
