from tortoise import fields, migrations
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_sessions")]

    operations = [
        ops.AddField(
            model_name="AccountRecord",
            name="email_verified",
            field=fields.BooleanField(default=False, db_default=False),
        ),
        ops.RunSQL(
            "UPDATE accounts SET email_verified = 1 "
            "WHERE EXISTS (SELECT 1 FROM json_each(accounts.grants) WHERE value = 'guide:admin')",
            reverse_sql=ops.RunSQL.noop,
        ),
    ]
