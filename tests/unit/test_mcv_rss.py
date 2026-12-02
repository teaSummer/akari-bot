"""Unit tests for Minecraft version push settings."""

import re
from types import SimpleNamespace

from core.tester import Tester, func_case
from modules.mcv import BEDROCK_RELEASE_TITLE_PATTERN
from modules.mcv.gdk import (
    _format_gdk_version,
    _get_latest_gdk_version,
    _parse_gdk_filename,
)
from modules.oauth.microsoft import _build_xbl_auth_payload
from modules.mcv_rss import filter_version_sessions, version_updates_enabled
from modules.mcv_rss.mcbv import (
    filter_version_sessions as filter_bedrock_version_sessions,
    version_channel_enabled as bedrock_version_channel_enabled,
    version_updates_enabled as bedrock_version_updates_enabled,
)


def _session(target_data=None):
    return SimpleNamespace(target_union_info=SimpleNamespace(target_data=target_data or {}))


def _message_session(target_data=None):
    return SimpleNamespace(session_info=_session(target_data))


async def _test_java_defaults_and_overrides():
    return (
        version_updates_enabled(_session(), "all")
        and version_updates_enabled(_session(), "dev")
        and version_updates_enabled(_session(), "release")
        and not version_updates_enabled(_session(), "unknown")
        and not version_updates_enabled(_session({"mcv_rss_je_all": False}), "dev")
        and not version_updates_enabled(_session({"mcv_rss_je_all": False}), "release")
        and not version_updates_enabled(_session({"mcv_rss_je_dev": False}), "dev")
        and version_updates_enabled(_session({"mcv_rss_je_dev": False}), "release")
        and not version_updates_enabled(_session({"mcv_rss_je_release": False}), "release")
        and version_updates_enabled(_session({"mcv_rss_je_release": False}), "dev")
        and not version_updates_enabled(_session({"mcv_rss_je_all": False, "mcv_rss_je_dev": True}), "dev")
        and version_updates_enabled(_session({"mcv_rss_je_dev": True}), "dev")
        and version_updates_enabled(_session({"mcv_rss_je_all": "yes"}), "release")
        and not version_updates_enabled(_session({"mcv_rss_je_all": []}), "release")
        and version_updates_enabled(_session({"mcv_rss_je_all": None}), "release")
        and not version_updates_enabled(_message_session({"mcv_rss_je_all": False}), "dev")
    )


async def _test_java_filtering():
    sessions = [
        _session(),
        _session({"mcv_rss_je_all": False}),
        _session({"mcv_rss_je_dev": False}),
        _session({"mcv_rss_je_release": False}),
    ]
    return (
        filter_version_sessions(sessions, "dev") == [sessions[0], sessions[3]]
        and filter_version_sessions(sessions, "release") == [sessions[0], sessions[2]]
        and filter_version_sessions(sessions, "unknown") == []
    )


async def _test_bedrock_defaults_and_channels():
    return (
        bedrock_version_updates_enabled(_session(), "all")
        and bedrock_version_updates_enabled(_session(), "dev")
        and bedrock_version_updates_enabled(_session(), "release")
        and bedrock_version_channel_enabled(_session(), "release", "google")
        and bedrock_version_channel_enabled(_session(), "release", "official")
        and not bedrock_version_channel_enabled(_session(), "release", "gdk")
        and bedrock_version_channel_enabled(_session(), "dev", "official")
        and not bedrock_version_channel_enabled(_session(), "dev", "google")
        and not bedrock_version_channel_enabled(_session(), "dev", "gdk")
        and not bedrock_version_updates_enabled(_session({"mcv_rss_be_all": False}), "release")
        and not bedrock_version_updates_enabled(_session({"mcv_rss_be_release": False}), "release")
        and bedrock_version_updates_enabled(_session({"mcv_rss_be_release": False}), "dev")
        and not bedrock_version_channel_enabled(_session({"mcv_rss_be_release_google": False}), "release", "google")
        and bedrock_version_channel_enabled(_session({"mcv_rss_be_release_official": False}), "release", "google")
        and not bedrock_version_channel_enabled(_session({"mcv_rss_be_dev_official": False}), "dev", "official")
        and not bedrock_version_channel_enabled(_session({"mcv_rss_be_dev_gdk": True}), "dev", "gdk")
        and bedrock_version_updates_enabled(_session({"mcv_rss_be_dev_gdk": True}), "dev_gdk")
        and not bedrock_version_updates_enabled(_session({"mcv_rss_be_release_gdk": True}), "release_gdk")
        and not bedrock_version_updates_enabled(_message_session({"mcv_rss_be_all": False}), "dev")
    )


