"""Synchronous observation of local provider lifecycle state."""

from pathlib import Path

from auth_guide.server.lifecycle import LifecyclePaths, LifecycleState, state_from_documents


def read_state(paths: LifecyclePaths) -> LifecycleState:
    """Read one server-owned lifecycle snapshot for a CLI command."""
    pid_document = _read_document(paths.pid, "ascii")
    state = state_from_documents(pid_document, None)
    if state.state in {"stopped", "stale"}:
        return state
    return state_from_documents(pid_document, _read_document(paths.metadata, "utf-8"))


def _read_document(path: Path, encoding: str) -> str | None:
    """Return an optional local lifecycle document without mutating it."""
    try:
        return path.read_text(encoding=encoding)
    except FileNotFoundError:
        return None
