from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.db import connections, connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils.timezone import localdate

from . import models as m, services


def waiting_student():
    section = m.Section.objects.get(kind="Lecture")
    student = m.Student.objects.get(user__username="student")
    reservation = m.SeatReservation.objects.create(section=section, programme=m.Programme.objects.get(level="PG"),
        seats=1, release_date=localdate()+timedelta(days=1))
    services.enrol(student.user, student, section.pk, "join")
    return student, reservation


@override_settings(DEBUG=True)
class PilotTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo")

    def test_clock_driven_promotion_and_replay(self):
        student, reservation = waiting_student()
        reservation.automatic_release = True
        reservation.save()
        run = lambda: call_command("release_reserved_seats", stdout=StringIO())
        run()
        self.assertFalse(m.Enrolment.objects.filter(student=student,status="Enrolled").exists())
        reservation.release_date = localdate()
        reservation.save()
        run()
        run()
        self.assertEqual(m.Notice.objects.filter(recipient=student.user,title__contains="registration").count(),1)
        self.assertEqual(m.Enrolment.objects.get(student=student, section=reservation.section).status,"Enrolled")
        self.assertTrue(m.Audit.objects.filter(actor=None, action="promote waitlist").exists())

    def test_disabled_policy_keeps_existing_queue(self):
        student, reservation = waiting_student()
        reservation.release_date = localdate()
        reservation.save()
        call_command("release_reserved_seats", stdout=StringIO())
        self.assertEqual(reservation.section.enrolment_set.get(student=student).status,"Waitlisted")


@override_settings(DEBUG=True, REFERENCE_PORTAL_ORIGIN="https://pilot.example", REFERENCE_EMAIL_ENABLED=True)
class ExternalRefereeTests(TransactionTestCase):
    def setUp(self):
        call_command("seed_demo")

    def test_external_referee(self):
        app=m.Application.objects.get()
        def change(op, **values):
            return self.client.post("/api/v1/portal/admissions/", {"id":app.pk,"operation":op,"values":values},content_type="application/json")
        def login(name):
            self.client.force_login(get_user_model().objects.get(username=name))
        login("registrar")
        self.assertEqual(change("invite_external",email="ref@example.org",deadline=str(localdate())).status_code,200)
        ref=m.ExternalReference.objects.get()
        self.assertEqual(ref.deliveries.get().state, "Queued")
        call_command("dispatch_reference_delivery", stdout=StringIO())
        old=mail.outbox[-1].body.split("Invitation code: ")[1]
        self.assertEqual(change("resend_external",invitation=str(ref.pk)).status_code,200)
        call_command("dispatch_reference_delivery", stdout=StringIO())
        code=mail.outbox[-1].body.split("Invitation code: ")[1]
        self.assertNotEqual(old,code)
        anonymous=Client()
        def submit(key):
            return anonymous.post("/reference/",{"code":key,"statement":"Restricted evidence","consent":"on"})
        self.assertContains(submit(old),"invalid or has closed")
        self.assertContains(submit(code),"has been received")
        self.assertContains(submit(code),"invalid or has closed")
        self.assertContains(self.client.get("/api/v1/portal/admissions/"),"Restricted evidence")
        login("applicant")
        response=self.client.get("/api/v1/portal/admissions/")
        self.assertContains(response,"Received")
        self.assertNotContains(response,"Restricted evidence")
        self.assertEqual(change("resend_external",invitation=str(ref.pk)).status_code,403)

    def test_revoke_and_expiry(self):
        from .external_references import digest
        app=m.Application.objects.get()
        ref=m.ExternalReference.objects.create(application=app,email="ref@example.org",deadline=localdate(),
            token_digest=digest("demo-code"))
        registrar=get_user_model().objects.get(username="registrar")
        self.client.force_login(registrar)
        response=self.client.post("/api/v1/portal/admissions/",{"id":app.pk,"operation":"revoke_external","values":{"invitation":str(ref.pk)}},content_type="application/json")
        self.assertEqual(response.status_code,200)
        self.assertContains(Client().post("/reference/",{"code":"demo-code","statement":"test","consent":"on"}),"invalid or has closed")
        ref.refresh_from_db()
        self.assertEqual(ref.status,"Revoked")
        ref.revoked=False
        ref.deadline=localdate()-timedelta(days=1)
        ref.token_digest=digest("expired")
        ref.save()
        self.assertContains(Client().post("/reference/",{"code":"expired","statement":"test","consent":"on"}),"invalid or has closed")


