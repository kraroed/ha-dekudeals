"""Direct tests for the live collection fetch and saved-export fallback."""

import asyncio

import aiohttp
import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.dekudeals import coordinator as coordinator_module
from custom_components.dekudeals.coordinator import DekuDealsCoordinator


class FakeResponse:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error

    async def __aenter__(self):
        if self.error:
            raise self.error
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    def raise_for_status(self):
        return None

    async def json(self, content_type=None):
        return self.payload


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.requested_url = None

    def get(self, url):
        self.requested_url = url
        return self.response


def _coordinator(monkeypatch, response, fallback_json=None, collection_url=None):
    session = FakeSession(response)
    coordinator = object.__new__(DekuDealsCoordinator)
    coordinator.hass = object()
    coordinator.collection_url = collection_url or "https://www.dekudeals.com/collection/example"
    coordinator.fallback_json = fallback_json
    coordinator.platform = "Switch"

    async def enrich(_self, items):
        return items

    monkeypatch.setattr(
        DekuDealsCoordinator, "_async_enrich_metadata", enrich
    )
    monkeypatch.setattr(
        coordinator_module, "async_get_clientsession", lambda _hass: session
    )
    return coordinator, session


def test_coordinator_fetches_live_json_export(monkeypatch):
    coordinator, session = _coordinator(
        monkeypatch,
        FakeResponse({"items": [{"name": "Live Game", "platform": "Switch"}]}),
    )

    items = asyncio.run(coordinator._async_update_data())

    assert session.requested_url == (
        "https://www.dekudeals.com/collection/example.json"
    )
    assert [item["name"] for item in items] == ["Live Game"]


def test_coordinator_uses_saved_json_when_live_fetch_fails(monkeypatch):
    coordinator, session = _coordinator(
        monkeypatch,
        FakeResponse(error=aiohttp.ClientError("offline")),
        fallback_json='{"items":[{"name":"Saved Game","platform":"Switch"}]}',
    )

    items = asyncio.run(coordinator._async_update_data())

    assert session.requested_url.endswith("/example.json")
    assert [item["name"] for item in items] == ["Saved Game"]


def test_coordinator_raises_when_live_fetch_fails_without_fallback(monkeypatch):
    coordinator, _session = _coordinator(
        monkeypatch,
        FakeResponse(error=aiohttp.ClientError("offline")),
    )

    with pytest.raises(UpdateFailed, match="Unable to refresh DekuDeals collection"):
        asyncio.run(coordinator._async_update_data())


def test_coordinator_rejects_invalid_saved_fallback(monkeypatch):
    coordinator, _session = _coordinator(
        monkeypatch,
        FakeResponse(error=aiohttp.ClientError("offline")),
        fallback_json='{"items":"not a list"}',
    )

    with pytest.raises(UpdateFailed, match="Both the live collection and saved export are invalid"):
        asyncio.run(coordinator._async_update_data())
