from core.builtins.bot import Bot
from core.builtins.message.internal import I18NContext
from core.component import module

from .microsoft import get_microsoft_oauth_status, register_microsoft_oauth

m = module(
    "oauth",
    developers=["teaSummer"],
    alias={
        "mcbv gdk login": "oauth login microsoft",
        "mcbv gdk logout": "oauth logout microsoft",
    },
    doc=True,
)


@m.command("{{I18N:oauth.help.status}}", required_superuser=True)
async def _(msg: Bot.MessageSession):
    if not msg.session_info.is_private:
        await msg.finish(I18NContext("oauth.message.private-only"))

    status = await get_microsoft_oauth_status()
    logged_in = bool(status["logged_in"])
    login_at = str(status["login_at"] or "-")
    account = str(status["account"] or "-")
    await msg.finish(
        I18NContext(
            "oauth.message.status",
            provider="Microsoft",
            status=I18NContext("oauth.status.logged-in" if logged_in else "oauth.status.logged-out"),
            login_at=login_at,
            account=account,
        )
    )


register_microsoft_oauth(m)
