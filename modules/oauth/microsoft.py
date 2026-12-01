from core.builtins.bot import Bot
from core.builtins.message.internal import I18NContext


async def get_microsoft_oauth_status() -> dict[str, str | bool]:
    from modules.mcv.gdk import get_gdk_oauth_status

    return await get_gdk_oauth_status()


async def _ensure_private(msg: Bot.MessageSession):
    if not msg.session_info.is_private:
        await msg.finish(I18NContext("oauth.message.microsoft.private-only"))


async def _handle_microsoft_grant(msg: Bot.MessageSession):
    await _ensure_private(msg)

    from modules.mcv.gdk import complete_gdk_device_code, grant_gdk_device_code

    grant = await grant_gdk_device_code()
    if not grant:
        await msg.finish(I18NContext("oauth.message.microsoft.grant.failed"))

    user_code, verification_uri, expires_in, device_code = grant
    await msg.send_message(
        I18NContext(
            "oauth.message.microsoft.grant.pending",
            code=user_code,
            url=verification_uri,
            expires=expires_in,
        ),
        quote=False,
    )

    result = await complete_gdk_device_code(device_code, expires_in)
    if result == "success":
        await msg.finish(I18NContext("oauth.message.microsoft.grant.success"))
    if result == "invalidated":
        await msg.finish(I18NContext("oauth.message.microsoft.grant.invalidated"))
    await msg.finish(I18NContext("oauth.message.microsoft.grant.failed"))


async def _handle_microsoft_revoke(msg: Bot.MessageSession):
    await _ensure_private(msg)

    from modules.mcv.gdk import revoke_gdk

    await revoke_gdk()
    await msg.finish(I18NContext("oauth.message.microsoft.revoke.success"))


def register_microsoft_oauth(module):
    @module.command("grant <provider> {{I18N:oauth.help.grant}}", required_superuser=True, parallel=True)
    async def _(msg: Bot.MessageSession, provider: str):
        if provider.lower() != "microsoft":
            await msg.finish(I18NContext("oauth.message.provider.unsupported", provider=provider))
        await _handle_microsoft_grant(msg)

    @module.command("revoke <provider> {{I18N:oauth.help.revoke}}", required_superuser=True, parallel=True)
    async def _(msg: Bot.MessageSession, provider: str):
        if provider.lower() != "microsoft":
            await msg.finish(I18NContext("oauth.message.provider.unsupported", provider=provider))
        await _handle_microsoft_revoke(msg)
