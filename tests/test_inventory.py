"""Tests for persistent physical-copy inventory behavior."""

import asyncio
from copy import deepcopy

import pytest

from custom_components.dekudeals import inventory as inventory_module
from custom_components.dekudeals.inventory import GameInventory, InventoryError

STORE_DATA = {}
FAIL_SAVE = set()
SILENT_FAIL_SAVE = set()
FAIL_LOAD = set()


class FakeStore:
    """Small in-memory stand-in for Home Assistant Store."""

    def __init__(self, hass, version, key, *, atomic_writes=False):
        self.key = key
        self.atomic_writes = atomic_writes

    async def async_load(self):
        if self.key in FAIL_LOAD:
            raise OSError("simulated storage read failure")
        return deepcopy(STORE_DATA.get(self.key))

    async def async_save(self, data):
        if self.key in FAIL_SAVE:
            raise OSError("simulated storage failure")
        if self.key in SILENT_FAIL_SAVE:
            # Home Assistant Store logs write errors and returns normally.
            return
        STORE_DATA[self.key] = deepcopy(data)


@pytest.fixture(autouse=True)
def reset_store(monkeypatch):
    STORE_DATA.clear()
    FAIL_SAVE.clear()
    SILENT_FAIL_SAVE.clear()
    FAIL_LOAD.clear()
    monkeypatch.setattr(inventory_module, "Store", FakeStore)


def _new_inventory(entry_id="test"):
    inventory = GameInventory(None, entry_id)
    asyncio.run(inventory.async_load())
    return inventory


def test_duplicate_titles_receive_distinct_copy_ids():
    inventory = _new_inventory()

    first = asyncio.run(inventory.async_register_copy("Same Game", "Switch"))
    second = asyncio.run(inventory.async_register_copy("Same Game", "Switch"))

    assert first != second
    assert len(inventory.snapshot()["copies"]) == 2


def test_lending_and_return_preserve_permanent_history():
    inventory = _new_inventory()
    copy_id = asyncio.run(inventory.async_register_copy("Example"))

    asyncio.run(
        inventory.async_lend_copy(
            copy_id, "Alex", "2026-12-01", "Bring it back safely"
        )
    )
    assert inventory.snapshot()["copies"][copy_id]["active_loan"]["borrower"] == "Alex"

    asyncio.run(inventory.async_return_copy(copy_id))
    snapshot = inventory.snapshot()

    assert snapshot["copies"][copy_id]["active_loan"] is None
    assert [event["event"] for event in snapshot["history"]] == ["lent", "returned"]
    assert snapshot["history"][-1]["borrower"] == "Alex"


def test_rejects_invalid_due_date_without_mutation():
    inventory = _new_inventory()
    copy_id = asyncio.run(inventory.async_register_copy("Example"))
    before = inventory.snapshot()

    with pytest.raises(InventoryError):
        asyncio.run(inventory.async_lend_copy(copy_id, "Alex", "12/01/2026"))

    assert inventory.snapshot() == before


def test_rejects_duplicate_lending_and_return_without_loan():
    inventory = _new_inventory()
    copy_id = asyncio.run(inventory.async_register_copy("Example"))
    asyncio.run(inventory.async_lend_copy(copy_id, "Alex"))

    with pytest.raises(InventoryError):
        asyncio.run(inventory.async_lend_copy(copy_id, "Jordan"))

    asyncio.run(inventory.async_return_copy(copy_id))
    with pytest.raises(InventoryError):
        asyncio.run(inventory.async_return_copy(copy_id))


def test_inventory_store_uses_atomic_writes():
    inventory = _new_inventory()
    assert inventory._store.atomic_writes is True


def test_failed_storage_save_rolls_back_memory_and_fails_closed():
    inventory = _new_inventory()
    before = inventory.snapshot()
    FAIL_SAVE.add("dekudeals_test_inventory")

    with pytest.raises(OSError):
        asyncio.run(inventory.async_register_copy("Example"))

    assert inventory.snapshot() == before
    assert "dekudeals_test_inventory" not in STORE_DATA
    with pytest.raises(InventoryError, match="not finished loading"):
        asyncio.run(inventory.async_register_copy("Retry"))


def test_failed_save_preserves_existing_copies_loans_and_history():
    inventory = _new_inventory()
    copy_id = asyncio.run(inventory.async_register_copy("Existing Game"))
    asyncio.run(inventory.async_lend_copy(copy_id, "Alex", "2026-12-01"))
    asyncio.run(inventory.async_return_copy(copy_id))
    before = inventory.snapshot()
    persisted_before = deepcopy(STORE_DATA["dekudeals_test_inventory"])
    FAIL_SAVE.add("dekudeals_test_inventory")

    with pytest.raises(OSError):
        asyncio.run(inventory.async_update_copy(copy_id, "updated notes"))

    assert inventory.snapshot() == before
    assert STORE_DATA["dekudeals_test_inventory"] == persisted_before
    reloaded = _new_inventory()
    assert reloaded.snapshot() == before


