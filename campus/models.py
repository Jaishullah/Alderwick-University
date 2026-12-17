from uuid import uuid4

from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models
from django.utils.timezone import now

User = settings.AUTH_USER_MODEL
P = models.PROTECT

class Named(models.Model):
    name = models.CharField(max_length=140)
    class Meta:
        abstract = True
    def __str__(self):
        return self.name

class Campus(Named):
    pass

class Faculty(Named):
    campus = models.ForeignKey(Campus, on_delete=P)

class Department(Named):
    faculty = models.ForeignKey(Faculty, on_delete=P)

class Programme(Named):
    department = models.ForeignKey(Department, on_delete=P)
    level = models.CharField(max_length=15, choices=[("UG", "Undergraduate"), ("PG", "Postgraduate")])

class Curriculum(models.Model):
    class Attempts(models.TextChoices):
        LEGACY = "legacy", "Alderwick 0022 legacy"
        BEST = "best", "Best released attempt"
        LATEST = "latest", "Latest released attempt"

    class Allocation(models.TextChoices):
        SHARED = "shared", "Shared elective groups"
        EXCLUSIVE = "exclusive", "First qualifying elective group"

    ceremony=models.CharField(max_length=120,blank=True)
    programme = models.ForeignKey(Programme, on_delete=P)
    version = models.CharField(max_length=20)
    credits = models.PositiveSmallIntegerField()
    attempt_policy = models.CharField(max_length=8, choices=Attempts.choices, default=Attempts.LEGACY)
    elective_allocation = models.CharField(max_length=9, choices=Allocation.choices, default=Allocation.SHARED)
    elective_pass_mark = models.PositiveSmallIntegerField(default=50, validators=[MaxValueValidator(100)])
    entry_cohort = models.CharField(max_length=60, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    require_thesis = models.BooleanField(default=False)

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.attempt_policy != self.Attempts.LEGACY and (not self.entry_cohort or not self.effective_from):
            raise ValidationError("Set the entry cohort and effective date for a versioned degree policy.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["programme", "version"], name="curriculum_version")]

class Term(Named):
    academic_year = models.CharField(max_length=12)
    starts = models.DateField()
    ends = models.DateField()
    registration_opens = models.DateField()
    registration_closes = models.DateField()

class Course(Named):
    code = models.CharField(max_length=20, unique=True)
    department = models.ForeignKey(Department, on_delete=P)
    credits = models.PositiveSmallIntegerField(default=15)

class Room(Named):
    campus = models.ForeignKey(Campus, on_delete=P)
    capacity = models.PositiveIntegerField()

class Staff(Named):
    user = models.OneToOneField(User, on_delete=P)
    employee_id = models.CharField(max_length=30, unique=True)
    expertise = models.TextField(blank=True)
    research = models.TextField(blank=True)
    teaching = models.TextField(blank=True)
    specializations = models.TextField(blank=True)
    qualifications = models.TextField(blank=True)
    languages = models.CharField(max_length=200, blank=True)
    office_hours = models.CharField(max_length=200, blank=True)
    supervision = models.CharField(max_length=250, blank=True)
    available = models.BooleanField(default=True)
    active = models.BooleanField(default=True)

class Appointment(models.Model):
    unit = models.ForeignKey("OperationalUnit",on_delete=P,null=True,blank=True)
    supervisor_position = models.ForeignKey("self",on_delete=P,null=True,blank=True,related_name="subordinates")
    continued_from = models.OneToOneField(
        "self", on_delete=P, null=True, blank=True, editable=False, related_name="continuation",
    )
    staff = models.ForeignKey(Staff, on_delete=P)
    department = models.ForeignKey(Department, on_delete=P, null=True, blank=True)
    title = models.CharField(max_length=100)
    supervisor = models.ForeignKey(Staff, on_delete=P, null=True, blank=True, related_name="reports")
    starts = models.DateField()
    ends = models.DateField(null=True, blank=True)
    workload = models.PositiveSmallIntegerField(default=100)
    def clean(self):
        from datetime import date, timedelta
        from django.core.exceptions import ValidationError
        if self.continued_from_id and self.starts:
            previous = self.continued_from
            fields = ("staff_id", "department_id", "unit_id", "title", "workload")
            if (previous.ends != self.starts - timedelta(days=1) or
                    any(getattr(previous, name) != getattr(self, name) for name in fields)):
                raise ValidationError("A supervisor continuation must preserve the original appointment and adjacent dates.")
        if self.supervisor_position_id:
            position=self.supervisor_position
            if position.staff_id!=self.supervisor_id:
                raise ValidationError("The selected position must belong to the supervisor.")
            if self.starts and (self.starts<position.starts or position.ends and self.starts>position.ends):
                raise ValidationError("The supervisor position must be active when reporting begins.")
        if not self.starts:
            return
        if self.ends and self.ends < self.starts:
            raise ValidationError("End date must follow the start date.")
        pending = [(self.supervisor_id, self.starts, self.ends or date.max, set())]
        while pending:
            manager, start, end, visited = pending.pop()
            if manager == self.staff_id and manager:
                raise ValidationError("This reporting relationship creates a cycle.")
            if not manager or manager in visited:
                continue
            edges = Appointment.objects.filter(staff_id=manager,starts__lte=end).exclude(pk=self.pk)
            for edge in edges.filter(models.Q(ends__isnull=True)|models.Q(ends__gte=start)):
                pending.append((edge.supervisor_id,max(start,edge.starts),min(end,edge.ends or date.max),visited|{manager}))

    def __str__(self):
        return f"{self.staff} · {self.title}"

class GrantQuerySet(models.QuerySet):
    def effective(self):
        from django.utils.timezone import localdate
        today = localdate()
        q = models.Q
        return self.filter(user__is_active=True).exclude(user__staff__active=False).filter(
            q(starts__isnull=True) | q(starts__lte=today),
            q(ends__isnull=True) | q(ends__gte=today),
            q(appointment__isnull=True) | (
                q(appointment__staff__user_id=models.F("user_id"), appointment__starts__lte=today)
                & (q(appointment__ends__isnull=True) | q(appointment__ends__gte=today))
            ),
        )


class Grant(models.Model):
    objects = GrantQuerySet.as_manager()
    starts = models.DateField(null=True, blank=True)
    ends = models.DateField(null=True, blank=True)
    appointment = models.ForeignKey(Appointment, null=True, blank=True, on_delete=P)
    carry_on_supervisor_change = models.BooleanField(
        default=False,
        help_text="Allow the same holder, scope and original expiry to continue after a supervisor-only change.",
    )

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.starts and self.ends and self.ends < self.starts:
            raise ValidationError("The grant must end on or after its start.")
        if self.appointment_id and self.appointment.staff.user_id != self.user_id:
            raise ValidationError("Choose an appointment belonging to this account.")
        if self.carry_on_supervisor_change and not self.appointment_id:
            raise ValidationError({"carry_on_supervisor_change": "Bind the approval to a specific appointment."})

    user = models.ForeignKey(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=30)
    campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=P)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=P)

