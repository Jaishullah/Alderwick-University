"""Fictional records for the local campus workspace, linked through normal workflows."""

from base64 import b64encode
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils.timezone import localdate, now

from . import ledger, models as m, portal, records, services


def _person(username):
    return get_user_model().objects.get_or_create(
        username=username, defaults={"password": make_password(None)},
    )[0]


def _position(username, name, title, unit, programme, supervisor, workload, role):
    user = _person(username)
    staff, _ = m.Staff.objects.get_or_create(user=user, defaults={
        "name": name,
        "employee_id": f"ALD-{username.split('.')[0].upper()}",
        "expertise": f"{unit.name} operations",
        "languages": "English",
    })
    appointment, _ = m.Appointment.objects.get_or_create(staff=staff, title=title, defaults={
        "unit": unit, "department": programme.department, "supervisor": supervisor,
        "starts": unit.starts, "workload": workload,
    })
    m.Grant.objects.get_or_create(user=user, role=role, appointment=appointment, defaults={
        "campus": unit.campus, "department": programme.department, "starts": unit.starts,
    })
    return user


def _staff(accounts, programme, term, north):
    units = {}
    for name in ("Admissions", "Accessibility", "Housing", "Careers and Placements"):
        units[name], _ = m.OperationalUnit.objects.get_or_create(
            name=name, campus=north, starts=term.starts,
        )
    supervisor = accounts["registrar"].staff
    positions = (
        ("cora.rios", "Cora Rios", "Admissions Officer", "Admissions", 80, "admissions_reviewer"),
        ("layla.mercer", "Layla Mercer", "Accessibility Adviser", "Accessibility", 100, "accessibility"),
        ("tariq.bell", "Tariq Bell", "Residential Services Coordinator", "Housing", 100, "housing"),
        ("robin.hale", "Robin Hale", "Careers Adviser", "Careers and Placements", 60, "careers"),
    )
    employees = {
        role: _position(username, name, title, units[unit], programme, supervisor, workload, role)
        for username, name, title, unit, workload, role in positions
    }
    for category, subject, capacity in (
        ("Teaching", "Applied software engineering", 0),
        ("Supervision", "Accessible software systems", 2),
        ("Qualification", "Postgraduate Certificate in Academic Practice", 0),
    ):
        teacher = accounts["faculty"].staff
        if not m.ExpertiseApproval.objects.filter(staff=teacher, category=category, subject=subject).exists():
            portal.execute(accounts["hr"], "expertise", 0, "approve", {
                "person": str(teacher.pk), "category": category, "subject": subject,
                "from": term.starts.isoformat(), "to": term.ends.isoformat(), "capacity": str(capacity),
            })

    for username, reason, days, decision in (
        ("librarian", "Regional collections workshop", 18, "approve"),
        ("faculty", "Teaching development conference", 25, None),
    ):
        start = term.starts + timedelta(days=days)
        end = start + timedelta(days=1)
        staff = accounts[username].staff
        if not m.StaffLeave.objects.filter(staff=staff, reason=reason).exists():
            portal.execute(staff.user, "leave", 0, "open", {
                "starts": start.isoformat(), "ends": end.isoformat(), "reason": reason,
            })
            leave = m.StaffLeave.objects.get(staff=staff, starts=start, reason=reason)
            if decision:
                portal.execute(accounts["hr"], "leave", leave.pk, decision, {})

    for name, days in (("Careers and placement fair", 24), ("Library skills workshop", 31)):
        m.Event.objects.get_or_create(name=name, term=term, campus=north, defaults={
            "date": term.starts + timedelta(days=days),
        })
    starts = now().replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=5)
    m.Duty.objects.get_or_create(name="Placement fair registration desk", campus=north, defaults={
        "staff": employees["careers"].staff, "starts": starts, "ends": starts + timedelta(hours=3),
        "location": "North Campus Student Centre",
    })
    return employees


def _supporting_file(application, title, statement):
    m.ApplicationEvidence.objects.get_or_create(
        application=application, title=title, defaults={"text": statement},
    )
    filename = "supporting-statement.txt"
    if not application.applicationfile_set.filter(filename=filename).exists():
        records.attach(application, filename, b64encode(statement.encode("utf-8")).decode("ascii"))