def test_silently_failed_store_write_rolls_back_memory():
    inventory = _new_inventory()
    before = inventory.snapshot()
    SILENT_FAIL_SAVE.add("dekudeals_test_inventory")

    with pytest.raises(InventoryError, match="did not retain"):
        asyncio.run(inventory.async_register_copy("Example"))

    assert inventory.snapshot() == before
    assert "dekudeals_test_inventory" not in STORE_DATA
    with pytest.raises(InventoryError, match="not finished loading"):
        asyncio.run(inventory.async_register_copy("Retry"))


def test_inventory_fails_closed_when_verification_read_fails():
    inventory = _new_inventory()
    copy_id = asyncio.run(inventory.async_register_copy("Existing Copy"))
    before = inventory.snapshot()
    FAIL_LOAD.add("dekudeals_test_inventory")

    with pytest.raises(InventoryError, match="reload before making further changes"):
        asyncio.run(inventory.async_register_copy("New Copy"))

    assert inventory.snapshot() == before
    with pytest.raises(InventoryError, match="not finished loading"):
        asyncio.run(inventory.async_register_copy("Another Copy"))

    FAIL_LOAD.clear()
    persisted = STORE_DATA["dekudeals_test_inventory"]
    assert len(persisted["copies"]) == 2
    assert copy_id in persisted["copies"]
    assert any(
        item["game"] == "New Copy" for item in persisted["copies"].values()
    )
    reloaded = _new_inventory()
    assert reloaded.snapshot() == persisted


def test_inventory_survives_reload():
    first = _new_inventory()
    copy_id = asyncio.run(first.async_register_copy("Example", "Switch 2"))

    second = _new_inventory()

    assert copy_id in second.snapshot()["copies"]
    assert second.snapshot()["copies"][copy_id]["platform"] == "Switch 2"


def test_concurrent_lend_attempts_allow_only_one_active_loan():
    inventory = _new_inventory()
    copy_id = asyncio.run(inventory.async_register_copy("Example"))

    async def attempt_both():
        results = await asyncio.gather(
            inventory.async_lend_copy(copy_id, "Alex"),
            inventory.async_lend_copy(copy_id, "Jordan"),
            return_exceptions=True,
        )
        return results

    results = asyncio.run(attempt_both())

    assert sum(result is None for result in results) == 1
    assert sum(isinstance(result, InventoryError) for result in results) == 1
    assert len(inventory.snapshot()["history"]) == 1


def test_rejects_malformed_persisted_inventory():
    STORE_DATA["dekudeals_broken_inventory"] = {
        "schema_version": 1,
        "copies": {
            "broken": {
                "copy_id": "broken",
                "game": "Example",
                "platform": "Switch",
                "format": "digital",
                "source": "manual",
                "active_loan": None,
            }
        },
        "history": [],
    }

    with pytest.raises(InventoryError):
        _new_inventory("broken")


def test_rejects_copy_record_missing_active_loan_field():
    STORE_DATA["dekudeals_missing_loan_inventory"] = {
        "schema_version": 1,
        "copies": {"copy-1": {
            "copy_id": "copy-1", "game": "Example", "platform": "Switch",
            "format": "physical", "source": "manual",
            "needs_review": False,
            "created_at": "2026-01-01T00:00:00+00:00",
        }},
        "history": [],
    }
    with pytest.raises(InventoryError, match="active loan state"):
        _new_inventory("missing_loan")


def test_returned_history_requires_original_lent_timestamp():
    malformed = {
        "schema_version": 1,
        "copies": {"copy-1": {
            "copy_id": "copy-1", "game": "Example", "platform": "Switch",
            "format": "physical", "source": "manual", "needs_review": False,
            "created_at": "2026-01-01T00:00:00+00:00", "active_loan": None,
        }},
        "history": [{
            "event_id": "event-1", "copy_id": "copy-1", "game": "Example",
            "event": "returned", "borrower": "Alex",
            "returned_at": "2026-01-02T00:00:00+00:00",
        }],
    }
    STORE_DATA["dekudeals_missing_lent_timestamp_inventory"] = malformed
    with pytest.raises(InventoryError, match="original lent timestamp"):
        _new_inventory("missing_lent_timestamp")


