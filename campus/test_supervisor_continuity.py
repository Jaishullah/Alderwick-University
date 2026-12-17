from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from . import models as m


class SupervisorContinuityTests(TestCase):
    year_start = date(2026, 1, 1)
    acting_end = date(2026, 6, 30)
    year_end = date(2026, 12, 31)
    effective = date(2026, 6, 15)
    preceding = effective - timedelta(days=1)

    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.hr = users.create_user("continuity-hr")
        m.Grant.objects.create(user=cls.hr, role="hr")
        site = m.Campus.objects.create(name="North continuity campus")
        faculty = m.Faculty.objects.create(name="Continuity faculty", campus=site)
        department = m.Department.objects.create(name="Computing", faculty=faculty)
        other_department = m.Department.objects.create(name="Mathematics", faculty=faculty)

        def staff(name):
            return m.Staff.objects.create(user=users.create_user(name), name=name, employee_id=name)

        def appointment(holder, title, *, end=cls.year_end, **fields):
            return m.Appointment.objects.create(
                staff=holder, title=title, department=department,
                starts=cls.year_start, ends=end, **fields,
            )

        cls.holder = staff("continuity-holder")
        cls.old_supervisor = appointment(staff("continuity-old"), "Dean")
        cls.new_supervisor = appointment(staff("continuity-new"), "Dean")
        cls.professor = appointment(cls.holder, "Professor")
        cls.acting = appointment(
            cls.holder, "Acting head", end=cls.acting_end,
            supervisor=cls.old_supervisor.staff, supervisor_position=cls.old_supervisor,
        )
        cls.tutor = appointment(
            staff("continuity-tutor"), "Tutor",
            supervisor=cls.holder, supervisor_position=cls.acting,
        )
        cls.head_grant = m.Grant.objects.create(
            user=cls.holder.user, role="head", appointment=cls.acting,
            campus=site, department=department, starts=cls.year_start, ends=cls.acting_end,
        )
        cls.other_grant = m.Grant.objects.create(
            user=cls.holder.user, role="head", appointment=cls.acting,
            campus=site, department=other_department, starts=cls.year_start, ends=cls.acting_end,
        )
        term = m.Term.objects.create(
            name="Continuity term", academic_year="2026", starts=cls.year_start,
            ends=cls.year_end, registration_opens=cls.year_start, registration_closes=cls.year_end,
        )

        def section(code, section_department, instructor):
            course = m.Course.objects.create(name=code, code=code, department=section_department)
            return m.Section.objects.create(
                name=code, course=course, term=term, campus=site, instructor=instructor,
                kind="Lecture", capacity=3,
            )

        cls.head_section = section("CONT-HEAD", department, cls.tutor.staff)
        cls.other_section = section("CONT-OTHER", other_department, cls.tutor.staff)
        cls.teaching_section = section("CONT-TEACH", department, cls.holder)

    def change_supervisor(self):
        self.client.force_login(self.hr)
        response = self.client.post("/api/v1/personnel/change/", {
            "operation": "supervisor",
            "person": self.holder.pk,
            "appointment": self.acting.pk,
            "date": self.effective.isoformat(),
            "supervisor_position": self.new_supervisor.pk,
        }, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        return m.Appointment.objects.get(staff=self.holder, title="Acting head", starts=self.effective)

    def chart(self, day):
        response = self.client.get("/api/v1/directory/", {"as_of": day.isoformat()})
        self.assertEqual(response.status_code, 200, response.content)
        return {
            appointment["id"]: appointment
            for person in response.json()["people"]
            for appointment in person["appointments"]
        }

    def test_subordinate_tracks_the_specific_successor_with_history_intact(self):
        successor = self.change_supervisor()
        previous_chart = self.chart(self.preceding)
        self.assertEqual(previous_chart[self.acting.pk]["supervisor_position"], self.old_supervisor.pk)
        self.assertEqual(previous_chart[self.tutor.pk]["supervisor_position"], self.acting.pk)
        self.assertNotIn(successor.pk, previous_chart)

        for day in (self.effective, self.effective + timedelta(days=1), self.acting_end):
            with self.subTest(day=day):
                chart = self.chart(day)
                self.assertNotIn(self.acting.pk, chart)
                self.assertEqual(chart[successor.pk]["supervisor_position"], self.new_supervisor.pk)
                self.assertEqual(chart[self.tutor.pk]["supervisor_position"], successor.pk)
        self.tutor.refresh_from_db()
        self.assertEqual(self.tutor.supervisor_position_id, self.acting.pk)
        july_chart = self.chart(self.acting_end + timedelta(days=1))
        self.assertIn(self.professor.pk, july_chart)
        self.assertIsNone(july_chart[self.tutor.pk]["supervisor_position"])

    def test_approved_grant_continues_only_for_the_same_scope_and_dates(self):
        self.head_grant.carry_on_supervisor_change = True
        self.head_grant.save(update_fields=["carry_on_supervisor_change"])
        successor = self.change_supervisor()
        copied = m.Grant.objects.get(appointment=successor)
        self.assertEqual(
            (copied.user_id, copied.role, copied.campus_id, copied.department_id),
            (self.head_grant.user_id, self.head_grant.role, self.head_grant.campus_id, self.head_grant.department_id),
        )
        self.assertEqual((copied.starts, copied.ends), (self.effective, self.acting_end))
        self.assertEqual(successor.ends, self.acting_end)
        self.assertEqual(successor.continued_from_id, self.acting.pk)
        self.acting.refresh_from_db()
        self.assertEqual(self.acting.ends, self.preceding)
        self.head_grant.refresh_from_db()
        self.assertEqual(self.head_grant.appointment_id, self.acting.pk)
        self.assertEqual((self.head_grant.starts, self.head_grant.ends), (self.year_start, self.acting_end))
        entry = m.Audit.objects.get(action="Appointment grant continued", target=f"Grant:{copied.pk}")
        self.assertEqual(entry.actor_id, self.hr.pk)
        self.assertIn(f"Grant:{self.head_grant.pk}", entry.reason)

        self.client.force_login(self.holder.user)
        for day, head_access, other_access in (
            (self.preceding, 200, 200),
            (self.effective, 200, 404),
            (self.effective + timedelta(days=1), 200, 404),
            (self.acting_end, 200, 404),
            (self.acting_end + timedelta(days=1), 404, 404),
        ):
            with self.subTest(day=day), patch("django.utils.timezone.localdate", return_value=day):
                for section, status in (
                    (self.head_section, head_access),
                    (self.other_section, other_access),
                    (self.teaching_section, 200),
                ):
                    self.assertEqual(self.client.get(f"/api/v1/sections/{section.pk}/roster/").status_code, status)
                    self.assertEqual(self.client.get(f"/reports/section/{section.pk}/", {"csv": 1}).status_code, status)
