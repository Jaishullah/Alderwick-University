from dataclasses import dataclass
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils.timezone import localdate
from . import models as m

def scope(user, role, campus_path, department_path=None):
    if user.is_superuser:
        return Q(pk__isnull=False)
    result = Q(pk__in=[])
    roles = (role,) if isinstance(role, str) else role
    grants = m.Grant.objects.effective().filter(user=user, role__in=roles)
    for campus_id, department_id in grants.values_list("campus_id", "department_id").distinct():
        condition = Q(pk__isnull=False)
        if campus_id:
            condition &= Q(**{campus_path: campus_id})
        if department_id:
            if not department_path:
                continue
            condition &= Q(**{department_path: department_id})
        result |= condition
    return result

def audit(actor, action, record, reason=""):
    m.Audit.objects.create(actor=actor, action=action, target=f"{type(record).__name__}:{record.pk}", reason=reason)

@transaction.atomic
def application_action(actor, pk, action):
    application = m.Application.objects.select_for_update().get(pk=pk)
    old = application.status
    transitions = {"review": ("Submitted", "In review"), "offer": ("In review", "Offer sent"),
                   "accept": ("Offer sent", "Accepted"), "decline": ("Offer sent", "Declined")}
    if action in transitions:
        before, after = transitions[action]
        if old != before:
            raise ValidationError("That action is unavailable at this stage.")
        application.status = after
    elif action == "clear" and old == "Accepted":
        if application.offercondition_set.filter(verified_by__isnull=True).exists():
            raise ValidationError("Verify the outstanding offer conditions first.")
        application.conditions_met = True
    elif action == "onboard":
        if old == "Onboarded":
            return
        if old != "Accepted" or not application.conditions_met:
            raise ValidationError("An accepted offer and cleared conditions are required.")
        get_user_model().objects.select_for_update().get(pk=application.applicant_id)
        student, added = m.Student.objects.get_or_create(user=application.applicant,
            defaults={"name": application.name, "institutional_id": f"STU-{application.applicant_id:06d}"})
        if added:
            m.Affiliation.objects.create(student=student, programme=application.programme, starts=application.term.starts)
        elif not m.Affiliation.objects.filter(student=student, programme=application.programme,
                  starts__lte=application.term.starts).filter(Q(ends__isnull=True)|Q(ends__gte=application.term.starts)).exists():
            raise ValidationError("An existing student requires a registrar-approved programme change.")
        m.Registration.objects.get_or_create(student=student, term=application.term)
        application.student = student
        application.status = "Onboarded"
    else:
        raise ValidationError("That action is unavailable at this stage.")
    application.save()
    audit(actor, action, application)

class RegistrationIssue(ValidationError):
    def __init__(self, message, next_action):
        super().__init__(message)
        self.next_action = next_action


def eligible(student, section, leaving=None):
    today = localdate()
    rule=m.RegistrationRule.objects.filter(section=section).first()
    opens=(rule.opens if rule else None) or section.term.registration_opens
    closes=(rule.closes if rule else None) or section.term.registration_closes
    if not opens <= today <= closes:
        raise RegistrationIssue("Registration is closed for this term.", "Contact the registrar about a late change.")
    if student.held or not m.Registration.objects.filter(student=student,term=section.term,active=True).exists():
        raise RegistrationIssue("Active registration without a hold is required.", "Check your registration with the registrar.")
    affiliations = m.Affiliation.objects.filter(student=student, starts__lte=today,
        programme__department__faculty__campus=section.campus)
    if not affiliations.filter(Q(ends__isnull=True)|Q(ends__gte=today)).exists() and not (rule and rule.cross_registered.filter(pk=student.pk).exists()):
        raise RegistrationIssue("Your active programme must belong to this campus.", "Ask your adviser about cross-registration.")
    active = m.Enrolment.objects.filter(student=student, status="Enrolled", section__term=section.term).exclude(section=section)
    if leaving is not None:
        active = active.exclude(section_id=leaving)
    if rule:
        if rule.linked_sections.exclude(pk__in=active.values("section_id")).exists():
            raise RegistrationIssue("Register for the required linked section first.", "Choose the linked component in Course registration.")
        # This local policy uses an explicit 50% released pass for prerequisites.
        passed=m.Result.objects.filter(enrolment__student=student,status="Released",mark__gte=50).values("enrolment__section__course_id")
        if rule.prerequisites.exclude(pk__in=passed).exists():
            raise RegistrationIssue("A required prerequisite has no released passing grade.", "Check your released results with your adviser.")
        if rule.corequisites.exclude(pk__in=active.values("section__course_id")).exists():
            raise RegistrationIssue("Enrol in the required corequisite first.", "Choose the corequisite in Course registration.")
        if rule.requires_consent and not rule.consented_students.filter(pk=student.pk).exists():
            raise RegistrationIssue("Instructor consent is required.", "Contact the section instructor.")
        if rule.credit_limit is not None:
            courses=m.Course.objects.filter(pk__in=active.values("section__course_id")).exclude(pk=section.course_id)
            if sum(courses.values_list("credits",flat=True))+section.course.credits>rule.credit_limit:
                raise RegistrationIssue("This registration exceeds the configured term credit limit.", "Review your course choices with your adviser.")
    enrolled = m.Meeting.objects.filter(section_id__in=active.values("section_id"))
    for meeting in section.meeting_set.all():
        if enrolled.filter(starts__lt=meeting.ends,ends__gt=meeting.starts).exists():
            raise RegistrationIssue("This section overlaps an enrolled class meeting.", "Select another section or review your timetable.")