def test_malformed_storage_is_not_overwritten_during_load():
    malformed = {
        "schema_version": 1,
        "copies": {"broken": {"copy_id": "broken", "format": "digital"}},
        "history": [],
    }
    STORE_DATA["dekudeals_broken_inventory"] = deepcopy(malformed)

    with pytest.raises(InventoryError):
        _new_inventory("broken")

    assert STORE_DATA["dekudeals_broken_inventory"] == malformed


def test_removed_imported_copy_retains_active_loan_and_history():
    inventory = _new_inventory()
    imported = {
        "name": "Borrowed Game",
        "format": "physical",
        "platform": "Switch",
        "link": "https://www.dekudeals.com/items/borrowed-game",
        "added_at": "2026-01-01",
    }
    asyncio.run(inventory.async_reconcile_collection([imported]))
    copy_id = next(iter(inventory.snapshot()["copies"]))

    asyncio.run(inventory.async_lend_copy(copy_id, "Alex", "2026-12-01"))
    before = inventory.snapshot()

    result = asyncio.run(inventory.async_reconcile_collection([]))
    after = inventory.snapshot()

    assert result["created"] == 0
    assert after["copies"][copy_id]["collection_present"] is False
    assert after["copies"][copy_id]["needs_review"] is True
    assert after["copies"][copy_id]["active_loan"] == before["copies"][copy_id]["active_loan"]
    assert after["history"] == before["history"]



def test_imported_physical_copy_persists_artwork_and_description():
    inventory = _new_inventory()
    imported = {
        "name": "Artwork Game",
        "format": "physical",
        "platform": "Switch",
        "link": "https://www.dekudeals.com/items/artwork-game",
        "added_at": "2026-01-01",
        "image": "https://cdn.example/artwork.jpg",
        "description": "A short game description.",
    }

    asyncio.run(inventory.async_reconcile_collection([imported]))
    copy = next(iter(inventory.snapshot()["copies"].values()))

    assert copy["image"] == imported["image"]
    assert copy["description"] == imported["description"]


def test_separate_config_entries_keep_inventory_and_loans_isolated():
    switch_inventory = _new_inventory("legacy-switch-entry")
    playstation_inventory = _new_inventory("playstation-entry")

    switch_copy = asyncio.run(
        switch_inventory.async_register_copy("Example Game", "Switch")
    )
    playstation_copy = asyncio.run(
        playstation_inventory.async_register_copy("Example Game", "PlayStation 5")
    )
    asyncio.run(switch_inventory.async_lend_copy(switch_copy, "Alex"))

    reloaded_switch = _new_inventory("legacy-switch-entry")
    reloaded_playstation = _new_inventory("playstation-entry")

    assert set(reloaded_switch.snapshot()["copies"]) == {switch_copy}
    assert set(reloaded_playstation.snapshot()["copies"]) == {playstation_copy}
    assert reloaded_switch.snapshot()["copies"][switch_copy]["active_loan"]["borrower"] == "Alex"
    assert reloaded_playstation.snapshot()["copies"][playstation_copy]["active_loan"] is None
    assert reloaded_switch.snapshot()["history"][0]["borrower"] == "Alex"
    assert reloaded_playstation.snapshot()["history"] == []


def test_concurrent_collection_refresh_preserves_loan_and_history():
    inventory = _new_inventory()
    imported = {
        "name": "Concurrent Game",
        "format": "physical",
        "platform": "Switch",
        "link": "https://www.dekudeals.com/items/concurrent-game",
        "added_at": "2026-01-01",
    }

    async def refresh_and_lend():
        await inventory.async_reconcile_collection([imported])
        copy_id = next(iter(inventory.snapshot()["copies"]))
        await asyncio.gather(
            inventory.async_lend_copy(copy_id, "Alex", "2026-12-01", "Keep safe"),
            inventory.async_reconcile_collection([imported]),
            inventory.async_reconcile_collection([]),
        )
        snapshot = inventory.snapshot()
        assert snapshot["copies"][copy_id]["active_loan"]["borrower"] == "Alex"
        assert snapshot["copies"][copy_id]["collection_present"] is False
        assert [event["event"] for event in snapshot["history"]] == ["lent"]

        # A later reappearance and disappearance must not rewrite loan history.
        await inventory.async_reconcile_collection([imported])
        await inventory.async_reconcile_collection([])
        assert inventory.snapshot()["history"] == snapshot["history"]
        await inventory.async_return_copy(copy_id)
        final = inventory.snapshot()
        assert final["copies"][copy_id]["active_loan"] is None
        assert [event["event"] for event in final["history"]] == ["lent", "returned"]
        assert final["history"][0]["borrower"] == "Alex"
        assert final["history"][1]["borrower"] == "Alex"

    asyncio.run(asyncio.wait_for(refresh_and_lend(), timeout=5))