class Student(Named):
    user = models.OneToOneField(User, on_delete=P)
    institutional_id = models.CharField(max_length=35, unique=True)
    held = models.BooleanField(default=False)

class Affiliation(models.Model):
    student = models.ForeignKey(Student, on_delete=P)
    programme = models.ForeignKey(Programme, on_delete=P)
    starts = models.DateField()
    ends = models.DateField(null=True, blank=True)

class Registration(models.Model):
    cohort=models.CharField(max_length=60,blank=True)
    class_year=models.PositiveSmallIntegerField(null=True,blank=True)
    student = models.ForeignKey(Student, on_delete=P)
    term = models.ForeignKey(Term, on_delete=P)
    active = models.BooleanField(default=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "term"], name="one_term_registration")]

class Application(Named):
    applicant = models.ForeignKey(User, on_delete=P)
    programme = models.ForeignKey(Programme, on_delete=P)
    term = models.ForeignKey(Term, on_delete=P)
    conditions_met = models.BooleanField(default=False)
    status = models.CharField(max_length=20, default="Submitted", choices=[(s,s) for s in
        ("Draft", "Submitted", "In review", "Offer sent", "Accepted", "Declined", "Onboarded")])
    student = models.ForeignKey(Student, null=True, blank=True, on_delete=P)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["applicant","programme","term"], name="one_application_per_intake")]

