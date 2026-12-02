import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from core.logger import Logger
from core.utils.http import post_url
from modules.oauth.database import (
    delete_oauth_credential,
    get_oauth_credential,
    get_oauth_refresh_token,
    save_oauth_refresh_token,
)

from .provider import OAuthGrant, OAuthGrantResult, OAuthProvider, OAuthStatus


MICROSOFT_CLIENT_ID = "00000000402b5328"
MICROSOFT_REDIRECT_URI = "https://login.live.com/oauth20_desktop.srf"
MICROSOFT_SCOPE = "service::user.auth.xboxlive.com::MBI_SSL"
MICROSOFT_DEVICE_CODE_ENDPOINT = "https://login.live.com/oauth20_connect.srf"
MICROSOFT_TOKEN_ENDPOINT = "https://login.live.com/oauth20_token.srf"


@dataclass
class _MicrosoftAuthState:
    xsts: dict[str, Any] | None = None
    xsts_expires_at: float = 0.0
    xsts_refresh_token_hash: str | None = None
    generation: int = 0
    granting: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


_microsoft_auth = _MicrosoftAuthState()


def _clear_xsts_cache() -> None:
    _microsoft_auth.xsts = None
    _microsoft_auth.xsts_expires_at = 0.0
    _microsoft_auth.xsts_refresh_token_hash = None


async def get_microsoft_oauth_status() -> OAuthStatus:
    refresh_token = await get_oauth_refresh_token("microsoft")
    credential = await get_oauth_credential("microsoft")
    return OAuthStatus(
        is_granted=bool(refresh_token),
        grant_time=credential.grant_time if credential else "",
        is_granting=_microsoft_auth.granting > 0,
    )


async def grant_microsoft_device_code() -> OAuthGrant | None:
    async with _microsoft_auth.lock:
        generation = _microsoft_auth.generation
        _microsoft_auth.granting += 1

    try:
        data = await post_url(
            MICROSOFT_DEVICE_CODE_ENDPOINT,
            data={"client_id": MICROSOFT_CLIENT_ID, "scope": MICROSOFT_SCOPE, "response_type": "device_code"},
            fmt="json",
            logging_err_resp=False,
        )
    except Exception:
        async with _microsoft_auth.lock:
            _microsoft_auth.granting -= 1
        Logger.exception("Failed to request Microsoft device code.")
        return None

    try:
        grant = OAuthGrant(
            user_code=str(data["user_code"]),
            verification_uri=str(data["verification_uri"]),
            expires_in=int(data["expires_in"]),
            state=str(data["device_code"]),
            generation=generation,
        )
    except (KeyError, TypeError, ValueError):
        async with _microsoft_auth.lock:
            _microsoft_auth.granting -= 1
        Logger.error("Invalid Microsoft device-code response.")
        return None

    async with _microsoft_auth.lock:
        if generation != _microsoft_auth.generation:
            _microsoft_auth.granting -= 1
            return None

    return grant


async def complete_microsoft_device_code(grant: OAuthGrant, interval: int = 5) -> OAuthGrantResult:
    deadline = time.monotonic() + grant.expires_in
    try:
        while time.monotonic() < deadline:
            try:
                data = await post_url(
                    MICROSOFT_TOKEN_ENDPOINT,
                    data={
                        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                        "client_id": MICROSOFT_CLIENT_ID,
                        "device_code": grant.state,
                    },
                    fmt="json",
                    status_code=None,
                    logging_err_resp=False,
                )
            except Exception:
                Logger.exception("Failed to poll Microsoft device authorization.")
                return OAuthGrantResult.FAILED
            error = data.get("error")
            if not error:
                refresh_token = data.get("refresh_token")
                if not refresh_token:
                    return OAuthGrantResult.FAILED
                async with _microsoft_auth.lock:
                    if grant.generation != _microsoft_auth.generation:
                        return OAuthGrantResult.INVALIDATED
                    await save_oauth_refresh_token(
                        "microsoft",
                        str(refresh_token),
                        grant_time=datetime.now(timezone.utc),
                    )
                    _clear_xsts_cache()
                return OAuthGrantResult.SUCCESS
            if error in {"authorization_pending", "slow_down"}:
                delay = max(int(data.get("interval", interval)), 5)
                if error == "slow_down":
                    interval = delay + 5
                await asyncio.sleep(interval)
                continue
            Logger.warning(f"Microsoft device authorization failed: {error}")
            return OAuthGrantResult.FAILED
        return OAuthGrantResult.FAILED
    finally:
        async with _microsoft_auth.lock:
            _microsoft_auth.granting -= 1