@dataclass
class SeatPool:
    enrolled: int
    capacity: int
    protected: int
    priority: set
    reservation: m.SeatReservation | None

    @property
    def empty(self):
        return max(0, self.capacity - self.enrolled)

    def available(self, student_id):
        return self.empty if student_id in self.priority else max(0, self.empty - self.protected)

    def admit(self, student_id):
        self.enrolled += 1
        if student_id in self.priority:
            self.protected = max(0, self.protected - 1)


def seat_pool(section):
    enrolled = section.enrolment_set.filter(status="Enrolled")
    today = localdate()
    reservation = m.SeatReservation.objects.filter(section=section, release_date__gt=today).first()
    priority = set()
    protected = 0
    if reservation:
        members = m.Affiliation.objects.filter(programme=reservation.programme, starts__lte=today).filter(
            Q(ends__isnull=True) | Q(ends__gte=today),
        ).values("student_id")
        participants = section.enrolment_set.values("student_id")
        priority.update(members.filter(student_id__in=participants).values_list("student_id", flat=True))
        taken = enrolled.filter(student_id__in=priority).count()
        protected = max(0, min(reservation.seats, section.capacity) - taken)
    return SeatPool(enrolled.count(), section.capacity, protected, priority, reservation)


def registration_availability(student, section, leaving=None):
    pool = seat_pool(section)
    status = section.enrolment_set.filter(student=student).values_list("status", flat=True).first()
    result = {
        "capacity": pool.capacity, "enrolled": pool.enrolled, "physically_empty": pool.empty,
        "available_to_you": 0, "your_status": status or "None", "outcome": "Blocked",
        "reason": "", "next_action": "",
    }
    if pool.reservation and student.pk not in pool.priority:
        if m.Affiliation.objects.filter(programme=pool.reservation.programme, student=student,
                starts__lte=localdate()).filter(Q(ends__isnull=True) | Q(ends__gte=localdate())).exists():
            pool.priority.add(student.pk)
    if pool.reservation:
        result["reservation"] = {
            "programme": pool.reservation.programme.name,
            "release_date": pool.reservation.release_date.isoformat(),
            "automatic_release": pool.reservation.automatic_release,
        }
    if status == "Enrolled":
        result.update(outcome="Enrolled", reason="You are already enrolled in this section.")
        return result
    try:
        eligible(student, section, leaving=leaving)
    except RegistrationIssue as issue:
        result.update(reason=issue.messages[0], next_action=issue.next_action)
        return result
    initial = pool.available(student.pk)
    for waiting in section.enrolment_set.filter(status="Waitlisted").select_related("student").order_by("queued_at", "pk"):
        if waiting.student_id == student.pk or not pool.available(student.pk):
            break
        if not pool.available(waiting.student_id):
            continue
        try:
            eligible(waiting.student, section)
        except RegistrationIssue:
            continue
        pool.admit(waiting.student_id)
    available = pool.available(student.pk)
    if available:
        result.update(available_to_you=available, outcome="Enrolled", reason="A seat is available to you.")
        return result
    if initial:
        reason = "Earlier eligible requests have priority for the available seats."
    elif result["physically_empty"]:
        reason = "The empty seats are reserved for a priority programme."
    else:
        reason = "This section is full."
    next_action = "Stay on the waitlist or choose another section." if status == "Waitlisted" else "Join the waitlist or choose another section."
    result.update(outcome="Waitlisted", reason=reason, next_action=next_action)
    return result

