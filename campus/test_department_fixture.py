import csv
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils.timezone import localdate, now

from . import models as m


@override_settings(DEBUG=True)
class DepartmentFixtureTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo")
        original = m.Section.objects.get(kind="Lecture")
        term = original.term
        cls.term = m.Term.objects.create(name="Reporting fixture", academic_year=term.academic_year,
            starts=term.starts, ends=term.ends, registration_opens=term.registration_opens,
            registration_closes=term.registration_closes)
        cls.computing = original.course.department
        maths = original.partners.get()
        cls.a = m.Section.objects.create(name="Counting A", course=original.course, term=cls.term,
            campus=original.campus, instructor=original.instructor, capacity=3, kind="Lecture")
        cls.a.partners.add(maths)
        cls.b = m.Section.objects.create(name="Counting B", course=original.course, term=cls.term,
            campus=original.campus, instructor=original.instructor, capacity=3, kind="Lab")
        home = m.Programme.objects.get(department=cls.computing, level="UG")
        partner = m.Programme.objects.create(name="Maths fixture", department=maths, level="UG")
        students = []
        user_model = get_user_model()
        for number, programme in enumerate((home, partner, None, None), 1):
            user = user_model.objects.create_user(username=f"reports-{number}")
            student = m.Student.objects.create(user=user, name=f"Fixture {number}", institutional_id=f"COUNT-{number}")
            if programme:
                m.Affiliation.objects.create(student=student, programme=programme, starts=cls.term.starts)
                m.Registration.objects.create(student=student, term=cls.term, cohort="Only S1" if number == 1 else "Partner")
            students.append(student)
        for section, number, status in ((cls.a, 0, "Enrolled"), (cls.a, 1, "Enrolled"),
                (cls.a, 2, "Waitlisted"), (cls.b, 0, "Enrolled"), (cls.b, 3, "Dropped")):
            m.Enrolment.objects.create(section=section, student=students[number], status=status)
        room = original.meeting_set.get().room
        for offset, section in enumerate((cls.a, cls.a, cls.b), 1):
            start = now() + timedelta(days=offset)
            m.Meeting.objects.create(section=section, room=room, starts=start, ends=start + timedelta(hours=1))
        cls.partner_account = user_model.objects.create_user(username="maths-head")
        m.Grant.objects.create(user=cls.partner_account, role="head", department=maths, campus=original.campus)

    def test_department_measures_match_scoped_api_screen_and_csv(self):
        self.client.force_login(get_user_model().objects.get(username="registrar"))
        filters = {"term": self.term.pk, "department": self.computing.pk,
                   "from": localdate().isoformat(), "to": (localdate() + timedelta(days=4)).isoformat()}
        report = self.client.get("/api/v1/reports/", filters).json()
        metrics = report["department_metrics"][0]
        expected = {"Courses": 1, "Sections": 2, "Meetings": 3, "Students taught": 2,
                    "Active enrolment rows": 3, "Home students": 1, "Waitlisted rows": 1, "Dropped rows": 1}
        for key, count in expected.items():
            self.assertEqual(metrics[key], count, key)
        screen = self.client.get("/reports/", filters)
        self.assertContains(screen, "Active enrolment rows")
        self.assertEqual(screen.context["rows"][0][3:5], (1, 2))
        download = self.client.get("/api/v1/reports/", {**filters, "export": "csv"})
        self.assertEqual(download.headers["Content-Type"], "text/csv; charset=utf-8")
        exported = next(csv.DictReader(StringIO(download.content.decode("utf-8"))))
        self.assertEqual({key: int(exported[key]) for key in expected}, expected)
        filtered = self.client.get("/api/v1/reports/", {**filters, "cohort": "Only S1"}).json()
        section = next(row for row in filtered["sections"] if row["id"] == self.a.pk)
        self.assertEqual((section["enrolled"], section["occupancy"], section["capacity"], section["seats"]), (1, 2, 3, 1))

    def test_partner_aggregate_grant_does_not_allow_opening_the_roster(self):
        self.client.force_login(self.partner_account)
        report = self.client.get("/api/v1/reports/", {"term": self.term.pk}).json()
        self.assertEqual(report["department_metrics"][0]["Sections"], 1)
        self.assertEqual(report["sections"], [])
        self.assertEqual(self.client.get(f"/api/v1/sections/{self.a.pk}/roster/").status_code, 404)
        self.assertEqual(self.client.get(f"/reports/section/{self.a.pk}/?csv=1").status_code, 404)
