from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection, connections
from django.test import TransactionTestCase, override_settings
from django.utils.timezone import localdate

from . import models as m, services


@override_settings(DEBUG=True)
class RegistrationAvailabilityTests(TransactionTestCase):
    def setUp(self):
        call_command("seed_demo")
        self.section = m.Section.objects.get(kind="Lecture")
        self.section.capacity = 3
        self.section.save(update_fields=["capacity"])
        students = list(m.Student.objects.order_by("pk"))
        for student in students:
            m.Enrolment.objects.update_or_create(student=student, section=self.section, defaults={"status": "Enrolled"})
        user = get_user_model().objects.create_user(username="third-student")
        self.student = m.Student.objects.create(user=user, name="Kit Lane", institutional_id="REG-003")
        programme = students[0].affiliation_set.get().programme
        m.Affiliation.objects.create(student=self.student, programme=programme, starts=self.section.term.starts)
        m.Registration.objects.create(student=self.student, term=self.section.term)
        self.client.force_login(user)
        self.preview_url = f"/api/v1/portal/enrolment/{self.section.pk}/availability/"

    def preview(self):
        response = self.client.get(self.preview_url)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def join(self, expected):
        return self.client.post("/api/v1/portal/enrolment/", {
            "operation": "join", "id": self.section.pk, "values": {"expected_status": expected},
        }, content_type="application/json")

    def queue_for_reserved_seat(self):
        reservation = m.SeatReservation.objects.create(section=self.section, programme=m.Programme.objects.get(level="PG"),
            release_date=localdate() + timedelta(days=1), automatic_release=True, seats=1)
        result = self.preview()
        self.assertEqual([result[field] for field in ("capacity", "enrolled", "physically_empty", "available_to_you")],
                         [3, 2, 1, 0])
        self.assertEqual(result["outcome"], "Waitlisted")
        self.assertIn("reserved", result["reason"])
        self.assertEqual(self.join("Waitlisted").json()["status"], "Waitlisted")
        self.assertEqual(self.section.enrolment_set.filter(status="Waitlisted").count(), 1)
        self.assertEqual(self.preview()["your_status"], "Waitlisted")
        reservation.release_date = localdate()
        reservation.save(update_fields=["release_date"])
        return reservation

    def assert_promoted_once(self):
        self.assertEqual(services.release_due_reservation(self.section.pk), 0)
        self.assertEqual(self.section.enrolment_set.filter(status="Enrolled").count(), 3)
        self.assertFalse(self.section.enrolment_set.filter(status="Waitlisted").exists())
        self.assertEqual(m.Notice.objects.filter(recipient=self.student.user, title__contains="registration").count(), 1)
        row = self.section.enrolment_set.get(student=self.student)
        self.assertEqual(m.Audit.objects.filter(target=f"Enrolment:{row.pk}", action="promote waitlist").count(), 1)

    def test_separate_capacity_facts_and_idempotent_promotion(self):
        self.queue_for_reserved_seat()
        m.Student.objects.filter(pk=self.student.pk).update(held=True)
        self.assertEqual(services.release_due_reservation(self.section.pk), 0)
        blocked = self.preview()
        self.assertEqual(blocked["physically_empty"], 1)
        self.assertEqual(blocked["available_to_you"], 0)
        self.assertEqual(blocked["your_status"], "Waitlisted")
        self.assertEqual(blocked["outcome"], "Blocked")
        self.assertIn("registrar", blocked["next_action"])
        m.Student.objects.filter(pk=self.student.pk).update(held=False)
        self.assertEqual(self.preview()["available_to_you"], 1)
        self.assertEqual(services.release_due_reservation(self.section.pk), 1)
        self.assert_promoted_once()

    def test_confirmation_reports_changed_availability(self):
        self.assertEqual(self.preview()["outcome"], "Enrolled")
        m.Section.objects.filter(pk=self.section.pk).update(capacity=2)
        result = self.join("Enrolled")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["status"], "Waitlisted")
        self.assertIn("Availability changed", result.json()["message"])

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
    def test_two_release_workers_promote_exactly_once(self):
        self.queue_for_reserved_seat()
        barrier = Barrier(2, timeout=15)

        def worker(_):
            try:
                barrier.wait()
                return services.release_due_reservation(self.section.pk)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(worker, range(2))), 1)
        self.assert_promoted_once()