@transaction.atomic
def enrol(actor, student, section_id, action):
    section = m.Section.objects.select_for_update().get(pk=section_id)
    waiting_ids = section.enrolment_set.filter(status="Waitlisted").values_list("student_id", flat=True)
    locked = {person.pk: person for person in m.Student.objects.select_for_update().filter(
        Q(pk=student.pk) | Q(pk__in=waiting_ids)).order_by("pk")}
    student = locked[student.pk]
    row = m.Enrolment.objects.filter(student=student, section=section).first()
    if action == "join":
        if row and row.status != "Dropped":
            return
        eligible(student,section)
        if not row:
            row = m.Enrolment(student=student, section=section)
        else:
            from django.utils.timezone import now
            row.queued_at = now()
        row.status = "Waitlisted"
        row.save()
        audit(actor,"join section",row)
    elif action == "drop" and row and row.status != "Dropped":
        row.status = "Dropped"
        row.save(update_fields=["status"])
        audit(actor,"drop section",row)
    else:
        raise ValidationError("There is no active section registration to drop.")
    promote_locked_queue(section, locked, actor)


@transaction.atomic
def swap_registration(actor, student, source_id, target_id):
    section_ids = [source_id, target_id]
    list(m.Section.objects.select_for_update().filter(pk__in=section_ids).order_by("pk"))
    waiting = m.Enrolment.objects.filter(section_id__in=section_ids, status="Waitlisted").values("student_id")
    list(m.Student.objects.select_for_update().filter(Q(pk=student.pk) | Q(pk__in=waiting)).order_by("pk"))
    if source_id == target_id or not m.Enrolment.objects.filter(student=student, section_id=source_id,
                                                                  status="Enrolled").exists():
        raise ValidationError("Select one of your currently enrolled sections.")
    enrol(actor, student, source_id, "drop")
    enrol(actor, student, target_id, "join")
    if not m.Enrolment.objects.filter(student=student, section_id=target_id, status="Enrolled").exists():
        raise ValidationError("No seat is available. Your original enrolment is retained.")


@transaction.atomic
def release_due_reservation(section_id):
    section = m.Section.objects.select_for_update().get(pk=section_id)
    if not m.SeatReservation.objects.filter(section=section, automatic_release=True,
                                             release_date__lte=localdate()).exists():
        return 0
    waiting = section.enrolment_set.filter(status="Waitlisted").values("student_id")
    locked = {student.pk: student for student in m.Student.objects.select_for_update()
              .filter(pk__in=waiting).order_by("pk")}
    return promote_locked_queue(section, locked, None)


def promote_locked_queue(section, locked, actor):
    """Caller holds the section lock and the relevant student locks."""
    promoted = 0
    pool = seat_pool(section)
    for waiting in section.enrolment_set.filter(status="Waitlisted").order_by("queued_at","pk"):
        if not pool.empty:
            break
        if not pool.available(waiting.student_id):
            continue
        current = locked[waiting.student_id]
        try:
            eligible(current,section)
        except RegistrationIssue as issue:
            target = f"Enrolment:{waiting.pk}"
            last_reason = m.Audit.objects.filter(target=target, action="waitlist promotion blocked").order_by("-pk").values_list("reason", flat=True).first()
            if last_reason != issue.messages[0]:
                audit(actor, "waitlist promotion blocked", waiting, issue.messages[0])
            continue
        waiting.status = "Enrolled"
        waiting.save(update_fields=["status"])
        audit(actor,"promote waitlist",waiting)
        m.Notice.objects.create(recipient_id=current.user_id,title="Your course registration has been updated.")
        pool.admit(waiting.student_id)
        promoted += 1
    return promoted

