"""
Record a polished demo video of WebWeaver's full pipeline UI.

Showcases: goal input, thinking log, A11y tree, subtask plan,
action timeline, screenshot updates, and the result banner.
So the demo video you are watching right now is a representation of the pipeline, but not the actual pipeline.

Usage:
    # Prerequisite: app running on localhost:8899
    docker compose up -d

    # Record the demo
    python scripts/record_demo.py

    # Output: ./demo-videos/*.webm
    # Optional: convert to mp4
    ffmpeg -i demo-videos/*.webm -c:v libx264 -crf 20 demo-videos/demo.mp4
"""

import base64
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

# --- Mock data ---

DEMO_TREE = {
    "role": "navigation",
    "name": "Main Nav",
    "children": [
        {"role": "heading", "name": "Flight Search"},
        {"role": "combobox", "name": "Where from?", "value": "Berlin"},
        {
            "role": "combobox",
            "name": "Where to?",
            "value": "Istanbul",
            "children": [
                {"role": "listitem", "name": "Istanbul (IST)"},
                {"role": "listitem", "name": "Istanbul (SAW)"},
            ],
        },
        {
            "role": "group",
            "name": "Dates",
            "children": [
                {"role": "textbox", "name": "Departure"},
                {"role": "textbox", "name": "Return"},
            ],
        },
        {
            "role": "group",
            "name": "Passengers",
            "children": [
                {"role": "spinbutton", "name": "Adults", "value": "2"},
                {"role": "checkbox", "name": "Direct flights only"},
            ],
        },
        {"role": "button", "name": "Search"},
        {"role": "link", "name": "Advanced options"},
        {
            "role": "dialog",
            "name": "Cookie consent",
            "children": [
                {"role": "button", "name": "Accept"},
                {"role": "button", "name": "Decline"},
            ],
        },
    ],
}

DEMO_TEXT = """navigation "Main Nav"
  heading "Flight Search"
  combobox "Where from?" = "Berlin"
  combobox "Where to?" = "Istanbul"
    listitem "Istanbul (IST)"
    listitem "Istanbul (SAW)"
  group "Dates"
    textbox "Departure"
    textbox "Return"
  group "Passengers"
    spinbutton "Adults" = "2"
    checkbox "Direct flights only"
  button "Search"
  link "Advanced options"
  dialog "Cookie consent"
    button "Accept"
    button "Decline"
"""

DEMO_SUBTASKS = [
    {"action": "Navigate to Google Flights"},
    {"action": "Enter departure city: Berlin"},
    {"action": "Enter destination: Istanbul"},
    {"action": "Find cheapest flight option"},
]

DEMO_HEADLINE = "The cheapest flight is $129 on Turkish Airlines, departing March 20 at 14:35"
DEMO_SUMMARY = (
    "Found round-trip flights from Berlin (BER) to Istanbul (IST). "
    "The cheapest option is Turkish Airlines TK1724 at $129, departing March 20 at 14:35 "
    "with a 1h layover in Ankara. Direct flights start at $189 on Pegasus Airlines."
)


SCREENSHOTS_DIR = Path(__file__).parent / "demo-screenshots"


def load_screenshot_b64(filename: str) -> str:
    """Load a pre-captured screenshot as base64."""
    path = SCREENSHOTS_DIR / filename
    return base64.b64encode(path.read_bytes()).decode()


def inject_event(page, event_type, data):
    """Inject a mock WebSocket event into the frontend's handleEvent."""
    page.evaluate("(evt) => handleEvent(evt)", {"type": event_type, "data": data})


