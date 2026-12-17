import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("campus", "0023_reference_delivery")]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="continued_from",
            field=models.OneToOneField(
                blank=True, editable=False, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="continuation", to="campus.appointment",
            ),
        ),
        migrations.AddField(
            model_name="grant",
            name="carry_on_supervisor_change",
            field=models.BooleanField(
                default=False,
                help_text="Allow the same holder, scope and original expiry to continue after a supervisor-only change.",
            ),
        ),
    ]
