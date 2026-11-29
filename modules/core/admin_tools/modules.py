from copy import deepcopy

from core.builtins.bot import Bot
from core.builtins.message.internal import I18NContext, Plain
from core.builtins.parser.command import CommandParser
from core.builtins.session.tasks import SessionTaskManager
from core.component import module
from core.constants.exceptions import InvalidHelpDocTypeError
from core.database.models import ModuleStatus, SenderUnionInfo
from core.loader import ModulesManager
from core.logger import Logger
from core.utils.game import PlayState
from modules.core.common_tools.help import check_context_admin, modules_list_help

# 模块受限成因到提示文案的映射，键取自 Module.unsupported_reason() 的返回值。
UNSUPPORTED_PROMPTS = {
    "rss": "core.message.module.enable.unsupported_rss",
    "regex": "core.message.module.enable.unsupported_regex",
    "event": "core.message.module.enable.unsupported_event",
}

# 机器人平台权限到中文名称的映射；未登记的权限直接回退为字段名，避免误报为其他能力。
BOT_PERMISSION_PROMPTS = {
    "can_read_all_messages": "core.message.module.bot_permission.read_all_messages",
    "can_send_messages": "core.message.module.bot_permission.send_messages",
    "can_send_proactive_messages": "core.message.module.bot_permission.send_proactive_messages",
    "can_manage_messages": "core.message.module.bot_permission.manage_messages",
    "can_manage_members": "core.message.module.bot_permission.manage_members",
    "can_restrict_members": "core.message.module.bot_permission.restrict_members",
    "can_react": "core.message.module.bot_permission.react",
}


def format_bot_permissions(msg: Bot.MessageSession, permissions: list[str]) -> str:
    locale = msg.session_info.locale
    return locale.t("message.delimiter").join(
        locale.t(
            BOT_PERMISSION_PROMPTS.get(permission, "core.message.module.bot_permission.unknown"),
            permission=permission.removeprefix("permissions."),
        )
        for permission in permissions
    )


m = module(
    "module",
    base=True,
    alias={
        "enable": "module enable",
        "disable": "module disable",
        "load": "module load",
        "reload": "module reload",
        "unload": "module unload",
    },
    doc=True,
)


