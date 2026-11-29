import re

from core.alive import Alive
from core.builtins.bot import Bot
from core.builtins.message.chain import MessageChain
from core.builtins.message.internal import ActionText, I18NContext, Plain
from core.builtins.parser.hooks import HookPoint, Stop
from core.builtins.parser.message import _dispatch_stage, _execute_module_command
from core.component import module
from core.config.core import CoreConfig
from core.database.models import SenderUnionInfo
from core.loader import ModulesManager
from core.utils.bud import claim_bud, create_bud, find_bud, release_buds
from core.utils.petal import cost_petal, sign_get_petal

petal_ = module(
    "petal", alias={"petals": "petal", "sign": "petal sign"}, base=True, doc=True, load=CoreConfig.enable_petal
)


class _InlineCommandSession(Bot.MessageSession):
    """执行签到消息中的内嵌命令，并把命令结果留在内存中。"""

    def __init__(self, session_info):
        super().__init__(session_info=session_info)
        self.inline_messages = []

    async def send_message(self, message_chain, *args, **kwargs):
        self.inline_messages.append(message_chain)
        self.sent.append(message_chain)
        return None


async def _execute_inline_command(msg: Bot.MessageSession, command: str) -> str | None:
    """通过标准命令执行链执行签到消息中的内嵌命令。"""
    command = command.strip()
    prefixes = [prefix for prefix in msg.session_info.prefixes if prefix]
    prefix = next((prefix for prefix in prefixes if command.startswith(prefix)), None)
    if not prefix:
        return None

    command = command[len(prefix) :].strip()
    first_word = command.split(maxsplit=1)[0] if command else ""
    if not first_word:
        return None

    modules = ModulesManager.return_modules_list(
        target_from=msg.session_info.target_from,
        client_name=msg.session_info.client_name,
    )
    resolved = ModulesManager.get_module_and_alias_first_words(first_word)
    module_name = next((name for name in resolved if name in modules), None)
    if module_name is None or module_name == "petal":
        return None

    inline_msg = _InlineCommandSession(msg.session_info)
    inline_msg.trigger_msg = command
    module = modules[module_name]

    prepare_result = await _dispatch_stage(
        HookPoint.COMMAND_PREPARE,
        inline_msg,
        module_name=module_name,
        command_first_word=module_name,
        data={"module": module},
    )
    if isinstance(prepare_result, Stop):
        return None

    before_parse_result = await _dispatch_stage(
        HookPoint.COMMAND_BEFORE_PARSE,
        inline_msg,
        module_name=module_name,
        command_first_word=module_name,
        data={"base": module.base},
    )
    if isinstance(before_parse_result, Stop):
        return None

    await _execute_module_command(inline_msg, module, module_name)

    rendered = []
    for chain in inline_msg.inline_messages:
        try:
            sendable = MessageChain.assign(chain).as_sendable(
                msg.session_info, parse_message=False, enable_markdown=msg.session_info.support_markdown
            )
            text = sendable.to_str()
        except Exception:
            continue
        if text:
            rendered.append(text)
    return "\n".join(rendered)


async def _render_custom_sign_message(msg: Bot.MessageSession, message: str) -> str:
    """展开签到消息中的内嵌命令；单个反引号执行命令，双反引号转义。"""
    prefixes = [prefix for prefix in msg.session_info.prefixes if prefix]
    if not prefixes:
        return message

    tick = chr(96)
    pattern = re.compile(tick + tick + "|" + tick + "([^" + tick + "]+)" + tick)
    result = []
    cursor = 0
    for match in pattern.finditer(message):
        result.append(message[cursor : match.start()])
        original = match.group(0)
        if original == tick + tick:
            result.append(tick)
        else:
            command = match.group(1).strip()
            if not any(command.startswith(prefix) for prefix in prefixes):
                result.append(original)
            else:
                rendered = await _execute_inline_command(msg, command)
                result.append(original if rendered is None else rendered)
        cursor = match.end()
    result.append(message[cursor:])
    return "".join(result)

