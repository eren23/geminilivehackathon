"""Global registry for non-serializable runtime objects keyed by session ID."""

_contexts: dict[str, dict] = {}


def set_context(session_id: str, **kwargs):
    _contexts[session_id] = kwargs


def get_context(session_id: str) -> dict:
    return _contexts[session_id]


def clear_context(session_id: str):
    _contexts.pop(session_id, None)
