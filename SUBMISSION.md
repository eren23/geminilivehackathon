# WebWeaver — DevPost Submission

> Copy-paste ready text for the DevPost submission form.

---

## Project Name

WebWeaver — Multi-Agent Browser AI

## Short Description

Natural language to automated browser actions, powered by 6 specialized Gemini agents that plan, execute, verify, and recover in real time.

## Category

UI Navigators

---

## What it does

WebWeaver transforms plain English goals into fully automated browser workflows using a pipeline of 6 specialized Gemini agents. A user types a goal like "Find the cheapest flight from Berlin to Istanbul on Google Flights," and the system takes over: a Planner agent decomposes the goal into atomic subtasks with dependency tracking, a Navigator agent drives a real Chromium browser using Gemini Computer Use to click, type, and scroll, and a Verifier agent checks screenshots and the page's accessibility tree to confirm each step succeeded.

When things go wrong — and they do on complex, dynamic web pages — an Error Recovery agent analyzes the failure, suggests an alternative approach, and the Navigator retries with a modified strategy. Once all subtasks are complete, a Summarizer agent delivers a concise headline and detailed summary directly answering the user's original goal.

Everything streams in real time to a live dashboard. Users watch the browser screenshot update with each action, see the agent pipeline progress through subtasks, explore the compressed accessibility tree visualization, and follow a timestamped action timeline. The result appears in a prominent banner at the top of the page — no waiting, no ambiguity.

## How we built it

We built WebWeaver on **Google ADK (Agent Development Kit)**, using its BaseAgent class to create the orchestration framework. Each of the 6 agents is a specialized ADK agent with its own Gemini model, system prompt, and function-calling schema. The Orchestrator coordinates the pipeline, yielding structured events that stream through FastAPI WebSockets to the frontend.

The browser automation layer uses **Playwright** with headless Chromium. The Navigator agent leverages **Gemini Computer Use** — sending screenshots to the model and receiving coordinate-based actions (click, type, scroll) in return. We built a DOM compression system that extracts the page's full accessibility tree via Chrome DevTools Protocol, then prunes it to interactive elements within 5 levels of depth. This compressed tree gives the Planner and Verifier agents enough context to understand the page without overwhelming the model's context window.

For the frontend, we built a real-time dashboard using vanilla HTML, CSS, and JavaScript — no framework overhead. WebSocket events drive every UI update: live browser screenshots, an interactive accessibility tree explorer, a subtask progress tracker, and an action timeline. The dark-themed interface uses JetBrains Mono and a cyan/green accent palette designed for readability during live demos.

The entire application is containerized with Docker and deployable to **Google Cloud Run** with a single script. Cloud Run provides 2 CPUs, 2GB memory, and 300-second request timeouts — enough for complex multi-step browser tasks.

## Technologies

- **Gemini 3 Flash** (`gemini-3-flash-preview`) — Planning, navigation, and error recovery
- **Gemini 3.1 Flash Lite** (`gemini-3.1-flash-lite-preview`) — Fast verification and summarization
- **Gemini 2.5 Computer Use** (`gemini-2.5-computer-use-preview`) — Fallback browser action execution
- **Google ADK** (Agent Development Kit) — Multi-agent orchestration framework
- **Google Cloud Run** — Serverless container deployment
- **Playwright** — Headless Chromium browser automation
- **FastAPI** — Async HTTP + WebSocket backend
- **Docker** — Containerization

## What we learned

**DOM compression is critical for context efficiency.** Full page DOMs can be 100K+ tokens. By extracting the accessibility tree via CDP and pruning to interactive elements within 5 depth levels, we cut context by ~90% while preserving everything agents need for planning and verification. The compressed tree format — `[role] name = "value"` — turned out to be more reliable for LLM reasoning than raw HTML.

**Multi-agent verification loops catch real failures.** Single-shot browser automation breaks constantly on dynamic SPAs — dropdowns don't open, auto-complete menus overlay inputs, page transitions take unpredictable time. The Verifier + Error Recovery loop catches these failures and retries with modified strategies. The verification confidence threshold (0.6) was calibrated through testing to balance false positives against missed failures.

**Event streaming architecture enables real-time observability.** By designing the Orchestrator to yield structured events at every pipeline stage, we got real-time UI updates for free. This same architecture makes debugging trivial — every action, screenshot, DOM snapshot, and verification decision is visible in the dashboard as it happens.

**Timeout layering prevents cascading hangs.** We use nested timeouts: 45s per model call, 60s per Computer Use step, 90s per sub-agent, 150s for the Navigator (which runs multiple CU steps). Without this layering, a single slow model response could block the entire pipeline indefinitely.

## What's next

- **Voice input via Gemini Live API** — Speak goals naturally instead of typing them
- **Multi-tab support** — Handle workflows that span multiple browser tabs or windows
- **Persistent task history** — Save and replay past automation runs
- **Parallel subtask execution** — Run independent subtasks concurrently for faster completion
- **Custom agent pipelines** — Let users configure which agents run and adjust verification thresholds

---

## Links

- **GitHub Repository**: https://github.com/eren23/geminilivehackathon
- **Demo Video**: Included in submission (demo-videos/demo.mp4)
