"""WebWeaver configuration constants."""

PLANNER_MODEL = "gemini-3-flash-preview"
NAVIGATOR_MODEL = "gemini-3-flash-preview"
NAVIGATOR_FALLBACK_MODEL = "gemini-2.5-computer-use-preview-10-2025"
VERIFIER_MODEL = "gemini-3.1-flash-lite-preview"
RECOVERY_MODEL = "gemini-3-flash-preview"
SUMMARIZER_MODEL = "gemini-3.1-flash-lite-preview"

VIEWPORT_WIDTH = 1440
VIEWPORT_HEIGHT = 900
MAX_STEPS_PER_SUBTASK = 15
MAX_RETRIES = 2
VERIFICATION_THRESHOLD = 0.6

# Timeout constants (seconds)
MODEL_CALL_TIMEOUT = 45
CU_STEP_TIMEOUT = 60  # per-step timeout for Computer Use loop
SUB_AGENT_TIMEOUT = 90
NAV_AGENT_TIMEOUT = 150
