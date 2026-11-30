"""Helpers for tracking background collection reconciliation tasks."""

from __future__ import annotations

import asyncio
from collections import deque


class ReconciliationTaskTracker:
    """Track reconciliation work so refreshes and unloads can await it."""

    _MAX_RECORDED_FAILURES = 32

    def __init__(self) -> None:
        self.tasks: dict[asyncio.Task, int] = {}
        self.latest_task: asyncio.Task | None = None
        self._next_sequence = 0
        # Keep a bounded diagnostic window. Sequence numbers let each refresh
        # report only failures from work scheduled during that refresh.
        self.failures: deque[tuple[int, BaseException]] = deque(
            maxlen=self._MAX_RECORDED_FAILURES
        )

    @property
    def sequence(self) -> int:
        """Return the latest task sequence for refresh-scoped waiting."""
        return self._next_sequence

    def add(self, task: asyncio.Task) -> None:
        """Register a task and consume its exception when it finishes."""
        self._next_sequence += 1
        sequence = self._next_sequence
        self.latest_task = task
        self.tasks[task] = sequence

        def _finished(done_task: asyncio.Task) -> None:
            self.tasks.pop(done_task, None)
            if not done_task.cancelled():
                error = done_task.exception()
                if error is not None:
                    self._record_failure(sequence, error)

        task.add_done_callback(_finished)

    def _record_failure(self, sequence: int, error: BaseException) -> None:
        """Retain the newest failures even when older tasks finish late."""
        recent = sorted(
            (*self.failures, (sequence, error)),
            key=lambda failure: failure[0],
        )[-self._MAX_RECORDED_FAILURES :]
        self.failures = deque(recent, maxlen=self._MAX_RECORDED_FAILURES)

    async def async_wait(self, since_sequence: int | None = None) -> list[BaseException]:
        """Wait for matching work and return its failures.

        When a sequence is supplied, only tasks scheduled after that point are
        awaited and only their failures are returned. With no sequence, wait
        for all active work (the config-entry unload path).
        """
        while True:
            pending = tuple(
                task
                for task, sequence in self.tasks.items()
                if since_sequence is None or sequence > since_sequence
            )
            if not pending:
                break
            await asyncio.gather(*pending, return_exceptions=True)
            # Let done callbacks record exceptions and remove completed tasks.
            await asyncio.sleep(0)

        if since_sequence is None:
            return []
        return [
            error
            for sequence, error in self.failures
            if sequence > since_sequence
        ]
