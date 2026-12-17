from django.core.management.base import BaseCommand
from django.utils.timezone import localdate

from campus.models import SeatReservation
from campus.services import release_due_reservation


class Command(BaseCommand):
    help = "Promote eligible waitlisted students for reservations with automatic release enabled."

    def handle(self, *args, **options):
        sections = SeatReservation.objects.filter(
            automatic_release=True, release_date__lte=localdate(),
            section__enrolment__status="Waitlisted",
        ).order_by("section_id").values_list("section_id", flat=True).distinct()
        promoted = sum(release_due_reservation(pk) for pk in sections.iterator())
        self.stdout.write(f"Promoted {promoted} waitlisted registrations.")