async def _test_bedrock_filtering():
    sessions = [
        _session(),
        _session({"mcv_rss_be_all": False}),
        _session({"mcv_rss_be_dev": False}),
        _session({"mcv_rss_be_dev_official": False}),
    ]
    return (
        filter_bedrock_version_sessions(sessions, "dev", "official") == [sessions[0], sessions[1], sessions[3]]
        and filter_bedrock_version_sessions(sessions, "release", "google") == [sessions[0], sessions[2], sessions[3]]
        and filter_bedrock_version_sessions(sessions, "dev", "google") == []
    )


async def _test_official_bedrock_release_title():
    def parse(title: str) -> str | None:
        match = re.match(BEDROCK_RELEASE_TITLE_PATTERN, title, re.IGNORECASE)
        return match.group("version") if match else None

    return (
        parse("Minecraft: Bedrock Edition 26.63 Hotfix Changelog") == "26.63"
        and parse("Minecraft: Bedrock Edition 26.60 Changelog") == "26.60"
        and parse("Minecraft: Bedrock Edition - 1.21.120 (Bedrock)") == "1.21.120"
        and parse("Minecraft - 1.21.120 (Bedrock)") == "1.21.120"
        and parse("1.21.120 Changelog") is None
    )


async def _test_gdk_auth_payload():
    payload = _build_xbl_auth_payload("access-token")
    return (
        payload["RelyingParty"] == "http://auth.xboxlive.com" and payload["Properties"]["RpsTicket"] == "t=access-token"
    )


async def _test_gdk_version_parsing():
    return (
        _format_gdk_version("1.26.5203.0") == "1.26.52.3"
        and _format_gdk_version("1.26.301.0") == "1.26.3.1"
        and _parse_gdk_filename("Microsoft.MinecraftUWP_1.26.5203.0_x64__8wekyb3d8bbwe.msixvc") == "1.26.52.3"
        and _parse_gdk_filename("update-1.26.5203.0.abcdef.xsp") is None
        and _parse_gdk_filename(
            "98bd2335/1.26.5203.0.abcdef/Microsoft.MinecraftWindowsBeta_1.26.5203.0_x64__8wekyb3d8bbwe.msixvc"
        )
        == "1.26.52.3"
        and _parse_gdk_filename("update-1.26.5203.xsp") is None
        and _get_latest_gdk_version(
            [
                {"FileName": "Microsoft.MinecraftUWP_1.26.6501.0_x64__8wekyb3d8bbwe.msixvc"},
                {"FileName": "Microsoft.MinecraftWindowsBeta_1.26.7000.70_x64__8wekyb3d8bbwe.msixvc"},
                {"FileName": "update-1.27.0040.0.abcdef.xsp"},
                {
                    "RelativeUrl": "8faf62df/1.27.0040.0/Microsoft.MinecraftWindowsBeta_1.27.0040.0_x64__8wekyb3d8bbwe.msixvc"
                },
            ]
        )
        == "1.26.70.0"
    )


@func_case
async def test_mcv_rss_version_push_settings(tester: Tester):
    await tester.test(_test_java_defaults_and_overrides, "Minecraft Java 版版本推送默认值与群组覆盖测试")
    await tester.test(_test_java_filtering, "Minecraft Java 版版本推送场景过滤测试")
    await tester.test(_test_bedrock_defaults_and_channels, "Minecraft 基岩版版本推送渠道与群组覆盖测试")
    await tester.test(_test_bedrock_filtering, "Minecraft 基岩版版本推送场景过滤测试")
    await tester.test(_test_gdk_version_parsing, "Minecraft GDK 版本解析测试")
    await tester.test(_test_gdk_auth_payload, "Minecraft GDK Xbox Live 身份验证参数测试")
    await tester.test(_test_official_bedrock_release_title, "Minecraft 官方基岩版正式版标题解析测试")
    return tester
