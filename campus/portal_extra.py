from datetime import date
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.timezone import localdate
from . import models as m
from .personnel import central_hr
from . import thesis
from .services import scope,audit
from .portal import card, action, choices, current_affiliations


def inbox(user):
    return [card(n.pk,n.title,{"Received":n.created,"Status":"Read" if n.read else "Unread"},
                 [] if n.read else [action("read","Mark read")]) for n in user.notice_set.order_by("-created")]


def leave(user):
    staff=m.Staff.objects.filter(user=user,active=True).first()
    hr=central_hr(user)
    records=[]
    if staff:
        records.append(card(0,"Request staff leave",{},[action("open","Request leave",{"starts":"Start date (YYYY-MM-DD)","ends":"End date (YYYY-MM-DD)","reason":"Reason for HR"})]))
    for r in (m.StaffLeave.objects.all() if hr else m.StaffLeave.objects.filter(staff=staff)).select_related("staff"):
        ops=[action(op,op.capitalize()) for op in ("approve","decline")] if hr and r.staff.user_id!=user.pk and r.status=="Requested" else []
        records.append(card(r.pk,r.staff,{"Start":r.starts,"End":r.ends,"Reason":r.reason,"Status":r.status},ops))
    return records


def research(user):
    # Registrar assignments are restricted to students affiliated to the registrar's units.
    permitted=scope(user,"registrar","programme__department__faculty__campus_id","programme__department_id")
    active=m.Affiliation.objects.filter(permitted,programme__level="PG",starts__lte=localdate()).filter(Q(ends__isnull=True)|Q(ends__gte=localdate()))
    students=m.Student.objects.filter(pk__in=active.values("student_id"))
    result=[]
    staff=m.Staff.objects.filter(active=True,available=True).order_by("name")
    if students.exists() and staff.exists():
        result.append(card(0,"New supervision assignment",{},[action("assign","Assign supervisor",{"student":choices(students),"supervisor":choices(staff),"topic":"Research topic"})]))
    for review in m.ResearchReview.objects.filter(Q(student__user=user)|Q(supervisor__user=user)|Q(student__in=students)|Q(thesisattempt__examiner__user=user)).distinct().select_related("student","supervisor"):
        fields={"Student":review.student,"Supervisor":review.supervisor,"Stage":review.stage}
        ops=[]
        if review.evaluation: fields["Self-evaluation"]=review.evaluation
        if review.feedback: fields["Released feedback"]=review.feedback
        if user.pk==review.student.user_id and review.stage=="In progress":
            ops.append(action("submit","Submit milestone",{"evaluation":"Milestone self-evaluation"}))
        if user.pk==review.supervisor.user_id and review.stage=="Submitted":
            ops.append(action("release","Release feedback",{"feedback":"Feedback to student"}))
        extra,buttons=thesis.options(user,review,students.filter(pk=review.student_id).exists())
        fields.update(extra)
        result.append(card(review.pk,review.topic,fields,ops+buttons))
    return result


def extra_change(user,name,pk,op,data):
    if name=="inbox":
        user.notice_set.filter(pk=pk).update(read=True)
        return
    if name=="leave":
        if op=="open":
            try: start,end=date.fromisoformat(data["starts"]),date.fromisoformat(data["ends"])
            except ValueError: raise ValidationError("Enter valid ISO dates.")
            if end<start or len(data["reason"])>250: raise ValidationError("Check dates and reason.")
            r=m.StaffLeave.objects.create(staff=user.staff,starts=start,ends=end,reason=data["reason"])
        else:
            r=m.StaffLeave.objects.get(pk=pk)
            r.status="Approved" if op=="approve" else "Declined"
            r.save(update_fields=["status"])
            m.Notice.objects.create(recipient=r.staff.user,title="Your staff leave request has a decision.")
    elif op=="assign":
        if len(data["topic"])>200: raise ValidationError("Topic exceeds 200 characters.")
        r=m.ResearchReview.objects.create(student_id=data["student"],supervisor_id=data["supervisor"],topic=data["topic"])
    else:
        r=m.ResearchReview.objects.get(pk=pk)
        if op not in ("submit","release"):
            return thesis.change(user,r,op,data)
        if op=="submit":
            r.stage="Submitted"
            r.evaluation=data["evaluation"]
        else:
            r.stage="Released"
            r.feedback=data["feedback"]
            m.Notice.objects.create(recipient=r.student.user,title="Supervision feedback is available.")
        r.save()
    audit(user,op,r)
