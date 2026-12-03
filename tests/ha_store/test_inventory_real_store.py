"""Integration regression tests against Home Assistant's real Store."""

import asyncio

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from custom_components.dekudeals.inventory import GameInventory, InventoryError


def test_real_store_verification_failure_fails_closed_and_recovers(tmp_path, monkeypatch):
    async def exercise():
        hass = HomeAssistant(str(tmp_path))
        inventory = GameInventory(hass, "store-regression")

        await inventory.async_load()
        assert inventory._store._io._atomic_writes is True

        original_async_save = Store.async_save

        async def silently_fail_save(self, data):
            # Model Store's documented behavior of handling a write failure
            # internally without raising to the caller.
            return None

        monkeypatch.setattr(Store, "async_save", silently_fail_save)
        with pytest.raises(InventoryError, match="did not retain"):
            await inventory.async_register_copy("Test Game", "Switch")
        with pytest.raises(InventoryError, match="not finished loading"):
            await inventory.async_register_copy("Second Game", "Switch")

        monkeypatch.setattr(Store, "async_save", original_async_save)

        recovered = GameInventory(hass, "store-regression")
        await recovered.async_load()
        assert recovered.snapshot()["copies"] == {}
        copy_id = await recovered.async_register_copy("Recovered Game", "Switch")

        reloaded = GameInventory(hass, "store-regression")
        await reloaded.async_load()
        assert reloaded.snapshot()["copies"][copy_id]["game"] == "Recovered Game"
        await hass.async_stop()

    asyncio.run(exercise())