@m.command(
    [
        "limit reset <module> {{I18N:core.help.setup.module.limit.reset}}",
        "limit <module> <limit> <window> <scope> {{I18N:core.help.setup.module.limit}}",
        "cooldown reset <module> <scope> {{I18N:core.help.setup.module.cooldown.reset}}",
        "cooldown <module> <second> <scope> {{I18N:core.help.setup.module.cooldown.module}}",
        "block reset <module> [<member>] {{I18N:core.help.setup.module.block.reset}}",
        "block <module> [<member>] {{I18N:core.help.setup.module.block}}",
        "{{I18N:core.help.setup.module}}",
    ],
    required_admin=True,
)
async def _(msg: Bot.MessageSession):
    parsed_msg = msg.parsed_msg or {}
    action = next((name for name in ("limit", "cooldown", "block") if parsed_msg.get(name, False)), "")
    if not action:
        target_data = msg.session_info.target_union_info.target_data or {}
        configured = target_data.get("module_rate_limits") or {}
        limit_lines = []
        for name, config in sorted(configured.items()):
            if not isinstance(config, dict):
                continue
            if "limit" in config or "scope" in config:
                config = {
                    "member": {
                        "limit": int(config.get("limit", 0)),
                        "window": int(config.get("window", 60)),
                    }
                }
            for scope in ("member", "group"):
                value = config.get(scope)
                if not isinstance(value, dict):
                    continue
                try:
                    limit = int(value.get("limit", 0))
                    window = int(value.get("window", 60))
                except (TypeError, ValueError):
                    continue
                if limit > 0:
                    limit_lines.append(
                        I18NContext(
                            "core.message.setup.module-limit.list.item",
                            module=name,
                            limit=limit,
                            window=window,
                            scope=scope,
                        )
                    )

        configured_blocks = target_data.get("module_blocks") or {}
        block_lines = []
        for name, config in sorted(configured_blocks.items()):
            if not isinstance(config, dict):
                continue
            if config.get("group"):
                block_lines.append(I18NContext("core.message.setup.module-block.list.item.group", module=name))
            for member_id in config.get("members") or []:
                block_lines.append(
                    I18NContext("core.message.setup.module-block.list.item.member", module=name, member=member_id)
                )

        cooldown_lines = []
        for name, config in sorted((target_data.get("module_cooldowns") or {}).items()):
            if not isinstance(config, dict):
                continue
            for scope in ("member", "group"):
                seconds = int(config.get(scope, 0) or 0)
                if seconds > 0:
                    cooldown_lines.append(
                        I18NContext(
                            "core.message.setup.module.list.cooldown.item",
                            module="全部模块" if name == "all" else name,
                            time=seconds,
                            scope=scope,
                        )
                    )
        sections = [
            I18NContext(
                "core.message.setup.module.list.cooldown",
                time=int(target_data.get("cooldown_time", 0)),
            )
        ]
        if cooldown_lines:
            sections.append(
                I18NContext(
                    "core.message.setup.module.list.cooldown.configured",
                    cooldowns=msg.session_info.locale.t("message.delimiter").join(str(line) for line in cooldown_lines),
                )
            )
        if limit_lines:
            sections.append(
                I18NContext(
                    "core.message.setup.module.list.limits",
                    limits=msg.session_info.locale.t("message.delimiter").join(str(line) for line in limit_lines),
                )
            )
        else:
            sections.append(I18NContext("core.message.setup.module.list.limits.none"))
        if block_lines:
            sections.append(
                I18NContext(
                    "core.message.setup.module.list.blocks",
                    blocks=msg.session_info.locale.t("message.delimiter").join(str(line) for line in block_lines),
                )
            )
        else:
            sections.append(I18NContext("core.message.setup.module.list.blocks.none"))
        await msg.finish(
            I18NContext(
                "core.message.setup.module.list",
                settings="\n".join(str(section) for section in sections),
            )
        )

    modules = ModulesManager.return_modules_list(
        target_from=msg.session_info.target_from,
        client_name=msg.session_info.client_name,
    )
    module_arg = parsed_msg.get("<module>")
    reset = bool(parsed_msg.get("reset", False))
    if action == "cooldown" and module_arg:
        module_name = str(module_arg).split()[0]
        if module_name == "all":
            canonical = "all"
        else:
            resolved = ModulesManager.get_module_and_alias_first_words(module_name) or [module_name]
            canonical = next((name for name in resolved if name in modules), None)
            if canonical is None:
                await msg.finish(I18NContext("core.message.module.enable.not_found", module=module_name))
        scope = str(parsed_msg.get("<scope>") or "").strip().lower()
        if scope not in {"member", "group"}:
            await msg.finish(I18NContext("core.message.setup.module-limit.invalid"))
        try:
            second = 0 if reset else int(parsed_msg.get("<second>"))
        except (TypeError, ValueError):
            await msg.finish(I18NContext("core.message.setup.cooldown.invalid"))
        if not 0 <= second <= 86_400:
            await msg.finish(I18NContext("core.message.setup.cooldown.invalid"))
        if not await msg.session_info.target_union_info.set_module_cooldown(canonical, second, scope):
            await msg.finish(I18NContext("core.message.setup.module.invalid"))
        await msg.finish(I18NContext("core.message.setup.module-cooldown.success", module="全部模块" if canonical == "all" else canonical, time=second, scope=scope))

    if not module_arg:
        await msg.finish(I18NContext("core.message.setup.module.invalid"))

    module_name = str(module_arg).split()[0]
    canonical = "all" if module_name == "all" else None
    module = None
    if canonical is None:
        resolved = ModulesManager.get_module_and_alias_first_words(module_name) or [module_name]
        canonical = next((name for name in resolved if name in modules), None)
        if canonical is None:
            await msg.finish(I18NContext("core.message.module.enable.not_found", module=module_name))
        module = modules[canonical]

    if action == "limit":
        if module is not None and (module.base or module.hidden or module.required_admin or module.required_superuser):
            await msg.finish(I18NContext("core.message.setup.module-limit.invalid"))
        if reset:
            for scope in ("member", "group"):
                if not await msg.session_info.target_union_info.set_module_rate_limit(canonical, 0, 60, scope):
                    await msg.finish(I18NContext("core.message.setup.module-limit.invalid"))
            await msg.finish(I18NContext("core.message.setup.module-limit.reset.success", module=canonical))
        try:
            limit = int(parsed_msg.get("<limit>"))
            window = int(parsed_msg.get("<window>"))
            scope = str(parsed_msg.get("<scope>") or "").strip().lower()
        except (TypeError, ValueError):
            await msg.finish(I18NContext("core.message.setup.module-limit.invalid"))
        if not 0 <= limit <= 1_000_000 or not 1 <= window <= 86_400 or scope not in {"member", "group"}:
            await msg.finish(I18NContext("core.message.setup.module-limit.invalid"))
        if not await msg.session_info.target_union_info.set_module_rate_limit(canonical, limit, window, scope):
            await msg.finish(I18NContext("core.message.setup.module-limit.invalid"))
        await msg.finish(
            I18NContext(
                "core.message.setup.module-limit.success",
                module="全部模块" if canonical == "all" else canonical,
                limit=limit,
                window=window,
                scope=scope,
            )
        )

    if action == "block":
        member = str(parsed_msg.get("<member>") or "").strip() or None
        member_union_id = None
        target_member = None
        if member:
            target_member = await SenderUnionInfo.get_by_sender_id(member)
            member_union_id = target_member.union_id
        if canonical != "all" and (module.base or module.hidden or module.required_superuser):
            await msg.finish(I18NContext("core.message.setup.module-block.invalid"))
        if member and msg.check_super_user():
            target_sender_data = target_member.sender_data
            if not isinstance(target_sender_data, dict):
                target_sender_data = {}
            stored_global_blocks = target_sender_data.get("global_module_blocks")
            global_blocks = (
                [name for name in stored_global_blocks if isinstance(name, str)]
                if isinstance(stored_global_blocks, list)
                else []
            )
            await msg.send_message(
                I18NContext(
                    "core.message.setup.module-block.global.confirm",
                    action="解除全局封禁" if reset else "全局封禁",
                    module=canonical,
                    member=member,
                )
            )
            answer = await msg.wait_next_message(timeout=30)
            response = answer.as_display(text_only=True).strip().lower()
            if response in {"all", "yes", "y", "是", "全部", "所有群组"}:
                if reset:
                    global_blocks = [name for name in global_blocks if name != canonical]
                elif canonical not in global_blocks:
                    global_blocks.append(canonical)
                await target_member.edit_sender_data("global_module_blocks", global_blocks or None)
                return await answer.finish(
                    I18NContext(
                        "core.message.setup.module-block.global.reset.success" if reset else "core.message.setup.module-block.global.success",
                        module=canonical,
                        member=member,
                    )
                )
            elif response in {"local", "no", "n", "否", "仅当前群组", "当前群组"}:
                await msg.session_info.target_union_info.set_module_block(canonical, member_union_id, not reset)
                return await answer.finish(
                    I18NContext(
                        "core.message.setup.module-block.reset.success" if reset else "core.message.setup.module-block.success",
                        module=canonical,
                        member=member,
                    )
                )
            else:
                return await answer.finish(I18NContext("core.message.setup.module-block.global.cancel"))
        await msg.session_info.target_union_info.set_module_block(canonical, member_union_id, not reset)
        if reset:
            await msg.finish(
                I18NContext("core.message.setup.module-block.reset.success", module=canonical, member=member or "group")
            )
        await msg.finish(
            I18NContext("core.message.setup.module-block.success", module=canonical, member=member or "group")
        )

    await msg.finish(I18NContext("core.message.setup.module.invalid"))



