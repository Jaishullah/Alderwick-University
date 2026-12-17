from django.core.management.base import BaseCommand

from campus.reference_delivery import dispatch


class Command(BaseCommand):
    help = "Attempt due external reference email deliveries."

    def handle(self, *args, **options):
        attempted = dispatch()
        self.stdout.write(f"Reference deliveries attempted: {attempted}")
