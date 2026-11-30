"""Refresh orchestration shared by collection services and tests."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any


class ReconciliationFailed(Exception):
    """Raised only when collection refresh succeeds but inventory persistence fails."""


async def async_refresh_and_reconcile(
    entry_data: dict[str, Any], refresh_method: Callable[[], Awaitable[None]]
) -> None:
    """Serialize manual refreshes and await their inventory reconciliation."""
    lock = entry_data.setdefault("refresh_lock", asyncio.Lock())
    async with lock:
        entry_data["reconciliation_task"] = None
        tracker = entry_data.get("reconciliation_tracker")
        # Snapshot before invoking the coordinator. Its update listener schedules
        # reconciliation tasks synchronously during a successful refresh.
        refresh_sequence = tracker.sequence if tracker is not None else None
        # Preserve coordinator/network exceptions as refresh errors. Only the
        # separately awaited inventory task is translated to reconciliation failure.
        await refresh_method()
        if tracker is not None:
            failures = await tracker.async_wait(since_sequence=refresh_sequence)
            if failures:
                raise ReconciliationFailed(
                    "The collection refreshed, but inventory reconciliation failed."
                ) from failures[0]
            return

        # Keep the helper independently testable and compatible with callers
        # that do not own a lifecycle tracker.
        task = entry_data.get("reconciliation_task")
        if task is not None:
            try:
                await task
            except Exception as err:
                raise ReconciliationFailed(
                    "The collection refreshed, but inventory reconciliation failed."
                ) from err


def schedule_reconciliation_update(
    entry_data: dict[str, Any],
    create_task: Callable[[Awaitable[None]], asyncio.Task],
    reconcile: Callable[[], Awaitable[None]],
    add_task: Callable[[asyncio.Task], None],
) -> None:
    """Schedule and track the reconciliation triggered by a coordinator update."""
    task = create_task(reconcile())
    entry_data["reconciliation_task"] = task
    add_task(task)