@skipUnless(connection.vendor=="postgresql","Requires PostgreSQL row locks")
class ReservationRaceTests(TransactionTestCase):
    @override_settings(DEBUG=True)
    def test_two_workers_and_an_arrival(self):
        call_command("seed_demo")
        student,reservation=waiting_student()
        reservation.release_date=localdate()
        reservation.automatic_release=True
        reservation.save()
        section_id=reservation.section_id
        barrier=Barrier(3,timeout=15)
        def work(job):
            try:
                barrier.wait()
                if job=="join":
                    person=m.Student.objects.get(user__username="student2")
                    services.enrol(person.user,person,section_id,"join")
                else:
                    services.release_due_reservation(section_id)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(work,["worker1","worker2","join"]))
        self.assertEqual(m.Enrolment.objects.filter(section_id=section_id,status="Enrolled").get().student_id,student.pk)
        self.assertEqual(m.Notice.objects.filter(title__contains="registration").count(),1)


@override_settings(DEBUG=True)
class GrantAndPagingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo")
        call_command("seed_phase2")

    def test_appointment_linked_authority_and_history(self):
        user=get_user_model().objects.get(username="head")
        grant=m.Grant.objects.get(user=user,role="head")
        position=user.staff.appointment_set.get(title="Head of Department")
        grant.appointment=position
        grant.save()
        self.client.force_login(user)
        section=m.Section.objects.get(kind="Lecture")
        url=f"/api/v1/sections/{section.pk}/roster/"
        self.assertEqual(self.client.get(url).status_code,200)
        day=localdate()-timedelta(days=1)
        position.ends=day
        position.save()
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get(f"/reports/section/{section.pk}/?csv=1").status_code,404)
        self.assertNotIn("head",self.client.get("/api/v1/me/").json()["roles"])
        self.assertTrue(user.staff.appointment_set.filter(title="Professor").exists())
        self.assertEqual(self.client.get(f"/api/v1/directory/?as_of={day}").status_code,403)
        self.client.force_login(get_user_model().objects.get(username="hr"))
        def head_titles(date):
            people=self.client.get(f"/api/v1/directory/?as_of={date}").json()["people"]
            return [a["title"] for p in people if p["id"]==user.staff.pk for a in p["appointments"]]
        self.assertIn("Head of Department",head_titles(day))
        self.assertNotIn("Head of Department",head_titles(localdate()))

    def test_filtered_section_pages_are_complete_and_stable(self):
        template=m.Section.objects.get(kind="Lecture")
        for n in range(32):
            m.Section.objects.create(name=f"Studio {n:02}",course=template.course,term=template.term,
                campus=template.campus,instructor=template.instructor,capacity=12,kind="Lab")
        self.client.force_login(get_user_model().objects.get(username="student"))
        def fetch(n):
            return self.client.get(f"/api/v1/portal/enrolment/?q=Studio&page={n}").json()
        first,second=fetch(1),fetch(2)
        ids=[r["id"] for r in first["records"] + second["records"]]
        self.assertEqual(ids,list(m.Section.objects.filter(name__startswith="Studio").order_by("pk").values_list("pk",flat=True)))
        self.assertTrue(first["has_next"])
        self.assertFalse(second["has_next"])
        self.assertEqual(first,fetch(1))
