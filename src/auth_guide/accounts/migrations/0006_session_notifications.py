from tortoise import fields, migrations
from tortoise.fields.base import OnDelete
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies = [("accounts", "0005_code_purpose")]
    operations = [
        ops.CreateModel(
            name="SessionNotificationRecord",
            fields=[
                ("id", fields.UUIDField(primary_key=True)),
                (
                    "session",
                    fields.ForeignKeyField(
                        "accounts.SessionRecord", related_name="notifications", on_delete=OnDelete.CASCADE
                    ),
                ),
                ("kind", fields.CharField(max_length=64)),
                ("created_at", fields.DatetimeField(auto_now_add=True)),
            ],
            options={"table": "session_notifications", "app": "accounts", "pk_attr": "id"},
            bases=["Model"],
        ),
    ]