@m.command("stop [global] {{I18N:core.help.module.stop}}", required_admin=True)
async def _(msg: Bot.MessageSession):
    parsed_msg = msg.parsed_msg or {}
    if parsed_msg.get("global", False):
        if not msg.check_super_user():
            await msg.finish(I18NContext("parser.superuser.permission.denied"))
        count = PlayState.disable_all()
        count += SessionTaskManager.cancel_all()
    else:
        count = PlayState.disable_channel_all(msg)
        count += await SessionTaskManager.cancel_channel_all(msg)
    await msg.finish(I18NContext("core.message.module.stop" if count else "core.message.module.stop.none"))


@m.command(
    [
        "reload <module> ... {{I18N:core.help.module.reload}}",
        "load <module> ... {{I18N:core.help.module.load}}",
        "unload <module> ... {{I18N:core.help.module.unload}}",
    ],
    required_superuser=True,
)
@m.command(
    "list [--legacy] [--img] {{I18N:core.help.module.list}}",
    options_desc={
        "--legacy": "{I18N:help.option.legacy}",
        "--img": "{I18N:help.option.img}",
    },
)
@m.command(
    [
        "enable <module>... {{I18N:core.help.module.enable}}",
        "enable all {{I18N:core.help.module.enable_all}}",
        "disable <module>... {{I18N:core.help.module.disable}}",
        "disable all {{I18N:core.help.module.disable_all}}",
    ],
    required_admin=True,
)
async def _(msg: Bot.MessageSession, img: bool = False, legacy: bool = False):
    parsed_msg = msg.parsed_msg or {}
    if parsed_msg.get("list", False):
        force_image = img
        await modules_list_help(msg, legacy, force_image)
    await config_modules(msg)


