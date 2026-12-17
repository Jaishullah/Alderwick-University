"""Shared department totals, calculated from scoped queries for HTML, API and CSV."""
from collections import Counter, defaultdict
from django.db.models import Count, Q
from django.utils.dateparse import parse_date
from . import models as m
from .services import scope

HEADERS = ["Campus", "Faculty", "Department", "Courses", "Sections", "Lectures", "Labs", "Tutorials",
           "Meetings", "Home students", "Students taught", "Instructors", "Active enrolment rows", "Waitlisted rows", "Dropped rows"]


def by_student_group(enrolments,term,params):
    people=m.Registration.objects.filter(term=term)
    if params.get("cohort"): people=people.filter(cohort=params["cohort"])
    if params.get("class_year","").isdecimal(): people=people.filter(class_year=params["class_year"])
    if params.get("cohort") or params.get("class_year","").isdecimal():
        enrolments=enrolments.filter(student_id__in=people.values("student_id"))
    return enrolments


def report_data(request):
    from .views import section_scope
    params=request.GET
    terms=m.Term.objects.all()
    if params.get("year"):
        terms=terms.filter(academic_year=params["year"])
    term=terms.filter(pk=params["term"]).first() if params.get("term","").isdecimal() else terms.order_by("-starts","-pk").first()
    user=request.user
    visible=scope(user,"registrar","faculty__campus_id","pk")|scope(user,"dean","faculty__campus_id","pk")|scope(user,"head","faculty__campus_id","pk")
    departments=m.Department.objects.filter(visible).select_related("faculty__campus")
    for key,lookup in [("campus","faculty__campus_id"),("faculty","faculty_id"),("department","pk")]:
        if params.get(key,"").isdecimal(): departments=departments.filter(**{lookup:params[key]})
    depts=list(departments.order_by("faculty__campus__name","faculty__name","name","pk"))
    # Partner departments may inspect aggregate counts; roster access remains home-department/instructor scoped.
    permitted_ids=[d.pk for d in depts]
    roster_scope=section_scope(user)
    sections=m.Section.objects.filter(term=term).filter(roster_scope|Q(partners__in=permitted_ids)).distinct()
    if params.get("campus","").isdecimal(): sections=sections.filter(campus_id=params["campus"])
    if params.get("faculty","").isdecimal() or params.get("department","").isdecimal():
        sections=sections.filter(Q(course__department_id__in=permitted_ids)|Q(partners__in=permitted_ids))
    programme=params.get("programme","")
    if programme.isdecimal(): sections=sections.filter(programmes__pk=programme)
    if params.get("kind"): sections=sections.filter(kind=params["kind"])
    scoped_ids=sections.values("pk")
    meetings=m.Meeting.objects.filter(section_id__in=scoped_ids)
    for param,lookup in [("from","starts__date__gte"),("to","starts__date__lte")]:
        try: date=parse_date(params.get(param,""))
        except ValueError: date=None
        if date: meetings=meetings.filter(**{lookup:date})
    meeting_counts=dict(meetings.values("section_id").annotate(n=Count("pk")).values_list("section_id","n"))
    home=defaultdict(set)
    if term:
        affiliations=m.Affiliation.objects.filter(programme__department_id__in=permitted_ids,starts__lte=term.ends,
            student__registration__term=term,student__registration__active=True).filter(Q(ends__isnull=True)|Q(ends__gte=term.ends))
        if programme.isdecimal(): affiliations=affiliations.filter(programme_id=programme)
        affiliations=by_student_group(affiliations,term,params)
        for d,student in affiliations.values_list("programme__department_id","student_id"): home[d].add(student)
    enrolled=defaultdict(set)
    states=defaultdict(Counter)
    for section,student,status in by_student_group(m.Enrolment.objects.filter(section_id__in=scoped_ids),term,params).values_list("section_id","student_id","status"):
        states[section][status]+=1
        if status=="Enrolled": enrolled[section].add(student)
    by_dept=defaultdict(list)
    selected=list(sections.select_related("course__department__faculty","campus","instructor").prefetch_related("partners","programmes").order_by("pk"))
    allowed=set(sections.filter(roster_scope).values_list("pk",flat=True))
    for section in selected:
        for d in {section.course.department_id,*(p.pk for p in section.partners.all())}: by_dept[d].append(section)
    rows=[]
    for d in depts:
        group=by_dept[d.pk]
        kinds=Counter(s.kind for s in group)
        rows.append((d.faculty.campus,d.faculty,d,len({s.course_id for s in group}),len(group),
            kinds["Lecture"],kinds["Lab"],kinds["Tutorial"],sum(meeting_counts.get(s.pk,0) for s in group),
            len(home[d.pk]),len(set().union(*(enrolled[s.pk] for s in group))),len({s.instructor_id for s in group}),
            *(sum(states[section.pk][status] for section in group) for status in ("Enrolled", "Waitlisted", "Dropped"))))
    details=[s for s in selected if s.pk in allowed]
    occupancy=dict(m.Enrolment.objects.filter(section_id__in=scoped_ids,status="Enrolled").values("section_id").annotate(n=Count("pk")).values_list("section_id","n")) if params.get("cohort") or params.get("class_year") else {pk:st["Enrolled"] for pk,st in states.items()}
    return HEADERS,rows,dict(occupancy=occupancy,selected=details,counts=states,term_filter=m.Term.objects.all(),campus_filter=m.Campus.objects.all(),date_filter=True,
        sections=[(s.pk,s.name,s.course.department,s.instructor,states[s.pk]["Enrolled"],s.capacity,states[s.pk]["Waitlisted"]) for s in details],
        total=len(selected),unique=len(set().union(*enrolled.values())),visible_departments=depts)
