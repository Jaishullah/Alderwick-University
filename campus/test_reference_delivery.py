from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils.timezone import localdate, now

from . import models as m, reference_delivery as delivery


@override_settings(DEBUG=True, REFERENCE_PORTAL_ORIGIN="https://pilot.example", REFERENCE_EMAIL_ENABLED=True,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ReferenceQueueTransactionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo")

    def test_invitation_audit_failure_rolls_back_queue_without_sending(self):
        application = m.Application.objects.get()
        self.client.force_login(get_user_model().objects.get(username="registrar"))
        mail.get_connection()
        with patch("campus.external_references.audit", side_effect=ValidationError("Rollback fixture")):
            result = self.client.post("/api/v1/portal/admissions/", {
                "operation": "invite_external", "id": application.pk, "values": {
                    "email": "referee@example.org", "deadline": str(localdate() + timedelta(days=2)),
                },
            }, content_type="application/json")
        self.assertEqual(result.status_code, 400)
        self.assertFalse(m.ExternalReference.objects.exists())
        self.assertFalse(m.ReferenceDelivery.objects.exists())
        self.assertFalse(m.Audit.objects.filter(action="invite_external").exists())
        self.assertEqual(len(mail.outbox), 0)


@override_settings(DEBUG=True, REFERENCE_PORTAL_ORIGIN="https://pilot.example", REFERENCE_EMAIL_ENABLED=True,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ReferenceDispatchTests(TransactionTestCase):
    def setUp(self):
        call_command("seed_demo")
        self.application = m.Application.objects.get()
        self.client.force_login(get_user_model().objects.get(username="registrar"))
        mail.get_connection()
        mail.outbox.clear()

    def action(self, operation, **values):
        return self.client.post("/api/v1/portal/admissions/", {
            "id": self.application.pk, "operation": operation, "values": values,
        }, content_type="application/json")

    def invite(self, email="referee@example.org"):
        result = self.action("invite_external", email=email, deadline=str(localdate() + timedelta(days=2)))
        self.assertEqual(result.status_code, 200)
        return m.ReferenceDelivery.objects.get(invitation__email=email)

    def test_transport_outage_retries_and_reports_terminal_failure(self):
        job = self.invite()
        self.assertEqual(job.state, delivery.State.QUEUED)
        clock = job.available_at + timedelta(seconds=1)
        with patch("campus.reference_delivery.EmailMessage.send", side_effect=OSError("PRIVATE TRANSPORT DETAIL")):
            for attempt, interval in enumerate(delivery.RETRY_AFTER, start=1):
                with patch("campus.reference_delivery.now", return_value=clock):
                    self.assertEqual(delivery.dispatch(), 1)
                    self.assertEqual(delivery.dispatch(), 0)
                job.refresh_from_db()
                self.assertEqual(job.state, delivery.State.QUEUED)
                self.assertEqual(job.attempts, attempt)
                self.assertEqual(job.available_at, clock + interval)
                clock = job.available_at
            with patch("campus.reference_delivery.now", return_value=clock):
                self.assertEqual(delivery.dispatch(), 1)
                self.assertEqual(delivery.dispatch(), 0)
        job.refresh_from_db()
        self.assertEqual(job.state, delivery.State.FAILED)
        self.assertEqual(job.attempts, 4)
        self.assertEqual(m.Audit.objects.filter(action="reference delivery failed", reason="transport").count(), 1)
        self.assertFalse(m.Audit.objects.filter(reason__contains="PRIVATE").exists())
        self.assertContains(self.client.get("/api/v1/portal/admissions/"), "Transport acceptance unconfirmed")
        self.client.force_login(self.application.applicant)
        response = self.client.get("/api/v1/portal/admissions/")
        self.assertContains(response, "Requested")
        self.assertNotContains(response, "unconfirmed")
        self.assertFalse(mail.outbox)

    def test_revoke_and_resend_supersede_queued_work(self):
        old = self.invite()
        revoked = self.invite("other@example.org")
        self.assertEqual(self.action("resend_external", invitation=str(old.invitation_id)).status_code, 200)
        self.assertEqual(self.action("revoke_external", invitation=str(revoked.invitation_id)).status_code, 200)
        self.assertEqual(delivery.dispatch(), 1)
        old.refresh_from_db()
        revoked.refresh_from_db()
        self.assertEqual(old.state, delivery.State.SUPERSEDED)
        self.assertEqual(revoked.state, delivery.State.SUPERSEDED)
        self.assertEqual(revoked.invitation.status, "Revoked")
        self.assertIsNone(revoked.invitation.token_digest)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["referee@example.org"])
        self.assertEqual(m.ExternalReference.objects.count(), 2)
        self.assertEqual(m.Audit.objects.filter(action="revoke_external").count(), 1)

    def test_lease_replay_reuses_code_and_ignores_old_acknowledgement(self):
        job = self.invite()
        old = delivery.claim(job.pk)
        self.assertTrue(delivery.send(job.pk, old))
        self.assertIsNone(delivery.claim(job.pk))
        with patch("campus.reference_delivery.now", return_value=now() + delivery.LEASE):
            replacement = delivery.claim(job.pk)
            self.assertNotEqual(old, replacement)
            self.assertTrue(delivery.send(job.pk, replacement))
            self.assertFalse(delivery.acknowledge(job.pk, old, True))
            self.assertTrue(delivery.acknowledge(job.pk, replacement, True))
        self.assertEqual(len(mail.outbox), 2)
        first, second = mail.outbox
        self.assertEqual(first.body, second.body)
        self.assertEqual(first.extra_headers["Message-ID"], second.extra_headers["Message-ID"])
        self.assertEqual(m.ExternalReference.objects.count(), 1)
        self.assertEqual(m.Audit.objects.filter(action="reference transport accepted").count(), 1)
        code = first.body.split("Invitation code: ")[1]
        client = Client()
        submission = {"code": code, "statement": "Restricted statement", "consent": "on"}
        self.assertContains(client.post("/reference/", submission), "has been received")
        self.assertContains(client.post("/reference/", submission), "invalid or has closed")
        self.assertEqual(m.Audit.objects.filter(action="external reference submitted").count(), 1)

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
    def test_two_workers_and_two_submissions(self):
        job = self.invite()

        def race(operation):
            barrier = Barrier(2, timeout=15)

            def worker(_):
                try:
                    barrier.wait()
                    return operation()
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(worker, range(2)))

        self.assertEqual(sum(race(delivery.dispatch)), 1)
        self.assertEqual(len(mail.outbox), 1)
        code = mail.outbox[0].body.split("Invitation code: ")[1]
        data = {"code": code, "statement": "Confidential workload fixture", "consent": "on"}

        def submit():
            return b"has been received" in Client().post("/reference/", data).content

        self.assertEqual(sum(race(submit)), 1)
        job.refresh_from_db()
        self.assertEqual(job.attempts, 1)
        self.assertEqual(job.state, delivery.State.ACCEPTED)
        self.assertEqual(job.invitation.status, "Received")
        self.assertEqual(m.Audit.objects.filter(action="external reference submitted").count(), 1)
