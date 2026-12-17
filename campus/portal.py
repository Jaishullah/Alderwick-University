"""Authenticated self-service and staff queues shared by Web and Android."""
from decimal import Decimal
from hashlib import sha256
from json import dumps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q, Subquery, Sum
from django.shortcuts import get_object_or_404
from django.utils.timezone import get_default_timezone_name, localdate, localtime, now
from django.urls import path
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from . import models as m, services as s, views as v, records as documents


def action(code, label, fields=None):
    return {"code": code, "label": label, "fields": fields or {}}


def card(pk, title, details, actions=()):
    return {"id": pk, "title": str(title), "details": {k: str(v) for k, v in details.items()}, "actions": actions}


def current_affiliations(student):
    return m.Affiliation.objects.filter(student=student, starts__lte=localdate()).filter(
        Q(ends__isnull=True) | Q(ends__gte=localdate())).select_related("programme")


def admissions(user):
    review = v.admissions_scope(user)
    managed = set(m.Application.objects.filter(review).values_list("pk", flat=True))
    result = []
    for a in m.Application.objects.filter((review & ~Q(status="Draft")) | Q(applicant=user)).select_related("term","programme"):
        ops = []
        if a.applicant_id == user.pk and a.status == "Offer sent":
            ops = ["accept","decline"]
        if a.pk in managed:
            ops += {"Submitted":["review"],"In review":["offer"],"Accepted":["onboard" if a.conditions_met else "clear"]}.get(a.status,[])
        fields={"Programme":a.programme,"Term":a.term,"Status":a.status,"Conditions":"Cleared" if a.conditions_met else "Pending"}
        for evidence in a.applicationevidence_set.all():
            fields[f"Supporting statement {evidence.pk} · {evidence.title}"]=evidence.text
        for doc in a.applicationfile_set.defer("data"):
            fields[f"Attachment {doc.pk}"]=f"{doc.filename} · {doc.scan_status}"
        actions=[action(op,op.capitalize()) for op in ops]
        if a.pk in managed and a.applicant_id!=user.pk:
            if m.Application.objects.filter(s.scope(user,"registrar","programme__department__faculty__campus_id","programme__department_id"),pk=a.pk).exists():
                actions.append(action("assign_reviewer","Assign reviewer",{"username":"Existing reviewer username"}))
            actions.append(action("invite_referee","Invite referee",{"username":"Agreed referee username","deadline":"Deadline (YYYY-MM-DD)"}))
            actions.append(action("invite_external", "Invite external referee", {"email":"Referee email", "deadline":"Deadline (YYYY-MM-DD)"}))
        open_invites = []
        for ref in a.externalreference_set.defer("submission").order_by("pk"):
            fields[f"External reference {ref.pk}"] = f"{ref.status} · due {ref.deadline}"
            if a.pk in managed and a.applicant_id != user.pk:
                if ref.submitted_at:
                    fields[f"External referee statement {ref.pk}"] = ref.submission
                latest = ref.deliveries.order_by("-pk").first()
                if latest:
                    fields[f"External reference delivery {ref.pk}"] = (
                        f"{latest.get_state_display()} | Attempts: {latest.attempts}"
                    )
                if ref.status == "Requested":
                    open_invites.append({"id": str(ref.pk), "label": ref.email})
        if open_invites:
            actions.extend([action("resend_external", "Resend invitation", {"invitation":open_invites}),
                            action("revoke_external", "Revoke invitation", {"invitation":open_invites})])
        for ref in a.referenceinvitation_set.defer("submission"):
            fields[f"Reference {ref.pk}"]=f"{'Received' if ref.submitted_at else 'Requested'} · due {ref.expires}"
            if ref.submitted_at and a.pk in managed and a.applicant_id!=user.pk:
                fields[f"Confidential reference {ref.pk}"]=ref.submission
        if hasattr(a,"applicationreviewer"): fields["Assigned reviewer"]=a.applicationreviewer.reviewer.get_username()
        pending=[]
        for condition in a.offercondition_set.order_by("pk"):
            fields[f"Condition {condition.pk}"]=f"{condition.name} · {condition.deadline or 'No deadline'} · {'Verified' if condition.verified_by_id else 'Pending'}"
            if not condition.verified_by_id: pending.append({"id":str(condition.pk),"label":condition.name})
        if a.pk in managed and a.status=="In review":
            actions.append(action("condition","Add offer condition",{"name":"Requirement","deadline":"Due date (YYYY-MM-DD)"}))
        if a.pk in managed and pending and a.status in ("In review","Offer sent","Accepted"):
            actions.append(action("verify","Verify condition",{"condition":pending}))

        if a.applicant_id==user.pk and a.status in ("Draft","Submitted","In review","Accepted","Offer sent"):
            actions.append(action("upload","Attach document",{"file":"@file"}))
        if a.applicationfile_set.filter(scan_status="Approved").exists():
            actions.append(action("read_file","Read attachment",{"file_id":[{"id":str(d.pk),"label":d.filename} for d in a.applicationfile_set.filter(scan_status="Approved").defer("data")]}))
        if a.applicant_id==user.pk and a.status in ("Draft","Submitted","In review","Offer sent","Accepted"):
            actions.append(action("evidence","Add private statement",{"title":"Document title","text":"Supporting statement (500 characters)"}))
        if a.applicant_id==user.pk and a.status=="Draft":
            actions.append(action("submit","Submit application"))
        result.append(card(a.pk,a.name,fields,actions))
    programmes = choices(m.Programme.objects.all())
    terms = choices(m.Term.objects.all())
    if programmes and terms:
        result.insert(0,card(0,"New application",{},[action("draft","Save draft",{"name":"Applicant name","programme":programmes,"term":terms}),action("apply","Apply",{"name":"Applicant name","programme":programmes,"term":terms})]))
    return result


