from django.contrib.auth import authenticate, login, logout
from collections.abc import Mapping
from django.db.models import Q
from django.middleware.csrf import get_token
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from . import models as m
from .services import scope
from .views import admissions_scope, section_scope


@never_cache
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def csrf(request):
    return Response({"csrf_token": get_token(request._request)})


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@csrf_protect
def sign_in(request):
    if not isinstance(request.data, Mapping):
        return Response({"detail": "Enter your username and password."}, status=400)
    username = request.data.get("username")
    password = request.data.get("password")
    if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or not password:
        return Response({"detail": "Enter your username and password."}, status=400)
    user = authenticate(request._request, username=username.strip(), password=password)
    if user is None:
        return Response({"detail": "The username or password is incorrect.", "code": "invalid_credentials"}, status=401)
    login(request._request, user)
    return Response({"csrf_token": get_token(request._request)})


@never_cache
@api_view(["POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def sign_out(request):
    logout(request._request)
    return Response(status=204)


def roles(user):
    names = set(m.Grant.objects.effective().filter(user=user).values_list("role", flat=True))
    if user.is_superuser:
        names.add("administrator")
    if m.Staff.objects.filter(user=user, active=True).exists():
        names.add("staff")
    if m.Section.objects.filter(instructor__user=user).exists():
        names.add("faculty")
    if m.Student.objects.filter(user=user).exists():
        names.add("student")
    return sorted(names or {"applicant"})


def _profile(user, names):
    person = m.Staff.objects.filter(user=user).first() or m.Student.objects.filter(user=user).first()
    return {"username": user.get_username(),
            "display_name": person.name if person else user.get_full_name() or user.get_username(),
            "roles": names}


def _dashboard(user, names):
    metrics = []
    def metric(label, count):
        metrics.append({"label": label, "value": count})

    metric("Applications you can view", m.Application.objects.filter(admissions_scope(user) | Q(applicant=user)).count())
    student = m.Student.objects.filter(user=user).first()
    if student:
        metric("Active term registrations", m.Registration.objects.filter(student=student, active=True).count())
        metric("Enrolled sections", m.Enrolment.objects.filter(student=student, status="Enrolled").count())
        metric("Waitlisted sections", m.Enrolment.objects.filter(student=student, status="Waitlisted").count())
    else:
        sections = m.Section.objects.filter(section_scope(user))
        if user.is_superuser or m.Grant.objects.effective().filter(user=user, role__in=["registrar", "head", "dean"]).exists() or sections.exists():
            metric("Sections in your scope", sections.count())
            metric("Unique enrolled students", m.Enrolment.objects.filter(section__in=sections, status="Enrolled").values("student_id").distinct().count())
    metric("Your active library loans", m.Loan.objects.filter(borrower=user, returned__isnull=True).count())
    from django.utils.timezone import localdate, now
    from . import services
    from .views import review_scope, finance_scope
    from .personnel import central_hr
    today=localdate()
    metric("Unread notices",m.Notice.objects.filter(recipient=user,read=False).count())
    due=m.Loan.objects.filter(borrower=user,returned__isnull=True).order_by("due").first()
    if due: metric("Next library due date",due.due.isoformat())
    if student:
        next_class=m.Meeting.objects.filter(section__enrolment__student=student,section__enrolment__status="Enrolled",ends__gt=now()).select_related("section").order_by("starts").first()
        if next_class: metric("Next class (UTC)",f"{next_class.section} · {next_class.starts:%d %b %H:%M}")
        metric("Registration hold", "Contact the registrar" if student.held else "Clear")
        metric("Open student requests",m.ServiceRequest.objects.filter(student=student,stage__in=["Department","Registrar"]).count())
        metric("Released results",m.Result.objects.filter(enrolment__student=student,status="Released").count())
        metric("Your balance (GBP)",format(sum(services.balance(inv) for inv in student.invoice_set.all()),".2f"))
        closes=m.Term.objects.filter(registration__student=student,registration__active=True,registration_closes__gte=today).order_by("registration_closes").first()
        if closes: metric("Registration closes",closes.registration_closes.isoformat())
    if "registrar" in names or user.is_superuser:
        metric("Applications awaiting review",m.Application.objects.filter(admissions_scope(user),status="Submitted").count())
        metric("Marks awaiting approval",m.Enrolment.objects.filter(review_scope(user),result__status="Submitted").count())
    if "finance" in names or user.is_superuser:
        metric("Unpaid invoices past due",sum(services.balance(i)>0 for i in m.Invoice.objects.filter(finance_scope(user),due__lt=today)))
    if central_hr(user): metric("Staff leave awaiting review",m.StaffLeave.objects.filter(status="Requested").count())
    return metrics


@never_cache
@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def profile(request):
    user = request.user
    return Response(_profile(user, roles(user)))


@never_cache
@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def dashboard(request):
    user = request.user
    return Response({"metrics": _dashboard(user, roles(user))})


@never_cache
@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def workspace(request):
    user = request.user
    names = roles(user)
    return Response({"profile": _profile(user, names), "metrics": _dashboard(user, names)})


urlpatterns = [
    path("csrf/", csrf),
    path("sign-in/", sign_in),
    path("sign-out/", sign_out),
    path("me/", profile),
    path("dashboard/", dashboard),
    path("workspace/", workspace),
]

@never_cache
@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def directory(request):
    from django.utils.timezone import localdate
    from .personnel import central_hr, reporting_position_on
    hr=central_hr(request.user)
    history=request.GET.get("history")=="1"
    from datetime import date
    as_of = request.GET.get("as_of")
    if (history or as_of) and not hr:
        return Response({"detail":"HR history access required."},status=403)
    appointments=m.Appointment.objects.all()
    day = None
    if as_of:
        try:
            day = date.fromisoformat(as_of)
        except ValueError:
            return Response({"detail":"Use YYYY-MM-DD for as_of."}, status=400)
        appointments = appointments.filter(starts__lte=day).filter(Q(ends__isnull=True) | Q(ends__gte=day))
    elif not history:
        day = localdate()
        appointments=appointments.filter(staff__active=True,starts__lte=day).filter(Q(ends__isnull=True)|Q(ends__gte=day))
    if not hr and m.Grant.objects.effective().filter(user=request.user,role__in=["head","dean"]).exists():
        appointments=appointments.filter(scope(request.user,"head","department__faculty__campus_id","department_id")|
            scope(request.user,"dean","department__faculty__campus_id","department_id"))
    appointments=appointments.select_related("staff","supervisor","supervisor_position","department__faculty__campus","unit__campus")
    people = {}
    for row in appointments.order_by("staff__name","pk"):
        person = row.staff
        entry = people.setdefault(person.pk, dict(id=person.pk,name=person.name,expertise=person.expertise,
            research=person.research,teaching=person.teaching,specializations=person.specializations,qualifications=person.qualifications,supervision=person.supervision,languages=person.languages,
            office_hours=person.office_hours,available=person.available,appointments=[]))
        dept = row.department
        supervisor_id, supervisor_position_id = row.supervisor_id, row.supervisor_position_id
        if day is not None and supervisor_position_id:
            position = reporting_position_on(row.supervisor_position, day)
            supervisor_id = position.staff_id if position else None
            supervisor_position_id = position.pk if position else None
        entry["appointments"].append(dict(id=row.pk,starts=row.starts,ends=row.ends,title=row.title,department=str(dept or ""),faculty=str(dept.faculty if dept else ""),
            campus=str(dept.faculty.campus if dept else row.unit.campus if row.unit_id else ""),unit=str(row.unit or ""),supervisor_position=supervisor_position_id,supervisor=supervisor_id))
    if not hr:
        visible_positions={a["id"] for p in people.values() for a in p["appointments"]}
        for entry in people.values():
            for position in entry["appointments"]:
                if position["supervisor"] not in people: position["supervisor"]=None
                if position["supervisor_position"] not in visible_positions:position["supervisor_position"]=None
    if hr and not as_of:
        for person in m.Staff.objects.exclude(pk__in=people):
            people[person.pk]={key:getattr(person,key) for key in ("id","name","expertise","research","teaching","specializations","qualifications","languages","supervision","available","office_hours")}
            people[person.pk]["appointments"]=[]
    return Response({"people":list(people.values()),"manage":hr,"units":list(m.OperationalUnit.objects.values("id","name")) if hr else [],"departments":list(m.Department.objects.values("id","name")) if hr else []})

@never_cache
@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def department_report(request):
    from .views import report_data
    headers, rows, options = report_data(request)
    sections=[]
    workload={}
    if request.GET.get("export")=="csv":
        import csv
        from django.http import HttpResponse
        response=HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"]='attachment; filename="department-totals.csv"'
        writer=csv.writer(response)
        writer.writerow(headers)
        for row in rows:
            writer.writerow([("'"+str(x)) if str(x).lstrip().startswith(("=","+","-","@")) else x for x in row])
        return response
    for item in options["selected"]:
        states=options["counts"][item.pk]
        enrolled=states["Enrolled"]
        workload[item.instructor_id]=workload.get(item.instructor_id,0)+1
        occupancy = options["occupancy"].get(item.pk, 0)
        sections.append(dict(id=item.pk,name=item.name,department=str(item.course.department),partners=[str(p) for p in item.partners.all()],
            faculty=str(item.course.department.faculty),campus=str(item.campus),programmes=[str(p) for p in item.programmes.all()],
            instructor=str(item.instructor),instructor_id=item.instructor_id,enrolled=enrolled,waiting=states["Waitlisted"],
            dropped=states["Dropped"],capacity=item.capacity,occupancy=occupancy,seats=max(0,item.capacity-occupancy),kind=item.kind))
    for item in sections:
        item["workload"]=workload[item["instructor_id"]]
    return Response({"departments":[dict(zip(headers,map(str,row))) for row in rows],"department_metrics":[dict(zip(headers,[str(x) for x in row[:3]]+list(row[3:]))) for row in rows],"sections":sections,
        "unique":options["unique"],"total":options["total"],"programmes":list(m.Programme.objects.values("id","name")),
        "faculties":list(m.Faculty.objects.filter(department__in=options["visible_departments"]).distinct().values("id","name")),
        "department_choices":[{"id":d.pk,"name":d.name} for d in options["visible_departments"]],
        "terms":list(options["term_filter"].values("id","name")), "campuses":list(options["campus_filter"].values("id","name"))})


@never_cache
@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def section_roster(request,pk):
    from django.shortcuts import get_object_or_404
    section=get_object_or_404(m.Section.objects.filter(section_scope(request.user)),pk=pk)
    from .reporting import by_student_group
    roster = by_student_group(section.enrolment_set.order_by("pk"), section.term, request.GET)
    columns = ("student__institutional_id", "student__name", "status")
    if request.GET.get("export") == "csv":
        from .views import roster_csv
        return roster_csv(roster.values_list(*columns))
    return Response({"rows": list(roster.values(*columns))})

urlpatterns += [path("directory/",directory),path("reports/",department_report),path("sections/<int:pk>/roster/",section_roster)]

from .personnel import change, duties
urlpatterns += [path("personnel/change/",change),path("duties/",duties)]
from .portal import urlpatterns as portal_routes
urlpatterns += portal_routes
