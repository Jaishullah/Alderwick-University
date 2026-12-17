from datetime import date, timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.timezone import localdate
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from . import models as m
from .services import audit

def central_hr(user):
    return user.is_superuser or m.Grant.objects.effective().filter(user=user,role="hr",campus=None,department=None).exists()


def reporting_position_on(position, day):
    while day >= position.starts:
        if position.ends is None or day <= position.ends:
            return position
        successor = getattr(position, "continuation", None)
        if successor is None or successor.starts != position.ends + timedelta(days=1):
            break
        position = successor
    return None


def continue_approved_grants(predecessor_id, successor, actor):
    approved = m.Grant.objects.select_for_update().filter(
        appointment_id=predecessor_id,
        user_id=successor.staff.user_id,
        carry_on_supervisor_change=True,
    ).filter(Q(ends__isnull=True) | Q(ends__gte=successor.starts)).order_by("pk")
    if successor.ends:
        approved = approved.filter(Q(starts__isnull=True) | Q(starts__lte=successor.ends))

    for original in approved:
        starts = max(original.starts or successor.starts, successor.starts)
        grant = m.Grant.objects.create(
            user_id=original.user_id,
            role=original.role,
            campus_id=original.campus_id,
            department_id=original.department_id,
            starts=starts,
            ends=original.ends,
            appointment=successor,
            carry_on_supervisor_change=True,
        )
        audit(
            actor, "Appointment grant continued", grant,
            f"From Grant:{original.pk} on Appointment:{predecessor_id} to Appointment:{successor.pk}, effective {starts}.",
        )


@api_view(["POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def change(request):
    if not central_hr(request.user):
        return Response({"detail":"Central HR access required."}, status=403)
    d=request.data
    predecessor_id = None
    try:
        with transaction.atomic():
            # Serialize changes to the reporting graph, including concurrent opposing edges.
            list(m.Staff.objects.order_by("pk").select_for_update().values_list("pk",flat=True))
            op=d["operation"]
            if op=="create":
                user=get_user_model()(username=d["username"].strip())
                user.set_unusable_password()
                user.full_clean()
                user.save()
                record=m.Staff(name=d["name"].strip(),employee_id=d["employee_id"].strip(),user=user)
            else:
                person=get_object_or_404(m.Staff,pk=int(d["person"]))
                if op=="expertise":
                    record=person
                    for key in ("specializations","research","teaching","supervision"):
                        setattr(record,key,d[key].strip())
                    record.available=d["available"]=="true"
                elif op=="assign":
                    record=m.Appointment(staff=person,title=d["title"].strip(),department_id=int(d["department"]) if d.get("department") else None,
                        supervisor_id=int(d["supervisor"]) if d.get("supervisor") else None,starts=date.fromisoformat(d["starts"]))
                    record.unit_id=int(d["unit"]) if d.get("unit") else None
                    record.supervisor_position_id=int(d["supervisor_position"]) if d.get("supervisor_position") else None
                elif op in ("end","supervisor"):
                    record=get_object_or_404(m.Appointment,pk=int(d["appointment"]),staff=person)
                    when=date.fromisoformat(d["date"])
                    if record.ends and when>record.ends:
                        raise ValidationError("Date falls after this appointment.")
                    if op=="end":
                        record.ends=when
                    else:
                        if when<record.starts:
                            raise ValidationError("Date precedes this appointment.")
                        if when>record.starts:
                            predecessor_id = record.pk
                            old_end=record.ends
                            record.ends=when-timedelta(days=1)
                            record.save(update_fields=["ends"])
                            record.pk=None
                            record.starts=when
                            record.ends=old_end
                            record.continued_from_id = predecessor_id
                        record.supervisor_position_id=int(d["supervisor_position"]) if d.get("supervisor_position") else None
                        record.supervisor_id=int(d["supervisor"]) if d.get("supervisor") else None
                else:
                    raise ValidationError("Unknown operation.")
            if isinstance(record, m.Appointment) and record.supervisor_position_id:
                position = get_object_or_404(m.Appointment, pk=record.supervisor_position_id)
                position = reporting_position_on(position, record.starts)
                if position is None:
                    raise ValidationError("The supervisor position must be active when reporting begins.")
                record.supervisor_position_id = position.pk
                if not record.supervisor_id:
                    record.supervisor_id = position.staff_id
            record.full_clean()
            record.save()
            audit(request.user,op,record)
            if predecessor_id is not None:
                continue_approved_grants(predecessor_id, record, request.user)
    except (KeyError,ValueError,TypeError,IntegrityError,ValidationError) as exc:
        return Response({"detail":" ".join(exc.messages) if isinstance(exc,ValidationError) else "Check the identifiers, dates and required fields."},status=400)
    return Response({"saved":True})

@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def duties(request):
    from .services import scope
    allowed=Q(staff__user=request.user)|scope(request.user,"security_supervisor","campus_id")
    duties=m.Duty.objects.filter(allowed).order_by("-starts","pk")
    return Response({"duties":list(duties.values("name","starts","ends","location","campus__name","staff__name"))})
