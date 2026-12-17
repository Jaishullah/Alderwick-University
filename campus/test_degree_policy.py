from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from . import models as m, progression


@override_settings(DEBUG=True)
class DegreePolicyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo")
        cls.student = m.Student.objects.get(user__username="student")
        cls.registrar = get_user_model().objects.get(username="registrar")
        cls.adviser = m.Staff.objects.get(user__username="faculty")
        cls.section = m.Section.objects.get(kind="Lecture")
        cls.programme = cls.student.affiliation_set.get().programme

    def course(self, code):
        return m.Course.objects.create(name=code, code=code, credits=10, department=self.programme.department)

    def assignment(self, name, attempt_policy, credits, allocation="shared", cohort="2025"):
        curriculum = m.Curriculum.objects.create(programme=self.programme, version=name, credits=credits,
            attempt_policy=attempt_policy, elective_allocation=allocation, entry_cohort=cohort,
            effective_from=date(int(cohort), 9, 1))
        return m.CurriculumAssignment.objects.create(curriculum=curriculum, student=self.student, adviser=self.adviser)

    def attempt(self, course, mark, offset=0, status="Released"):
        original = self.section.term
        day = timedelta(days=offset)
        term = m.Term.objects.create(name=f"Fixture term {offset}", academic_year=original.academic_year,
            starts=original.starts+day, ends=original.ends+day, registration_opens=original.registration_opens+day,
            registration_closes=original.registration_closes+day)
        section = m.Section.objects.create(course=course, term=term, campus=self.section.campus,
            instructor=self.section.instructor, name=course.name, capacity=20, kind="Lecture")
        enrolment = m.Enrolment.objects.create(section=section, student=self.student, status="Enrolled")
        return m.Result.objects.create(enrolment=enrolment, mark=mark, status=status)

    def group(self, assignment, name, *courses):
        group = m.ElectiveGroup.objects.create(curriculum=assignment.curriculum, name=name, minimum_credits=10)
        group.courses.add(*courses)

    def test_attempt_selection_and_award_snapshot_survive_later_policy_and_grade(self):
        course = self.course("DEG-101")
        high = self.attempt(course, 68)
        recent = self.attempt(course, 44, offset=40)
        self.attempt(course, 85, offset=80, status="Draft")
        best = self.assignment("UG Best 2025", "best", 10)
        self.group(best, "Core electives", course)
        details, ready = progression.requirements(best)
        self.assertTrue(ready)
        self.assertEqual(details["Distinct credits applied"], 10)
        self.assertIn(f"Attempt {high.pk} · 68", details["Credit source · DEG-101"])
        self.assertNotIn("85", str(details))
        progression.update(self.student.user, best.pk, "graduate", {})
        progression.update(self.registrar, best.pk, "award", {"decision": "Approved under UG Best 2025"})

        latest = self.assignment("UG Latest 2026", "latest", 10, cohort="2026")
        self.group(latest, "Core electives", course)
        changed, ready = progression.requirements(latest)
        self.assertFalse(ready)
        self.assertEqual(changed["Distinct credits applied"], 0)
        self.assertIn(f"Attempt {recent.pk} · 44", changed["Elective evidence · Core electives · DEG-101"])
        self.assertNotIn("85", str(changed))
        m.Result.objects.filter(pk=high.pk).update(mark=48)
        self.assertEqual(m.Graduation.objects.get(assignment=best).snapshot, details)
        self.client.force_login(self.student.user)
        reports = self.client.get("/api/v1/portal/degree/").json()["records"]
        frozen = next(report["details"] for report in reports if report["id"] == best.pk)
        self.assertEqual(frozen["Curriculum version"], "UG Best 2025")
        self.assertIn(f"Attempt {high.pk} · 68", frozen["Credit source · DEG-101"])

    def test_waiver_approved_substitution_and_exclusive_elective_assignment(self):
        choice, replacement, source, waived = [self.course(code) for code in ("DEG-201", "DEG-202", "DEG-203", "DEG-204")]
        attempt = self.attempt(choice, 64)
        assignment = self.assignment("UG Exclusive 2025", "latest", 30, "exclusive")
        self.group(assignment, "First group", choice)
        self.group(assignment, "Second group", choice)
        for course in (replacement, waived):
            m.CurriculumRequirement.objects.create(curriculum=assignment.curriculum, course=course)
        substitution = m.CreditRecognition.objects.create(assignment=assignment, course=replacement, source_course=source,
            kind="Substitution", reason="Approved equivalent assessment", approved_by=self.registrar)
        m.CreditRecognition.objects.create(assignment=assignment, course=waived, kind="Waiver",
            reason="Approved zero-credit requirement waiver", approved_by=self.registrar)
        report, ready = progression.requirements(assignment)
        self.assertFalse(ready)
        self.assertEqual(report["Distinct credits applied"], 20)
        self.assertEqual(report["Credit shortfall"], 10)
        self.assertIn(f"Attempt {attempt.pk}", report["Credit source · DEG-201"])
        self.assertIn(f"Decision {substitution.pk}", report["Credit source · DEG-202"])
        self.assertIn("Waiver", report["DEG-204"])
        self.assertNotIn("Credit source · DEG-204", report)
        self.assertIn("10 / 10", report["Electives · First group"])
        self.assertIn("0 / 10", report["Electives · Second group"])
        self.client.force_login(self.adviser.user)
        response = self.client.get("/api/v1/portal/degree/")
        self.assertContains(response, "Approved zero-credit requirement waiver")
        self.assertContains(response, "Approved equivalent assessment")

    def test_postgraduate_taught_credits_and_designated_thesis(self):
        course = self.course("PG-101")
        self.attempt(course, 59)
        programme = m.Programme.objects.get(level="PG")
        curriculum = m.Curriculum.objects.create(programme=programme, version="PG Thesis 2026", credits=10,
            attempt_policy="latest", elective_pass_mark=60, entry_cohort="2026", effective_from=date(2026, 9, 1),
            require_thesis=True)
        assignment = m.CurriculumAssignment.objects.create(curriculum=curriculum, student=self.student, adviser=self.adviser)
        m.CurriculumRequirement.objects.create(curriculum=curriculum, course=course, minimum_mark=55)
        other = m.ResearchReview.objects.create(student=self.student, supervisor=self.adviser, topic="Previous project")
        m.ThesisAttempt.objects.create(review=other, manuscript_reference="fictional-other", outcome="Passed")
        details, ready = progression.requirements(assignment)
        self.assertEqual(details["Distinct credits applied"], 10)
        self.assertFalse(ready)
        review = m.ResearchReview.objects.create(student=self.student, supervisor=self.adviser, topic="Current thesis")
        assignment.thesis_review = review
        assignment.save(update_fields=["thesis_review"])
        attempt = m.ThesisAttempt.objects.create(review=review, manuscript_reference="fictional-current", private_review="PRIVATE")
        self.assertFalse(progression.requirements(assignment)[1])
        attempt.outcome = "Passed"
        attempt.save(update_fields=["outcome"])
        details, ready = progression.requirements(assignment)
        self.assertTrue(ready)
        self.assertIn(f"Thesis attempt {attempt.pk} · Passed", details["Thesis"])
        self.assertNotIn("PRIVATE", str(details))
