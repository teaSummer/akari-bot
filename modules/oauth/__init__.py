from core.builtins.bot import Bot
from core.builtins.message.internal import I18NContext
from core.component import module

from .microsoft import get_microsoft_oauth_status, register_microsoft_oauth

m = module(
    "oauth",
    base=True,
    developers=["teaSummer"],
    doc=True,
)


@m.command("list {{I18N:oauth.help.status}}", required_superuser=True)
async def _(msg: Bot.MessageSession):
    if not msg.session_info.is_private:
        await msg.finish(I18NContext("oauth.message.private-only"))

    status = await get_microsoft_oauth_status()
    is_granted = bool(status["is_granted"])
    if is_granted:
        await msg.finish(
            I18NContext(
                "oauth.message.status.granted",
                provider="Microsoft",
                grant_at=str(status["grant_at"] or "-"),
            )
        )
    await msg.finish(
        I18NContext(
            "oauth.message.status.not-granted",
            provider="Microsoft",
        )
    )


register_microsoft_oauth(m)
