import re
from datetime import datetime

import orjson
from bs4 import BeautifulSoup


from core.builtins.bot import Bot
from core.builtins.message.chain import MessageChain
from core.builtins.message.internal import I18NContext, FormattedTime
from core.component import module
from core.config.core import CoreConfig
from core.logger import Logger
from core.scheduler import IntervalTrigger
from core.utils.http import get_url
from core.utils.storedata import get_stored_list, update_stored_list
from core.utils.web_render import web_render, SourceOptions

SNAPSHOT_PATTERN = re.compile(r"^(?P<major>[\d.]+)-snapshot-?(?P<patch>\d+)$")
OLD_SNAPSHOT_PATTERN = re.compile(r"^(1\d)|(2[0-5])[w|W]\d{2}[A-Fa-f]$")
PRERELEASE_PATTERN = re.compile(r"^(?P<major>[\d.]+)-pre-?(?P<patch>\d+)$")
RELEASE_CANDIDATE_PATTERN = re.compile(r"^(?P<major>[\d.]+)-rc-?(?P<patch>\d+)$")
RELEASE_PATTERN = re.compile(r"^\d{1,2}\.\d+(\.\d+)?$")

CHANGELOG_URL_PREFIX = "https://www.minecraft.net/en-us/article/minecraft"

BETA_PREVIEW_SECTION_URL = (
    "https://feedback.minecraft.net/hc/en-us/sections/360001185332-Beta-and-Preview-Information-and-Changelogs"
)
VERSION_UPDATE_TARGET_KEYS = {
    "all": "mcv_rss_je_all",
    "dev": "mcv_rss_je_dev",
    "release": "mcv_rss_je_release",
}
VERSION_UPDATE_DEFAULTS = {"all": True, "dev": True, "release": True}


def _get_version_target_data(session):
    target_union_info = getattr(session, "target_union_info", None)
    if target_union_info is None:
        session_info = getattr(session, "session_info", None)
        target_union_info = getattr(session_info, "target_union_info", None)
    target_data = getattr(target_union_info, "target_data", {}) if target_union_info else {}
    return target_data if isinstance(target_data, dict) else {}


def version_updates_enabled(session, channel: str) -> bool:
    if channel not in VERSION_UPDATE_TARGET_KEYS:
        return False
    target_data = _get_version_target_data(session)
    if not bool(target_data.get(VERSION_UPDATE_TARGET_KEYS["all"], VERSION_UPDATE_DEFAULTS["all"])):
        return False
    return bool(target_data.get(VERSION_UPDATE_TARGET_KEYS[channel], VERSION_UPDATE_DEFAULTS[channel]))


def filter_version_sessions(session_list, channel: str):
    return [session for session in session_list if version_updates_enabled(session, channel)]


async def post_version_update(module_name: str, message: MessageChain, channel: str):
    sessions = await Bot.get_enabled_this_module(module_name)
    await Bot.post_message(
        module_name,
        message=message,
        session_list=filter_version_sessions(sessions, channel),
    )


def get_changelog_url(version: str) -> str | None:
    """Generate changelog url of the given minecraft version id"""
    if m := re.match(SNAPSHOT_PATTERN, version):
        return f"{CHANGELOG_URL_PREFIX}-{m.group('major').replace('.', '-')}-snapshot-{m.group('patch')}"
    if m := re.match(PRERELEASE_PATTERN, version):
        return f"{CHANGELOG_URL_PREFIX}-{m.group('major').replace('.', '-')}-pre-release-{m.group('patch')}"
    if m := re.match(RELEASE_CANDIDATE_PATTERN, version):
        return f"{CHANGELOG_URL_PREFIX}-{m.group('major').replace('.', '-')}-release-candidate-{m.group('patch')}"
    if re.match(RELEASE_PATTERN, version):
        return f"{CHANGELOG_URL_PREFIX}-java-edition-{version.replace('.', '-')}"
    if re.match(OLD_SNAPSHOT_PATTERN, version):
        return f"{CHANGELOG_URL_PREFIX}-snapshot-{version}"
    return None


async def get_article(version):
    link = get_changelog_url(version)
    try:
        if link:
            html = await web_render.source(SourceOptions(url=str(link)))

            soup = BeautifulSoup(html, "html.parser")

            title = soup.find("h1")
            if title and title.text == "404":
                return "", ""
            if title:
                return link, title.text
    except Exception:
        if CoreConfig.debug:
            Logger.exception()
    return "", ""


startup_mute = True

mcv_rss = module(
    "mcv-rss",
    developers=["OasisAkari", "Dianliang233"],
    desc="{I18N:mcv_rss.help.mcv-rss.desc}",
    alias=["mcv_rss", "mcvrss"],
    doc=True,
    rss=True,
)


