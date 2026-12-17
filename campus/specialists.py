from datetime import date
from django.db.models import Q
from django.utils.timezone import localdate
from django.core.exceptions import ValidationError
from . import models as m
from .personnel import central_hr
from .services import scope,audit

def records(user):
    from .portal import action,card,choices
    appointments=m.Appointment.objects.filter(staff__active=True,starts__lte=localdate()).filter(Q(ends__gte=localdate())|Q(ends__isnull=True))
    is_hr=central_hr(user)
    if not is_hr and m.Grant.objects.effective().filter(user=user,role__in=["head","dean"]).exists():
        appointments=appointments.filter(scope(user,"head","department__faculty__campus_id","department_id")|scope(user,"dean","department__faculty__campus_id","department_id"))
    staff=m.Staff.objects.filter(pk__in=appointments.values("staff_id")).order_by("name")
    rows=[]
    if is_hr and staff.exists():
        rows.append(card(0,"Record expertise approval",{},[action("approve","Record approval",{
            "person":choices(staff),"category":[{"id":x,"label":x} for x in ("Research","Teaching","Supervision","Qualification")],
            "subject":"Subject or qualification","from":"Effective date (YYYY-MM-DD)","to":"End date (YYYY-MM-DD)","capacity":"Supervision capacity (0 for other categories)"})]))
    for a in m.ExpertiseApproval.objects.filter(staff__in=staff).select_related("staff").order_by("staff__name","subject"):
        rows.append(card(a.pk,a.staff.name,{"Category":a.category,"Subject":a.subject,"From":a.starts,"Until":a.ends or "Open","Capacity":a.capacity if a.capacity is not None else "—"}))
    return rows

def approve(user,values):
    try:
        starts=date.fromisoformat(values["from"]);ends=date.fromisoformat(values["to"]);capacity=int(values["capacity"])
    except ValueError: raise ValidationError("Enter valid dates and numeric capacity.")
    item=m.ExpertiseApproval(staff_id=values["person"],category=values["category"],subject=values["subject"],starts=starts,ends=ends,
                             capacity=capacity if values["category"]=="Supervision" else None)
    item.full_clean()
    item.save()
    audit(user,"record expertise approval",item)
