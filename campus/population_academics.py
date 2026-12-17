"""Add a coherent set of fictional teaching and academic records."""

from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import models as m, progression, services
from .portal import execute, execute_once


def student(identifier, given, family, programme, starts):
    existing = m.Student.objects.filter(institutional_id=identifier).first()
    if existing:
        return existing
    user, _ = get_user_model().objects.get_or_create(
        username=f"{given.lower()}.{family.lower()}",
        defaults={"first_name": given, "last_name": family, "password": make_password(None)},
    )
    person, created = m.Student.objects.get_or_create(
        user=user, defaults={"name": f"{given} {family}", "institutional_id": identifier},
    )
    if created:
        m.Affiliation.objects.create(student=person, programme=programme, starts=starts)
    return person


def available_times(day, room, instructor, hours):
    collision = Q(room=room) | Q(section__instructor=instructor)
    for offset in range(14):
        date = day + timedelta(days=offset)
        if date.weekday() >= 5:
            continue
        for hour in (9, 11, 14, 16):
            start = timezone.make_aware(datetime.combine(date, time(hour)))
            end = start + timedelta(hours=hours)
            if any(model.objects.filter(collision, starts__lt=end, ends__gt=start).exists()
                   for model in (m.Meeting, m.ExamSession)):
                continue
            return start, end
    raise ValueError(f"No available teaching slot near {day} for {room}.")


def section(course, term, programme, instructor, room, day, kind="Lecture"):
    name = f"{course.name} — {kind.lower()} A"
    row, created = m.Section.objects.get_or_create(
        course=course, term=term, name=name,
        defaults={"campus": room.campus, "instructor": instructor, "kind": kind, "capacity": min(room.capacity, 24)},
    )
    if created:
        row.programmes.add(programme)
        start, end = available_times(day, room, instructor, 1)
        meeting = m.Meeting(section=row, room=room, starts=start, ends=end)
        meeting.full_clean()
        meeting.save()
    return row


def register(person, row, registrar, *, historical=False):
    registration, _ = m.Registration.objects.get_or_create(
        student=person, term=row.term,
        defaults={"cohort": f"{row.term.starts.year} entry", "class_year": 2, "active": not historical},
    )
    existing = m.Enrolment.objects.filter(student=person, section=row).first()
    if existing:
        return existing if existing.status == "Enrolled" else None
    if historical:
        if row.enrolment_set.filter(status="Enrolled").count() >= row.capacity:
            return None
        enrolment = m.Enrolment.objects.create(student=person, section=row, status="Enrolled")
        services.audit(registrar, "record historical enrolment", enrolment)
        return enrolment
    if not registration.active or services.registration_availability(person, row)["outcome"] != "Enrolled":
        return None
    services.enrol(person.user, person, row.pk, "join")
    return m.Enrolment.objects.filter(student=person, section=row, status="Enrolled").first()


def release_mark(enrolment, amount, registrar, correction=None):
    if not enrolment or m.Result.objects.filter(enrolment=enrolment).exists():
        return
    teacher = enrolment.section.instructor.user
    execute(teacher, "assessments", enrolment.pk, "submit", {"mark": str(amount)})
    execute(registrar, "assessments", enrolment.pk, "approve", {})
    execute(registrar, "assessments", enrolment.pk, "release", {})
    if correction is not None:
        execute(registrar, "assessments", enrolment.pk, "correct", {
            "mark": str(correction), "reason": "Second-marker moderation confirmed the higher project score.",
        })


def exam(row, room, registrar, participants):
    if not any(participants):
        return
    session = m.ExamSession.objects.filter(section=row).order_by("starts", "pk").first()
    if not session:
        start, end = available_times(
            max(row.term.starts + timedelta(days=43), timezone.localdate() + timedelta(days=7)),
            room, row.instructor, 2,
        )
        execute(registrar, "exams", 0, "schedule", {
            "section": str(row.pk), "room": str(room.pk), "starts": start.isoformat(), "ends": end.isoformat(),
        })
        session = m.ExamSession.objects.get(section=row, starts=start)
    if session.starts <= timezone.now() or session.room != room:
        return
    for registration in participants:
        if registration and not session.examentry_set.filter(student=registration.student).exists():
            execute(registration.student.user, "exams", session.pk, "enter", {})