def main():
    output_dir = Path("demo-videos")
    output_dir.mkdir(exist_ok=True)

    # Load real Google Flights screenshots captured from the browser
    landing_b64 = load_screenshot_b64("01-flights-landing.png")
    search_b64 = load_screenshot_b64("02-flights-berlin-entered.png")
    results_b64 = load_screenshot_b64("03-flights-results.png")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(output_dir),
            record_video_size={"width": 1280, "height": 720},
        )
        page = context.new_page()

        # --- Scene 1: Open app ---
        page.goto("http://localhost:8899")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2000)

        # --- Scene 2: Type a goal ---
        goal_input = page.locator("#goalInput")
        goal_input.click()
        goal_input.fill("")
        page.wait_for_timeout(500)
        goal_input.type(
            "Find the cheapest flight from Berlin to Istanbul", delay=60
        )
        page.wait_for_timeout(1500)

        # --- Scene 3: Inject thinking events ---
        inject_event(page, "thinking", {"message": "Analyzing goal and planning approach..."})
        page.wait_for_timeout(1000)

        # --- Scene 4: Inject DOM snapshot (A11y tree) ---
        inject_event(page, "dom_snapshot", {
            "tree": DEMO_TREE,
            "text": DEMO_TEXT,
            "source": "planning",
            "subtask_index": None,
            "timestamp": time.time(),
        })
        page.wait_for_timeout(1000)

        # --- Scene 5: Inject plan ---
        inject_event(page, "plan_created", {"subtasks": DEMO_SUBTASKS})
        page.wait_for_timeout(1500)

        # --- Scene 6: Execute subtask 0 ---
        inject_event(page, "subtask_started", {"index": 0, "action": "Navigate to Google Flights"})
        page.wait_for_timeout(800)
        inject_event(page, "action_executed", {
            "action": "navigate",
            "args": {"url": "https://www.google.com/travel/flights"},
            "url": "https://www.google.com/travel/flights",
            "screenshot_b64": landing_b64,
        })
        page.wait_for_timeout(800)
        inject_event(page, "subtask_verified", {"index": 0, "success": True, "reason": "Google Flights page loaded"})
        page.wait_for_timeout(1000)

        # --- Scene 7: Execute subtask 1 ---
        inject_event(page, "subtask_started", {"index": 1, "action": "Enter departure city: Berlin"})
        page.wait_for_timeout(600)
        inject_event(page, "action_executed", {
            "action": "type",
            "args": {"text": "Berlin", "element": "departure input"},
            "url": "https://www.google.com/travel/flights",
            "screenshot_b64": search_b64,
        })
        page.wait_for_timeout(600)
        inject_event(page, "subtask_verified", {"index": 1, "success": True, "reason": "Berlin entered as departure"})
        page.wait_for_timeout(800)

        # --- Scene 8: Execute subtask 2 ---
        inject_event(page, "subtask_started", {"index": 2, "action": "Enter destination: Istanbul"})
        page.wait_for_timeout(600)
        inject_event(page, "action_executed", {
            "action": "type",
            "args": {"text": "Istanbul", "element": "destination input"},
            "url": "https://www.google.com/travel/flights",
            "screenshot_b64": search_b64,
        })
        page.wait_for_timeout(600)

        # Inject updated tree after navigation
        inject_event(page, "dom_snapshot", {
            "tree": DEMO_TREE,
            "text": DEMO_TEXT,
            "source": "post_navigation",
            "subtask_index": 2,
            "timestamp": time.time(),
        })
        page.wait_for_timeout(400)

        inject_event(page, "subtask_verified", {"index": 2, "success": True, "reason": "Istanbul entered as destination"})
        page.wait_for_timeout(800)

        # --- Scene 9: Execute subtask 3 ---
        inject_event(page, "subtask_started", {"index": 3, "action": "Find cheapest flight option"})
        page.wait_for_timeout(600)
        inject_event(page, "action_executed", {
            "action": "click",
            "args": {"element": "Search button"},
            "url": "https://www.google.com/travel/flights/search",
            "screenshot_b64": results_b64,
        })
        page.wait_for_timeout(600)
        inject_event(page, "action_executed", {
            "action": "extract",
            "args": {"data": "flight prices"},
            "url": "https://www.google.com/travel/flights/search",
        })
        page.wait_for_timeout(600)
        inject_event(page, "subtask_verified", {"index": 3, "success": True, "reason": "Found cheapest flight: $129 Turkish Airlines"})
        page.wait_for_timeout(1000)

        # --- Scene 10: Task completed with result banner ---
        inject_event(page, "task_completed", {
            "headline": DEMO_HEADLINE,
            "summary": DEMO_SUMMARY,
        })
        page.wait_for_timeout(3000)

        # --- Scene 11: Quick look at A11y Tree tab ---
        page.locator('button[data-tab="tree"]').click()
        page.wait_for_timeout(2000)

        # Hover a few nodes
        page.locator(".tree-node-card.role-heading").first.hover()
        page.wait_for_timeout(600)
        page.locator(".tree-node-card.role-interactive", has_text="Search").hover()
        page.wait_for_timeout(600)
        page.locator(".tree-node-card.role-input", has_text="Where to?").hover()
        page.wait_for_timeout(600)

        # --- Scene 12: Back to browser tab, result banner still visible ---
        page.locator('button[data-tab="browser"]').click()
        page.wait_for_timeout(2500)

        # Close context to finalize video
        context.close()
        browser.close()

    # Find the generated video
    videos = list(output_dir.glob("*.webm"))
    if videos:
        latest = max(videos, key=lambda f: f.stat().st_mtime)
        print(f"Demo video saved: {latest}")
    else:
        print("Warning: no video file found in demo-videos/")


if __name__ == "__main__":
    main()
