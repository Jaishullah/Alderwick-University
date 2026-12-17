from base64 import b64decode, b64encode
from subprocess import DEVNULL, CompletedProcess, TimeoutExpired
from unittest.mock import call, patch

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings

from .models import Application, ApplicationFile, Grant


PORTAL = "/api/v1/portal/admissions/"
SCANNER = "campus.management.commands.scan_attachments.subprocess.run"
SCAN_COMMAND = ["clamscan", "--no-summary", "-"]
CLEAN_PDF = b"%PDF-1.4\nFictional accepted transcript\n%%EOF\n"
REJECTED_PDF = b"%PDF-1.4\nFictional fingerprint for scanner rejection\n%%EOF\n"


class AdmissionsScanTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed_demo")
        cls.application = Application.objects.select_related("programme").get()
        users = get_user_model().objects
        cls.registrar = users.get(username="registrar")
        cls.original_reviewer = users.create_user("original-reviewer")
        cls.assigned_reviewer = users.create_user("assigned-reviewer")
        for reviewer in (cls.original_reviewer, cls.assigned_reviewer):
            Grant.objects.create(
                user=reviewer,
                role="admissions_reviewer",
                department=cls.application.programme.department,
            )

    @staticmethod
    def session(user):
        client = Client()
        client.force_login(user)
        return client

    def act(self, client, operation, **values):
        return client.post(
            PORTAL, {"id": self.application.pk, "operation": operation, "values": values},
            content_type="application/json",
        )

    def upload(self, applicant, filename, content):
        response = self.act(applicant, "upload", filename=filename, file=b64encode(content).decode("ascii"))
        self.assertEqual(response.status_code, 200, response.content)
        return ApplicationFile.objects.get(application=self.application, filename=filename)

    @staticmethod
    def url(document):
        return f"/api/v1/application-files/{document.pk}/"

    def assert_quarantined(self, client, document, status, *, scanned):
        document.refresh_from_db()
        self.assertEqual(document.scan_status, status)
        self.assertEqual(document.scanned_at is not None, scanned)
        self.assertEqual(client.get(self.url(document)).status_code, 404)
        self.assertIn(self.act(client, "read_file", file_id=str(document.pk)).status_code, (400, 403))

    def assert_download(self, client, document, content):
        response = client.get(self.url(document))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.content, content)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", response["Cache-Control"])
        inline = self.act(client, "read_file", file_id=str(document.pk))
        self.assertEqual(inline.status_code, 200, inline.content)
        self.assertEqual(b64decode(inline.json()["binary"]), content)

    def test_pending_clean_and_rejected_private_files(self):
        applicant = self.session(self.application.applicant)
        clean = self.upload(applicant, "clean.pdf", CLEAN_PDF)
        rejected = self.upload(applicant, "rejected.pdf", REJECTED_PDF)
        for document in (clean, rejected):
            self.assert_quarantined(applicant, document, "Pending", scanned=False)

        scanner_results = {CLEAN_PDF: 0, REJECTED_PDF: 1}

        def scan_fixture(command, **options):
            return CompletedProcess(command, scanner_results[options["input"]])

        with patch(SCANNER, side_effect=scan_fixture) as scan:
            call_command("scan_attachments")
        self.assertCountEqual(scan.call_args_list, [
            call(SCAN_COMMAND, input=content, stdout=DEVNULL, stderr=DEVNULL, timeout=60)
            for content in (CLEAN_PDF, REJECTED_PDF)
        ])

        clean.refresh_from_db()
        self.assertEqual(clean.scan_status, "Approved")
        self.assertIsNotNone(clean.scanned_at)
        self.assert_download(applicant, clean, CLEAN_PDF)
        self.assert_quarantined(applicant, rejected, "Rejected", scanned=True)

    def test_scanner_failure_keeps_pending_file_quarantined_until_retry(self):
        applicant = self.session(self.application.applicant)
        document = self.upload(applicant, "unscanned.pdf", CLEAN_PDF)
        failures = (
            ("missing executable", FileNotFoundError(), None),
            ("scanner timeout", TimeoutExpired(SCAN_COMMAND, 60), None),
            ("scanner error", None, CompletedProcess(SCAN_COMMAND, 2)),
        )
        for scenario, exception, result in failures:
            with self.subTest(scenario=scenario):
                with patch(SCANNER, side_effect=exception, return_value=result):
                    with self.assertRaisesRegex(CommandError, "remains? quarantined"):
                        call_command("scan_attachments")
                self.assert_quarantined(applicant, document, "Pending", scanned=False)

        with patch(SCANNER, return_value=CompletedProcess(SCAN_COMMAND, 0)):
            call_command("scan_attachments")
        self.assert_download(applicant, document, CLEAN_PDF)

    def test_reassignment_revokes_direct_and_inline_file_access_in_existing_session(self):
        applicant = self.session(self.application.applicant)
        registrar = self.session(self.registrar)
        original = self.session(self.original_reviewer)
        successor = self.session(self.assigned_reviewer)
        document = self.upload(applicant, "review.pdf", CLEAN_PDF)
        with patch(SCANNER, return_value=CompletedProcess(SCAN_COMMAND, 0)):
            call_command("scan_attachments")
        self.assertEqual(successor.get(self.url(document)).status_code, 404)

        response = self.act(registrar, "assign_reviewer", username=self.original_reviewer.username)
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_download(original, document, CLEAN_PDF)

        response = self.act(registrar, "assign_reviewer", username=self.assigned_reviewer.username)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(original.get(self.url(document)).status_code, 404)
        self.assertEqual(self.act(original, "read_file", file_id=str(document.pk)).status_code, 403)
        self.assert_download(successor, document, CLEAN_PDF)
        self.assert_download(applicant, document, CLEAN_PDF)