def _admissions(accounts, employees, programme, term):
    registrar = accounts["registrar"]
    reviewer = employees["admissions_reviewer"]
    ref_due = max(localdate() + timedelta(days=14), term.starts + timedelta(days=21))
    cases = (
        ("iris.hart", "Iris Hart", ("review", "offer", "accept", "clear", "onboard")),
        ("yusuf.rowan", "Yusuf Rowan", ("review", "offer", "accept")),
        ("eva.okafor", "Eva Okafor", ("review",)),
        ("noah.klein", "Noah Klein", ()),
    )
    for username, name, stages in cases:
        applicant = _person(username)
        application, created = m.Application.objects.get_or_create(
            applicant=applicant, programme=programme, term=term, defaults={"name": name},
        )
        if not created:
            continue
        portal.execute(registrar, "admissions", application.pk, "assign_reviewer", {"username": reviewer.username})
        _supporting_file(
            application, "Statement of academic interests",
            f"{name} plans to study practical software development, data analysis and accessible design.",
        )
        portal.execute(registrar, "admissions", application.pk, "invite_referee", {
            "username": accounts["faculty"].username, "deadline": ref_due.isoformat(),
        })
        invitation = application.referenceinvitation_set.get(referee=accounts["faculty"])
        if stages:
            portal.execute(accounts["faculty"], "references", invitation.pk, "submit", {
                "statement": f"{name} completed the preparatory project and documented the design decisions clearly.",
            })
        for stage in stages:
            actor = applicant if stage == "accept" else registrar
            portal.execute(actor, "admissions", application.pk, stage, {})
            if stage == "review":
                portal.execute(registrar, "admissions", application.pk, "condition", {
                    "name": "Verify previous study record", "deadline": ref_due.isoformat(),
                })
                if "clear" in stages:
                    condition = application.offercondition_set.get(name="Verify previous study record")
                    portal.execute(registrar, "admissions", application.pk, "verify", {
                        "condition": str(condition.pk),
                    })

    legacy = m.Application.objects.filter(
        applicant__username="applicant", name="Amira Rahman", programme=programme, term=term,
    ).first()
    if legacy and legacy.applicationfile_set.count() < 10:
        _supporting_file(
            legacy, "Statement of study interests",
            "I would like to study software development and learn how to design reliable public services.",
        )
    example = m.Application.objects.get(applicant__username="eva.okafor", programme=programme, term=term)
    # An expired address is reserved for a closed historical request, with no dispatch record.
    m.ExternalReference.objects.get_or_create(application=example, email="reference@example.invalid", defaults={
        "deadline": term.starts - timedelta(days=1),
    })


def _library(accounts, student, north, city):
    north_branch = m.Branch.objects.get(name="North Library", campus=north)
    city_branch = m.Branch.objects.get(name="City Library", campus=city)
    librarian = accounts["librarian"]
    titles = (
        ("Practical Database Design", "Miriam Holt", "Computer Science"),
        ("Designing Accessible Services", "Sofia Parker", "Design"),
        ("Statistical Reasoning for Researchers", "Caleb Wells", "Mathematics"),
        ("Cities and the Modern Archive", "Nadia Crowe", "History"),
        ("Writing for Academic Study", "Jonah Ellis", "Academic Skills"),
        ("Principles of Software Testing", "Grace Medina", "Computer Science"),
    )
    for number, (title, author, subject) in enumerate(titles, 201):
        book, _ = m.Book.objects.get_or_create(name=title, author=author, defaults={"subject": subject})
        item, added = m.Copy.objects.get_or_create(barcode=f"ALD-N-{number}", defaults={
            "book": book, "branch": north_branch, "shelf": f"Level 2 · {number - 200:02d}",
        })
        m.Copy.objects.get_or_create(barcode=f"ALD-C-{number}", defaults={
            "book": book, "branch": city_branch, "shelf": f"Main · {number - 200:02d}",
        })
        if not added:
            continue
        if number in (201, 202):
            m.CirculationRule.objects.create(copy=item, loan_days=14, max_renewals=2, hold_days=4)
            if number == 201:
                limit = m.LoanPolicy.objects.get(borrower_type="student").max_loans
                if m.Loan.objects.filter(borrower=student.user, returned__isnull=True).count() < limit:
                    services.circulate(librarian, item.pk, student.user, "checkout")
            else:
                services.circulate(student.user, item.pk, student.user, "reserve")
        elif number == 203:
            portal.execute(librarian, "library", item.pk, "transfer", {"destination": str(city_branch.pk)})


