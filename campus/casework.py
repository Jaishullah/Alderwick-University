from django.db.models import Q
from . import models as m
from .services import scope,audit

TEAMS={"accessibility":"Accessibility support","housing":"Housing application","careers":"Careers support"}

def cases(user):
    from .portal import current_affiliations,choices,card,action
    rows=[]
    student=m.Student.objects.filter(user=user).first()
    if student:
        programmes=choices(m.Programme.objects.filter(affiliation__in=current_affiliations(student)).distinct())
        if programmes:
            rows.append(card(0,"New service case",{},[action("open","Submit case",{"programme":programmes,"team":[{"id":k,"label":v} for k,v in TEAMS.items()],"description":"Private details for the service team"})]))
    permitted=Q(pk__in=[])
    for team in TEAMS:
        permitted |= Q(team=team)&scope(user,team,"programme__department__faculty__campus_id","programme__department_id")
    ids=set(m.CampusCase.objects.filter(permitted).values_list("pk",flat=True))
    for case in m.CampusCase.objects.filter(Q(pk__in=ids)|Q(student__user=user)).select_related("student","programme"):
        ops=[]
        if case.pk in ids and case.student.user_id!=user.pk and not case.decided_by_id:
            ops.append(action("resolve","Send outcome",{"outcome":"Outcome shared with student"}))
        rows.append(card(case.pk,TEAMS[case.team],{"Student":case.student,"Submitted":case.created,"Details":case.description,"Outcome":case.outcome or "Awaiting service team"},ops))
    return rows

def update(user,pk,op,fields):
    if op=="open":
        case=m.CampusCase.objects.create(student=user.student,programme_id=fields["programme"],team=fields["team"],description=fields["description"])
    else:
        case=m.CampusCase.objects.get(pk=pk)
        case.decided_by=user
        case.outcome=fields["outcome"]
        case.save(update_fields=["decided_by","outcome"])
        m.Notice.objects.create(recipient=case.student.user,title="Your campus service request has an update.")
    audit(user,op+" campus case",case)
