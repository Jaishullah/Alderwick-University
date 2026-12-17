import uuid

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("campus", "0022_dated_grants")]

    operations = [
        migrations.CreateModel(
            name="ReferenceDelivery",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nonce", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("state", models.CharField(choices=[("Queued", "Queued"), ("Sending", "Claimed by a worker"),
                    ("Accepted", "Accepted by mail transport"), ("Failed", "Transport acceptance unconfirmed"),
                    ("Superseded", "Superseded or closed")], default="Queued", max_length=12)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("available_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("lease_token", models.UUIDField(editable=False, null=True)),
                ("lease_until", models.DateTimeField(editable=False, null=True)),
                ("accepted_at", models.DateTimeField(editable=False, null=True)),
                ("error_category", models.CharField(blank=True, max_length=20)),
                ("invitation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                    related_name="deliveries", to="campus.externalreference")),
            ],
            options={"indexes": [models.Index(fields=["state", "available_at"], name="ref_delivery_ready_idx")]},
        ),
    ]
