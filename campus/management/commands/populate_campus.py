from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from campus import models as m
from campus.population_academics import populate as populate_academics
from campus.population_operations import populate as populate_operations


class Command(BaseCommand):
    help = "Add fictional academic and operational records to a seeded local SQLite campus workspace."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG or connection.vendor != "sqlite":
            raise CommandError("Use the local fictional SQLite workspace for campus population.")
        if not m.Student.objects.filter(user__username="student2").exists():
            raise CommandError("Initialize the fictional campus accounts before adding operational records.")

        populate_academics()
        populate_operations()

        for username, original, number in (
            ("student", "STU-DEMO1", "ALD-2026-1001"),
            ("student2", "STU-DEMO2", "ALD-2026-1002"),
        ):
            student = m.Student.objects.select_for_update().filter(
                user__username=username, institutional_id=original,
            ).first()
            if student and not m.Student.objects.filter(institutional_id=number).exists():
                student.institutional_id = number
                student.save(update_fields=["institutional_id"])

        self.stdout.write(self.style.SUCCESS("Academic and operational campus records are ready."))
