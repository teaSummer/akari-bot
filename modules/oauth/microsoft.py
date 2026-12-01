from core.builtins.bot import Bot
from core.builtins.message.internal import I18NContext

from .gdk import complete_gdk_device_code, get_gdk_oauth_status, login_gdk_device_code, logout_gdk


async def get_microsoft_oauth_status() -> dict[str, str | bool]:
    return await get_gdk_oauth_status()


async def _ensure_private(msg: Bot.MessageSession):
    if not msg.session_info.is_private:
        await msg.finish(I18NContext("oauth.message.microsoft.private-only"))


async def _handle_microsoft_login(msg: Bot.MessageSession):
    await _ensure_private(msg)

    login = await login_gdk_device_code()
    if not login:
        await msg.finish(I18NContext("oauth.message.microsoft.login-failed"))

    user_code, verification_uri, expires_in, device_code = login
    await msg.send_message(
        I18NContext(
            "oauth.message.microsoft.login-pending",
            code=user_code,
            url=verification_uri,
            expires=expires_in,
        ),
        quote=False,
    )

    result = await complete_gdk_device_code(device_code, expires_in)
    if result == "success":
        await msg.finish(I18NContext("oauth.message.microsoft.login-success"))
    if result == "invalidated":
        await msg.finish(I18NContext("oauth.message.microsoft.login-invalidated"))
    await msg.finish(I18NContext("oauth.message.microsoft.login-failed"))


async def _handle_microsoft_logout(msg: Bot.MessageSession):
    await _ensure_private(msg)

    await logout_gdk()
    await msg.finish(I18NContext("oauth.message.microsoft.logout-success"))


def register_microsoft_oauth(module):
    @module.command("login <provider> {{I18N:oauth.help.login}}", required_superuser=True, parallel=True)
    async def _(msg: Bot.MessageSession, provider: str):
        if provider.lower() != "microsoft":
            await msg.finish(I18NContext("oauth.message.provider-unsupported", provider=provider))
        await _handle_microsoft_login(msg)

    @module.command("logout <provider> {{I18N:oauth.help.logout}}", required_superuser=True, parallel=True)
    async def _(msg: Bot.MessageSession, provider: str):
        if provider.lower() != "microsoft":
            await msg.finish(I18NContext("oauth.message.provider-unsupported", provider=provider))
        await _handle_microsoft_logout(msg)
