from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.test import Client, TestCase, override_settings

from .models import Audit, Enrolment, Section, Student


@override_settings(DEBUG=True)
class RegistrationSessionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        cls.student = Student.objects.get(user__username="student2")
        cls.section = Section.objects.get(kind="Lecture")

    def post(self, client, key, action="join"):
        return client.post("/api/v1/portal/enrolment/", {
            "id": self.section.pk, "operation": action,
            "values": {"operation_key": str(key), "expected_status": "Waitlisted"},
        }, content_type="application/json")

    def outcome(self, client, key):
        return client.get(f"/api/v1/portal/enrolment/operations/{key}/")

    def test_confirmation_open_when_server_expires_session(self):
        self.client.force_login(self.student.user)
        preview = self.client.get(f"/api/v1/portal/enrolment/{self.section.pk}/availability/")
        self.assertEqual(preview.status_code, 200)
        Session.objects.filter(session_key=self.client.session.session_key).delete()

        result = self.post(self.client, uuid4())
        self.assertEqual(result.status_code, 403)
        self.assertEqual(result.json().get("code"), "session_expired")
        self.assertIn("no-store", preview.headers.get("Cache-Control", ""))
        self.assertFalse(Enrolment.objects.filter(student=self.student, section=self.section).exists())

        self.client.force_login(get_user_model().objects.get(username="hr"))
        denied = self.post(self.client, uuid4())
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json().get("code"), "permission_denied")
        self.assertEqual(self.client.get("/api/v1/me/").json()["username"], "hr")

    def test_lost_reply_can_be_reconciled_and_retried_once(self):
        self.client.force_login(self.student.user)
        key = uuid4()
        self.assertEqual(self.outcome(self.client, key).json(), {"state": "unconfirmed"})
        # The POST completes on the server but the first response never reaches the client.
        saved = self.post(self.client, key)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.outcome(self.client, key).json(), {"state": "committed", "result": saved.json()})
        retry = self.post(self.client, key)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json(), saved.json())
        self.assertEqual(self.post(self.client, key, "drop").status_code, 409)
        row = Enrolment.objects.get(student=self.student, section=self.section)
        self.assertEqual(Audit.objects.filter(action="join section", target=f"Enrolment:{row.pk}").count(), 1)

        different_user = Client()
        different_user.force_login(get_user_model().objects.get(username="student"))
        self.assertEqual(self.outcome(different_user, key).json(), {"state": "unconfirmed"})

    def test_failed_change_does_not_report_a_commit(self):
        self.client.force_login(self.student.user)
        key = uuid4()
        Student.objects.filter(pk=self.student.pk).update(held=True)
        self.assertEqual(self.post(self.client, key).status_code, 400)
        self.assertEqual(self.outcome(self.client, key).json(), {"state": "unconfirmed"})
        self.assertFalse(Enrolment.objects.filter(student=self.student, section=self.section).exists())
