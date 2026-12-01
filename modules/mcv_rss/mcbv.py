import asyncio

from google_play_scraper import app as google_play_scraper

from core.builtins.bot import Bot
from core.builtins.message.chain import MessageChain
from core.builtins.message.internal import I18NContext
from core.component import module
from core.config.core import CoreConfig
from core.constants import Secret
from core.logger import Logger
from core.scheduler import IntervalTrigger
from core.utils.storedata import get_stored_list, update_stored_list
from modules.mcv.config import MCVSecretConfig
from modules.mcv.gdk import get_gdk_version
from modules.mcv.mcv import _get_official_bedrock_release_version, _get_official_beta_preview_version

VERSION_UPDATE_TARGET_KEYS = {
    "all": "mcv_rss_be_all",
    "dev": "mcv_rss_be_dev",
    "release": "mcv_rss_be_release",
    "release_google": "mcv_rss_be_release_google",
    "release_official": "mcv_rss_be_release_official",
    "release_gdk": "mcv_rss_be_release_gdk",
    "dev_official": "mcv_rss_be_dev_official",
    "dev_gdk": "mcv_rss_be_dev_gdk",
}
VERSION_UPDATE_DEFAULTS = {
    "all": True,
    "dev": True,
    "release": True,
    "release_google": True,
    "release_official": True,
    "release_gdk": False,
    "dev_official": True,
    "dev_gdk": False,
}


def _get_version_target_data(session):
    target_union_info = getattr(session, "target_union_info", None)
    if target_union_info is None:
        session_info = getattr(session, "session_info", None)
        target_union_info = getattr(session_info, "target_union_info", None)
    target_data = getattr(target_union_info, "target_data", {}) if target_union_info else {}
    return target_data if isinstance(target_data, dict) else {}


def _bedrock_platforms(channel: str) -> tuple[str, ...]:
    return ("official", "gdk") if channel == "dev" else ("google", "official", "gdk")


def version_updates_enabled(session, channel: str) -> bool:
    if channel not in VERSION_UPDATE_TARGET_KEYS:
        return False
    target_data = _get_version_target_data(session)
    edition_defaults = VERSION_UPDATE_DEFAULTS.copy()
    if MCVSecretConfig.gdk_refresh_token:
        edition_defaults["release_gdk"] = True
        edition_defaults["dev_gdk"] = True

    if not bool(target_data.get(VERSION_UPDATE_TARGET_KEYS["all"], edition_defaults["all"])):
        return False
    if channel == "all":
        return True

    if channel in {"dev", "release"}:
        if not bool(target_data.get(VERSION_UPDATE_TARGET_KEYS[channel], edition_defaults[channel])):
            return False
        return any(
            bool(
                target_data.get(
                    VERSION_UPDATE_TARGET_KEYS[f"{channel}_{platform}"],
                    edition_defaults[f"{channel}_{platform}"],
                )
            )
            for platform in _bedrock_platforms(channel)
        )

    for base_channel in ("dev", "release"):
        if channel.startswith(f"{base_channel}_"):
            platform = channel.removeprefix(f"{base_channel}_")
            if platform not in _bedrock_platforms(base_channel):
                return False
            return bool(
                target_data.get(VERSION_UPDATE_TARGET_KEYS[base_channel], edition_defaults[base_channel])
            ) and bool(target_data.get(VERSION_UPDATE_TARGET_KEYS[channel], edition_defaults[channel]))
    return False


def version_channel_enabled(session, channel: str, platform: str | None = None) -> bool:
    if platform:
        if channel not in {"dev", "release"} or platform not in _bedrock_platforms(channel):
            return False
        return version_updates_enabled(session, f"{channel}_{platform}")
    return version_updates_enabled(session, channel)


def filter_version_sessions(session_list, channel: str, platform: str | None = None):
    return [session for session in session_list if version_channel_enabled(session, channel, platform)]


async def post_version_update(
    module_name: str,
    message: MessageChain,
    channel: str,
    platform: str | None = None,
):
    sessions = await Bot.get_enabled_this_module(module_name)
    await Bot.post_message(
        module_name,
        message=message,
        session_list=filter_version_sessions(sessions, channel, platform),
    )


async def get_bedrock_release_version() -> str:
    return await _get_official_bedrock_release_version() or ""


async def get_bedrock_preview_version() -> str:
    return await _get_official_beta_preview_version() or ""


startup_mute = True

mcbv_rss = module(
    "mcbv-rss",
    developers=["OasisAkari"],
    desc="{I18N:mcbv_rss.help.mcbv-rss.desc}",
    alias=["mcbv_rss", "mcbvrss"],
    doc=True,
    rss=True,
)


