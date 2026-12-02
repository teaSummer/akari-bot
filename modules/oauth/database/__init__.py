from datetime import datetime

from .models import OAuthCredential


async def get_oauth_credential(provider: str) -> OAuthCredential | None:
    return await OAuthCredential.get_or_none(provider=provider.lower())


async def get_oauth_refresh_token(provider: str) -> str:
    credential = await get_oauth_credential(provider)
    return credential.refresh_token if credential else ""


async def save_oauth_refresh_token(
    provider: str,
    refresh_token: str,
    *,
    grant_time: datetime | None = None,
) -> OAuthCredential:
    defaults = {"refresh_token": refresh_token}
    if grant_time is not None:
        defaults["grant_time"] = grant_time.isoformat(timespec="seconds")
    credential, _ = await OAuthCredential.update_or_create(
        provider=provider.lower(),
        defaults=defaults,
    )
    return credential


async def delete_oauth_credential(provider: str) -> None:
    await OAuthCredential.filter(provider=provider.lower()).delete()


__all__ = [
    "OAuthCredential",
    "delete_oauth_credential",
    "get_oauth_credential",
    "get_oauth_refresh_token",
    "save_oauth_refresh_token",
]