@transaction.atomic
def populate():
    """Extend the campus records while preserving all previously entered values."""
    current = m.Term.objects.filter(name="Michaelmas").order_by("-starts", "-pk").first()
    if current is None:
        raise ValueError("Load the initial Alderwick campus data first.")
    archive, _ = m.Term.objects.get_or_create(
        name="Trinity", academic_year=current.academic_year,
        defaults={"starts": current.starts - timedelta(days=220), "ends": current.starts - timedelta(days=140),
                  "registration_opens": current.starts - timedelta(days=239),
                  "registration_closes": current.starts - timedelta(days=206)},
    )
    computing = m.Programme.objects.get(name="BSc Computer Science")
    history = m.Programme.objects.get(name="MA Global History")
    teacher = m.Staff.objects.get(employee_id="EMP-FACULTY")
    supervisor = m.Staff.objects.get(employee_id="EMP-HEAD")
    registrar = get_user_model().objects.get(username="registrar")
    omar = m.Student.objects.get(user__username="student2")
    undergraduates = [student(identifier, given, family, computing, archive.starts) for identifier, given, family in (
        ("ALD-261041", "Siena", "Malik"), ("ALD-261042", "Isaac", "Bennett"),
        ("ALD-261043", "Dalia", "Ibrahim"), ("ALD-261044", "Jonah", "Price"),
    )]
    postgraduates = [student(identifier, given, family, history, archive.starts) for identifier, given, family in (
        ("ALD-262041", "Nadia", "Hale"), ("ALD-262042", "Leo", "Fletcher"), ("ALD-262043", "Rania", "Bell"),
    )]
    north_room, _ = m.Room.objects.get_or_create(
        name="Turing Studio 204", campus=computing.department.faculty.campus, defaults={"capacity": 32},
    )
    city_room, _ = m.Room.objects.get_or_create(
        name="Mercer Seminar Room 2", campus=history.department.faculty.campus, defaults={"capacity": 28},
    )

    courses = {}
    for code, name, programme, credit in (
        ("CS241", "Software Design Studio", computing, 15),
        ("CS316", "Data Management", computing, 15),
        ("CS378", "Secure Systems", computing, 15),
        ("CS329", "Computer Networks", computing, 15),
        ("MA604", "Historical Research Methods", history, 30),
        ("MA628", "Archives and Digital Sources", history, 30),
        ("MA639", "Global Exchange and Migration", history, 30),
        ("MA644", "Public History Practice", history, 30),
        ("MA690", "History Dissertation", history, 60),
    ):
        courses[code], _ = m.Course.objects.get_or_create(
            code=code, defaults={"name": name, "department": programme.department, "credits": credit},
        )
    north_policy, _ = m.Curriculum.objects.get_or_create(
        programme=computing, version=f"{current.starts.year}-Computing",
        defaults={"credits": 120, "attempt_policy": m.Curriculum.Attempts.BEST,
                  "elective_allocation": m.Curriculum.Allocation.EXCLUSIVE,
                  "entry_cohort": f"{current.starts.year} entry", "effective_from": archive.starts},
    )
    for code in ("CS241", "CS316"):
        m.CurriculumRequirement.objects.get_or_create(curriculum=north_policy, course=courses[code])
    electives, created = m.ElectiveGroup.objects.get_or_create(
        curriculum=north_policy, name="Systems and networks", defaults={"minimum_credits": 15},
    )
    if created:
        electives.courses.add(courses["CS378"], courses["CS329"])
    for person in undergraduates:
        m.CurriculumAssignment.objects.get_or_create(
            student=person, curriculum=north_policy, defaults={"adviser": supervisor},
        )
    recognition = m.CurriculumAssignment.objects.get(student=undergraduates[0], curriculum=north_policy)
    if not recognition.creditrecognition_set.filter(course=courses["CS329"]).exists():
        progression.update(registrar, recognition.pk, "recognise_transfer", {
            "course": str(courses["CS329"].pk), "source_reference": "ALD-CREDIT-1041",
            "reason": "An approved partner module covered network design and troubleshooting.",
        })

    prior = section(courses["CS241"], archive, computing, teacher, north_room, archive.starts + timedelta(days=12))
    for person, mark in zip([omar, *undergraduates], (73, 66, 78, 54, 81), strict=True):
        release_mark(register(person, prior, registrar, historical=True), mark, registrar,
                     correction=76 if person.pk == omar.pk else None)

    for offset, code, kind, participants in (
        (7, "CS241", "Lab", [omar, undergraduates[0], undergraduates[1]]),
        (8, "CS316", "Lecture", [omar, *undergraduates]),
        (9, "CS378", "Tutorial", undergraduates[1:]),
        (10, "CS329", "Lecture", undergraduates[:3]),
    ):
        row = section(courses[code], current, computing, teacher, north_room,
                      current.starts + timedelta(days=offset), kind)
        if code == "CS378":
            m.SeatReservation.objects.get_or_create(
                section=row, defaults={"programme": computing, "seats": min(4, row.capacity),
                                       "release_date": current.registration_closes},
            )
            m.RegistrationRule.objects.get_or_create(section=row, defaults={"credit_limit": 75})
        registrations = [register(person, row, registrar) for person in participants]
        if code in ("CS241", "CS316"):
            exam(row, north_room, registrar, registrations)

    linked_lecture = m.Section.objects.get(
        course=courses["CS316"], term=current, name=f"{courses['CS316'].name} — lecture A",
    )
    secure_lab = section(courses["CS378"], current, computing, teacher, north_room,
                         current.starts + timedelta(days=11), "Lab")
    rule, created = m.RegistrationRule.objects.get_or_create(section=secure_lab, defaults={
        "requires_consent": True, "credit_limit": 75,
    })
    if created:
        cleared_student = undergraduates[0]
        rule.prerequisites.add(courses["CS241"])
        rule.corequisites.add(courses["CS316"])
        rule.linked_sections.add(linked_lecture)
        rule.consented_students.add(cleared_student)
        rule.cross_registered.add(postgraduates[0])
        if services.registration_availability(cleared_student, secure_lab)["outcome"] == "Enrolled":
            execute_once(cleared_student.user, {
                "id": secure_lab.pk, "operation": "join", "values": {
                    "expected_status": "Enrolled",
                    "operation_key": "72652846-78a2-49c4-a05d-5e58e251b209",
                },
            })

    populate_postgraduate(current, archive, history, courses, postgraduates, city_room, teacher, supervisor, registrar)