def choices(records):
    return [{"id": str(x.pk), "label": str(x)} for x in records]


def visible_sections(user):
    student = m.Student.objects.filter(user=user).first()
    scope = v.section_scope(user)
    if student:
        scope |= Q(registrationrule__cross_registered=student) | Q(campus_id__in=current_affiliations(student).values("programme__department__faculty__campus_id")) | Q(enrolment__student=student)
    return m.Section.objects.filter(scope).distinct().order_by("pk")


def sections(user, queryset=None):
    student = m.Student.objects.filter(user=user).first()
    queryset = visible_sections(user) if queryset is None else queryset
    roster_scope = m.Section.objects.filter(v.section_scope(user), pk=OuterRef("pk"))
    next_meeting = m.Meeting.objects.filter(section_id=OuterRef("pk"), starts__gte=now()).order_by("starts", "pk")
    page_rows = m.Section.objects.filter(pk__in=queryset.order_by().values("pk")).order_by("pk")
    page_rows = page_rows.select_related("term", "course", "instructor", "campus").annotate(
        can_view_roster=Exists(roster_scope),
        enrolled_count=Count("enrolment", filter=Q(enrolment__status="Enrolled"), distinct=True),
        next_meeting_start=Subquery(next_meeting.values("starts")[:1]),
        next_meeting_room=Subquery(next_meeting.values("room__name")[:1]),
    )
    if student:
        own_registration = m.Enrolment.objects.filter(student=student, section_id=OuterRef("pk"))
        page_rows = page_rows.annotate(own_status=Subquery(own_registration.values("status")[:1]))
    page_rows = list(page_rows)
    active_by_term = {}
    if student and page_rows:
        term_ids = {section.term_id for section in page_rows}
        active = m.Enrolment.objects.filter(student=student, status="Enrolled", section__term_id__in=term_ids)
        for enrolment in active.select_related("section").order_by("section_id"):
            active_by_term.setdefault(enrolment.section.term_id, []).append(enrolment.section)

    result = []
    for section in page_rows:
        status = section.own_status if student else None
        ops = []
        if student:
            ops.append(action("drop","Drop section") if status in ("Enrolled","Waitlisted") else action("join","Join section"))
            others = choices(other for other in active_by_term.get(section.term_id, ()) if other.pk != section.pk)
            if others and status != "Enrolled":
                ops.append(action("swap","Swap into this section",{"source":others}))
        schedule = "No upcoming meeting scheduled"
        if section.next_meeting_start:
            start = localtime(section.next_meeting_start)
            schedule = f"{start:%Y-%m-%d %H:%M} {get_default_timezone_name()} · {section.next_meeting_room}"
        row = card(section.pk, section.name, {"Course":section.course.code, "Term":section.term,
            "Campus":section.campus, "Component":section.kind, "Instructor":section.instructor,
            "Next meeting":schedule,
            "Capacity":section.capacity, "Enrolled":section.enrolled_count,
            "Physically empty":max(0, section.capacity - section.enrolled_count),
            "Your registration":status or "None"}, ops)
        result.append({**row, "can_view_roster": section.can_view_roster})
    return result


REGISTRATION_PAGE_SIZE = 25


class RegistrationFilters(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, max_value=100000, required=False)
    q = serializers.CharField(allow_blank=True, required=False)
    campus = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    term = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)


