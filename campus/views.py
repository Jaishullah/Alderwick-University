import csv
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localdate
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from . import models as m, services as s

def page(request,title,headers,rows,**extra):
    return render(request,"workspace.html",dict(title=title,headers=headers,rows=rows,**extra))

def action(url,label,**fields):
    return (url,label,fields.items())

@login_required
def home(request):
    return page(request,"Campus Operations",["Library titles","Campuses"],
                [(m.Book.objects.count(),m.Campus.objects.count())],hero=True)

@login_required
def staff(request):
    q=request.GET.get("q","").strip()
    qs=m.Appointment.objects.filter(staff__active=True,starts__lte=localdate()).filter(
        Q(ends__isnull=True)|Q(ends__gte=localdate())).select_related("staff","department__faculty__campus","supervisor")
    if q:
        qs=qs.filter(Q(staff__name__icontains=q)|Q(staff__expertise__icontains=q)|Q(title__icontains=q)|
                     Q(department__name__icontains=q)|Q(department__faculty__campus__name__icontains=q)|
                     Q(staff__supervision__icontains=q))
    if request.GET.get("available"):
        qs=qs.filter(staff__available=True)
    return page(request,"Staff and expertise",["Name","Appointment","Department","Reports to","Expertise","Supervision","Languages","Office hours"],
                [(r.staff,r.title,r.department,r.supervisor,r.staff.expertise,r.staff.supervision,r.staff.languages,r.staff.office_hours) for r in qs],
                searchable=True,availability=True)

def section_scope(user):
    grants = s.scope(user, ("registrar", "head", "dean"), "campus_id", "course__department_id")
    return grants | Q(instructor__user=user)

@login_required
def reports(request):
    headers, rows, options = report_data(request)
    return page(request, "Department reports", headers, rows, **options)

from .reporting import report_data,by_student_group

