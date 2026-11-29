"""Tests for defensive parsing of persisted module policy data."""

from types import SimpleNamespace

from modules.core.hooks.policies import _global_module_blocks


def test_global_module_blocks_accepts_only_string_lists():
    assert _global_module_blocks(SimpleNamespace(sender_data={"global_module_blocks": ["wordle", "all"]})) == {
        "wordle",
        "all",
    }


def test_global_module_blocks_ignores_malformed_persisted_data():
    assert _global_module_blocks(SimpleNamespace(sender_data={"global_module_blocks": "not-all"})) == set()
    assert _global_module_blocks(SimpleNamespace(sender_data={"global_module_blocks": ["wordle", None, 1]})) == {
        "wordle"
    }
    assert _global_module_blocks(SimpleNamespace(sender_data=None)) == set()
