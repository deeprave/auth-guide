"""Provider-owned asynchronous hand-off for email operations."""

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any


class BackgroundEmail:
    """Track email work until it completes or the provider shuts down."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[None]] = set()

    def submit(self, operation: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(self._run(operation))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, operation: Coroutine[Any, Any, None]) -> None:
        try:
            await operation
        except Exception:
            logging.getLogger(__name__).warning("Background email operation failed")

    async def aclose(self) -> None:
        if self._tasks:
            await asyncio.gather(*self._tasks)