class RegistrationCard(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    details = serializers.DictField(child=serializers.CharField())
    actions = serializers.ListField(child=serializers.DictField())
    can_view_roster = serializers.BooleanField()


class RegistrationChoice(serializers.Serializer):
    id = serializers.CharField()
    label = serializers.CharField()


class RegistrationOptions(serializers.Serializer):
    campuses = RegistrationChoice(many=True)
    terms = RegistrationChoice(many=True)


class RegistrationPage(serializers.Serializer):
    records = RegistrationCard(many=True)
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    has_next = serializers.BooleanField()
    has_previous = serializers.BooleanField()
    filters = RegistrationOptions()


def registration_results(user, query_params):
    filters = RegistrationFilters(data=query_params)
    filters.is_valid(raise_exception=True)
    params = filters.validated_data
    visible = visible_sections(user)
    filtered = visible
    if query := params.get("q"):
        filtered = filtered.filter(Q(name__icontains=query) | Q(course__code__icontains=query) |
                                   Q(term__name__icontains=query) | Q(instructor__name__icontains=query) |
                                   Q(course__name__icontains=query) | Q(campus__name__icontains=query) |
                                   Q(kind__icontains=query))
    if "campus" in params:
        filtered = filtered.filter(campus_id=params["campus"])
    if "term" in params:
        filtered = filtered.filter(term_id=params["term"])
    if "page" not in params:
        return {"records": sections(user, filtered)}

    page = params["page"]
    start = (page - 1) * REGISTRATION_PAGE_SIZE
    ids = list(filtered.values_list("pk", flat=True)[start:start + REGISTRATION_PAGE_SIZE + 1])
    campuses = m.Campus.objects.filter(pk__in=visible.order_by().values("campus_id")).order_by("name", "pk")
    terms = m.Term.objects.filter(pk__in=visible.order_by().values("term_id")).order_by("name", "pk")
    return RegistrationPage({
        "records": sections(user, filtered.filter(pk__in=ids[:REGISTRATION_PAGE_SIZE])),
        "page": page,
        "page_size": REGISTRATION_PAGE_SIZE,
        "has_next": len(ids) > REGISTRATION_PAGE_SIZE,
        "has_previous": page > 1,
        "filters": {"campuses": choices(campuses), "terms": choices(terms)},
    }).data


class RegistrationPreviewQuery(serializers.Serializer):
    source = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def registration_preview(request, pk):
    from django.conf import settings
    from rest_framework.exceptions import PermissionDenied

    student = m.Student.objects.filter(user=request.user).first()
    if not student:
        raise PermissionDenied("This preview is available to students.")
    section = get_object_or_404(visible_sections(request.user).select_related("term", "campus"), pk=pk)
    parameters = RegistrationPreviewQuery(data=request.query_params)
    parameters.is_valid(raise_exception=True)
    source = parameters.validated_data.get("source")
    if source is not None:
        if source == pk or not m.Enrolment.objects.filter(student=student, section__term=section.term,
                section_id=source, status="Enrolled").exists():
            raise serializers.ValidationError({"source": "Select one of your enrolled sections in this term."})
    result = s.registration_availability(student, section, leaving=source)
    result["meetings"] = list(section.meeting_set.order_by("starts", "pk").values("starts", "ends", "room__name"))
    result["time_zone"] = settings.TIME_ZONE
    return Response(result)


def assessments(user):
    review=v.review_scope(user)
    managed=set(m.Enrolment.objects.filter(review).values_list("pk",flat=True))
    scope=review|Q(section__instructor__user=user)|Q(student__user=user,result__status="Released")
    result=[]
    for e in m.Enrolment.objects.filter(scope).select_related("result","section__instructor","student"):
        grade=getattr(e,"result",None)
        ops=[]
        if not grade and e.section.instructor.user_id==user.pk and e.status=="Enrolled":
            ops=[action("submit","Submit mark",{"mark":"Percentage mark"})]
        if grade and e.pk in managed and grade.status in ("Submitted","Approved"):
            op="approve" if grade.status=="Submitted" else "release"
            ops=[action(op,op.capitalize())]
        details={"Student":e.student,"Mark":grade.mark if grade else "Pending","Status":grade.status if grade else "Awaiting mark"}
        if grade and grade.status=="Released":
            if e.pk in managed:
                ops.append(action("correct","Correct released mark",{"mark":"Corrected percentage","reason":"Reason visible in academic history"}))
            for rev in grade.graderevision_set.order_by("pk"):
                details[f"Revision {rev.pk}"]=f"{rev.previous} → {rev.corrected} · {rev.reason}"
        result.append(card(e.pk,e.section,details,ops))
    return result


def catalogue():
    from django.db.models import Prefetch
    return m.Copy.objects.select_related("book","branch").prefetch_related(
        Prefetch("loan_set",queryset=m.Loan.objects.filter(returned__isnull=True),to_attr="active_loans"),
        Prefetch("copytransfer_set",queryset=m.CopyTransfer.objects.filter(status="In transit"),to_attr="transfers"),
        Prefetch("hold_set",queryset=m.Hold.objects.filter(active=True).filter(Q(expires__isnull=True)|Q(expires__gt=localdate())),to_attr="holds")).order_by("barcode","pk")


def library(user,copies=None):
    allowed=set(m.Branch.objects.filter(s.scope(user,"librarian","campus_id")).values_list("pk",flat=True))
    borrowers=choices(get_user_model().objects.filter(Q(student__isnull=False)|Q(staff__active=True)).distinct()) if allowed else []
    branches=choices(m.Branch.objects.all()) if allowed else []
    can_borrow=m.Staff.objects.filter(user=user,active=True).exists() or m.Student.objects.filter(user=user).exists()
    result=[]
    for item in catalogue() if copies is None else copies:
        desk=item.branch_id in allowed
        loan=next(iter(item.active_loans),None)
        move=next(iter(item.transfers),None)
        reserved=bool(item.holds)
        details={"Author":item.book.author,"Subject":item.book.subject,"ISBN":item.book.isbn,"Barcode":item.barcode,"Branch":item.branch,
                 "Availability":"In transit" if move else item.condition if item.condition!="Good" else "On loan" if loan else "Reserved" if reserved else "Available"}
        ops=[]
        if move:
            if move.destination_id in allowed:
                ops.append(action("receive","Receive transfer",{"transfer":[{"id":str(move.pk),"label":f"Transfer {move.pk}"}]}))
            if desk:
                ops.append(action("cancel","Cancel transfer"))
        else:
            if can_borrow and item.condition=="Good" and (not loan or loan.borrower_id!=user.pk):
                ops.append(action("reserve","Reserve"))
            if loan and (loan.borrower_id==user.pk or desk):
                details["Due"]=loan.due
                if desk:
                    ops.append(action("return","Return"))
                if loan.borrower_id==user.pk:
                    ops.append(action("renew","Renew"))
            if desk and not loan and item.condition=="Good":
                ops.append(action("checkout","Check out",{"borrower":borrowers}))
                targets=[b for b in branches if b["id"]!=str(item.branch_id)]
                if targets and not reserved:
                    ops.append(action("transfer","Transfer to branch",{"destination":targets}))
        result.append(card(item.pk,item.book.name,details,ops))
    return result


def finance(user):
    scope=v.finance_scope(user)
    managed=set(m.Invoice.objects.filter(scope).values_list("pk",flat=True))
    result=[]
    for inv in m.Invoice.objects.filter(scope|Q(student__user=user)).select_related("student","term"):
        due=s.balance(inv)
        ops=[]
        if inv.pk in managed and due>0:
            ops.append(action("pay","Record payment",{"amount":"Amount (GBP)","reference":"Unique receipt reference"}))
        details={"Student":inv.student,"Term":inv.term,"Due":inv.due,"Charge (GBP)":inv.amount,"Balance (GBP)":due}
        for entry in inv.ledgeradjustment_set.order_by("pk"):
            details[f"{entry.kind} · {entry.reference}"]=f"{entry.amount} {entry.currency} · {entry.reason}"
        for inst in inv.instalment_set.order_by("due"):
            details[f"Scheduled instalment · {inst.due}"]=f"{inst.amount} GBP"
        if inv.pk in managed:
            ops.append(action("adjust","Record account entry",{"kind":[{"id":v,"label":v} for v in m.LedgerAdjustment.KINDS],"amount":"Amount (GBP)","reference":"Unique entry reference","reason":"Reason visible on statement"}))
            ops.append(action("instalment","Schedule instalment",{"amount":"Amount (GBP)","due":"Due date (YYYY-MM-DD)"}))
        refundable=[]
        for pay in inv.payment_set.prefetch_related("refund_set"):
            details["Payment "+pay.reference]=pay.amount
            remaining=pay.amount
            for refund in pay.refund_set.all():
                details["Refund "+refund.reference]=refund.amount
                remaining-=refund.amount
            if remaining:
                refundable.append({"id":str(pay.pk),"label":pay.reference})
        if refundable and inv.pk in managed:
            from django.conf import settings
            review_required=settings.INDEPENDENT_REFUNDS
            ops.append(action("propose" if review_required else "refund","Request refund" if review_required else "Record refund",{"payment":refundable,"amount":"Amount (GBP)","reference":"Unique refund reference","reason":"Reason"}))
        if inv.pk in managed:
            pending=[]
            for review in inv.refundreview_set.filter(status="Pending"):
                details["Refund proposal "+review.reference]=f"{review.amount} GBP · awaiting independent approval"
                if review.requested_by_id!=user.pk: pending.append({"id":str(review.pk),"label":review.reference})
            if pending:
                for op in ("authorize","reject"):
                    ops.append(action(op,op.capitalize()+" refund",{"review":pending}))
        result.append(card(inv.pk,inv.name,details,ops))
    return result


categories=["Leave","Programme transfer","Personal details","Proof of enrolment","Transcript","Graduation","Supervision review"]
def requests(user):
    head=s.scope(user,"head","programme__department__faculty__campus_id","programme__department_id")
    registrar=s.scope(user,"registrar","programme__department__faculty__campus_id","programme__department_id")
    result=[]
    student=m.Student.objects.filter(user=user).first()
    if student:
        progs=choices(m.Programme.objects.filter(affiliation__in=current_affiliations(student)).distinct())
        if progs:
            result.append(card(0,"New student request",{},[action("open","Submit request",{"programme":progs,
                "category":[{"id":c,"label":c} for c in categories],"note":"Details for the reviewing office"})]))
    for r in m.ServiceRequest.objects.filter(Q(student__user=user)|head|registrar).select_related("student","programme"):
        details={"Student":r.student,"Programme":r.programme,"Submitted":r.opened.date(),"Details":r.description,"Current step":r.stage}
        for d in r.requestdecision_set.order_by("pk"):
            details[f"{d.created.date()} · {d.stage} · {d.pk}"]=d.note
        ops=[]
        review=head if r.stage=="Department" else registrar
        if r.stage in ("Department","Registrar") and r.student.user_id!=user.pk and m.ServiceRequest.objects.filter(review,pk=r.pk).exists():
            ops=[action(op,op.capitalize(),{"note":"Decision shared with student"}) for op in ("approve","decline")]
        if hasattr(r,"issuedrecord"):
            details["Document"]=f"Issued record {r.issuedrecord.pk} · {r.issuedrecord.issued.date()}"
            details.update(r.issuedrecord.snapshot)
        result.append(card(r.pk,r.category,details,ops))
    return result


def timetable(user):
    scope=Q(section__instructor__user=user)|Q(section__enrolment__student__user=user,section__enrolment__status="Enrolled")
    return [card(mtg.pk,mtg.section,{"Start":mtg.starts,"End":mtg.ends,"Room":mtg.room,"Campus":mtg.room.campus}) for mtg in
            m.Meeting.objects.filter(scope).distinct().select_related("section","room__campus").order_by("starts")]


from .portal_extra import inbox, leave, research, extra_change

from . import exams,casework,specialists,ledger,progression

def references(user):
    rows=[]
    for invite in m.ReferenceInvitation.objects.filter(referee=user).select_related("application__programme"):
        actions=[]
        if not invite.submitted_at and invite.expires>=localdate():
            actions=[action("submit","Consent and submit confidential reference",{"statement":"Confidential reference for assigned staff"})]
        rows.append(card(invite.pk,invite.application.name,{"Programme":invite.application.programme,"Deadline":invite.expires,
            "Status":"Submitted" if invite.submitted_at else "Expired" if invite.expires<localdate() else "Requested"},actions))
    return rows


MODULES={"references":references,"expertise":specialists.records,"campus-services":casework.cases,"exams":exams.exams,"degree":progression.records,"inbox":inbox,"leave":leave,"research":research,"admissions":admissions,"enrolment":sections,"assessments":assessments,"library":library,"finance":finance,"requests":requests,"timetable":timetable}


class Change(serializers.Serializer):
    id=serializers.IntegerField(min_value=0)
    operation=serializers.CharField(max_length=30)
    values=serializers.DictField(child=serializers.CharField(max_length=1398104),default=dict)


class RegistrationKeyConflict(APIException):
    status_code = 409
    default_detail = "This registration request key already identifies a different change."
    default_code = "operation_key_conflict"


def execute_once(user, change):
    values = change["values"]
    raw_key = values.pop("operation_key", None)
    if raw_key is None:
        return execute(user, "enrolment", **change)
    key = serializers.UUIDField().run_validation(raw_key)
    fingerprint = sha256(dumps(change, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    receipt, created = m.RegistrationOperation.objects.get_or_create(
        actor=user, key=key, defaults={"fingerprint": fingerprint},
    )
    if not created:
        if receipt.fingerprint != fingerprint:
            raise RegistrationKeyConflict()
        return receipt.outcome
    receipt.outcome = execute(user, "enrolment", **change)
    receipt.save(update_fields=["outcome"])
    return receipt.outcome


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def registration_operation(request, key):
    receipt = m.RegistrationOperation.objects.filter(actor=request.user, key=key).first()
    if receipt:
        return Response({"state": "committed", "result": receipt.outcome})
    return Response({"state": "unconfirmed"})


@api_view(["GET","POST"])
@permission_classes([IsAuthenticated])
def module(request, name):
    if name not in MODULES:
        return Response({"detail":"Unknown module."},status=404)
    if request.method=="GET":
        if name == "enrolment":
            return Response(registration_results(request.user, request.query_params))
        if name=="library" and "page" in request.query_params:
            try:
                number=int(request.query_params["page"])
                if not 1<=number<=100000: raise ValueError()
            except ValueError: return Response({"detail":"Invalid page number."},status=400)
            query=request.query_params.get("q","").strip()
            catalog=catalogue()
            if query:
                catalog=catalog.filter(Q(book__name__icontains=query)|Q(book__author__icontains=query)|Q(book__subject__icontains=query)|
                    Q(book__isbn__icontains=query)|Q(barcode__icontains=query)|Q(branch__name__icontains=query))
            start=(number-1)*25
            page=list(catalog[start:start+26])
            return Response({"records":library(request.user,page[:25]),"page":number,"has_next":len(page)>25})
        records=MODULES[name](request.user)
        q=request.query_params.get("q","").strip().casefold()
        if q:
            records=[r for r in records if q in " ".join([r["title"],*r["details"].values()]).casefold()]
        return Response({"records":records})
    serializer=Change(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            if name == "enrolment":
                result = execute_once(request.user, serializer.validated_data)
            else:
                result = execute(request.user, name, **serializer.validated_data)
    except ValidationError as error:
        return Response({"detail":" ".join(error.messages)},status=400)
    return Response(result if result is not None else {"saved":True})


def execute(user,name,id,operation,values):
    # Lock the authoritative object before checking the action and its allowed selections.
    models={"references":m.ReferenceInvitation,"degree":m.CurriculumAssignment,"expertise":m.ExpertiseApproval,"campus-services":m.CampusCase,"exams":m.ExamSession,"inbox":m.Notice,"leave":m.StaffLeave,"research":m.ResearchReview,"admissions":m.Application,"enrolment":m.Section,"assessments":m.Enrolment,"library":m.Copy,"finance":m.Invoice,"requests":m.ServiceRequest}
    if name not in models:
        raise ValidationError("This view is read-only.")
    if id:
        if name=="enrolment" and operation=="swap":
            raw=values.get("source","")
            if not raw.isascii() or not raw.isdecimal() or len(raw) > 19 or int(raw) >= 2**63:
                raise ValidationError("Select a source section.")
            list(m.Section.objects.select_for_update().filter(pk__in=[id,int(raw)]).order_by("pk"))
        get_object_or_404(models[name].objects.select_for_update(),pk=id)
    from rest_framework.exceptions import PermissionDenied
    if name == "admissions" and operation == "onboard" and m.Application.objects.filter(
            v.admissions_scope(user), pk=id, status="Onboarded").exclude(applicant=user).exists():
        return {"saved": True}
    # A successful payment or refund can remove its action from the current screen.
    # Confirm a matching receipt for an authorized retry before consulting that screen.
    if name=="finance" and operation in ("pay","refund") and m.Invoice.objects.filter(v.finance_scope(user),pk=id).exists():
        if operation=="pay" and m.Payment.objects.filter(invoice_id=id,reference=values.get("reference")).exists():
            return s.payment(user,id,values.get("amount"),values.get("reference"))
        if operation=="refund" and m.Refund.objects.filter(payment__invoice_id=id,reference=values.get("reference")).exists():
            if not all(values.get(k) for k in ("payment","amount","reason","reference")):
                raise ValidationError("Complete the refund fields.")
            if not values["payment"].isdecimal(): raise ValidationError("Select an existing receipt.")
            return record_refund(user,id,values)
    if name == "library":
        candidates = library(user, catalogue().filter(pk=id))
    elif name == "enrolment":
        candidates = sections(user, visible_sections(user).filter(pk=id))
    else:
        candidates = MODULES[name](user)
    if name=="library" and operation=="receive" and str(values.get("transfer","")).isdecimal():
        prior=m.CopyTransfer.objects.filter(pk=values["transfer"],copy_id=id,status="Received",
              destination__in=m.Branch.objects.filter(s.scope(user,"librarian","campus_id"))).first()
        if prior: return {"saved":True}
    matching=next((r for r in candidates if r["id"]==id),None)
    if not matching: raise PermissionDenied("This record is outside your access.")
    act=next((a for a in matching["actions"] if a["code"]==operation),None)
    if not act: raise PermissionDenied("This action is unavailable.")
    for key,field in act["fields"].items():
        # Existing clients receive the current transfer without a token.
        if name=="library" and operation=="receive" and key=="transfer" and key not in values: continue
        value=values.get(key,"")
        if not value or isinstance(field,list) and value not in {option["id"] for option in field}:
            raise ValidationError("Complete every field with an available choice.")
    if any(len(value)>500 for key,value in values.items() if key!="file" or operation!="upload"):
        raise ValidationError("Text fields are limited to 500 characters.")
    if name=="references":
        ref=m.ReferenceInvitation.objects.get(pk=id,referee=user)
        ref.submission=values["statement"]
        ref.submitted_at=now()
        ref.save(update_fields=["submission","submitted_at"])
        s.audit(user,"submit confidential reference",ref)
    elif name=="degree":
        progression.update(user,id,operation,values)
    elif name=="expertise":
        specialists.approve(user,values)
    elif name=="campus-services":
        casework.update(user,id,operation,values)
    elif name=="exams":
        exams.update(user,id,operation,values)
    elif name in ("inbox","leave","research"):
        extra_change(user,name,id,operation,values)
    elif name=="admissions":
        if operation in ("apply","draft"):
            if len(values["name"])>140: raise ValidationError("Applicant name exceeds 140 characters.")
            m.Application.objects.get_or_create(applicant=user,programme_id=values["programme"],term_id=values["term"],defaults={"name":values["name"],"status":"Draft" if operation=="draft" else "Submitted"})
        elif operation=="submit":
            m.Application.objects.filter(pk=id).update(status="Submitted")
        elif operation in ("invite_external", "resend_external", "revoke_external"):
            from .external_references import manage_invitation
            manage_invitation(user, m.Application.objects.get(pk=id), operation, values)
        elif operation in ("assign_reviewer","invite_referee"):
            from datetime import date
            app=m.Application.objects.get(pk=id)
            recipient=get_user_model().objects.filter(username=values["username"],is_active=True).first()
            if not recipient or recipient.pk==app.applicant_id: raise ValidationError("Choose an active account other than the applicant.")
            if operation=="assign_reviewer":
                if not m.Application.objects.filter(s.scope(recipient,"admissions_reviewer","programme__department__faculty__campus_id","programme__department_id"),pk=id).exists():
                    raise ValidationError("The reviewer needs an admissions reviewer grant for this programme.")
                obj,_=m.ApplicationReviewer.objects.update_or_create(application=app,defaults={"reviewer":recipient,"assigned_by":user})
            else:
                try: deadline=date.fromisoformat(values["deadline"])
                except ValueError: raise ValidationError("Enter a valid deadline.")
                if deadline<localdate(): raise ValidationError("Deadline has passed.")
                obj,created=m.ReferenceInvitation.objects.get_or_create(application=app,referee=recipient,defaults={"invited_by":user,"expires":deadline})
                if created:m.Notice.objects.create(recipient=recipient,title="A university reference request is available.")
            s.audit(user,operation,obj)
        elif operation=="condition":
            from datetime import date
            try: due=date.fromisoformat(values["deadline"])
            except ValueError: raise ValidationError("Enter a valid due date.")
            if len(values["name"])>140: raise ValidationError("Shorten the condition title.")
            condition=m.OfferCondition.objects.create(application_id=id,name=values["name"],deadline=due)
            s.audit(user,"add condition",condition)
        elif operation=="verify":
            condition=m.OfferCondition.objects.get(pk=values["condition"],application_id=id)
            condition.verified_by=user
            condition.save(update_fields=["verified_by"])
            s.audit(user,"verify condition",condition)
        elif operation=="upload":
            documents.attach(m.Application.objects.get(pk=id),values.get("filename",""),values["file"])
        elif operation=="read_file":
            doc=get_object_or_404(m.ApplicationFile,pk=values["file_id"],application_id=id,scan_status="Approved")
            if doc.media_type!="text/plain":
                import base64
                return {"binary":base64.b64encode(bytes(doc.data)).decode("ascii"),"title":doc.filename,"mime":doc.media_type}
            return {"text":bytes(doc.data).decode("utf-8"),"title":doc.filename}
        elif operation=="evidence":
            if len(values["title"])>120: raise ValidationError("Title exceeds 120 characters.")
            m.ApplicationEvidence.objects.create(application_id=id,title=values["title"],text=values["text"])
        else:
            s.application_action(user,id,operation)
            m.Notice.objects.create(recipient_id=m.Application.objects.get(pk=id).applicant_id,title="Your application status has changed.")
    elif name=="enrolment":
        student=m.Student.objects.get(user=user)
        expected = values.get("expected_status")
        try:
            if operation == "swap":
                s.swap_registration(user, student, int(values["source"]), id)
            else:
                s.enrol(user, student, id, operation)
        except s.RegistrationIssue as issue:
            message = [*issue.messages, issue.next_action]
            if expected in ("Enrolled", "Waitlisted"):
                message.insert(0, "Availability changed while the confirmation was open.")
            if operation == "swap":
                message.append("Your original enrolment is retained.")
            raise ValidationError(message) from issue
        status = m.Enrolment.objects.get(student=student, section_id=id).status
        message = {"Enrolled": "You are enrolled.", "Waitlisted": "You are on the waitlist.",
                   "Dropped": "Your registration was dropped."}[status]
        if expected in ("Enrolled", "Waitlisted") and status != expected:
            message = "Availability changed while the confirmation was open. " + message
        return {"saved": True, "status": status, "message": message}
    elif name=="assessments":
        mark=values.get("mark","")
        number=int(mark) if mark.isascii() and mark.isdecimal() and len(mark)<=3 else None
        if operation=="correct":
            grade=m.Result.objects.select_for_update().get(enrolment_id=id,status="Released")
            if number is None or number>100 or len(values["reason"])>250: raise ValidationError("Enter a valid mark and reason.")
            m.GradeRevision.objects.create(result=grade,actor=user,previous=grade.mark,corrected=number,reason=values["reason"])
            grade.mark=number
            grade.save(update_fields=["mark"])
            s.audit(user,"correct released grade",grade,values["reason"])
        else:
            s.record_result(user,id,operation,number)
        if operation in ("release","correct"):
            m.Notice.objects.create(recipient=m.Enrolment.objects.get(pk=id).student.user,title="Your academic results have been updated.")
    elif name=="library":
        item=m.Copy.objects.get(pk=id)
        if operation=="transfer":
            transfer=m.CopyTransfer.objects.create(copy=item,source=item.branch,destination_id=values["destination"])
            s.audit(user,"dispatch copy",transfer)
        elif operation in ("receive","cancel"):
            move=item.copytransfer_set.get(status="In transit")
            move.status="Received" if operation=="receive" else "Cancelled"
            move.save(update_fields=["status"])
            if operation=="receive":
                item.branch=move.destination
                item.save(update_fields=["branch"])
            s.audit(user,operation,move)
        else:
            borrower=user
            if operation=="checkout": borrower=get_user_model().objects.get(pk=values["borrower"])
            if operation=="return": borrower=item.loan_set.get(returned__isnull=True).borrower
            s.circulate(user,id,borrower,operation)
    elif name=="requests":
        if operation=="open":
            r=m.ServiceRequest.objects.create(student=user.student,programme_id=values["programme"],category=values["category"],description=values["note"])
            s.audit(user,"submit request",r)
        else:
            r=m.ServiceRequest.objects.get(pk=id)
            m.RequestDecision.objects.create(request=r,actor=user,stage=r.stage,note=values["note"])
            r.stage="Declined" if operation=="decline" else "Registrar" if r.stage=="Department" else "Approved"
            r.save(update_fields=["stage"])
            if r.stage=="Approved" and r.category in ("Transcript","Proof of enrolment"): documents.issue(r,user)
            s.audit(user,operation,r)
            m.Notice.objects.create(recipient=r.student.user,title="Your student request has a decision.")
    elif name=="finance":
        if operation in ("adjust","instalment"):
            ledger.update(user,id,operation,values)
        elif operation=="pay":
            s.payment(user,id,values["amount"],values["reference"])
        elif operation=="propose":
            try: amount=Decimal(values["amount"])
            except ArithmeticError: raise ValidationError("Enter a valid amount.")
            receipt=m.Payment.objects.get(pk=values["payment"],invoice_id=id)
            if not amount.is_finite() or not 0<amount<=receipt.amount or amount!=amount.quantize(Decimal(".01")) or len(values["reference"])>80 or len(values["reason"])>250:
                raise ValidationError("Check amount, reason and reference.")
            review,created=m.RefundReview.objects.get_or_create(reference=values["reference"],defaults={"invoice_id":id,"payment":receipt,"amount":amount,"reason":values["reason"],"requested_by":user})
            if not created and (review.payment_id!=receipt.pk or review.amount!=amount or review.reason!=values["reason"] or review.requested_by_id!=user.pk):
                raise ValidationError("Refund reference already used.")
            if created: s.audit(user,"request refund",review)
        elif operation in ("authorize","reject"):
            review=get_object_or_404(m.RefundReview.objects.select_for_update(),pk=values["review"],status="Pending",invoice_id=id)
            if review.requested_by_id==user.pk: raise PermissionDenied("Independent approval required.")
            if operation=="authorize":
                record_refund(user,id,{"payment":review.payment_id,"amount":str(review.amount),"reason":review.reason,"reference":review.reference})
            review.decided_by=user
            review.status="Approved" if operation=="authorize" else "Rejected"
            review.save(update_fields=["decided_by","status"])
            s.audit(user,operation+" refund",review)
        else:
            record_refund(user,id,values)


def record_refund(user,invoice_id,values):
    from decimal import InvalidOperation
    receipt=get_object_or_404(m.Payment.objects.select_for_update(),pk=values["payment"],invoice_id=invoice_id)
    try:
        amount=Decimal(values["amount"])
        valid=amount.is_finite() and 0<amount<=receipt.amount and amount==amount.quantize(Decimal(".01"))
    except InvalidOperation:
        valid=False
    if not valid or len(values["reference"])>80 or len(values["reason"])>250:
        raise ValidationError("Check the refund amount, reason and reference.")
    previous=m.Refund.objects.filter(reference=values["reference"]).first()
    if previous:
        if previous.payment_id==receipt.pk and previous.amount==amount and previous.reason==values["reason"]: return
        raise ValidationError("Refund reference already used.")
    refunded=receipt.refund_set.aggregate(total=Sum("amount"))["total"] or 0
    if amount>receipt.amount-refunded: raise ValidationError("Refund exceeds the remaining payment.")
    refund,created=m.Refund.objects.get_or_create(reference=values["reference"],defaults={"payment":receipt,"amount":amount,"actor":user,"reason":values["reason"]})
    if not created and (refund.payment_id!=receipt.pk or refund.amount!=amount or refund.reason!=values["reason"]): raise ValidationError("Refund reference already used.")
    if created: s.audit(user,"refund",refund,refund.reason)


urlpatterns = [
    path("application-files/<int:pk>/", documents.download),
    path("portal/enrolment/<int:pk>/availability/", registration_preview),
    path("portal/enrolment/operations/<uuid:key>/", registration_operation),
    path("portal/<slug:name>/", module),
]