def populate_postgraduate(current, archive, history, courses, people, room, teacher, supervisor, registrar):
    first, second, alumnus = people
    taught_codes = ("MA604", "MA628", "MA639", "MA644", "MA690")
    policy, _ = m.Curriculum.objects.get_or_create(
        programme=history, version=f"{current.starts.year}-Research",
        defaults={"credits": 180, "attempt_policy": m.Curriculum.Attempts.BEST, "require_thesis": True,
                  "entry_cohort": f"{current.starts.year} entry", "effective_from": archive.starts,
                  "ceremony": "Summer Congregation · Mercer Hall"},
    )
    for offset, (code, mark) in enumerate(zip(taught_codes, (72, 67, 74, 71, 76), strict=True)):
        m.CurriculumRequirement.objects.get_or_create(curriculum=policy, course=courses[code])
        row = section(courses[code], archive, history, teacher, room, archive.starts + timedelta(days=23 + offset))
        release_mark(register(alumnus, row, registrar, historical=True), mark, registrar)

    for offset, code in enumerate(taught_codes[:2]):
        row = section(courses[code], current, history, teacher, room, current.starts + timedelta(days=12 + offset))
        registrations = [register(person, row, registrar) for person in (first, second)]
        if offset == 0:
            exam(row, room, registrar, registrations)
    topic = "Port communities and family correspondence across the Mediterranean"
    archival_review, created = m.ResearchReview.objects.get_or_create(
        student=alumnus, topic=topic, defaults={
            "supervisor": supervisor, "evaluation": "Compared shipping records with three correspondence collections.",
            "feedback": "The source comparison is well supported. Clarify the sampling notes in the appendix.",
            "stage": "Passed",
        },
    )
    if created:
        m.ThesisAttempt.objects.create(
            review=archival_review, manuscript_reference="ALD-HIST-MS-2043", examiner=teacher,
            recommendation="The revised methods chapter supports independent examination.",
            private_review="The argument and archival methodology meet the programme standard.",
            viva=timezone.make_aware(datetime.combine(archive.ends - timedelta(days=5), time(11))),
            outcome="Passed", released_feedback="The board confirmed the dissertation passed.",
        )
    assignment, created = m.CurriculumAssignment.objects.get_or_create(
        student=alumnus, curriculum=policy, defaults={"adviser": supervisor, "thesis_review": archival_review},
    )
    if created and progression.requirements(assignment)[1]:
        execute(alumnus.user, "degree", assignment.pk, "graduate", {})
        execute(registrar, "degree", assignment.pk, "award", {"decision": "Master of Arts in Global History awarded."})

    for person, topic in (
        (first, "The social history of municipal markets in the twentieth century"),
        (second, "Working lives in railway company archives"),
    ):
        review = m.ResearchReview.objects.filter(student=person, topic=topic).first()
        if not review:
            execute(registrar, "research", 0, "assign", {
                "student": str(person.pk), "supervisor": str(supervisor.pk), "topic": topic,
            })
            review = m.ResearchReview.objects.get(student=person, topic=topic)
            execute(person.user, "research", review.pk, "submit", {
                "evaluation": "Completed the literature review and identified the first two collections for comparison.",
            })
            if person == first:
                execute(supervisor.user, "research", review.pk, "release", {
                    "feedback": "Proceed with the sources assessment and update the interview plan.",
                })
        m.CurriculumAssignment.objects.get_or_create(
            student=person, curriculum=policy, defaults={"adviser": supervisor, "thesis_review": review},
        )
