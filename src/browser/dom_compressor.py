"""DOM compressor: accessibility tree → compact text for LLM planning."""

from __future__ import annotations

import logging

from src.browser.controller import BrowserController

logger = logging.getLogger(__name__)

SKIP_ROLES = frozenset({
    "generic", "presentation", "none", "paragraph",
    "StaticText", "LineBreak", "InlineTextBox",
})

MAX_DEPTH = 5
MAX_NAME_LEN = 80
MAX_VALUE_LEN = 40


async def get_compressed_dom(browser: BrowserController) -> str:
    """Full pipeline: get accessibility tree → prune → format as text."""
    raw_tree = await browser.get_accessibility_tree()
    if not raw_tree:
        logger.warning("get_compressed_dom: raw accessibility tree is None (url=%s)", await browser.get_url())
        return "(empty page)"
    pruned = prune_tree(raw_tree, max_depth=MAX_DEPTH, skip_roles=SKIP_ROLES)
    if not pruned:
        return "(no interactive elements)"
    return tree_to_text(pruned)


async def get_compressed_dom_full(browser: BrowserController) -> tuple[dict | None, str]:
    """Return both the pruned dict (for frontend) and text (for LLM agents)."""
    raw_tree = await browser.get_accessibility_tree()
    if not raw_tree:
        logger.warning("get_compressed_dom_full: raw accessibility tree is None (url=%s)", await browser.get_url())
        return None, "(empty page)"
    pruned = prune_tree(raw_tree, max_depth=MAX_DEPTH, skip_roles=SKIP_ROLES)
    if not pruned:
        return None, "(no interactive elements)"
    return pruned, tree_to_text(pruned)


def prune_tree(
    node: dict,
    max_depth: int,
    skip_roles: frozenset[str],
    depth: int = 0,
) -> dict | None:
    """Recursively prune accessibility tree to essential interactive elements."""
    if depth > max_depth:
        return None

    role = node.get("role", "")
    name = node.get("name", "")
    value = node.get("value", "")
    children = node.get("children", [])

    # Truncate long text
    if len(name) > MAX_NAME_LEN:
        name = name[:MAX_NAME_LEN] + "..."
    if isinstance(value, str) and len(value) > MAX_VALUE_LEN:
        value = value[:MAX_VALUE_LEN] + "..."

    # Recursively prune children
    pruned_children = []
    for child in children:
        pruned = prune_tree(child, max_depth, skip_roles, depth + 1)
        if pruned:
            pruned_children.append(pruned)

    # Skip roles we don't care about — but keep their children
    if role in skip_roles:
        if len(pruned_children) == 1:
            return pruned_children[0]
        if pruned_children:
            return {"role": "group", "name": "", "children": pruned_children}
        return None

    # Remove empty leaf containers
    if not name and not value and not pruned_children:
        return None

    result = {"role": role}
    if name:
        result["name"] = name
    if value:
        result["value"] = value
    if pruned_children:
        result["children"] = pruned_children

    return result


def tree_to_text(tree: dict, indent: int = 0) -> str:
    """Convert pruned tree to indented text for LLM consumption.

    Example output:
        [navigation] Main Navigation
          [link] Home
          [link] Flights
        [search] Flight Search
          [combobox] Where from? = "Berlin"
          [combobox] Where to?
          [button] Search
    """
    lines = []
    prefix = "  " * indent
    role = tree.get("role", "")
    name = tree.get("name", "")
    value = tree.get("value", "")

    # Build the line
    line = f"{prefix}[{role}]"
    if name:
        line += f" {name}"
    if value:
        line += f' = "{value}"'
    lines.append(line)

    for child in tree.get("children", []):
        lines.append(tree_to_text(child, indent + 1))

    return "\n".join(lines)