@mcv_rss.command(
    "{{I18N:mcv_rss.help.status}}",
    available_without_enable=True,
)
async def _(msg: Bot.MessageSession):
    status = []
    for channel in ("all", "dev", "release"):
        status.append(
            I18NContext(
                "mcv_rss.message.settings.status",
                edition="JE",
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


@mcv_rss.command(
    "<edition> <channel> <action> {{I18N:mcv_rss.help.settings}}",
    required_admin=True,
    available_without_enable=True,
)
async def _(msg: Bot.MessageSession, edition: str, channel: str, action: str):
    edition = edition.lower()
    channel = channel.lower()
    action = action.lower()
    if edition != "je":
        await msg.finish(I18NContext("mcv_rss.message.settings.invalid-edition"))
    if channel not in VERSION_UPDATE_TARGET_KEYS:
        await msg.finish(I18NContext("mcv_rss.message.settings.invalid-channel"))
    if action not in {"on", "off", "status"}:
        await msg.finish(I18NContext("mcv_rss.message.settings.invalid-action"))

    enabled = version_updates_enabled(msg, channel)
    if action == "status":
        await msg.finish(
            I18NContext(
                "mcv_rss.message.settings.status",
                channel=channel,
                enabled=str(
                    I18NContext("mcv_rss.message.settings.enabled" if enabled else "mcv_rss.message.settings.disabled")
                ),
            )
        )

    new_value = action == "on"
    await msg.session_info.target_union_info.edit_target_data(VERSION_UPDATE_TARGET_KEYS[channel], new_value)
    await msg.finish(
        I18NContext(
            "mcv_rss.message.settings.updated",
            channel=channel,
            enabled=str(
                I18NContext("mcv_rss.message.settings.enabled" if new_value else "mcv_rss.message.settings.disabled")
            ),
        )
    )


# for future use

# mcv_jira_rss = module(
#     "mcv_jira_rss",
#     developers=["OasisAkari", "Dianliang233"],
#     recommend_modules=["mcv_rss"],
#     desc="{I18N:mcv_rss.help.mcv-jira-rss.desc}",
#     alias="mcvjirarss",
#     doc=True,
#     rss=True,
# )
#
#
# @mcv_jira_rss.hook()
# async def _(fetch: Bot, ctx: Bot.ModuleHookContext):
#     await fetch.post_message("mcv_jira_rss", **ctx.args)


@mcv_rss.schedule(IntervalTrigger(seconds=60))
async def _():
    global startup_mute
    url = "https://piston-meta.mojang.com/mc/game/version_manifest.json"
    try:
        verlist = await get_stored_list(Bot.Info.client_name, "mcv_rss")
        file = orjson.loads(await get_url(url, attempt=1, logging_err_resp=False))
        latest = file.get("latest", {})
        release = latest.get("release", "")
        snapshot = latest.get("snapshot", "")
        time_release = 0
        time_snapshot = 0
        for v in file.get("versions", []):
            if v.get("id") == release:
                time_release = datetime.fromisoformat(v.get("releaseTime", "")).timestamp()
            if v.get("id") == snapshot:
                time_snapshot = datetime.fromisoformat(v.get("releaseTime", "")).timestamp()

        if release and release not in verlist:
            Logger.info(f"Huh, we found {release}.")
            if not startup_mute:
                await post_version_update(
                    "mcv-rss",
                    MessageChain.assign(
                        [
                            I18NContext(
                                "mcv_rss.message.mcv-rss.release",
                                version=release,
                                record_time=FormattedTime(time_release, simple=True),
                                posted_time=FormattedTime(datetime.now().timestamp(), simple=True),
                            )
                        ]
                    ),
                    "release",
                )
            verlist.append(release)
            await update_stored_list(Bot.Info.client_name, "mcv_rss", verlist)
            article = await get_article(release)
            if article[0] != "":
                news_titles = await get_stored_list(Bot.Info.client_name, "mcnews")
                if article[1] not in news_titles:
                    if not startup_mute:
                        await post_version_update(
                            "minecraft-news",
                            MessageChain.assign(
                                [
                                    I18NContext(
                                        "minecraft_news.message.update_log",
                                        version=release,
                                        article=article[0],
                                    )
                                ]
                            ),
                            "release",
                        )
                    news_titles.append(article[1])
                    await update_stored_list(Bot.Info.client_name, "mcnews", news_titles)

        if snapshot and snapshot not in verlist:
            Logger.info(f"Huh, we found {snapshot}.")
            if not startup_mute:
                await post_version_update(
                    "mcv-rss",
                    MessageChain.assign(
                        [
                            I18NContext(
                                "mcv_rss.message.mcv-rss.snapshot",
                                version=snapshot,
                                record_time=FormattedTime(time_snapshot, simple=True),
                                posted_time=FormattedTime(datetime.now().timestamp(), simple=True),
                            )
                        ]
                    ),
                    "dev",
                )
            verlist.append(snapshot)
            await update_stored_list(Bot.Info.client_name, "mcv_rss", verlist)
        startup_mute = False
    except Exception:
        if CoreConfig.debug:
            Logger.exception()
