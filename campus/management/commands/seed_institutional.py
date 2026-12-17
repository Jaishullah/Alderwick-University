from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import transaction
from campus import models as m

class Command(BaseCommand):
    help="Add fictional operational units and structured expertise to the existing demo without changing existing records."
    @transaction.atomic
    def handle(self,*args,**kwargs):
        if not settings.DEBUG: raise CommandError("For development demo data only.")
        person=m.Staff.objects.filter(user__username="faculty",employee_id="EMP-FACULTY").first()
        term=m.Term.objects.filter(name="Michaelmas").order_by("pk").first()
        if not person or not term: raise CommandError("Run against a seeded fictional development database.")
        for campus in m.Campus.objects.all():
            for name in ("Library","Campus security","Registrar","Facilities","Laboratories"):
                m.OperationalUnit.objects.get_or_create(name=name,campus=campus,starts=term.starts)
        for category,subject,capacity in [("Research","Artificial intelligence",None),("Teaching","Data Structures",None),("Supervision","AI thesis",0)]:
            m.ExpertiseApproval.objects.get_or_create(staff=person,category=category,subject=subject,starts=term.starts,defaults={"ends":term.ends,"capacity":capacity})
