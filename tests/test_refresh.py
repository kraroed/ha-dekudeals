"""Tests for manual refresh/reconciliation service sequencing."""

import asyncio

import pytest

from custom_components.dekudeals.lifecycle import ReconciliationTaskTracker
from custom_components.dekudeals.refresh import (
    ReconciliationFailed,
    async_refresh_and_reconcile,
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



def test_artwork_refresh_waits_for_coordinator_reconciliation_listener():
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
            # The coordinator update listener schedules reconciliation before
            # async_request_refresh / async_refresh_artwork returns.
            schedule_reconciliation_update(
                entry_data, asyncio.create_task, reconcile, add_task
            )
            await reconciliation_started.wait()

        artwork_service = asyncio.create_task(
            async_refresh_and_reconcile(entry_data, artwork_refresh)
        )
        await reconciliation_started.wait()

        task = entry_data["reconciliation_task"]
        assert task in tracker_tasks
        assert not task.done()
        assert not artwork_service.done()
        assert inventory == original_inventory

        release_reconciliation.set()
        await artwork_service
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
            async_refresh_and_reconcile(entry_data, artwork_refresh)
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
            await async_refresh_and_reconcile(entry_data, failing_artwork)
        assert "suppress_reconciliation" not in entry_data

    asyncio.run(asyncio.wait_for(run(), timeout=5))



def test_refresh_waits_for_every_coordinator_reconciliation_task():
    async def run():
        tracker = ReconciliationTaskTracker()
        entry_data = {"reconciliation_tracker": tracker}
        first_started = asyncio.Event()
        second_started = asyncio.Event()
        release_first = asyncio.Event()
        release_second = asyncio.Event()
        completed = []

        async def first():
            first_started.set()
            await release_first.wait()
            completed.append("first")

        async def second():
            second_started.set()
            await release_second.wait()
            completed.append("second")

        async def refresh():
            schedule_reconciliation_update(
                entry_data, asyncio.create_task, first, tracker.add
            )
            schedule_reconciliation_update(
                entry_data, asyncio.create_task, second, tracker.add
            )
            await first_started.wait()
            await second_started.wait()

        service = asyncio.create_task(async_refresh_and_reconcile(entry_data, refresh))
        await asyncio.sleep(0)
        assert not service.done()
        release_first.set()
        await asyncio.sleep(0)
        assert not service.done()
        assert completed == ["first"]
        release_second.set()
        await service
        assert set(completed) == {"first", "second"}
        assert not tracker.tasks

    asyncio.run(asyncio.wait_for(run(), timeout=5))


def test_refresh_reports_failure_from_non_latest_reconciliation_task():
    async def run():
        tracker = ReconciliationTaskTracker()
        entry_data = {"reconciliation_tracker": tracker}

        async def failing():
            raise OSError("first reconciliation failed")

        async def succeeding():
            await asyncio.sleep(0)

        async def refresh():
            schedule_reconciliation_update(
                entry_data, asyncio.create_task, failing, tracker.add
            )
            schedule_reconciliation_update(
                entry_data, asyncio.create_task, succeeding, tracker.add
            )
            await asyncio.sleep(0)

        with pytest.raises(ReconciliationFailed, match="inventory reconciliation failed"):
            await async_refresh_and_reconcile(entry_data, refresh)

    asyncio.run(asyncio.wait_for(run(), timeout=5))



def test_previous_background_failure_does_not_fail_later_successful_refresh():
    async def run():
        tracker = ReconciliationTaskTracker()
        entry_data = {"reconciliation_tracker": tracker}

        async def previous_failure():
            raise OSError("earlier background reconciliation failed")

        tracker.add(asyncio.create_task(previous_failure()))
        await tracker.async_wait()
        assert tracker.failures
        assert tracker.sequence == 1

        async def refresh():
            async def reconcile():
                await asyncio.sleep(0)

            schedule_reconciliation_update(
                entry_data, asyncio.create_task, reconcile, tracker.add
            )

        await async_refresh_and_reconcile(entry_data, refresh)
        assert tracker.sequence == 2
        assert tracker.failures  # Retained only as bounded diagnostics.
    
    asyncio.run(asyncio.wait_for(run(), timeout=5))


def test_refresh_reports_only_failures_scheduled_after_its_start():
    async def run():
        tracker = ReconciliationTaskTracker()
        entry_data = {"reconciliation_tracker": tracker}
        old_started = asyncio.Event()
        release_old = asyncio.Event()

        async def old_background_task():
            old_started.set()
            await release_old.wait()
            raise OSError("older background reconciliation failed")

        tracker.add(asyncio.create_task(old_background_task()))
        await old_started.wait()

        async def refresh():
            async def current_reconciliation():
                await asyncio.sleep(0)

            schedule_reconciliation_update(
                entry_data, asyncio.create_task, current_reconciliation, tracker.add
            )
            release_old.set()

        await async_refresh_and_reconcile(entry_data, refresh)

    asyncio.run(asyncio.wait_for(run(), timeout=5))



def test_late_older_failures_do_not_evict_current_refresh_failure():
    async def run():
        tracker = ReconciliationTaskTracker()
        entry_data = {"reconciliation_tracker": tracker}
        release_old = asyncio.Event()
        old_started = 0
        all_old_started = asyncio.Event()

        async def old_failure():
            nonlocal old_started
            old_started += 1
            if old_started == tracker._MAX_RECORDED_FAILURES + 8:
                all_old_started.set()
            await release_old.wait()
            raise OSError("older background failure")

        old_tasks = [
            asyncio.create_task(old_failure())
            for _ in range(tracker._MAX_RECORDED_FAILURES + 8)
        ]
        for task in old_tasks:
            tracker.add(task)
        await all_old_started.wait()

        async def refresh():
            async def current_failure():
                raise OSError("current refresh failure")

            schedule_reconciliation_update(
                entry_data, asyncio.create_task, current_failure, tracker.add
            )
            # Ensure the current failure is recorded before older tasks finish.
            while not any(
                error.args == ("current refresh failure",)
                for _, error in tracker.failures
            ):
                await asyncio.sleep(0)
            release_old.set()
            await asyncio.gather(*old_tasks, return_exceptions=True)
            await asyncio.sleep(0)

        with pytest.raises(ReconciliationFailed) as error:
            await async_refresh_and_reconcile(entry_data, refresh)
        assert isinstance(error.value.__cause__, OSError)
        assert str(error.value.__cause__) == "current refresh failure"

    asyncio.run(asyncio.wait_for(run(), timeout=5))
