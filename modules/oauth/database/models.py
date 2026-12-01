from tortoise import fields

from core.database.base import DBModel


class OAuthCredential(DBModel):
    """Persisted OAuth credentials and account metadata."""

    provider = fields.CharField(max_length=64, primary_key=True)
    refresh_token = fields.TextField(default="")
    login_at = fields.CharField(max_length=64, default="")
    account = fields.CharField(max_length=512, default="")

    class Meta:
        table = "module_oauth_credentials"


__all__ = ["OAuthCredential"]
