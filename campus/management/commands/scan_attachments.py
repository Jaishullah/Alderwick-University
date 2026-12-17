import subprocess
from django.core.management.base import BaseCommand,CommandError
from django.utils.timezone import now
from campus.models import ApplicationFile


class Command(BaseCommand):
    help="Scan pending private admissions files with a locally maintained ClamAV installation."
    def handle(self,*args,**options):
        for doc in ApplicationFile.objects.filter(scan_status="Pending").order_by("pk").iterator(chunk_size=5):
            try:
                scan=subprocess.run(["clamscan","--no-summary","-"],input=bytes(doc.data),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60)
            except (OSError,subprocess.TimeoutExpired) as exc:
                raise CommandError("Scanner unavailable; files remain quarantined.") from exc
            if scan.returncode not in (0,1):raise CommandError("Scanner failed; file remains quarantined.")
            ApplicationFile.objects.filter(pk=doc.pk,scan_status="Pending").update(
                scan_status="Approved" if scan.returncode==0 else "Rejected",scanned_at=now())
