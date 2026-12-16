from tortoise import fields, migrations
from tortoise.fields.base import OnDelete
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_email_verification")]

    operations = [
        ops.CreateModel(
            name="EmailVerificationRecord",
            fields=[
                ("id", fields.UUIDField(primary_key=True)),
                (
                    "account",
                    fields.OneToOneField(
                        "accounts.AccountRecord", related_name="email_verification", on_delete=OnDelete.CASCADE
                    ),
                ),
                ("email", fields.CharField(max_length=254)),
                ("verifier", fields.CharField(max_length=64, unique=True)),
                ("expires_at", fields.DatetimeField()),
            ],
            options={"table": "email_verifications", "app": "accounts", "pk_attr": "id"},
            bases=["Model"],
        ),
    ]
