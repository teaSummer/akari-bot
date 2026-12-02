from core.builtins.bot import Bot
from core.builtins.message.internal import I18NContext
from core.component import module

from .microsoft import MicrosoftOAuthProvider
from .provider import OAuthGrantResult, registry

m = module(
    "oauth",
    base=True,
    developers=["teaSummer"],
    doc=True,
)

registry.register(MicrosoftOAuthProvider())


@m.command("list {{I18N:oauth.help.status}}", required_superuser=True)
async def _(msg: Bot.MessageSession):
    if not msg.session_info.is_private:
        await msg.finish(I18NContext("oauth.message.private-only"))

    providers = registry.all()
    if not providers:
        await msg.finish(I18NContext("oauth.message.status.empty"))

    lines = []
    for provider in providers:
        status = await provider.status()
        provider_name = str(I18NContext(f"oauth.provider.{provider.key}.name"))
        provider_purpose = str(I18NContext(f"oauth.provider.{provider.key}.purpose"))
        if status.is_granted:
            lines.append(
                str(
                    I18NContext(
                        "oauth.message.status.granted",
                        provider=provider_name,
                        purpose=provider_purpose,
                        grant_time=status.grant_time or "-",
                    )
                )
            )
        else:
            lines.append(
                str(
                    I18NContext(
                        "oauth.message.status.not-granted",
                        provider=provider_name,
                        purpose=provider_purpose,
                    )
                )
            )

    await msg.finish("\n\n".join(lines))


@m.command("grant <provider> {{I18N:oauth.help.grant}}", required_superuser=True, parallel=True)
async def _(msg: Bot.MessageSession, provider: str):
    if not msg.session_info.is_private:
        await msg.finish(I18NContext("oauth.message.private-only"))

    oauth = registry.get(provider)
    if oauth is None:
        await msg.finish(I18NContext("oauth.message.provider.unsupported", provider=provider))

    provider_name = str(I18NContext(f"oauth.provider.{oauth.key}.name"))
    grant = await oauth.grant()
    if grant is None:
        await msg.finish(
            I18NContext(
                "oauth.message.grant.failed",
                provider=provider_name,
            )
        )

    await msg.send_message(
        I18NContext(
            "oauth.message.grant.pending",
            provider=provider_name,
            code=grant.user_code,
            url=grant.verification_uri,
            expires=grant.expires_in,
        ),
        quote=False,
    )

    result = await oauth.complete(grant)
    if result == OAuthGrantResult.SUCCESS:
        await msg.finish(I18NContext("oauth.message.grant.success", provider=provider_name))
    if result == OAuthGrantResult.INVALIDATED:
        await msg.finish(I18NContext("oauth.message.grant.invalidated", provider=provider_name))
    await msg.finish(I18NContext("oauth.message.grant.failed", provider=provider_name))


@m.command("revoke <provider> {{I18N:oauth.help.revoke}}", required_superuser=True, parallel=True)
async def _(msg: Bot.MessageSession, provider: str):
    if not msg.session_info.is_private:
        await msg.finish(I18NContext("oauth.message.private-only"))

    oauth = registry.get(provider)
    if oauth is None:
        await msg.finish(I18NContext("oauth.message.provider.unsupported", provider=provider))

    provider_name = str(I18NContext(f"oauth.provider.{oauth.key}.name"))
    status = await oauth.status()
    if not status.is_granted and not status.is_granting:
        await msg.finish(I18NContext("oauth.message.revoke.not-granted", provider=provider_name))

    await oauth.revoke()
    await msg.finish(I18NContext("oauth.message.revoke.success", provider=provider_name))