def roster_csv(rows):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="section-roster.csv"'
    writer = csv.writer(response)
    writer.writerow(["Student ID", "Student", "Status"])
    writer.writerows(["'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value for value in row] for row in rows)
    return response


@never_cache
@login_required
def roster(request,pk):
    section=get_object_or_404(m.Section.objects.filter(section_scope(request.user)),pk=pk)
    rows=[(r.student.institutional_id,r.student.name,r.status) for r in by_student_group(section.enrolment_set.select_related("student"),section.term,request.GET)]
    if request.GET.get("csv")=="1":
        return roster_csv(rows)
    return page(request,section.name+" roster",["Student ID","Student","Status"],rows,export=True)

def admissions_scope(user):
    registrar=s.scope(user,"registrar","programme__department__faculty__campus_id","programme__department_id")
    reviewer=s.scope(user,"admissions_reviewer","programme__department__faculty__campus_id","programme__department_id")
    return registrar | (reviewer & Q(applicationreviewer__reviewer=user))

@login_required
def admissions(request):
    qs=m.Application.objects.filter((admissions_scope(request.user)&~Q(status="Draft"))|Q(applicant=request.user)).select_related("programme","term")
    rows, actions = [], []
    staff_ids = set(qs.filter(admissions_scope(request.user)).values_list("pk", flat=True))
    for row in qs:
        rows.append((row.name, row.programme, row.term, row.status))
        allowed = []
        if row.applicant_id == request.user.pk and row.status == "Offer sent":
            allowed = ["accept", "decline"]
        elif row.pk in staff_ids:
            allowed = {"Submitted": ["review"], "In review": ["offer"],
                       "Accepted": ["onboard" if row.conditions_met else "clear"]}.get(row.status, [])
        actions.append([action(f"/admissions/{row.pk}/", step.capitalize(), operation=step) for step in allowed])
    return page(request,"Admissions",["Applicant","Programme","Term","Status"],rows,
                row_actions=actions,application_form=not request.user.is_staff,
                programmes=m.Programme.objects.all(),terms=m.Term.objects.all())

@login_required
@require_POST
def apply(request):
    name=request.POST.get("name","").strip()
    if name and len(name)<=140:
        programme=get_object_or_404(m.Programme,pk=request.POST.get("programme"))
        term=get_object_or_404(m.Term,pk=request.POST.get("term"))
        m.Application.objects.get_or_create(applicant=request.user,programme=programme,term=term,defaults={"name":name})
    return redirect("admissions")

def perform(request, fn, destination):
    try:
        fn()
        messages.success(request,"Update saved.")
    except ValidationError as error:
        messages.error(request," ".join(error.messages))
    return redirect(destination)

@login_required
@require_POST
def admission_action(request,pk):
    operation=request.POST.get("operation")
    allowed=Q(applicant=request.user) if operation in ("accept","decline") else admissions_scope(request.user)
    get_object_or_404(m.Application.objects.filter(allowed),pk=pk)
    return perform(request,lambda:s.application_action(request.user,pk,operation),"admissions")

@login_required
def sections(request):
    student=m.Student.objects.filter(user=request.user).first()
    qs=m.Section.objects.filter(section_scope(request.user))
    if student:
        campus_ids=m.Affiliation.objects.filter(student=student,starts__lte=localdate()).filter(
            Q(ends__isnull=True)|Q(ends__gte=localdate())).values("programme__department__faculty__campus_id")
        qs=m.Section.objects.filter(Q(campus_id__in=campus_ids)|Q(enrolment__student=student)).distinct()
    rows, actions=[],[]
    for item in qs.select_related("course","campus","term","instructor"):
        enrolment=item.enrolment_set.filter(student=student).first() if student else None
        enrolled=item.enrolment_set.filter(status="Enrolled").count()
        rows.append((item.course.code,item.name,item.term,item.campus,item.instructor,f"{enrolled} / {item.capacity}",
                     enrolment.status if enrolment else "—"))
        if student:
            operation="drop" if enrolment and enrolment.status!="Dropped" else "join"
            actions.append([action(f"/sections/{item.pk}/",operation.capitalize(),operation=operation)])
    return page(request,"Courses and enrolment",["Code","Section","Term","Campus","Instructor","Seats filled","Your status"],rows,row_actions=actions)

@login_required
@require_POST
def section_action(request,pk):
    student=get_object_or_404(m.Student,user=request.user)
    get_object_or_404(m.Section,pk=pk)
    return perform(request,lambda:s.enrol(request.user,student,pk,request.POST.get("operation")),"sections")

@login_required
def library(request):
    q=request.GET.get("q","").strip()
    copies=m.Copy.objects.select_related("book","branch")
    if q:
        copies=copies.filter(Q(book__name__icontains=q)|Q(book__author__icontains=q)|Q(book__subject__icontains=q)|Q(book__isbn__icontains=q))
    own=m.Loan.objects.filter(borrower=request.user).select_related("copy__book").order_by("-pk")
    librarian=s.scope(request.user,"librarian","branch__campus_id")
    allowed=set(m.Copy.objects.filter(librarian).values_list("pk",flat=True))
    circulation=m.Loan.objects.filter(copy_id__in=allowed,returned__isnull=True).select_related("copy","borrower")
    borrowers=get_user_model().objects.filter(Q(student__isnull=False)|Q(staff__active=True)).distinct().order_by("username") if allowed else []
    rows,actions=[],[]
    can_borrow=m.Student.objects.filter(user=request.user).exists() or m.Staff.objects.filter(user=request.user,active=True).exists()
    for copy in copies:
        loan=m.Loan.objects.filter(copy=copy,returned__isnull=True).first()
        reserved=m.Hold.objects.filter(copy=copy,active=True).filter(Q(expires__isnull=True)|Q(expires__gt=localdate())).exists()
        availability=copy.condition if copy.condition!="Good" else "On loan" if loan else "Reserved" if reserved else "Available"
        rows.append((copy.book,copy.book.author,copy.book.subject,copy.book.isbn,copy.branch,copy.barcode,copy.shelf,availability))
        items=[]
        if can_borrow and availability not in ("Damaged","Lost") and (not loan or loan.borrower_id!=request.user.pk):
            items.append(action(f"/library/{copy.pk}/","Reserve",operation="reserve"))
        if loan and loan.borrower_id==request.user.pk:
            items.append(action(f"/library/{copy.pk}/","Renew",operation="renew"))
        actions.append(items)
    return page(request,"University library",["Title","Author","Subject","ISBN","Branch","Barcode","Shelf","Availability"],rows,
                row_actions=actions,searchable=True,own=own,holds=m.Hold.objects.filter(borrower=request.user,active=True).select_related("copy__book"),
                desk=m.Copy.objects.filter(pk__in=allowed).select_related("book","branch"), borrowers=borrowers, circulation=circulation)

@login_required
@require_POST
def library_action(request,pk):
    operation=request.POST.get("operation")
    if operation in ("checkout","return"):
        get_object_or_404(m.Copy.objects.filter(s.scope(request.user,"librarian","branch__campus_id")),pk=pk)
        borrower=get_object_or_404(get_user_model(),pk=request.POST.get("borrower"))
    else:
        get_object_or_404(m.Copy,pk=pk)
        borrower=request.user
    return perform(request,lambda:s.circulate(request.user,pk,borrower,operation),"library")

def review_scope(user):
    return s.scope(user,"registrar","section__campus_id","section__course__department_id")

@login_required
def results(request):
    own=Q(student__user=request.user,result__status="Released")
    teacher=Q(section__instructor__user=request.user)
    review=review_scope(request.user)
    qs=m.Enrolment.objects.filter(own|teacher|review).select_related("section","student","result")
    rows, actions, submissions=[],[],[]
    for row in qs:
        result=getattr(row,"result",None)
        rows.append((row.section,row.student,result.mark if result else "—",result.status if result else "Awaiting submission"))
        if not result and row.section.instructor.user_id==request.user.pk and row.status=="Enrolled":
            submissions.append((row.pk,row.section,row.student))
        available=[]
        if result and m.Enrolment.objects.filter(review,pk=row.pk).exists():
            if result.status=="Submitted":
                available.append(action(f"/results/{row.pk}/","Approve",operation="approve"))
            if result.status=="Approved":
                available.append(action(f"/results/{row.pk}/","Release",operation="release"))
        actions.append(available)
    return page(request,"Assessments",["Section","Student","Mark","Status"],rows,row_actions=actions,submissions=submissions)

@login_required
@require_POST
def result_action(request,pk):
    operation=request.POST.get("operation")
    submit=operation=="submit"
    scope=Q(section__instructor__user=request.user) if submit else review_scope(request.user)
    get_object_or_404(m.Enrolment.objects.filter(scope),pk=pk)
    raw=request.POST.get("mark","")
    mark=int(raw) if raw.isascii() and raw.isdecimal() and len(raw)<=3 else None
    return perform(request,lambda:s.record_result(request.user,pk,operation,mark),"results")

def finance_scope(user):
    from django.db.models import Exists, OuterRef
    if user.is_superuser:
        return Q(pk__isnull=False)
    allowed = Q(pk__in=[])
    affiliations = m.Affiliation.objects.filter(
        student_id=OuterRef("student_id"), starts__lte=OuterRef("term__ends")
    ).filter(Q(ends__isnull=True) | Q(ends__gte=OuterRef("term__ends")))
    for grant in m.Grant.objects.effective().filter(user=user,role="finance"):
        if not grant.campus_id and not grant.department_id:
            return Q(pk__isnull=False)
        selected=affiliations
        if grant.campus_id:
            selected=selected.filter(programme__department__faculty__campus_id=grant.campus_id)
        if grant.department_id:
            selected=selected.filter(programme__department_id=grant.department_id)
        allowed |= Q(Exists(selected))
    return allowed

@login_required
def finance(request):
    permitted=finance_scope(request.user)
    qs=m.Invoice.objects.filter(permitted|Q(student__user=request.user)).distinct().select_related("student","term")
    rows, payment_forms, receipts=[],[],[]
    for invoice in qs:
        owed=s.balance(invoice)
        rows.append((invoice,invoice.student,invoice.term,invoice.due,invoice.amount,owed,"Paid" if owed==0 else "Partial" if owed<invoice.amount else "Outstanding"))
        if owed>0 and m.Invoice.objects.filter(permitted,pk=invoice.pk).exists():
            payment_forms.append((invoice.pk,invoice.name,owed))
        receipts.extend(invoice.payment_set.all())
    return page(request,"Student finance",["Invoice","Student","Term","Due","Charge (GBP)","Balance (GBP)","Status"],
                rows,payment_forms=payment_forms,receipts=receipts)

@login_required
@require_POST
def finance_action(request,pk):
    get_object_or_404(m.Invoice.objects.filter(finance_scope(request.user)).distinct(),pk=pk)
    return perform(request,lambda:s.payment(request.user,pk,request.POST.get("amount",""),request.POST.get("reference","").strip()),"finance")

@login_required
def calendar(request):
    rows=[(event.name,event.campus,event.term,event.date)
          for event in m.Event.objects.select_related("campus","term").order_by("date")]
    return page(request,"Academic calendar",["Event","Campus","Term","Date"],rows)

@login_required
def duties(request):
    qs=m.Duty.objects.filter(staff__user=request.user)
    return page(request,"My campus duties",["Assignment","Campus","Location","Starts","Ends"],
                [(duty,duty.campus,duty.location,duty.starts,duty.ends) for duty in qs.select_related("campus")])
