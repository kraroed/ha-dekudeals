"""Integration regression tests against Home Assistant's real Store."""

import asyncio

import pytest
from atomicwrites import AtomicWriter
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
import homeassistant.util.file as ha_file

from custom_components.dekudeals.inventory import GameInventory, InventoryError


def test_real_store_atomic_write_failure_fails_closed_and_recovers(tmp_path, monkeypatch):
    async def exercise():
        hass = HomeAssistant(str(tmp_path))
        inventory = GameInventory(hass, "store-regression")

        await inventory.async_load()
        assert inventory._store._io._atomic_writes is True
        baseline_id = await inventory.async_register_copy("Completed Loan Game", "Switch")
        active_loan_id = await inventory.async_register_copy("Active Loan Game", "Switch")

        # Seed both a completed loan-history record and a separate active loan
        # in the real Home Assistant Store before simulating the failed write.
        await inventory.async_lend_copy(baseline_id, "Alex", "2026-12-01")
        await inventory.async_return_copy(baseline_id)
        await inventory.async_lend_copy(
            active_loan_id, "Jordan", "2026-12-15", "Keep the case safe"
        )
        baseline = inventory.snapshot()
        assert baseline["copies"][active_loan_id]["active_loan"]["borrower"] == "Jordan"
        assert [event["event"] for event in baseline["history"]] == [
            "lent", "returned", "lent"
        ]

        class FailingAtomicWriter(AtomicWriter):
            def commit(self, file_object):
                # The temporary file has been written; fail before it can replace
                # the existing inventory file.
                raise OSError("simulated atomic replacement failure")

        monkeypatch.setattr(ha_file, "AtomicWriter", FailingAtomicWriter)
        with pytest.raises(InventoryError, match="did not retain"):
            await inventory.async_update_copy(active_loan_id, "failed update")
        assert inventory.snapshot() == baseline
        with pytest.raises(InventoryError, match="not finished loading"):
            await inventory.async_register_copy("Blocked Game", "Switch")

        monkeypatch.setattr(ha_file, "AtomicWriter", AtomicWriter)

        recovered = GameInventory(hass, "store-regression")
        await recovered.async_load()
        assert recovered.snapshot() == baseline
        assert recovered.snapshot()["copies"][active_loan_id]["active_loan"] == (
            baseline["copies"][active_loan_id]["active_loan"]
        )
        assert recovered.snapshot()["history"] == baseline["history"]
        recovered_id = await recovered.async_register_copy("Recovered Game", "Switch")

        reloaded = GameInventory(hass, "store-regression")
        await reloaded.async_load()
        assert set(reloaded.snapshot()["copies"]) == {
            baseline_id, active_loan_id, recovered_id
        }
        assert reloaded.snapshot()["copies"][active_loan_id]["active_loan"] == (
            baseline["copies"][active_loan_id]["active_loan"]
        )
        assert reloaded.snapshot()["history"] == baseline["history"]
        await hass.async_stop(force=True)

    asyncio.run(exercise())