def _finance(accounts, student, term):
    finance = accounts["finance"]
    tuition, created = m.Invoice.objects.get_or_create(
        name="Michaelmas tuition and student services", student=student, term=term, defaults={
            "amount": Decimal("2450.00"), "due": term.starts + timedelta(days=45),
        },
    )
    if created:
        ledger.update(finance, tuition.pk, "adjust", {
            "amount": "400.00", "kind": "Scholarship", "reference": "ALD-AWARD-261157",
            "reason": "Academic progression bursary",
        })
        services.payment(finance, tuition.pk, "650.00", "ALD-RCPT-261238")
        for days, amount in ((45, "750.00"), (72, "650.00")):
            ledger.update(finance, tuition.pk, "instalment", {
                "amount": amount, "due": (term.starts + timedelta(days=days)).isoformat(),
            })
    equipment, created = m.Invoice.objects.get_or_create(
        name="Laboratory equipment deposit", student=student, term=term, defaults={
            "amount": Decimal("75.00"), "due": term.starts + timedelta(days=14),
        },
    )
    if created:
        services.payment(finance, equipment.pk, "75.00", "ALD-RCPT-261245")
        review = m.RefundReview.objects.create(
            invoice=equipment, payment=equipment.payment_set.get(reference="ALD-RCPT-261245"),
            reference="ALD-REF-261245", amount=Decimal("25.00"),
            reason="Returned spare laboratory accessories", requested_by=finance,
        )
        administrator = accounts["administrator"]
        portal.record_refund(administrator, equipment.pk, {
            "payment": review.payment_id, "amount": str(review.amount), "reason": review.reason,
            "reference": review.reference,
        })
        review.decided_by = administrator
        review.status = "Approved"
        review.save(update_fields=["decided_by", "status"])
        services.audit(administrator, "authorize refund", review)
        ledger.update(finance, equipment.pk, "adjust", {
            "amount": "25.00", "kind": "Fee waiver", "reference": "ALD-DEP-261245",
            "reason": "Release the deposit for the returned equipment",
        })


def _student_services(accounts, employees, student, programme):
    for category, note, history in (
        ("Proof of enrolment", "Please confirm my registration for my placement application.", (
            ("head", "Programme and active registration verified."),
            ("registrar", "Confirmation of registration issued in the student portal."),
        )),
        ("Personal details", "Please update the preferred format of my name in correspondence.", (
            ("head", "Programme office has verified the request."),
        )),
    ):
        student_request = m.ServiceRequest.objects.filter(
            student=student, programme=programme, category=category, description=note,
        ).first()
        if student_request is None:
            portal.execute(student.user, "requests", 0, "open", {
                "category": category, "programme": str(programme.pk), "note": note,
            })
            student_request = m.ServiceRequest.objects.get(
                student=student, programme=programme, category=category, description=note,
            )
            for actor, decision in history:
                portal.execute(accounts[actor], "requests", student_request.pk, "approve", {"note": decision})
    for team, note, outcome in (
        ("careers", "I would like feedback on my CV before applying for a software placement.",
         "Book a CV review with the careers team. Bring your draft and a placement description."),
        ("housing", "I would like information about rooms available near North Campus.", ""),
        ("accessibility", "Can materials for the laboratory induction be supplied in advance?",
         "The laboratory induction notes are available from the programme office before the session."),
    ):
        if not m.CampusCase.objects.filter(student=student, team=team, description=note).exists():
            portal.execute(student.user, "campus-services", 0, "open", {
                "team": team, "programme": str(programme.pk), "description": note,
            })
            if outcome:
                case = m.CampusCase.objects.get(student=student, team=team, description=note)
                portal.execute(employees[team], "campus-services", case.pk, "resolve", {"outcome": outcome})
    for title in ("Career placement fair registration is open.", "North Library has added new course reading."):
        m.Notice.objects.get_or_create(recipient=student.user, title=title)


@transaction.atomic
def populate():
    """Add campus operations to the established fictional student accounts."""
    accounts = get_user_model().objects.in_bulk(field_name="username")
    student = m.Student.objects.get(user=accounts["student2"])
    programme = m.Programme.objects.get(name="BSc Computer Science")
    term = m.Term.objects.filter(name="Michaelmas", registration__student=student).latest("starts", "pk")
    north, city = m.Campus.objects.get(name="North Campus"), m.Campus.objects.get(name="City Campus")
    employees = _staff(accounts, programme, term, north)
    _admissions(accounts, employees, programme, term)
    _library(accounts, student, north, city)
    _finance(accounts, student, term)
    _student_services(accounts, employees, student, programme)