class Section(Named):
    course = models.ForeignKey(Course, on_delete=P)
    term = models.ForeignKey(Term, on_delete=P)
    campus = models.ForeignKey(Campus, on_delete=P)
    programmes = models.ManyToManyField(Programme, blank=True)
    partners = models.ManyToManyField(Department, blank=True)
    instructor = models.ForeignKey(Staff, on_delete=P)
    kind = models.CharField(max_length=10, choices=[(x,x) for x in ("Lecture","Lab","Tutorial")])
    capacity = models.PositiveIntegerField()

class Meeting(models.Model):
    section = models.ForeignKey(Section, on_delete=P)
    room = models.ForeignKey(Room, on_delete=P)
    starts = models.DateTimeField()
    ends = models.DateTimeField()

    def clean(self):
        from django.core.exceptions import ValidationError
        if not all((self.starts,self.ends,self.section_id,self.room_id)):
            return
        if self.starts >= self.ends:
            raise ValidationError("Meeting end time must follow its start.")
        if self.room.campus_id != self.section.campus_id:
            raise ValidationError("Use a room at the section’s campus.")
        collisions = Meeting.objects.filter(starts__lt=self.ends,ends__gt=self.starts).exclude(pk=self.pk)
        if collisions.filter(models.Q(room=self.room)|models.Q(section__instructor=self.section.instructor)).exists():
            raise ValidationError("The instructor or room already has a meeting at that time.")
        enrolled=Enrolment.objects.filter(section=self.section,status="Enrolled").values("student_id")
        if collisions.exclude(section=self.section).filter(section__enrolment__student_id__in=enrolled,
            section__enrolment__status="Enrolled").exists():
            raise ValidationError("The meeting overlaps an enrolled student’s other class.")

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends__gt=models.F("starts")),name="meeting_end_after_start")]

class Enrolment(models.Model):
    student = models.ForeignKey(Student, on_delete=P)
    section = models.ForeignKey(Section, on_delete=P)
    status = models.CharField(max_length=12, default="Waitlisted")
    queued_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["student","section"], name="one_section_enrolment")]


class RegistrationOperation(models.Model):
    actor = models.ForeignKey(User, on_delete=models.CASCADE)
    key = models.UUIDField()
    fingerprint = models.CharField(max_length=64)
    outcome = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["actor", "key"], name="registration_operation_per_actor")]


class Book(Named):
    author = models.CharField(max_length=140)
    subject = models.CharField(max_length=140)
    isbn = models.CharField(max_length=20, blank=True)
    digital_url = models.URLField(blank=True)

class Branch(Named):
    campus = models.ForeignKey(Campus, on_delete=P)

class Copy(models.Model):
    book = models.ForeignKey(Book, on_delete=P)
    branch = models.ForeignKey(Branch, on_delete=P)
    barcode = models.CharField(max_length=30, unique=True)
    shelf = models.CharField(max_length=50)
    condition = models.CharField(max_length=12, default="Good", choices=[(x,x) for x in ("Good","Damaged","Lost")])
    def __str__(self):
        return f"{self.barcode} · {self.book}"

class Loan(models.Model):
    copy = models.ForeignKey(Copy, on_delete=P)
    borrower = models.ForeignKey(User, on_delete=P)
    due = models.DateField()
    returned = models.DateField(null=True, blank=True)
    renewals = models.PositiveSmallIntegerField(default=0)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["copy"], condition=models.Q(returned__isnull=True), name="one_open_loan")]

