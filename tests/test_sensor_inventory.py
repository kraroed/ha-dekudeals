"""Regression tests for the physical possession sensor attributes."""

from custom_components.dekudeals.sensor import (
    INVENTORY_DESCRIPTIONS,
    InventorySensor,
)


class FakeInventory:
    def __init__(self, copies):
        self._snapshot = {"copies": {item["copy_id"]: item for item in copies}, "history": []}

    def snapshot(self):
        return self._snapshot


def test_in_possession_count_and_attributes_exclude_lent_copies():
    copies = [
        {"copy_id": "owned-a", "game": "Game A", "active_loan": None},
        {
            "copy_id": "lent-b",
            "game": "Game B",
            "active_loan": {"borrower": "Alex"},
        },
        {"copy_id": "owned-c", "game": "Game C", "active_loan": None},
    ]
    description = next(
        item for item in INVENTORY_DESCRIPTIONS if item.key == "in_possession"
    )
    sensor = InventorySensor(FakeInventory(copies), "entry", description, None)

    assert sensor.native_value == 2
    attributes = sensor.extra_state_attributes
    assert [item["copy_id"] for item in attributes["copies"]] == [
        "owned-a",
        "owned-c",
    ]
    assert attributes["items_truncated"] is False


def test_in_possession_treats_missing_loan_field_as_not_lent():
    copies = [
        {"copy_id": "legacy-copy", "game": "Legacy Game"},
        {
            "copy_id": "lent-copy",
            "game": "Lent Game",
            "active_loan": {"borrower": "Jordan"},
        },
    ]
    description = next(
        item for item in INVENTORY_DESCRIPTIONS if item.key == "in_possession"
    )
    sensor = InventorySensor(FakeInventory(copies), "entry", description, None)

    assert sensor.native_value == 1
    assert [item["copy_id"] for item in sensor.extra_state_attributes["copies"]] == [
        "legacy-copy"
    ]
