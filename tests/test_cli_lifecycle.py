"""Behaviour tests for synchronous CLI lifecycle observation."""

import json
import os

from auth_guide.cli.lifecycle import read_state
from auth_guide.server.lifecycle import paths_for


def test_cli_lifecycle_reader_observes_a_running_provider(tmp_path) -> None:
    """CLI lifecycle inspection reads the shared files without an async runtime."""
    paths = paths_for(tmp_path)
    paths.pid.write_text(f"{os.getpid()}\n", encoding="ascii")
    paths.metadata.write_text(json.dumps({"generation": 1, "listen": "https://localhost:8443"}), encoding="utf-8")

    state = read_state(paths)

    assert state.state == "running"
    assert state.pid == os.getpid()
    assert state.generation == 1


def test_cli_lifecycle_reader_ignores_unreadable_orphan_metadata(tmp_path) -> None:
    """A status command reports stopped when no server PID owns metadata."""
    paths = paths_for(tmp_path)
    paths.metadata.write_bytes(b"\xff")

    assert read_state(paths).state == "stopped"
