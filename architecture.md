# WebWeaver Architecture

## System Architecture

```mermaid
graph TB
    User([User]) -->|"Enter goal"| Frontend["Frontend<br/>(HTML/JS/CSS)"]
    Frontend -->|"POST /api/task"| FastAPI["FastAPI Backend<br/>Port 8899"]
    Frontend <-->|"WebSocket /ws/{id}"| FastAPI

    FastAPI --> TM["Task Manager"]
    TM --> Orch["Orchestrator<br/>(Google ADK BaseAgent)"]

    subgraph AgentPipeline["Agent Pipeline"]
        direction TB
        Planner["1. Planner Agent<br/>gemini-3-flash-preview<br/>Goal → Subtasks"]
        Navigator["2. Navigator Agent<br/>gemini-3-flash-preview<br/>Subtask → Browser Actions"]
        Verifier["3. Verifier Agent<br/>gemini-3.1-flash-lite-preview<br/>Screenshot → Pass/Fail"]
        Recovery["4. Error Recovery Agent<br/>gemini-3-flash-preview<br/>Failure → New Strategy"]
        Summarizer["5. Summarizer Agent<br/>gemini-3.1-flash-lite-preview<br/>Results → Summary"]
    end

    Orch --> Planner
    Planner -->|"Plan with subtasks"| Navigator
    Navigator -->|"Action result"| Verifier
    Verifier -->|"Failed"| Recovery
    Recovery -->|"Retry"| Navigator
    Verifier -->|"All passed"| Summarizer

    Navigator --> CU["Computer Use Loop<br/>(max 15 steps)"]
    CU --> Browser["Playwright<br/>Chromium Browser"]
    Navigator -.->|"Fallback model"| FallbackModel["gemini-2.5-computer-use<br/>-preview"]

    Browser --> DOM["DOM Compressor"]
    DOM --> A11y["Compressed<br/>Accessibility Tree"]
    A11y -->|"Context for planning"| Planner
    A11y -->|"Context for verification"| Verifier
    A11y -->|"Context for recovery"| Recovery

    Browser -->|"Screenshots"| Navigator
    Browser -->|"Screenshots"| Verifier

    subgraph Events["Real-time Event Stream"]
        direction LR
        E1["thinking"]
        E2["plan_created"]
        E3["dom_snapshot"]
        E4["action_executed"]
        E5["subtask_verified"]
        E6["task_completed"]
    end

    Orch -->|"Yields events"| Events
    Events -->|"WebSocket broadcast"| Frontend

    style Orch fill:#1a1a2e,stroke:#00d4ff,color:#fff
    style Browser fill:#1a1a2e,stroke:#00ff88,color:#fff
    style Frontend fill:#1a1a2e,stroke:#00d4ff,color:#fff
    style AgentPipeline fill:#0d0d1a,stroke:#00d4ff,color:#fff
    style Events fill:#0d0d1a,stroke:#00ff88,color:#fff
    style Planner fill:#1a1a2e,stroke:#00d4ff,color:#fff
    style Navigator fill:#1a1a2e,stroke:#00d4ff,color:#fff
    style Verifier fill:#1a1a2e,stroke:#00d4ff,color:#fff
    style Recovery fill:#1a1a2e,stroke:#ff4466,color:#fff
    style Summarizer fill:#1a1a2e,stroke:#00ff88,color:#fff
```

## Agent Execution Flow

```mermaid
sequenceDiagram
    participant U as User
    participant F as Frontend
    participant S as FastAPI Server
    participant O as Orchestrator
    participant P as Planner
    participant N as Navigator
    participant V as Verifier
    participant E as Error Recovery
    participant Sum as Summarizer
    participant B as Browser

    U->>F: Enter goal
    F->>S: POST /api/task
    S-->>F: task_id
    F->>S: WebSocket /ws/{task_id}

    S->>O: execute_task(goal)
    O->>B: Capture DOM + Screenshot
    B-->>O: Compressed A11y tree

    O->>P: Plan(goal, DOM, screenshot)
    P-->>O: Subtasks [1..N]
    O-->>F: plan_created event

    loop For each subtask
        O->>B: Fresh DOM snapshot
        O-->>F: dom_snapshot event
        O->>N: Execute(subtask, DOM, screenshot)

        loop Computer Use (max 15 steps)
            N->>B: Action (click/type/scroll)
            B-->>N: New screenshot
            N-->>F: action_executed event
        end

        O->>B: Post-navigation DOM
        O->>V: Verify(screenshot, DOM, criteria)
        V-->>O: {verified, confidence, reason}
        O-->>F: subtask_verified event

        alt Verification failed & retries remain
            O->>E: Recover(failure, DOM, screenshot)
            E-->>O: Modified strategy
            O-->>F: recovery_strategy event
            O->>N: Retry with new strategy
            O->>V: Re-verify
        end
    end

    O->>Sum: Summarize(goal, results, URL)
    Sum-->>O: {headline, detail}
    O-->>F: task_completed event
    F->>U: Show result banner
```

## Models Used

| Agent | Model | Purpose |
|-------|-------|---------|
| Planner | `gemini-3-flash-preview` | Goal decomposition into subtasks |
| Navigator | `gemini-3-flash-preview` | Primary browser action execution |
| Navigator (fallback) | `gemini-2.5-computer-use-preview` | Fallback for Computer Use |
| Verifier | `gemini-3.1-flash-lite-preview` | Fast verification checks |
| Error Recovery | `gemini-3-flash-preview` | Failure analysis and re-strategizing |
| Summarizer | `gemini-3.1-flash-lite-preview` | Quick result summarization |
