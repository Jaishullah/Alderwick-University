from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from . import models as m
from .services import scope,audit


def exams(user):
    from .portal import action,card,choices
    sections=m.Section.objects.filter(scope(user,"registrar","campus_id","course__department_id"))
    enrolled=m.Enrolment.objects.filter(student__user=user,status="Enrolled").values("section_id")
    rooms=m.Room.objects.filter(campus_id__in=sections.values("campus_id"))
    records=[]
    if sections.exists() and rooms.exists():
        records.append(card(0,"Schedule examination",{},[action("schedule","Schedule exam",{
            "section":choices(sections),"room":choices(rooms),"starts":"Start with UTC offset (YYYY-MM-DDTHH:MM+00:00)",
            "ends":"End with UTC offset (YYYY-MM-DDTHH:MM+00:00)"})]))
    sessions=m.ExamSession.objects.filter(Q(section__in=sections)|Q(section_id__in=enrolled)|Q(section__instructor__user=user))
    for exam in sessions.select_related("section","room").order_by("starts"):
        info={"Room":exam.room,"Start":exam.starts,"End":exam.ends}
        ops=[]
        if exam.section_id in {e["section_id"] for e in enrolled}:
            registered=m.ExamEntry.objects.filter(session=exam,student__user=user).exists()
            info["Your entry"]="Registered" if registered else "Open" if exam.starts>timezone.now() else "Closed"
            if not registered and exam.starts>timezone.now(): ops.append(action("enter","Register for exam"))
        records.append(card(exam.pk,exam.section,info,ops))
    return records


def update(user,pk,op,values):
    now=timezone.now()
    if op=="enter":
        exam=m.ExamSession.objects.get(pk=pk)
        student=m.Student.objects.select_for_update().get(user=user)
        entries=m.ExamEntry.objects.filter(student=student,session__starts__lt=exam.ends,session__ends__gt=exam.starts)
        if entries.exclude(session=exam).exists(): raise ValidationError("You already have an exam at this time.")
        if exam.examentry_set.count()>=exam.room.capacity: raise ValidationError("The examination room is full.")
        entry,created=m.ExamEntry.objects.get_or_create(session=exam,student=student)
        if created: audit(user,"register exam",entry)
        return
    section=m.Section.objects.select_for_update().get(pk=values["section"])
    room=m.Room.objects.select_for_update().get(pk=values["room"])
    m.Staff.objects.select_for_update().get(pk=section.instructor_id)
    try:
        start,end=parse_datetime(values["starts"]),parse_datetime(values["ends"])
    except ValueError:
        raise ValidationError("Enter valid dates with timezone offsets.")
    if not start or not end or timezone.is_naive(start) or timezone.is_naive(end) or not now<start<end:
        raise ValidationError("Choose a future start and a later end, with timezone offsets.")
    if room.campus_id!=section.campus_id: raise ValidationError("Room and section must share a campus.")
    clashes=Q(room=room)|Q(section__instructor_id=section.instructor_id)
    for model in (m.Meeting,m.ExamSession):
        if model.objects.filter(clashes,starts__lt=end,ends__gt=start).exists():
            raise ValidationError("The room or instructor has a conflicting booking.")
    exam=m.ExamSession.objects.create(section=section,room=room,starts=start,ends=end)
    audit(user,"schedule exam",exam)
