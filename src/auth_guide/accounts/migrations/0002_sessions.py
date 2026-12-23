from tortoise import fields, migrations
from tortoise.fields.base import OnDelete
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [
        ops.AddField(model_name="AccountTokenRecord", name="session_bound", field=fields.BooleanField(default=False)),
        ops.CreateModel(
            name="SessionRecord",
            fields=[
                ("id", fields.UUIDField(primary_key=True)),
                (
                    "account",
                    fields.ForeignKeyField(
                        "accounts.AccountRecord", related_name="sessions", on_delete=OnDelete.CASCADE
                    ),
                ),
                (
                    "account_token",
                    fields.OneToOneField(
                        "accounts.AccountTokenRecord", related_name="session", null=True, on_delete=OnDelete.SET_NULL
                    ),
                ),
                ("access_verifier", fields.CharField(max_length=64, unique=True)),
                ("refresh_verifier", fields.CharField(max_length=64, unique=True, null=True)),
                ("browser_api_token", fields.CharField(max_length=255, null=True)),
                ("access_expires_at", fields.DatetimeField()),
                ("refresh_expires_at", fields.DatetimeField(null=True)),
                ("revoked", fields.BooleanField(default=False)),
            ],
            options={"table": "sessions", "app": "accounts", "pk_attr": "id"},
            bases=["Model"],
        ),
        ops.CreateModel(
            name="UsedRefreshRecord",
            fields=[
                ("id", fields.UUIDField(primary_key=True)),
                (
                    "session",
                    fields.ForeignKeyField(
                        "accounts.SessionRecord", related_name="used_refreshes", on_delete=OnDelete.CASCADE
                    ),
                ),
                ("verifier", fields.CharField(max_length=64, unique=True)),
            ],
            options={"table": "used_refresh_tokens", "app": "accounts", "pk_attr": "id"},
            bases=["Model"],
        ),
    ]
