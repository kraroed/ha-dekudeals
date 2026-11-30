"""Pure helpers for config-entry fallback option precedence."""

from __future__ import annotations

from typing import Any

from .const import CONF_COLLECTION_JSON, CONF_THEGAMESDB_API_KEY


def build_options(fallback_json: str, api_key: str) -> dict[str, str]:
    """Persist fallback and API-key values, including an explicitly empty fallback."""
    return {
        CONF_COLLECTION_JSON: fallback_json.strip(),
        CONF_THEGAMESDB_API_KEY: api_key.strip(),
    }


def get_collection_fallback(
    entry_data: dict[str, Any], entry_options: dict[str, Any]
) -> str | None:
    """Prefer options even when the saved fallback was intentionally cleared."""
    return entry_options.get(
        CONF_COLLECTION_JSON, entry_data.get(CONF_COLLECTION_JSON)
    )
