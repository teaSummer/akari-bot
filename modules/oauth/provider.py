from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum


class OAuthGrantResult(StrEnum):
    SUCCESS = "success"
    INVALIDATED = "invalidated"
    FAILED = "failed"


@dataclass(frozen=True)
class OAuthStatus:
    is_granted: bool
    grant_time: str = ""
    is_granting: bool = False


@dataclass(frozen=True)
class OAuthGrant:
    user_code: str
    verification_uri: str
    expires_in: int
    state: str
    generation: int = 0


class OAuthProvider(ABC):
    key: str

    @abstractmethod
    async def status(self) -> OAuthStatus:
        raise NotImplementedError

    @abstractmethod
    async def grant(self) -> OAuthGrant | None:
        raise NotImplementedError

    @abstractmethod
    async def complete(self, grant: OAuthGrant) -> OAuthGrantResult:
        raise NotImplementedError

    @abstractmethod
    async def revoke(self) -> None:
        raise NotImplementedError


class OAuthProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, OAuthProvider] = {}

    def register(self, provider: OAuthProvider) -> None:
        key = provider.key.lower()
        if key in self._providers:
            raise ValueError(f"OAuth provider already registered: {key}")
        self._providers[key] = provider

    def get(self, key: str) -> OAuthProvider | None:
        return self._providers.get(key.lower())

    def all(self) -> tuple[OAuthProvider, ...]:
        return tuple(self._providers.values())


registry = OAuthProviderRegistry()


__all__ = [
    "OAuthGrant",
    "OAuthGrantResult",
    "OAuthProvider",
    "OAuthProviderRegistry",
    "OAuthStatus",
    "registry",
]