@petal_.command("{{I18N:core.help.petal}}")
async def _(msg: Bot.MessageSession):
    await msg.finish(I18NContext("core.message.petal.self", petal=msg.session_info.petal))


@petal_.command("sign {{I18N:core.help.petal.sign}}")
async def _(msg: Bot.MessageSession):
    if msg.session_info.target_union_info.target_data.get("petal_sign", True):
        amount = await sign_get_petal(msg)
        if amount:
            elements = [I18NContext("core.message.petal.sign.success")]
            custom_message = msg.session_info.target_union_info.target_data.get("petal_sign_message")
            if custom_message:
                custom_message = await _render_custom_sign_message(msg, custom_message)
                elements.append(Plain(custom_message, allow_parse=False))
            elements.append(I18NContext("petal.message.gained.success", amount=amount))
            await msg.finish(elements)
        else:
            await msg.finish(I18NContext("core.message.petal.sign.already"))
    else:
        await msg.finish(I18NContext("core.message.petal.sign.disabled"))


@petal_.command("give <petal> <user> {{I18N:core.help.petal.give}}")
async def _(msg: Bot.MessageSession, petal: int, user: str):
    if petal <= 0:
        await msg.finish(I18NContext("petal.message.count.invalid"))
    if not user.startswith(f"{msg.session_info.client_name}|"):  # 客户端级隔离，避免刷花瓣
        await msg.finish(I18NContext("message.id.invalid.sender", sender=msg.session_info.sender_from))
    if user == msg.session_info.sender_id:
        await msg.finish(I18NContext("core.message.petal.give.self"))
    sender_union_info = await SenderUnionInfo.get_by_sender_id(user, create=False)
    if not sender_union_info:
        await msg.finish(I18NContext("message.id.not_found.sender"))
    if await msg.wait_confirm(I18NContext("core.message.petal.give.confirm", sender=user, give_petal=petal)):
        if await cost_petal(msg, petal):
            await sender_union_info.modify_petal(petal)
            await msg.finish(
                I18NContext(
                    "core.message.petal.give.success",
                    sender=user,
                    give_petal=petal,
                    petal=msg.session_info.petal,
                )
            )
        else:
            await msg.finish()
    else:
        await msg.finish()


@petal_.command(
    [
        "[<user>] {{I18N:core.help.petal.admin}}",
        "modify <petal> [<user>] {{I18N:core.help.petal.modify}}",
        "clear [<user>] {{I18N:core.help.petal.clear}}",
    ],
    required_superuser=True,
)
async def _(msg: Bot.MessageSession):
    user = msg.parsed_msg.get("<user>", False)
    if msg.parsed_msg.get("modify", False):
        petal = msg.parsed_msg.get("<petal>", False)
        if user:
            if not Alive.determine_sender_from(user):
                await msg.finish(I18NContext("message.id.invalid.sender", sender=msg.session_info.sender_from))
            sender_union_info = await SenderUnionInfo.get_by_sender_id(user)
            await sender_union_info.modify_petal(petal)
            await msg.finish(
                I18NContext("core.message.petal.modify", sender=user, add_petal=petal, petal=sender_union_info.petal)
            )
        else:
            await msg.session_info.sender_union_info.modify_petal(petal)
            await msg.finish(
                I18NContext(
                    "core.message.petal.modify.self",
                    add_petal=petal,
                    petal=msg.session_info.sender_union_info.petal,
                )
            )
    elif msg.parsed_msg.get("clear", False):
        if user:
            if not Alive.determine_sender_from(user):
                await msg.finish(I18NContext("message.id.invalid.sender", sender=msg.session_info.sender_from))
            sender_union_info = await SenderUnionInfo.get_by_sender_id(user, create=False)
            if not sender_union_info:
                if not await msg.wait_confirm(I18NContext("message.id.init.sender.confirm"), append_instruction=False):
                    await msg.finish()
                sender_union_info = await SenderUnionInfo.resolve_union(user)
            await sender_union_info.clear_petal()
            await msg.finish(I18NContext("core.message.petal.clear", sender=user))
        else:
            await msg.session_info.sender_union_info.clear_petal()
            await msg.finish(I18NContext("core.message.petal.clear.self"))
    else:
        if user:
            if not Alive.determine_sender_from(user):
                await msg.finish(I18NContext("message.id.invalid.sender", sender=msg.session_info.sender_from))
            sender_union_info = await SenderUnionInfo.get_by_sender_id(user, create=False)
            if not sender_union_info:
                if not await msg.wait_confirm(I18NContext("message.id.init.sender.confirm"), append_instruction=False):
                    await msg.finish()
                sender_union_info = await SenderUnionInfo.resolve_union(user)
            await msg.finish(I18NContext("core.message.petal", sender=user, petal=sender_union_info.petal))
        else:
            await msg.finish(I18NContext("core.message.petal.self", petal=msg.session_info.petal))