@pytest.mark.parametrize("resolution", ["present", "not_present", "manual"])
def test_resolve_match_persists_each_review_outcome_and_preserves_loan(resolution):
    inventory = _new_inventory()
    imported = {
        "name": "Review Game",
        "format": "physical",
        "platform": "Switch",
        "link": "https://www.dekudeals.com/items/review-game",
        "added_at": "2026-01-01",
    }
    asyncio.run(inventory.async_reconcile_collection([imported]))
    copy_id = next(iter(inventory.snapshot()["copies"]))

    asyncio.run(inventory.async_lend_copy(copy_id, "Alex", "2026-12-01"))
    inventory._data["copies"][copy_id]["needs_review"] = True
    inventory._data["copies"][copy_id]["review_reason"] = "test_review"

    asyncio.run(inventory.async_resolve_match(copy_id, resolution))
    snapshot = inventory.snapshot()
    item = snapshot["copies"][copy_id]

    assert item["match_confirmed"] is True
    assert item["needs_review"] is False
    assert item["review_reason"] is None
    assert item["active_loan"]["borrower"] == "Alex"
    assert [event["event"] for event in snapshot["history"]] == ["lent"]

    if resolution == "manual":
        assert item["source"] == "manual"
        assert item["source_identity"] is None
        assert item["source_fingerprint"] is None
        assert item["collection_present"] is None
    else:
        assert item["collection_present"] is (resolution == "present")

    reloaded = _new_inventory()
    assert reloaded.snapshot() == snapshot


def test_present_resolution_adopts_single_candidate_fingerprint_across_refresh():
    inventory = _new_inventory()
    old_row = {
        "name": "Fingerprint Review Game",
        "format": "physical",
        "platform": "Switch",
        "link": "https://www.dekudeals.com/items/fingerprint-review-game",
        "added_at": "2026-01-01",
    }
    new_row = {**old_row, "added_at": "2026-02-01"}

    asyncio.run(inventory.async_reconcile_collection([old_row]))
    copy_id = next(iter(inventory.snapshot()["copies"]))

    result = asyncio.run(inventory.async_reconcile_collection([new_row]))
    flagged = inventory.snapshot()["copies"][copy_id]
    assert result["ambiguous"] == 1
    assert flagged["needs_review"] is True
    assert len(flagged["review_candidate_fingerprints"]) == 1

    asyncio.run(inventory.async_resolve_match(copy_id, "present"))
    resolved = inventory.snapshot()["copies"][copy_id]
    assert resolved["source_fingerprint"] == flagged["review_candidate_fingerprints"][0]
    assert resolved["collection_present"] is True
    assert resolved["needs_review"] is False
    assert "review_candidate_fingerprints" not in resolved

    next_refresh = asyncio.run(inventory.async_reconcile_collection([new_row]))
    final = inventory.snapshot()
    assert next_refresh["created"] == 0
    assert next_refresh["ambiguous"] == 0
    assert final["copies"][copy_id]["needs_review"] is False
    assert final["copies"][copy_id]["collection_present"] is True
    assert final["copies"][copy_id]["source_fingerprint"] == resolved["source_fingerprint"]


def test_present_resolution_rejects_multiple_candidate_fingerprints():
    inventory = _new_inventory()
    old_row = {
        "name": "Ambiguous Review Game",
        "format": "physical",
        "platform": "Switch",
        "link": "https://www.dekudeals.com/items/ambiguous-review-game",
        "added_at": "2026-01-01",
    }
    new_rows = [
        {**old_row, "added_at": "2026-02-01"},
        {**old_row, "added_at": "2026-03-01"},
    ]
    asyncio.run(inventory.async_reconcile_collection([old_row]))
    copy_id = next(iter(inventory.snapshot()["copies"]))
    asyncio.run(inventory.async_reconcile_collection(new_rows))
    before = inventory.snapshot()

    with pytest.raises(InventoryError, match="no single confirmed source row"):
        asyncio.run(inventory.async_resolve_match(copy_id, "present"))

    assert inventory.snapshot() == before


def test_resolve_match_rejects_unknown_resolution_without_mutation():
    inventory = _new_inventory()
    copy_id = asyncio.run(inventory.async_register_copy("Review Game"))
    before = inventory.snapshot()

    with pytest.raises(InventoryError, match="Resolution must be"):
        asyncio.run(inventory.async_resolve_match(copy_id, "guess"))

    assert inventory.snapshot() == before