class Hold(models.Model):
    expires = models.DateField(null=True,blank=True)
    copy = models.ForeignKey(Copy, on_delete=P)
    borrower = models.ForeignKey(User, on_delete=P)
    created = models.DateTimeField(auto_now_add=True)
    active = models.BooleanField(default=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["copy","borrower"], condition=models.Q(active=True), name="one_active_hold")]

class LoanPolicy(models.Model):
    borrower_type = models.CharField(max_length=10, unique=True, choices=[("student","Student"),("staff","Staff")])
    max_loans = models.PositiveSmallIntegerField(default=5)
    loan_days = models.PositiveSmallIntegerField(default=14)
    max_renewals = models.PositiveSmallIntegerField(default=1)

class Audit(models.Model):
    actor = models.ForeignKey(User, on_delete=P, null=True, blank=True)
    action = models.CharField(max_length=60)
    target = models.CharField(max_length=150)
    reason = models.CharField(max_length=250, blank=True)
    created = models.DateTimeField(auto_now_add=True)

class Result(models.Model):
    enrolment = models.OneToOneField(Enrolment, on_delete=P)
    mark = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=12, default="Submitted")
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(mark__lte=100), name="percentage_mark")]

class Invoice(Named):
    student = models.ForeignKey(Student, on_delete=P)
    term = models.ForeignKey(Term, on_delete=P)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    due = models.DateField()
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="positive_invoice")]

class Payment(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=P)
    reference = models.CharField(max_length=80, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="positive_payment")]

class Event(Named):
    term = models.ForeignKey(Term, on_delete=P)
    campus = models.ForeignKey(Campus, on_delete=P)
    date = models.DateField()

class Duty(Named):
    staff = models.ForeignKey(Staff, on_delete=P)
    campus = models.ForeignKey(Campus, on_delete=P)
    starts = models.DateTimeField()
    ends = models.DateTimeField()
    location = models.CharField(max_length=100)


class ServiceRequest(models.Model):
    student = models.ForeignKey(Student, on_delete=P)
    programme = models.ForeignKey(Programme, on_delete=P)
    category = models.CharField(max_length=40)
    description = models.TextField()
    opened = models.DateTimeField(auto_now_add=True)
    stage = models.CharField(max_length=20, default="Department")


class RequestDecision(models.Model):
    request = models.ForeignKey(ServiceRequest, on_delete=P)
    actor = models.ForeignKey(User, on_delete=P)
    stage = models.CharField(max_length=20)
    note = models.CharField(max_length=500)
    created = models.DateTimeField(auto_now_add=True)


class CopyTransfer(models.Model):
    copy = models.ForeignKey(Copy, on_delete=P)
    source = models.ForeignKey(Branch, on_delete=P, related_name="outbound")
    destination = models.ForeignKey(Branch, on_delete=P, related_name="inbound")
    status = models.CharField(max_length=15, default="In transit")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["copy"], condition=models.Q(status="In transit"), name="one_open_transfer")]


class Refund(models.Model):
    payment = models.ForeignKey(Payment, on_delete=P)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reference = models.CharField(max_length=80, unique=True)
    reason = models.CharField(max_length=250)
    actor = models.ForeignKey(User, on_delete=P)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="positive_refund")]


class ApplicationEvidence(models.Model):
    application = models.ForeignKey(Application, on_delete=P)
    title = models.CharField(max_length=120)
    text = models.TextField()
    created = models.DateTimeField(auto_now_add=True)


class Notice(models.Model):
    recipient = models.ForeignKey(User, on_delete=P)
    title = models.CharField(max_length=140)
    created = models.DateTimeField(auto_now_add=True)
    read = models.BooleanField(default=False)


class ResearchReview(models.Model):
    student = models.ForeignKey(Student, on_delete=P)
    supervisor = models.ForeignKey(Staff, on_delete=P)
    topic = models.CharField(max_length=200)
    evaluation = models.TextField(blank=True)
    feedback = models.TextField(blank=True)
    stage = models.CharField(max_length=20, default="In progress")


