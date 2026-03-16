# WebWeaver — Multi-Agent Browser AI

> Natural language to automated browser actions, powered by 6 specialized Gemini agents.

WebWeaver transforms plain English goals into fully automated browser workflows. Tell it what you want — "Find the cheapest flight from Berlin to Istanbul" — and watch as a team of AI agents plans the steps, drives the browser, verifies results, recovers from errors, and delivers a summary. All in real time, streamed to a live dashboard.

Built for the **Gemini Live Agent Challenge** — Category: **UI Navigators**.

![Architecture](architecture.png)

## How It Works

WebWeaver uses a **multi-agent pipeline** where each agent handles a distinct phase of browser automation:

```
User Goal → Planner → Navigator → Verifier → Error Recovery → Summarizer → Result
```

| Agent | Model | Role |
|-------|-------|------|
| **Planner** | `gemini-3-flash-preview` | Decomposes goal into atomic subtasks with dependencies |
| **Navigator** | `gemini-3-flash-preview` + `gemini-2.5-computer-use-preview` fallback | Executes browser actions via Gemini Computer Use |
| **Verifier** | `gemini-3.1-flash-lite-preview` | Validates each subtask against success criteria |
| **Error Recovery** | `gemini-3-flash-preview` | Analyzes failures and suggests alternative approaches |
| **Summarizer** | `gemini-3.1-flash-lite-preview` | Produces a final headline and detailed result |
| **Orchestrator** | — | Coordinates the pipeline, streams events to the UI |

The Navigator uses **Gemini Computer Use** to interact with a real Chromium browser — clicking, typing, scrolling, and navigating just like a human. The Verifier checks screenshots and the accessibility tree to confirm each step succeeded. If something fails, the Error Recovery agent re-strategizes and retries (up to 2 attempts per subtask).

## Architecture

```mermaid
graph TB
    User([User]) -->|"Enter goal"| Frontend["Frontend<br/>(HTML/JS/CSS)"]
    Frontend -->|"POST /api/task"| FastAPI["FastAPI Backend"]
    Frontend <-->|"WebSocket /ws/{id}"| FastAPI

    FastAPI --> TM["Task Manager"]
    TM --> Orch["Orchestrator<br/>(Google ADK BaseAgent)"]

    Orch --> Planner["Planner Agent<br/>gemini-3-flash-preview"]
    Orch --> Navigator["Navigator Agent<br/>gemini-3-flash-preview"]
    Orch --> Verifier["Verifier Agent<br/>gemini-3.1-flash-lite-preview"]
    Orch --> Recovery["Error Recovery Agent<br/>gemini-3-flash-preview"]
    Orch --> Summarizer["Summarizer Agent<br/>gemini-3.1-flash-lite-preview"]

    Navigator --> CU["Computer Use Loop"]
    CU --> Browser["Playwright Browser<br/>(Chromium)"]
    Navigator -.->|"fallback"| CUModel["gemini-2.5-computer-use-preview"]

    Browser --> DOM["DOM Compressor"]
    DOM --> A11y["Accessibility Tree"]
    A11y -->|"Compressed context"| Planner
    A11y -->|"Compressed context"| Verifier
    A11y -->|"Compressed context"| Recovery

    style Orch fill:#1a1a2e,stroke:#00d4ff,color:#fff
    style Browser fill:#1a1a2e,stroke:#00ff88,color:#fff
    style Frontend fill:#1a1a2e,stroke:#00d4ff,color:#fff
```

## Tech Stack

- **Gemini 3 Flash** / **Gemini 3.1 Flash Lite** / **Gemini 2.5 Computer Use** — multi-model agent pipeline
- **Google ADK** (Agent Development Kit) — agent orchestration framework
- **Playwright** — headless Chromium browser automation
- **FastAPI** + **WebSockets** — real-time streaming backend
- **Docker** + **Google Cloud Run** — containerized deployment

## Quick Start

### Prerequisites

- Docker and Docker Compose
- A [Gemini API key](https://aistudio.google.com/apikey)

### Setup

```bash
# 1. Clone the repository
git clone https://github.com/eren23/geminilivehackathon.git
cd webweaver

# 2. Configure your API key
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY

# 3. Start the application
docker compose up -d

# 4. Open the dashboard
open http://localhost:8899
```

That's it. Enter a goal like "Search for flights from Berlin to Istanbul on Google Flights" and watch the agents work.

### Local Development (without Docker)

```bash
# Requires Python 3.12+
pip install -e .
playwright install chromium

# Set your API key
export GEMINI_API_KEY=your-key-here

# Run the server
uvicorn src.server.app:app --host 0.0.0.0 --port 8899
```

## Cloud Deployment

Deploy to Google Cloud Run with a single command:

```bash
export GCP_PROJECT_ID=your-project-id
export GEMINI_API_KEY=your-key-here

./scripts/deploy.sh
```

This builds the Docker image, pushes it to GCR, and deploys to Cloud Run with 2 CPU, 2GB memory, and 300s request timeout.

## Project Structure

```
src/
├── agents/              # Multi-agent pipeline
│   ├── orchestrator.py  # Pipeline coordination & event streaming
│   ├── planner.py       # Goal → subtask decomposition
│   ├── navigator.py     # Browser action execution (Computer Use)
│   ├── verifier.py      # Screenshot + A11y tree verification
│   ├── error_recovery.py# Failure analysis & retry strategies
│   └── summarizer.py    # Final result generation
├── browser/             # Browser automation layer
│   ├── controller.py    # Playwright wrapper & A11y tree extraction
│   ├── computer_use.py  # Gemini Computer Use execution loop
│   └── dom_compressor.py# DOM → compressed accessibility tree
├── server/              # FastAPI backend
│   ├── app.py           # Application setup & lifespan
│   ├── routes.py        # HTTP endpoints
│   ├── ws.py            # WebSocket event streaming
│   └── task_manager.py  # Task execution & broadcasting
├── frontend/            # Web dashboard
│   ├── index.html       # Layout & structure
│   ├── app.js           # Real-time event handling & UI updates
│   └── styles.css       # Dark theme styling
├── models/
│   └── datatypes.py     # Data contracts
└── config.py            # Model names, timeouts, thresholds
```

## Demo

A demo video is available at [`demo-videos/demo.mp4`](demo-videos/demo.mp4).

## License

MIT
