from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.utils.timezone import localdate
from . import models as m, services


class ReleaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed_demo")

    def login(self,name):
        user=get_user_model().objects.get(username=name)
        self.client.force_login(user)
        return user

    def act(self,module,pk,code,expected=200,**values):
        response=self.client.post(f"/api/v1/portal/{module}/",{"id":pk,"operation":code,"values":values},content_type="application/json")
        self.assertEqual(response.status_code,expected,response.content)

    def test_reference_privacy_and_assigned_review_scope(self):
        app=m.Application.objects.get()
        reviewer=get_user_model().objects.get(username="hr")
        m.Grant.objects.create(user=reviewer,role="admissions_reviewer",department=app.programme.department)
        self.login("hr")
        self.assertNotContains(self.client.get("/api/v1/portal/admissions/"),app.name)
        self.login("registrar")
        self.act("admissions",app.pk,"assign_reviewer",username="hr")
        self.act("admissions",app.pk,"invite_referee",username="faculty",deadline=str(localdate()+timedelta(days=3)))
        ref=m.ReferenceInvitation.objects.get()
        self.login("student2")
        self.act("references",ref.pk,"submit",403,statement="Someone else's invitation")
        self.login("faculty");self.act("references",ref.pk,"submit",statement="Confidential recommendation")
        self.login("applicant")
        detail=self.client.get("/api/v1/portal/admissions/")
        self.assertContains(detail,"Received");self.assertNotContains(detail,"Confidential recommendation")
        self.login("hr");self.assertContains(self.client.get("/api/v1/portal/admissions/"),"Confidential recommendation")
        m.Grant.objects.filter(user=reviewer,role="admissions_reviewer").delete()
        self.assertNotContains(self.client.get("/api/v1/portal/admissions/"),"Confidential recommendation")

    def test_reserved_seat_waits_until_release(self):
        section=m.Section.objects.get(kind="Lecture")
        student=m.Student.objects.get(user__username="student")
        reservation=m.SeatReservation.objects.create(section=section,programme=m.Programme.objects.get(level="PG"),seats=1,release_date=localdate()+timedelta(days=1))
        services.enrol(student.user,student,section.pk,"join")
        row=section.enrolment_set.get(student=student)
        self.assertEqual(row.status,"Waitlisted")
        reservation.release_date=localdate();reservation.save()
        second=m.Student.objects.get(user__username="student2")
        services.enrol(second.user,second,section.pk,"join")
        row.refresh_from_db();self.assertEqual(row.status,"Enrolled")
        self.assertEqual(m.Notice.objects.filter(recipient=student.user,title__contains="registration").count(),1)

    def test_expired_hold_and_copy_policy(self):
        item=m.Copy.objects.filter(loan__isnull=True).first()
        librarian=self.login("librarian");borrower=get_user_model().objects.get(username="student")
        other=get_user_model().objects.get(username="student2")
        m.CirculationRule.objects.create(copy=item,loan_days=4,max_renewals=0,hold_days=2)
        services.circulate(other,item.pk,other,"reserve")
        hold=m.Hold.objects.get(copy=item,borrower=other)
        self.assertEqual(hold.expires,localdate()+timedelta(days=2))
        hold.expires=localdate();hold.save()
        services.circulate(librarian,item.pk,borrower,"checkout")
        self.assertEqual(m.Loan.objects.get(copy=item).due,localdate()+timedelta(days=4))

    def test_cohort_import_preview_and_atomic_apply(self):
        reg=m.Registration.objects.select_related("student").first()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "cohorts.csv"
            valid = f"student_id,term_id,cohort,class_year\n{reg.student.institutional_id},{reg.term_id},Autumn,2\n"
            path.write_text(valid, encoding="utf-8")
            call_command("import_cohorts", str(path), stdout=StringIO())
            reg.refresh_from_db();self.assertEqual(reg.cohort,"")
            path.write_text(valid + "missing,1,Bad,2\n", encoding="utf-8")
            with self.assertRaises(CommandError):call_command("import_cohorts",str(path),apply=True,stdout=StringIO())
            reg.refresh_from_db();self.assertEqual(reg.cohort,"")