class StaffLeave(models.Model):
    staff = models.ForeignKey(Staff, on_delete=P)
    starts = models.DateField()
    ends = models.DateField()
    reason = models.CharField(max_length=250)
    status = models.CharField(max_length=12, default="Requested")


class GradeRevision(models.Model):
    result = models.ForeignKey(Result, on_delete=P)
    actor = models.ForeignKey(User, on_delete=P)
    previous = models.PositiveSmallIntegerField()
    corrected = models.PositiveSmallIntegerField()
    reason = models.CharField(max_length=250)
    created = models.DateTimeField(auto_now_add=True)


class CurriculumRequirement(models.Model):
    curriculum = models.ForeignKey(Curriculum, on_delete=P)
    course = models.ForeignKey(Course, on_delete=P)
    minimum_mark = models.PositiveSmallIntegerField(default=50)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["curriculum","course"],name="one_required_course_version"),
                       models.CheckConstraint(condition=models.Q(minimum_mark__lte=100),name="valid_requirement_mark")]


class CurriculumAssignment(models.Model):
    adviser=models.ForeignKey(Staff,on_delete=P,null=True,blank=True)
    student = models.ForeignKey(Student, on_delete=P)
    curriculum = models.ForeignKey(Curriculum, on_delete=P)
    thesis_review = models.ForeignKey(ResearchReview, on_delete=P, null=True, blank=True)

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.thesis_review_id and self.thesis_review.student_id != self.student_id:
            raise ValidationError("Choose a thesis review for this student.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student","curriculum"],name="one_student_curriculum")]


class RegistrationRule(models.Model):
    opens=models.DateField(null=True,blank=True)
    closes=models.DateField(null=True,blank=True)
    cross_registered=models.ManyToManyField(Student,blank=True,related_name="cross_registration_permissions")
    linked_sections=models.ManyToManyField(Section,blank=True,related_name="linked_registration_rules")
    section = models.OneToOneField(Section,on_delete=P)
    prerequisites = models.ManyToManyField(Course,related_name="prerequisite_rules",blank=True)
    corequisites = models.ManyToManyField(Course,related_name="corequisite_rules",blank=True)
    credit_limit = models.PositiveSmallIntegerField(null=True,blank=True)
    requires_consent = models.BooleanField(default=False)
    consented_students = models.ManyToManyField(Student,blank=True)


class IssuedRecord(models.Model):
    request = models.OneToOneField(ServiceRequest, on_delete=P)
    issued_by = models.ForeignKey(User,on_delete=P)
    issued = models.DateTimeField(auto_now_add=True)
    snapshot = models.JSONField()


class ApplicationFile(models.Model):
    media_type=models.CharField(max_length=60,default="text/plain")
    scan_status=models.CharField(max_length=12,default="Approved")
    scanned_at=models.DateTimeField(null=True,blank=True)
    application = models.ForeignKey(Application,on_delete=P)
    filename = models.CharField(max_length=120)
    data = models.BinaryField()
    uploaded = models.DateTimeField(auto_now_add=True)


class ExamSession(models.Model):
    section = models.ForeignKey(Section, on_delete=P)
    room = models.ForeignKey(Room, on_delete=P)
    starts = models.DateTimeField()
    ends = models.DateTimeField()
    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(ends__gt=models.F("starts")),name="exam_positive_duration"),
            models.UniqueConstraint(fields=["section","starts"],name="one_section_exam_start")
        ]


class ExamEntry(models.Model):
    session = models.ForeignKey(ExamSession,on_delete=P)
    student = models.ForeignKey(Student,on_delete=P)
    created = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["session","student"],name="one_exam_entry")]


class OperationalUnit(Named):
    campus = models.ForeignKey(Campus,on_delete=P)
    starts = models.DateField()
    ends = models.DateField(null=True,blank=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(ends__isnull=True)|models.Q(ends__gte=models.F("starts")),name="unit_effective_dates")]