@transaction.atomic
def circulate(actor, copy_id, borrower, action):
    item = m.Copy.objects.select_for_update().get(pk=copy_id)
    if m.CopyTransfer.objects.filter(copy=item, status="In transit").exists():
        raise ValidationError("The copy is in transit.")
    borrower = get_user_model().objects.select_for_update().get(pk=borrower.pk)
    student = m.Student.objects.filter(user=borrower).exists()
    if not student and not m.Staff.objects.filter(user=borrower,active=True).exists():
        raise ValidationError("Only students and active staff may borrow or reserve books.")
    policy = m.LoanPolicy.objects.get(borrower_type="student" if student else "staff")
    item_rule=m.CirculationRule.objects.filter(copy=item).first()
    loan_days=item_rule.loan_days if item_rule else policy.loan_days
    renewal_limit=item_rule.max_renewals if item_rule else policy.max_renewals
    m.Hold.objects.filter(copy=item,active=True,expires__lte=localdate()).update(active=False)
    loan = m.Loan.objects.filter(copy=item,returned__isnull=True).first()
    holds = m.Hold.objects.filter(copy=item,active=True).order_by("created","pk")
    first = holds.first()
    today = localdate()
    if action == "reserve":
        if item.condition != "Good":
            raise ValidationError("This copy is unavailable for reservation.")
        if loan and loan.borrower_id == borrower.pk:
            raise ValidationError("You already hold this copy.")
        m.Hold.objects.get_or_create(copy=item,borrower=borrower,active=True,defaults={"expires":today+timedelta(days=item_rule.hold_days) if item_rule and item_rule.hold_days else None})
    elif action == "checkout":
        if loan or item.condition != "Good" or (first and first.borrower_id != borrower.pk):
            raise ValidationError("This copy is unavailable for this borrower.")
        if m.Loan.objects.filter(borrower=borrower,returned__isnull=True).count() >= policy.max_loans:
            raise ValidationError("The borrower has reached their loan limit.")
        m.Loan.objects.create(copy=item,borrower=borrower,due=today+timedelta(days=loan_days))
        holds.filter(borrower=borrower).update(active=False)
    elif action == "return" and loan and loan.borrower_id == borrower.pk:
        loan.returned = today
        loan.save(update_fields=["returned"])
    elif action == "renew" and loan and loan.borrower_id == borrower.pk:
        if holds.exclude(borrower=borrower).exists() or loan.due < today or loan.renewals >= renewal_limit:
            raise ValidationError("A reservation, overdue loan, or renewal limit prevents renewal.")
        loan.due = max(today,loan.due)+timedelta(days=loan_days)
        loan.renewals += 1
        loan.save(update_fields=["due","renewals"])
    else:
        raise ValidationError("That circulation action is unavailable.")
    audit(actor, action, item)

@transaction.atomic
def record_result(actor, pk, operation, mark=None):
    registration = m.Enrolment.objects.select_for_update().get(pk=pk)
    result = m.Result.objects.filter(enrolment=registration).first()
    if operation == "submit":
        if registration.status != "Enrolled" or result or not isinstance(mark,int) or not 0 <= mark <= 100:
            raise ValidationError("An enrolled student, a new result, and a mark from 0 to 100 are required.")
        result = m.Result.objects.create(enrolment=registration,mark=mark)
    else:
        transitions = {"approve": ("Submitted","Approved"),"release": ("Approved","Released")}
        if operation not in transitions or not result or result.status != transitions[operation][0]:
            raise ValidationError("That result action is unavailable at this stage.")
        result.status = transitions[operation][1]
        result.save(update_fields=["status"])
    audit(actor,operation,result)

def balance(invoice):
    from decimal import Decimal
    from django.db.models import Sum
    paid = invoice.payment_set.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    refunded = m.Refund.objects.filter(payment__invoice=invoice).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    totals=invoice.ledgeradjustment_set.aggregate(charges=Sum("amount",filter=Q(kind="Additional charge")),
        credits=Sum("amount",filter=~Q(kind="Additional charge")))
    return invoice.amount-paid+refunded+(totals["charges"] or 0)-(totals["credits"] or 0)

@transaction.atomic
def payment(actor, pk, amount_input, reference):
    from decimal import Decimal, InvalidOperation
    invoice = m.Invoice.objects.select_for_update().get(pk=pk)
    try:
        amount=Decimal(amount_input)
        valid=amount.is_finite() and amount>0 and amount<=Decimal("99999999.99") and amount==amount.quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError):
        valid=False
    if not valid or not reference or len(reference)>80:
        raise ValidationError("Enter a positive amount with up to two decimal places and a receipt reference.")
    existing=m.Payment.objects.filter(reference=reference).first()
    if existing:
        if existing.invoice_id==pk and existing.amount==amount:
            return
        raise ValidationError("That receipt reference is already in use.")
    if amount>balance(invoice):
        raise ValidationError("Payment exceeds the outstanding balance.")
    receipt,created=m.Payment.objects.get_or_create(reference=reference,defaults={"invoice":invoice,"amount":amount})
    if not created and (receipt.invoice_id!=pk or receipt.amount!=amount):
        raise ValidationError("That receipt reference is already in use.")
    if created:
        audit(actor,"record payment",receipt)
