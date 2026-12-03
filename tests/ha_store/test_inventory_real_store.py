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
        baseline_id = await inventory.async_register_copy("Baseline Game", "Switch")

        class FailingAtomicWriter(AtomicWriter):
            def commit(self, file_object):
                # The temporary file has been written; fail before it can replace
                # the existing inventory file.
                raise OSError("simulated atomic replacement failure")

        monkeypatch.setattr(ha_file, "AtomicWriter", FailingAtomicWriter)
        with pytest.raises(InventoryError, match="did not retain"):
            await inventory.async_register_copy("Failed Game", "Switch")
        with pytest.raises(InventoryError, match="not finished loading"):
            await inventory.async_register_copy("Blocked Game", "Switch")

        monkeypatch.setattr(ha_file, "AtomicWriter", AtomicWriter)

        recovered = GameInventory(hass, "store-regression")
        await recovered.async_load()
        assert set(recovered.snapshot()["copies"]) == {baseline_id}
        recovered_id = await recovered.async_register_copy("Recovered Game", "Switch")

        reloaded = GameInventory(hass, "store-regression")
        await reloaded.async_load()
        assert set(reloaded.snapshot()["copies"]) == {baseline_id, recovered_id}
        await hass.async_stop(force=True)

    asyncio.run(exercise())
