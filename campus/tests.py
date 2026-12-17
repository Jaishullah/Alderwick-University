from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from . import models as m

class WorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed_demo", verbosity=0)

    def login(self, name):
        self.client.force_login(get_user_model().objects.get(username=name))

    def test_application_onboarding_is_idempotent(self):
        application=m.Application.objects.get()
        url=f"/admissions/{application.pk}/"
        self.login("student")
        self.assertEqual(self.client.post(url,{"operation":"accept"}).status_code,404)
        self.login("applicant")
        self.assertEqual(self.client.post(url,{"operation":"accept"}).status_code,302)
        self.login("registrar")
        for step in ("onboard","clear","onboard","onboard"):
            self.assertEqual(self.client.post(url,{"operation":step}).status_code,302)
        application.refresh_from_db()
        self.assertEqual(application.status,"Onboarded")
        self.assertEqual(m.Student.objects.filter(user=application.applicant).count(),1)
        self.assertEqual(m.Registration.objects.filter(student=application.student).count(),1)

    def test_waitlist_skips_ineligible_student(self):
        section=m.Section.objects.get(kind="Lecture")
        url=f"/sections/{section.pk}/"
        self.login("student")
        self.client.post(url,{"operation":"join"})
        self.login("student2")
        self.client.post(url,{"operation":"join"})
        self.assertEqual(section.enrolment_set.get(student__user__username="student2").status,"Waitlisted")
        m.Student.objects.filter(user__username="student2").update(held=True)
        self.login("student")
        self.client.post(url,{"operation":"drop"})
        self.assertEqual(section.enrolment_set.get(student__user__username="student2").status,"Waitlisted")
        self.assertEqual(section.enrolment_set.filter(status="Enrolled").count(),0)

    def test_waitlist_promotion_and_distinct_student_report(self):
        lecture=m.Section.objects.get(kind="Lecture")
        lab=m.Section.objects.get(kind="Lab")
        self.login("student")
        self.client.post(f"/sections/{lecture.pk}/",{"operation":"join"})
        self.login("student2")
        self.client.post(f"/sections/{lecture.pk}/",{"operation":"join"})
        self.client.post(f"/sections/{lab.pk}/",{"operation":"join"})
        self.login("student")
        self.client.post(f"/sections/{lecture.pk}/",{"operation":"drop"})
        self.assertEqual(lecture.enrolment_set.get(student__user__username="student2").status,"Enrolled")
        self.login("registrar")
        self.assertEqual(self.client.get("/reports/").context["unique"],1)
        self.assertEqual(self.client.get("/reports/").context["total"],2)
        self.assertContains(self.client.get(f"/reports/section/{lecture.pk}/?csv=1"),"Omar Farouk")
        self.login("security")
        self.assertEqual(self.client.get(f"/reports/section/{lecture.pk}/?csv=1").status_code,404)

    def test_library_scope_and_reservation(self):
        copy=m.Copy.objects.get(barcode="ALD-01-01")
        other=m.Copy.objects.get(barcode="ALD-01-02")
        url=f"/library/{copy.pk}/"
        borrower=m.Student.objects.get(user__username="student").user_id
        self.login("librarian")
        self.assertContains(self.client.get("/library/"),"Circulation desk")
        self.assertEqual(self.client.post(f"/library/{other.pk}/",{"operation":"checkout","borrower":borrower}).status_code,404)
        self.client.post(url,{"operation":"checkout","borrower":borrower})
        self.client.post(url,{"operation":"checkout","borrower":borrower})
        self.assertEqual(m.Loan.objects.filter(copy=copy,returned__isnull=True).count(),1)
        self.login("student2")
        self.client.post(url,{"operation":"reserve"})
        self.login("student")
        self.client.post(url,{"operation":"renew"})
        self.assertEqual(m.Loan.objects.get(copy=copy).renewals,0)
        self.login("librarian")
        self.client.post(url,{"operation":"return","borrower":borrower})
        self.assertFalse(m.Loan.objects.filter(copy=copy,returned__isnull=True).exists())

    def test_results_only_visible_after_release(self):
        section=m.Section.objects.get(kind="Lecture")
        self.login("student")
        self.client.post(f"/sections/{section.pk}/",{"operation":"join"})
        registration=section.enrolment_set.get()
        url=f"/results/{registration.pk}/"
        self.login("security")
        self.assertEqual(self.client.post(url,{"operation":"submit","mark":"87"}).status_code,404)
        self.login("faculty")
        self.client.post(url,{"operation":"submit","mark":"87"})
        self.login("student")
        self.assertEqual(self.client.get("/results/").context["rows"],[])
        self.login("registrar")
        self.client.post(url,{"operation":"approve"})
        self.client.post(url,{"operation":"release"})
        self.login("student")
        self.assertEqual(self.client.get("/results/").context["rows"][0][2],87)
        self.login("student2")
        self.assertEqual(self.client.get("/results/").context["rows"],[])

    def test_payment_receipt_is_idempotent_and_private(self):
        invoice=m.Invoice.objects.get()
        url=f"/finance/{invoice.pk}/"
        data={"amount":"100.00","reference":"RECEIPT-001"}
        self.login("security")
        self.assertEqual(self.client.post(url,data).status_code,404)
        self.login("finance")
        self.client.post(url,data)
        self.client.post(url,data)
        self.assertEqual(invoice.payment_set.count(),1)
        self.assertContains(self.client.get("/finance/"),"2400.00")
        self.login("student")
        self.assertContains(self.client.get("/finance/"),"RECEIPT-001")
        self.login("student2")
        self.assertNotContains(self.client.get("/finance/"),"RECEIPT-001")

    def test_login_and_main_navigation(self):
        self.assertContains(self.client.get("/accounts/login/"),"Campus Operations")
        self.assertEqual(self.client.post("/accounts/login/",{"username":"head","password":"Alderwick-Demo-2026"}).status_code,302)
        for path in ("/","/admissions/","/sections/","/staff/?q=Cybersecurity","/reports/","/library/","/results/","/finance/","/calendar/","/duties/"):
            self.assertEqual(self.client.get(path).status_code,200,path)
        self.assertContains(self.client.get("/staff/?q=Cybersecurity"),"Nikhil Patel")
        self.assertNotContains(self.client.get("/staff/?q=Cybersecurity"),"Cassie Wong")

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from .services import enrol

@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class FinalSeatTests(TransactionTestCase):
    def test_two_sessions_contend_for_last_seat(self):
        with override_settings(DEBUG=True):
            call_command("seed_demo", verbosity=0)
        section=m.Section.objects.get(kind="Lecture")
        student_ids=list(m.Student.objects.values_list("pk",flat=True))
        ready=Barrier(2,timeout=10)

        def register(pk):
            close_old_connections()
            try:
                student=m.Student.objects.select_related("user").get(pk=pk)
                ready.wait()
                enrol(student.user,student,section.pk,"join")
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as worker:
            list(worker.map(register,student_ids))
        self.assertEqual(section.enrolment_set.filter(status="Enrolled").count(),1)
        self.assertEqual(section.enrolment_set.filter(status="Waitlisted").count(),1)