@mcbv_rss.command(
    "{{I18N:mcbv_rss.help.status}}",
    available_without_enable=True,
)
async def _(msg: Bot.MessageSession):
    status = []
    for channel in (
        "all",
        "dev",
        "release",
        "release_google",
        "release_official",
        "release_gdk",
        "dev_official",
        "dev_gdk",
    ):
        status.append(
            I18NContext(
                "mcbv_rss.message.settings.status",
                channel=channel,
                enabled=str(
                    I18NContext(
                        "mcv_rss.message.settings.enabled"
                        if version_updates_enabled(msg, channel)
                        else "mcv_rss.message.settings.disabled"
                    )
                ),
            )
        )
    await msg.finish(MessageChain.assign(status))


async def _update_version_setting(
    msg: Bot.MessageSession,
    channel: str,
    action: str,
    platform: str | None = None,
):
    channel = channel.lower()
    action = action.lower()
    platform = platform.lower() if platform else None
    if channel not in {"all", "dev", "release"}:
        await msg.finish(I18NContext("mcbv_rss.message.settings.invalid-channel"))
    if action not in {"on", "off", "status"}:
        await msg.finish(I18NContext("mcbv_rss.message.settings.invalid-action"))
    if platform and (channel == "all" or platform not in _bedrock_platforms(channel)):
        await msg.finish(I18NContext("mcbv_rss.message.settings.invalid-platform"))

    if platform:
        enabled = version_channel_enabled(msg, channel, platform)
        target_keys = [VERSION_UPDATE_TARGET_KEYS[f"{channel}_{platform}"]]
        channel_name = f"{channel}_{platform}"
    else:
        enabled = version_updates_enabled(msg, channel)
        target_keys = (
            [VERSION_UPDATE_TARGET_KEYS[f"{channel}_{name}"] for name in _bedrock_platforms(channel)]
            if channel in {"dev", "release"}
            else [VERSION_UPDATE_TARGET_KEYS[channel]]
        )
        channel_name = channel

    if action == "status":
        await msg.finish(
            I18NContext(
                "mcbv_rss.message.settings.status",
                channel=channel_name,
                enabled=str(
                    I18NContext("mcv_rss.message.settings.enabled" if enabled else "mcv_rss.message.settings.disabled")
                ),
            )
        )

    new_value = action == "on"
    for target_key in target_keys:
        await msg.session_info.target_union_info.edit_target_data(target_key, new_value)
    await msg.finish(
        I18NContext(
            "mcbv_rss.message.settings.updated",
            channel=channel_name,
            enabled=str(
                I18NContext("mcv_rss.message.settings.enabled" if new_value else "mcv_rss.message.settings.disabled")
            ),
        )
    )


@mcbv_rss.command(
    "<channel> <action> {{I18N:mcbv_rss.help.settings}}",
    required_admin=True,
    available_without_enable=True,
)
async def _(msg: Bot.MessageSession, channel: str, action: str):
    await _update_version_setting(msg, channel, action)


@mcbv_rss.command(
    "<channel> <platform> <action> {{I18N:mcbv_rss.help.settings}}",
    required_admin=True,
    available_without_enable=True,
)
async def _(msg: Bot.MessageSession, channel: str, platform: str, action: str):
    await _update_version_setting(msg, channel, action, platform)


@mcbv_rss.schedule(IntervalTrigger(seconds=180))
async def _():
    global startup_mute
    sources = (
        ("release", "google", "com.mojang.minecraftpe", "google"),
        ("release", "gdk", None, "gdk"),
        ("release", "official", None, "official_release"),
        ("dev", "official", None, "preview"),
        ("dev", "gdk", None, "gdk"),
    )
    for channel, platform, source, source_type in sources:
        try:
            if source_type == "google":
                if Secret.ip_country == "China" or not Secret.ip_country:
                    continue
                version_data = await asyncio.to_thread(google_play_scraper, source, lang="en", country="us")
                version = version_data.get("version", "") if isinstance(version_data, dict) else ""
            elif source_type == "official_release":
                version = await get_bedrock_release_version()
            elif source_type == "preview":
                version = await get_bedrock_preview_version()
            elif source_type == "gdk":
                version = await get_gdk_version("release" if channel == "release" else "preview")
            else:
                version = ""
            if not version:
                continue

            storage_key = f"mcbv_rss_{channel}_{platform}"
            versions = await get_stored_list(Bot.Info.client_name, storage_key)
            if version in versions:
                continue

            Logger.info(f"Huh, we found Bedrock {channel} {platform} {version}.")
            if not startup_mute:
                message_key = "mcbv_rss.message.mcbv-rss.preview" if channel == "dev" else "mcbv_rss.message.mcbv-rss"
                await post_version_update(
                    "mcbv-rss",
                    MessageChain.assign(
                        [
                            I18NContext(
                                message_key,
                                version=version,
                                platform=platform,
                            )
                        ]
                    ),
                    channel,
                    platform,
                )
            versions.append(version)
            await update_stored_list(Bot.Info.client_name, storage_key, versions)
        except Exception:
            if CoreConfig.debug:
                Logger.exception()
    startup_mute = False
