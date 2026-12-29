from tortoise import fields, migrations
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_session_notifications")]
    operations = [
        ops.AddField(model_name="AccountRecord", name="data", field=fields.JSONField(default=dict, db_default="{}")),
        ops.AddField(model_name="SessionRecord", name="data", field=fields.JSONField(default=dict, db_default="{}")),
    ]
