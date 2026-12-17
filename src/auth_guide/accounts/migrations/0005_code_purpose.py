from tortoise import fields, migrations
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_email_verification_nonces")]

    operations = [
        ops.AddField(
            model_name="EmailVerificationRecord",
            name="purpose",
            field=fields.CharField(max_length=32, default="email_verification", db_default="email_verification"),
        ),
    ]
