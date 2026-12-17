from datetime import timedelta
from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import transaction
from django.utils.timezone import now
from campus import models as m

class Command(BaseCommand):
    help="Add fictional Phase 2 examples after seed_demo."
    @transaction.atomic
    def handle(self,*args,**kwargs):
        if not settings.DEBUG:
            raise CommandError("Development databases only.")
        faculty=m.Staff.objects.get(user__username="faculty")
        faculty.research="Artificial intelligence and human-centred AI"
        faculty.specializations="Cybersecurity"
        faculty.teaching="Data Structures, Algorithms"
        faculty.available=False
        faculty.save()
        north=m.Programme.objects.get(name="BSc Computer Science")
        history=m.Programme.objects.get(name="MA Global History")
        term=m.Term.objects.get(name="Michaelmas")
        m.Section.objects.get_or_create(course=m.Course.objects.get(code="CS301"),term=term,name="Data Structures — tutorial C",
            defaults={"campus":north.department.faculty.campus,"instructor":faculty,"capacity":16,"kind":"Tutorial"})
        for section in m.Section.objects.filter(course__code="CS301"):
            section.programmes.add(north)
            m.Enrolment.objects.get_or_create(section=section,student=m.Student.objects.get(user__username="student"),defaults={"status":"Enrolled"})
        course,_=m.Course.objects.get_or_create(code="HIS210",defaults={"name":"Global Histories","department":history.department})
        city=history.department.faculty.campus
        city_section,_=m.Section.objects.get_or_create(course=course,term=term,name="Global Histories tutorial",defaults={
            "campus":city,"instructor":faculty,"capacity":20,"kind":"Tutorial"})
        city_section.programmes.add(history)
        room,_=m.Room.objects.get_or_create(name="History Hall",campus=city,defaults={"capacity":20})
        if not city_section.meeting_set.exists():
            start=now()+timedelta(days=8)
            m.Meeting.objects.create(section=city_section,room=room,starts=start,ends=start+timedelta(hours=1))

        curriculum = m.Curriculum.objects.get(programme=north,version="2026")
        m.CurriculumRequirement.objects.get_or_create(curriculum=curriculum,course=m.Course.objects.get(code="CS301"))
        for person in m.Student.objects.filter(affiliation__programme=north).distinct():
            m.CurriculumAssignment.objects.get_or_create(student=person,curriculum=curriculum)
