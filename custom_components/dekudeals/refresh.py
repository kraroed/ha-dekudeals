"""Refresh orchestration shared by collection services and tests."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any


class ReconciliationFailed(Exception):
    """Raised only when collection refresh succeeds but inventory persistence fails."""


async def async_refresh_artwork_serialized(
    entry_data: dict[str, Any], refresh_method: Callable[[], Awaitable[None]]
) -> None:
    """Serialize artwork refresh with manual collection refreshes.

    Artwork refreshes also fetch fresh collection data. Their coordinator update
    must therefore flow through the normal inventory reconciliation listener.
    """
    lock = entry_data.setdefault("refresh_lock", asyncio.Lock())
    async with lock:
        await refresh_method()


async def async_refresh_and_reconcile(
    entry_data: dict[str, Any], refresh_method: Callable[[], Awaitable[None]]
) -> None:
    """Serialize manual refreshes and await their inventory reconciliation."""
    lock = entry_data.setdefault("refresh_lock", asyncio.Lock())
    async with lock:
        entry_data["reconciliation_task"] = None
        # Preserve coordinator/network exceptions as refresh errors. Only the
        # separately awaited inventory task is translated to reconciliation failure.
        await refresh_method()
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
