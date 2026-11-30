"""Tests for manual refresh/reconciliation service sequencing."""

import asyncio

import pytest

from custom_components.dekudeals.refresh import (
    ReconciliationFailed,
    async_refresh_and_reconcile,
    async_refresh_artwork_serialized,
    schedule_reconciliation_update,
)


def test_refresh_service_waits_for_inventory_reconciliation():
    async def run():
        entry_data = {}
        started = asyncio.Event()
        release = asyncio.Event()
        completed = []

        async def refresh():
            async def reconcile():
                started.set()
                await release.wait()
                completed.append(True)

            task = asyncio.create_task(reconcile())
            entry_data["reconciliation_task"] = task

        service = asyncio.create_task(async_refresh_and_reconcile(entry_data, refresh))
        await started.wait()
        await asyncio.sleep(0)
        assert not service.done()
        assert completed == []

        release.set()
        await service
        assert completed == [True]

    asyncio.run(asyncio.wait_for(run(), timeout=5))


def test_refresh_service_propagates_reconciliation_failure():
    async def run():
        entry_data = {}

        async def refresh():
            async def reconcile():
                raise OSError("storage write failed")

            entry_data["reconciliation_task"] = asyncio.create_task(reconcile())

        with pytest.raises(ReconciliationFailed, match="inventory reconciliation failed"):
            await async_refresh_and_reconcile(entry_data, refresh)

    asyncio.run(asyncio.wait_for(run(), timeout=5))


def test_overlapping_manual_refreshes_are_serialized():
    async def run():
        entry_data = {}
        active = 0
        maximum_active = 0
        order = []

        async def refresh():
            nonlocal active, maximum_active
            active += 1
            maximum_active = max(maximum_active, active)
            order.append("start")
            await asyncio.sleep(0)
            order.append("end")
            active -= 1

        await asyncio.gather(
            async_refresh_and_reconcile(entry_data, refresh),
            async_refresh_and_reconcile(entry_data, refresh),
        )
        assert maximum_active == 1
        assert order == ["start", "end", "start", "end"]

    asyncio.run(asyncio.wait_for(run(), timeout=5))



def test_collection_refresh_failure_is_not_misreported_as_reconciliation_failure():
    async def run():
        async def refresh():
            raise ConnectionError("DekuDeals is unreachable")

        with pytest.raises(ConnectionError, match="DekuDeals is unreachable"):
            await async_refresh_and_reconcile({}, refresh)

    asyncio.run(asyncio.wait_for(run(), timeout=5))



def test_artwork_refresh_allows_coordinator_reconciliation_listener():
    async def run():
        inventory = {"copies": [{"copy_id": "copy-1", "notes": "preserve"}]}
        original_inventory = {"copies": [{"copy_id": "copy-1", "notes": "preserve"}]}
        entry_data = {"inventory": inventory}
        reconciliation_started = asyncio.Event()
        release_reconciliation = asyncio.Event()
        tracker_tasks = set()

        def add_task(task):
            tracker_tasks.add(task)
            task.add_done_callback(tracker_tasks.discard)

        async def reconcile():
            reconciliation_started.set()
            await release_reconciliation.wait()

        async def artwork_refresh():
            # This simulates the coordinator's update callback firing while
            # the artwork refresh is still in progress.
            schedule_reconciliation_update(
                entry_data, asyncio.create_task, reconcile, add_task
            )
            await reconciliation_started.wait()

        artwork = asyncio.create_task(
            async_refresh_artwork_serialized(entry_data, artwork_refresh)
        )
        await reconciliation_started.wait()

        task = entry_data["reconciliation_task"]
        assert task in tracker_tasks
        assert not task.done()
        assert inventory == original_inventory

        release_reconciliation.set()
        await artwork
        await task
        assert task.done()
        assert inventory == original_inventory
        assert "suppress_reconciliation" not in entry_data

    asyncio.run(asyncio.wait_for(run(), timeout=5))


def test_artwork_refresh_shares_collection_lock_and_propagates_errors():
    async def run():
        entry_data = {}
        entered = asyncio.Event()
        release = asyncio.Event()
        order = []

        async def artwork_refresh():
            entered.set()
            await release.wait()
            order.append("artwork")

        artwork = asyncio.create_task(
            async_refresh_artwork_serialized(entry_data, artwork_refresh)
        )
        await entered.wait()

        async def collection_refresh():
            order.append("collection")

        collection = asyncio.create_task(
            async_refresh_and_reconcile(entry_data, collection_refresh)
        )
        await asyncio.sleep(0)
        assert order == []
        assert not collection.done()

        release.set()
        await asyncio.gather(artwork, collection)
        assert order == ["artwork", "collection"]
        assert "suppress_reconciliation" not in entry_data

        async def failing_artwork():
            raise RuntimeError("artwork provider failed")

        with pytest.raises(RuntimeError, match="artwork provider failed"):
            await async_refresh_artwork_serialized(
                entry_data, failing_artwork
            )
        assert "suppress_reconciliation" not in entry_data

    asyncio.run(asyncio.wait_for(run(), timeout=5))