async def config_modules(msg: Bot.MessageSession):
    parsed_msg = msg.parsed_msg or {}
    is_superuser = msg.check_super_user()
    alias = ModulesManager.modules_aliases
    modules_ = ModulesManager.return_modules_list(
        target_from=msg.session_info.target_from, client_name=msg.session_info.client_name
    )
    enabled_modules_list = deepcopy(msg.session_info.enabled_modules or [])
    wait_config = [parsed_msg.get("<module>")] + parsed_msg.get("...", [])
    wait_config_list = []
    for module_ in wait_config:
        if module_ not in wait_config_list:
            if module_ in alias:
                wait_config_list.append(alias[module_].split()[0])
            elif not module_:
                continue
            else:
                wait_config_list.append(module_.split()[0])
    msglist = []
    recommend_modules_list = []
    recommend_modules_help_doc_list = []
    if parsed_msg.get("enable", False):
        bot_state = None
        bot_state_checked = False

        async def get_missing_bot_permissions(module_) -> list[str]:
            nonlocal bot_state, bot_state_checked
            if not module_.bot_permissions_for_enable():
                return []
            if not bot_state_checked:
                bot_state_checked = True
                try:
                    bot_state = await msg.check_bot_state()
                except Exception:
                    # 状态查询失败不能把暂时的 RPC 或网络问题误报为机器人无权限；
                    # 只有平台明确返回 False 才会阻止开启，查询失败仍按既有能力声明处理。
                    Logger.exception(
                        f"Failed to check bot state before enabling modules in {msg.session_info.target_id}: "
                    )
            return module_.unsupported_bot_permissions(bot_state)

        enable_list = []
        if parsed_msg.get("all", False):
            for function in modules_:
                if function[0] == "_":
                    continue
                if modules_[function].base or modules_[function].hidden or modules_[function].required_superuser:
                    continue
                if modules_[function].unsupported_reason(msg.session_info):
                    continue
                if await get_missing_bot_permissions(modules_[function]):
                    continue
                enable_list.append(function)
        else:
            for module_ in wait_config_list:
                if module_ not in modules_:
                    msglist.append(I18NContext("core.message.module.enable.not_found", module=module_))
                else:
                    if not modules_[module_]._db_load:
                        msglist.append(I18NContext("parser.module.unloaded", module=module_))
                    elif modules_[module_].required_superuser and not is_superuser:
                        msglist.append(I18NContext("parser.superuser.permission.denied"))
                    elif (
                        modules_[module_].base
                        or modules_[module_].required_superuser
                        or not msg.session_info.require_enable_modules
                    ):
                        msglist.append(I18NContext("core.message.module.enable.already", module=module_))
                    elif reason := modules_[module_].unsupported_reason(msg.session_info):
                        msglist.append(I18NContext(UNSUPPORTED_PROMPTS[reason]))
                    elif missing := await get_missing_bot_permissions(modules_[module_]):
                        msglist.append(
                            I18NContext(
                                "core.message.module.enable.unsupported_bot_permissions",
                                permissions=format_bot_permissions(msg, missing),
                            )
                        )
                    else:
                        enable_list.append(module_)
                        recommend = modules_[module_].recommend_modules
                        if recommend:
                            for r in recommend:
                                if r not in enable_list and r not in enabled_modules_list:
                                    recommend_modules_list.append(r)
        if enable_list and await msg.session_info.target_union_info.config_module(enable_list, True):
            for x in enable_list:
                if x in enabled_modules_list:
                    msglist.append(I18NContext("core.message.module.enable.already", module=x))
                else:
                    msglist.append(I18NContext("core.message.module.enable.success", module=x))
                    if modules_[x].event:
                        msglist.append(I18NContext("core.message.module.enable.event_permissions"))
                    support_lang = modules_[x].support_languages
                    if support_lang:
                        if msg.session_info.locale.locale not in support_lang:
                            msglist.append(I18NContext("core.message.module.unsupported_language", module=x))
        if recommend_modules_list:
            is_admin = is_superuser or await check_context_admin(msg)
            for m in recommend_modules_list:
                try:
                    recommend_modules_help_doc_list.append(I18NContext("core.message.module.recommends.help", module=m))

                    if modules_[m].desc:
                        recommend_modules_help_doc_list.append(Plain(msg.session_info.locale.t_str(modules_[m].desc)))
                    hdoc = CommandParser(
                        modules_[m],
                        msg=msg,
                        module_name=modules_[m].module_name,
                        command_prefixes=msg.session_info.prefixes,
                        is_superuser=is_superuser,
                        is_admin=is_admin,
                    ).return_formatted_help_doc()
                    if hdoc:
                        recommend_modules_help_doc_list.append(Plain(hdoc))
                except InvalidHelpDocTypeError:
                    pass
    elif parsed_msg.get("disable", False):
        disable_list = []
        if parsed_msg.get("all", False):
            for function in modules_:
                if function[0] == "_":
                    continue
                if modules_[function].base or modules_[function].hidden or modules_[function].required_superuser:
                    continue
                disable_list.append(function)
        else:
            for module_ in wait_config_list:
                if module_ not in modules_:
                    msglist.append(I18NContext("core.message.module.disable.not_found", module=module_))
                else:
                    if not modules_[module_]._db_load:
                        msglist.append(I18NContext("parser.module.unloaded", module=module_))
                    elif modules_[module_].required_superuser and not is_superuser:
                        msglist.append(I18NContext("parser.superuser.permission.denied"))
                    elif modules_[module_].base:
                        msglist.append(I18NContext("core.message.module.disable.base", module=module_))
                    elif modules_[module_].required_superuser or not msg.session_info.require_enable_modules:
                        msglist.append(I18NContext("core.message.module.disable.failed", module=module_))
                    else:
                        disable_list.append(module_)

        if await msg.session_info.target_union_info.config_module(disable_list, False):
            for x in disable_list:
                if x not in enabled_modules_list:
                    msglist.append(I18NContext("core.message.module.disable.already", module=x))
                else:
                    msglist.append(I18NContext("core.message.module.disable.success", module=x))
    elif parsed_msg.get("reload", False):

        async def module_reload(module, extra_modules):
            status, reload_count = await ModulesManager.reload_module(module)
            if not status:
                return I18NContext("core.message.module.reload.failed")
            if reload_count > 1:
                return Plain(
                    str(I18NContext("core.message.module.reload.success", module=module))
                    + ("\n" if len(extra_modules) != 0 else "")
                    + "\n".join(extra_modules)
                    + "\n"
                    + str(I18NContext("core.message.module.reload.with", reload_count=reload_count - 1))
                )
            if reload_count == 1:
                return Plain(
                    str(I18NContext("core.message.module.reload.success", module=module))
                    + ("\n" if len(extra_modules) != 0 else "")
                    + "\n".join(extra_modules)
                    + "\n"
                    + str(I18NContext("core.message.module.reload.no_more"))
                )

        for module_ in wait_config_list:
            if module_ not in modules_:
                msglist.append(I18NContext("core.message.module.reload.not_found", module=module_))
            else:
                extra_reload_modules = ModulesManager.search_related_module(module_, False)
                if extra_reload_modules:
                    if not await msg.wait_confirm(
                        I18NContext("core.message.module.reload.confirm", modules="\n".join(extra_reload_modules)),
                        append_instruction=False,
                    ):
                        await msg.finish()
                msglist.append(await module_reload(module_, extra_reload_modules))
    elif parsed_msg.get("load", False):
        for module_ in wait_config_list:
            if module_ not in await ModuleStatus.get_unloaded_modules():
                msglist.append(I18NContext("core.message.module.load.not_found"))
                continue
            if await ModulesManager.load_module(module_):
                msglist.append(I18NContext("core.message.module.load.success", module=module_))
            else:
                msglist.append(I18NContext("core.message.module.load.failed"))

    elif parsed_msg.get("unload", False):
        for module_ in wait_config_list:
            if module_ not in await ModuleStatus.get_loaded_modules():
                msglist.append(I18NContext("core.message.module.unload.not_found"))
                continue
            if modules_[module_].base:
                msglist.append(I18NContext("core.message.module.unload.base", module=module_))
                continue
            if await ModulesManager.unload_module(module_):
                msglist.append(I18NContext("core.message.module.unload.success", module=module_))

    if msglist:
        if not recommend_modules_help_doc_list:
            await msg.finish(msglist)
        else:
            await msg.send_message(msglist)
    if recommend_modules_help_doc_list:
        if await msg.wait_confirm(
            [I18NContext("core.message.module.recommends", modules="\n".join(recommend_modules_list))]
            + recommend_modules_help_doc_list
        ):
            if await msg.session_info.target_union_info.config_module(recommend_modules_list, True):
                msglist = []
                for x in recommend_modules_list:
                    msglist.append(I18NContext("core.message.module.enable.success", module=x))
                await msg.finish(msglist)
        else:
            await msg.finish()
    else:
        return
