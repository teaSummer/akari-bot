"""Unit tests for Minecraft version push settings."""

from types import SimpleNamespace

from core.tester import Tester, func_case
from modules.mcv_rss import filter_version_sessions, version_updates_enabled


def _session(target_data=None):
    return SimpleNamespace(target_union_info=SimpleNamespace(target_data=target_data or {}))


def _message_session(target_data=None):
    return SimpleNamespace(session_info=_session(target_data))


async def _test_defaults_and_overrides():
    return (
        version_updates_enabled(_session(), "je", "all")
        and version_updates_enabled(_session(), "je", "dev")
        and version_updates_enabled(_session(), "je", "release")
        and version_updates_enabled(_session(), "be", "all")
        and not version_updates_enabled(_session(), "be", "dev")
        and version_updates_enabled(_session(), "be", "release")
        and not version_updates_enabled(_session({"mcv_rss_je_all": False}), "je", "release")
        and not version_updates_enabled(_session({"mcv_rss_je_dev": False}), "je", "dev")
        and version_updates_enabled(_session({"mcv_rss_je_dev": False}), "je", "release")
        and not version_updates_enabled(_message_session({"mcv_rss_be_all": False}), "be", "dev")
        and version_updates_enabled(_session({"mcv_rss_be_dev": True}), "be", "dev")
        and version_updates_enabled(_session({"mcv_rss_je_all": "yes"}), "je", "release")
        and not version_updates_enabled(_session({"mcv_rss_je_all": []}), "je", "release")
        and version_updates_enabled(_session({"mcv_rss_je_all": None}), "je", "release")
    )


async def _test_filtering():
    sessions = [
        _session(),
        _session({"mcv_rss_je_all": False}),
        _session({"mcv_rss_je_dev": False}),
        _session({"mcv_rss_be_dev": True}),
    ]
    return (
        filter_version_sessions(sessions, "je", "dev") == [sessions[0], sessions[3]]
        and filter_version_sessions(sessions, "je", "release") == [sessions[0], sessions[2], sessions[3]]
        and filter_version_sessions(sessions, "be", "dev") == [sessions[3]]
    )


@func_case
async def test_mcv_rss_version_push_settings(tester: Tester):
    await tester.test(_test_defaults_and_overrides, "Minecraft 版本推送默认值与群组覆盖测试")
    await tester.test(_test_filtering, "Minecraft 版本推送场景过滤测试")
    return tester
