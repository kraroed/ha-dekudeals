"""Regression tests for config-entry fallback option clearing."""

from custom_components.dekudeals.config_helpers import (
    build_options,
    get_collection_fallback,
)
from custom_components.dekudeals.const import (
    CONF_COLLECTION_JSON,
    CONF_THEGAMESDB_API_KEY,
)


def test_cleared_fallback_is_persisted_and_overrides_setup_data_after_reload():
    original_fallback = '{"items":[{"name":"Old offline copy"}]}'

    # Options flow stores the empty string instead of omitting the key.
    saved_options = build_options("   ", "  api-key  ")
    assert saved_options[CONF_COLLECTION_JSON] == ""
    assert saved_options[CONF_THEGAMESDB_API_KEY] == "api-key"

    # A subsequent config-entry setup must honor that explicit empty value.
    reloaded_fallback = get_collection_fallback(
        {CONF_COLLECTION_JSON: original_fallback},
        saved_options,
    )
    assert reloaded_fallback == ""


def test_missing_fallback_option_preserves_setup_time_fallback():
    original_fallback = '{"items":[{"name":"Offline copy"}]}'

    assert get_collection_fallback(
        {CONF_COLLECTION_JSON: original_fallback},
        {},
    ) == original_fallback


def test_nonempty_fallback_option_replaces_setup_time_fallback():
    original_fallback = '{"items":[{"name":"Old offline copy"}]}'
    replacement = '{"items":[{"name":"New offline copy"}]}'

    saved_options = build_options(replacement, "")

    assert get_collection_fallback(
        {CONF_COLLECTION_JSON: original_fallback},
        saved_options,
    ) == replacement