class ExpertiseApproval(models.Model):
    staff = models.ForeignKey(Staff,on_delete=P)
    category = models.CharField(max_length=20,choices=[(v,v) for v in ("Research","Teaching","Supervision","Qualification")])
    subject = models.CharField(max_length=150)
    starts = models.DateField()
    ends = models.DateField(null=True,blank=True)
    capacity = models.PositiveIntegerField(null=True,blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(ends__isnull=True)|models.Q(ends__gte=models.F("starts")),name="expertise_effective_dates")]


class OfferCondition(Named):
    application=models.ForeignKey(Application,on_delete=P)
    deadline=models.DateField(null=True,blank=True)
    verified_by=models.ForeignKey(User,on_delete=P,null=True,blank=True)


class RefundReview(models.Model):
    invoice=models.ForeignKey(Invoice,on_delete=P)
    payment=models.ForeignKey(Payment,on_delete=P)
    reference=models.CharField(unique=True,max_length=80)
    amount=models.DecimalField(decimal_places=2,max_digits=10)
    reason=models.CharField(max_length=250)
    requested_by=models.ForeignKey(User,on_delete=P,related_name="refund_proposals")
    decided_by=models.ForeignKey(User,on_delete=P,null=True,blank=True,related_name="refund_decisions")
    status=models.CharField(max_length=12,default="Pending")


class CampusCase(models.Model):
    student=models.ForeignKey(Student,on_delete=P)
    programme=models.ForeignKey(Programme,on_delete=P)
    team=models.CharField(max_length=24)
    description=models.TextField()
    outcome=models.TextField(blank=True)
    decided_by=models.ForeignKey(User,on_delete=P,null=True,blank=True)
    created=models.DateTimeField(auto_now_add=True)


class ThesisAttempt(models.Model):
    review=models.ForeignKey(ResearchReview,on_delete=P)
    manuscript_reference=models.CharField(max_length=500)
    examiner=models.ForeignKey(Staff,on_delete=P,null=True,blank=True)
    recommendation=models.CharField(max_length=500,blank=True)
    private_review=models.TextField(blank=True)
    viva=models.DateTimeField(null=True,blank=True)
    outcome=models.CharField(max_length=20,blank=True)
    released_feedback=models.TextField(blank=True)
    submitted=models.DateTimeField(auto_now_add=True)


class LedgerAdjustment(models.Model):
    KINDS=("Scholarship","Sponsor contribution","Fee waiver","Additional charge")
    invoice=models.ForeignKey(Invoice,on_delete=P)
    kind=models.CharField(max_length=24,choices=[(v,v) for v in KINDS])
    currency=models.CharField(max_length=3,default="GBP",editable=False)
    reference=models.CharField(max_length=80,unique=True)
    amount=models.DecimalField(max_digits=10,decimal_places=2)
    reason=models.CharField(max_length=250)
    recorded_by=models.ForeignKey(User,on_delete=P)
    created=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(amount__gt=0),name="positive_ledger_adjustment")]


class Instalment(models.Model):
    invoice=models.ForeignKey(Invoice,on_delete=P)
    due=models.DateField()
    amount=models.DecimalField(max_digits=10,decimal_places=2)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(amount__gt=0),name="positive_instalment"),
            models.UniqueConstraint(fields=["invoice","due"],name="one_instalment_per_date")]


class ElectiveGroup(Named):
    curriculum=models.ForeignKey(Curriculum,on_delete=P)
    courses=models.ManyToManyField(Course)
    minimum_credits=models.PositiveSmallIntegerField()


class CreditRecognition(models.Model):
    assignment=models.ForeignKey(CurriculumAssignment,on_delete=P)
    course=models.ForeignKey(Course,on_delete=P)
    kind=models.CharField(max_length=20,choices=[(x,x) for x in ("Transfer credit","Substitution","Exception","Waiver")])
    reason=models.CharField(max_length=250)
    approved_by=models.ForeignKey(User,on_delete=P)
    source_course = models.ForeignKey(Course, on_delete=P, null=True, blank=True, related_name="substitution_decisions")
    source_reference = models.CharField(max_length=100, blank=True)
    awarded_credits = models.PositiveSmallIntegerField(null=True, blank=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["assignment","course"],name="one_recognition_per_course")]


