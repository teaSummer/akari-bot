from tortoise import fields

from core.database.base import DBModel


class OAuthCredential(DBModel):
    """Persisted OAuth credentials and login metadata."""

    provider = fields.CharField(max_length=64, primary_key=True)
    refresh_token = fields.TextField(default="")
    grant_time = fields.CharField(max_length=64, default="")

    class Meta:
        table = "module_oauth_credentials"


__all__ = ["OAuthCredential"]