@petal_.command("bud send <petal> <count> <passcode> {{I18N:core.help.petal.bud.send}}")
async def _(msg: Bot.MessageSession, petal: int, count: int, passcode: str):
    if petal <= 0:
        await msg.finish(I18NContext("petal.message.count.invalid"))
    if count <= 0 or petal < count:
        await msg.finish(I18NContext("core.message.petal.bud.count.invalid"))
    passcode = passcode.strip()
    if not await msg.wait_confirm(
        I18NContext("core.message.petal.bud.send.confirm", total=petal, count=count, code=passcode)
    ):
        await msg.finish()
    sender_union_info = msg.session_info.sender_union_info
    if not sender_union_info or not msg.session_info.sender_union_id:
        await msg.finish()
    if not await cost_petal(msg, petal):
        await msg.finish()
    bud = await create_bud(msg.session_info.sender_id, msg.session_info.sender_union_id, petal, count, passcode)
    if bud is None:
        await sender_union_info.modify_petal(petal)
        await msg.finish(I18NContext("core.message.petal.bud.code.exists"))
    await msg.finish(
        I18NContext(
            "core.message.petal.bud.send.success",
            id=bud["id"],
            total=petal,
            count=count,
            cmd=ActionText(f"{msg.session_info.prefixes[0]}petal bud {passcode}"),
        )
    )


@petal_.command("bud <passcode> {{I18N:core.help.petal.bud}}")
async def _(msg: Bot.MessageSession, passcode: str):
    status, _, amount = await claim_bud(msg, passcode.strip())
    if status == "success":
        await msg.finish(
            [
                I18NContext("core.message.petal.bud.receive.success"),
                I18NContext("petal.message.gained.success", amount=amount),
            ]
        )
    elif status == "already":
        await msg.finish(I18NContext("core.message.petal.bud.receive.already"))
    elif status == "empty":
        await msg.finish(I18NContext("core.message.petal.bud.receive.empty"))
    else:
        await msg.finish(I18NContext("core.message.petal.bud.receive.not_found"))


@petal_.command("bud info <id> {{I18N:core.help.petal.bud.info}}")
async def _(msg: Bot.MessageSession, id: str):
    bud = await find_bud(id.strip())
    if bud is None:
        await msg.finish(I18NContext("core.message.petal.bud.info.not_found"))
    records = bud["records"]
    lines = [
        I18NContext(
            "core.message.petal.bud.info",
            sender=bud["sender_id"],
            code=bud["code"],
            total=bud["total"],
            claimed=len(records),
            count=bud["count"],
        ),
    ]
    if not records:
        lines.append(I18NContext("none"))
    else:
        for r in records:
            lines.append(I18NContext("core.message.petal.bud.info.record", sender=r["sender_id"], amount=r["amount"]))
    await msg.finish(lines)


@petal_.command("bud release {{I18N:core.help.petal.bud.release}}", required_superuser=True)
async def _(msg: Bot.MessageSession):
    released = await release_buds()
    if released:
        await msg.finish(I18NContext("core.message.petal.bud.release", count=released))
    await msg.finish(I18NContext("core.message.petal.bud.release.none"))