class Graduation(models.Model):
    assignment=models.OneToOneField(CurriculumAssignment,on_delete=P)
    status=models.CharField(max_length=24,default="Applied")
    decision=models.CharField(max_length=500,blank=True)
    awarded_by=models.ForeignKey(User,on_delete=P,null=True,blank=True)
    snapshot=models.JSONField(default=dict)
    ceremony=models.CharField(max_length=120,blank=True)


class SeatReservation(models.Model):
    automatic_release = models.BooleanField(default=False, help_text="Allow the scheduled worker to promote eligible waitlisted students on or after the release date.")
    section = models.OneToOneField(Section, on_delete=P)
    programme = models.ForeignKey(Programme, on_delete=P)
    seats = models.PositiveIntegerField()
    release_date = models.DateField()


class CirculationRule(models.Model):
    copy = models.OneToOneField(Copy, on_delete=P)
    loan_days = models.PositiveSmallIntegerField()
    max_renewals = models.PositiveSmallIntegerField()
    hold_days = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(loan_days__gt=0),name="positive_copy_loan_days"),
            models.CheckConstraint(condition=models.Q(hold_days__gt=0)|models.Q(hold_days__isnull=True),name="positive_copy_hold_days")
        ]


class ApplicationReviewer(models.Model):
    application=models.OneToOneField(Application,on_delete=P)
    reviewer=models.ForeignKey(User,on_delete=P)
    assigned_by=models.ForeignKey(User,on_delete=P,related_name="review_assignments_created")


class ReferenceInvitation(models.Model):
    application=models.ForeignKey(Application,on_delete=P)
    referee=models.ForeignKey(User,on_delete=P)
    expires=models.DateField()
    invited_by=models.ForeignKey(User,on_delete=P,related_name="references_requested")
    submission=models.TextField(blank=True)
    submitted_at=models.DateTimeField(null=True,blank=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=["application","referee"],name="one_reference_for_referee")]


class ExternalReference(models.Model):
    application = models.ForeignKey(Application, on_delete=P)
    email = models.EmailField()
    deadline = models.DateField()
    token_digest = models.CharField(max_length=64, unique=True, null=True, editable=False)
    submission = models.TextField(blank=True, editable=False)
    submitted_at = models.DateTimeField(null=True, editable=False)
    revoked = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["application", "email"], name="external_ref_per_application")]

    @property
    def status(self):
        from django.utils.timezone import localdate
        if self.submitted_at:
            return "Received"
        if self.revoked:
            return "Revoked"
        return "Expired" if self.deadline < localdate() else "Requested"


class ReferenceDelivery(models.Model):
    class State(models.TextChoices):
        QUEUED = "Queued", "Queued"
        SENDING = "Sending", "Claimed by a worker"
        ACCEPTED = "Accepted", "Accepted by mail transport"
        FAILED = "Failed", "Transport acceptance unconfirmed"
        SUPERSEDED = "Superseded", "Superseded or closed"

    invitation = models.ForeignKey(ExternalReference, on_delete=P, related_name="deliveries")
    nonce = models.UUIDField(default=uuid4, unique=True, editable=False)
    state = models.CharField(max_length=12, choices=State.choices, default=State.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    available_at = models.DateTimeField(default=now)
    lease_token = models.UUIDField(null=True, editable=False)
    lease_until = models.DateTimeField(null=True, editable=False)
    accepted_at = models.DateTimeField(null=True, editable=False)
    error_category = models.CharField(max_length=20, blank=True)

    class Meta:
        indexes = [models.Index(fields=["state", "available_at"], name="ref_delivery_ready_idx")]