async def revoke_microsoft_oauth() -> None:
    async with _microsoft_auth.lock:
        _microsoft_auth.generation += 1
        _clear_xsts_cache()
    await delete_oauth_credential("microsoft")


def _build_xbl_auth_payload(access_token: str) -> dict[str, Any]:
    return {
        "RelyingParty": "http://auth.xboxlive.com",
        "TokenType": "JWT",
        "Properties": {"AuthMethod": "RPS", "SiteName": "user.auth.xboxlive.com", "RpsTicket": f"t={access_token}"},
    }


async def get_microsoft_xsts_authorization() -> dict[str, str] | None:
    generation = _microsoft_auth.generation
    refresh_token = await get_oauth_refresh_token("microsoft")
    if not refresh_token:
        async with _microsoft_auth.lock:
            if generation == _microsoft_auth.generation:
                _clear_xsts_cache()
        return None

    refresh_token_hash = hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()
    async with _microsoft_auth.lock:
        if generation != _microsoft_auth.generation:
            return None
        if (
            _microsoft_auth.xsts
            and _microsoft_auth.xsts_refresh_token_hash == refresh_token_hash
            and time.time() < _microsoft_auth.xsts_expires_at - 300
        ):
            return _microsoft_auth.xsts

    try:
        token = await post_url(
            MICROSOFT_TOKEN_ENDPOINT,
            data={
                "client_id": MICROSOFT_CLIENT_ID,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
                "redirect_uri": MICROSOFT_REDIRECT_URI,
                "scope": MICROSOFT_SCOPE,
            },
            fmt="json",
            logging_err_resp=False,
        )
        access_token = token.get("access_token")
        if not access_token:
            return None

        new_refresh_token = token.get("refresh_token")
        if new_refresh_token:
            refresh_token = str(new_refresh_token)
            refresh_token_hash = hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()
            async with _microsoft_auth.lock:
                if generation != _microsoft_auth.generation:
                    return None
                if await get_oauth_credential("microsoft"):
                    await save_oauth_refresh_token("microsoft", refresh_token)

        xbl = await post_url(
            "https://user.auth.xboxlive.com/user/authenticate",
            data=json.dumps(_build_xbl_auth_payload(access_token)),
            headers={"Content-Type": "application/json", "x-xbl-contract-version": "1"},
            fmt="json",
            logging_err_resp=False,
        )
        user_token = xbl.get("Token")
        if not user_token:
            return None

        xsts = await post_url(
            "https://xsts.auth.xboxlive.com/xsts/authorize",
            data=json.dumps(
                {
                    "RelyingParty": "http://update.xboxlive.com",
                    "TokenType": "JWT",
                    "Properties": {"UserTokens": [user_token], "SandboxId": "RETAIL"},
                }
            ),
            headers={"Content-Type": "application/json", "x-xbl-contract-version": "1"},
            fmt="json",
            logging_err_resp=False,
        )
        uhs = xsts["DisplayClaims"]["xui"][0]["uhs"]
        authorization = {"authorization": f"XBL3.0 x={uhs};{xsts['Token']}"}

        async with _microsoft_auth.lock:
            if generation != _microsoft_auth.generation:
                return None
            current_refresh_token = await get_oauth_refresh_token("microsoft")
            if not current_refresh_token:
                _clear_xsts_cache()
                return None
            current_hash = hashlib.sha256(current_refresh_token.encode("utf-8")).hexdigest()
            if current_hash != refresh_token_hash:
                _clear_xsts_cache()
                return None
            _microsoft_auth.xsts = authorization
            _microsoft_auth.xsts_expires_at = time.time() + 3600
            _microsoft_auth.xsts_refresh_token_hash = refresh_token_hash
            return authorization
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        async with _microsoft_auth.lock:
            if generation == _microsoft_auth.generation:
                _clear_xsts_cache()
        return None
    except Exception:
        async with _microsoft_auth.lock:
            if generation == _microsoft_auth.generation:
                _clear_xsts_cache()
        Logger.exception("Failed to authenticate Microsoft account.")
        return None


class MicrosoftOAuthProvider(OAuthProvider):
    key = "microsoft"

    async def status(self) -> OAuthStatus:
        return await get_microsoft_oauth_status()

    async def grant(self) -> OAuthGrant | None:
        return await grant_microsoft_device_code()

    async def complete(self, grant: OAuthGrant) -> OAuthGrantResult:
        return await complete_microsoft_device_code(grant)

    async def revoke(self) -> None:
        await revoke_microsoft_oauth()


__all__ = [
    "MicrosoftOAuthProvider",
    "complete_microsoft_device_code",
    "get_microsoft_oauth_status",
    "get_microsoft_xsts_authorization",
    "grant_microsoft_device_code",
    "revoke_microsoft_oauth",
]
