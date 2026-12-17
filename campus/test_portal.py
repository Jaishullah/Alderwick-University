from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils.timezone import localdate
from . import models as m, services as s


class PortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed_demo")
            call_command("seed_phase2")

    def login(self,username):
        self.client.force_login(get_user_model().objects.get(username=username))

    def change(self,module,pk,op,expected=200,**values):
        response=self.client.post(f"/api/v1/portal/{module}/",{"id":pk,"operation":op,"values":values},content_type="application/json")
        self.assertEqual(response.status_code,expected,response.content)

    def rows(self,module):
        response=self.client.get(f"/api/v1/portal/{module}/")
        self.assertEqual(response.status_code,200,response.content)
        return response.json()["records"]

    def test_all_modules_load_for_each_demo_role(self):
        from .portal import MODULES
        for user in get_user_model().objects.all():
            self.client.force_login(user)
            for name in MODULES:
                with self.subTest(user=user.username,module=name): self.rows(name)

    def test_draft_to_enrolment_and_student_privacy(self):
        self.login("applicant")
        prog=m.Programme.objects.get(level="PG")
        self.change("admissions",0,"draft",name="Demo applicant",programme=prog.pk,term=m.Term.objects.first().pk)
        a=m.Application.objects.get(programme=prog)
        self.change("admissions",a.pk,"evidence",title="Statement",text="A private academic statement")
        self.change("admissions",a.pk,"submit")
        self.login("student2")
        self.assertNotIn("private academic statement",str(self.rows("admissions")))
        self.login("registrar")
        for op in ("review","offer"): self.change("admissions",a.pk,op)
        self.login("applicant"); self.change("admissions",a.pk,"accept")
        self.login("registrar")
        for op in ("clear", "onboard", "onboard"):
            self.change("admissions", a.pk, op)
        self.assertEqual(m.Student.objects.filter(user=a.applicant).count(),1)
        self.assertTrue(m.Registration.objects.filter(student__user=a.applicant).exists())
        self.assertTrue(self.rows("research")[0]["actions"])
        a.refresh_from_db()
        campus = prog.department.faculty.campus
        course = m.Course.objects.create(name="Graduate History fixture", code="HST-PILOT", credits=10, department=prog.department)
        section = m.Section.objects.create(name="History seminar", course=course, term=a.term, campus=campus,
            instructor=m.Staff.objects.get(user__username="faculty"), kind="Tutorial", capacity=3)
        curriculum = m.Curriculum.objects.create(programme=prog, version="History pilot", credits=10,
            attempt_policy="latest", entry_cohort="Pilot", effective_from=a.term.starts)
        assignment = m.CurriculumAssignment.objects.create(student=a.student, curriculum=curriculum, adviser=section.instructor)
        m.CurriculumRequirement.objects.create(curriculum=curriculum, course=course)
        self.login("applicant")
        self.change("enrolment", section.pk, "join", expected_status="Enrolled")
        enrolment = m.Enrolment.objects.get(student=a.student, section=section, status="Enrolled")
        self.change("requests", 0, "open", programme=prog.pk, category="Proof of enrolment", note="Please issue")
        certificate = m.ServiceRequest.objects.get(student=a.student, category="Proof of enrolment")
        m.Grant.objects.create(user=get_user_model().objects.get(username="head"), role="head", department=prog.department)
        self.login("head")
        self.change("requests", certificate.pk, "approve", note="Verified")
        self.login("faculty")
        self.change("assessments", enrolment.pk, "submit", mark="72")
        self.login("registrar")
        self.change("requests", certificate.pk, "approve", note="Approved for issuance")
        for operation in ("approve", "release"):
            self.change("assessments", enrolment.pk, operation)
        self.assertEqual(certificate.issuedrecord.snapshot["Student ID"], a.student.institutional_id)
        self.login("applicant")
        self.assertIn("Attempt", str(self.rows("degree")))
        self.change("degree", assignment.pk, "graduate")
        self.login("registrar")
        self.change("degree", assignment.pk, "award", decision="Checked the fictional journey")
        self.assertEqual(assignment.graduation.snapshot["Distinct credits applied"], 10)
        self.login("student2")
        self.assertNotIn(a.student.institutional_id, str(self.rows("requests")))

    def test_department_and_registrar_request_timeline(self):
        self.login("student")
        self.change("requests",0,"open",category="Transcript",programme=m.Programme.objects.get(level="UG").pk,note="For a scholarship.")
        r=m.ServiceRequest.objects.get()
        self.login("student2")
        self.assertNotIn("scholarship",str(self.rows("requests")))
        self.change("requests",r.pk,"approve",403,note="wrong account")
        self.login("head"); self.change("requests",r.pk,"approve",note="Record checked")
        self.login("registrar"); self.change("requests",r.pk,"approve",note="Approved for issuance")
        self.login("student"); self.assertIn("Approved for issuance",str(self.rows("requests")))
        self.assertEqual(r.requestdecision_set.count(),2)

    def test_refund_and_duplicate_payment(self):
        inv=m.Invoice.objects.first()
        self.login("student")
        self.change("finance",inv.pk,"pay",403,amount="20",reference="demo-501")
        self.login("finance")
        for _ in range(2): self.change("finance",inv.pk,"pay",amount="20",reference="demo-501")
        receipt=m.Payment.objects.get(reference="demo-501")
        before=s.balance(inv)
        for _ in range(2): self.change("finance",inv.pk,"refund",payment=receipt.pk,reference="RF501",amount="8.50",reason="Partial reversal")
        self.assertEqual(str(s.balance(inv)-before),"8.50")
        self.assertEqual(m.Refund.objects.filter(reference="RF501").count(),1)

    def test_transfer_scope_and_circulation(self):
        copy=m.Copy.objects.filter(branch__campus__name="North Campus",loan__isnull=True).first()
        target=m.Branch.objects.exclude(pk=copy.branch_id).first()
        self.login("librarian")
        self.change("library",copy.pk,"transfer",destination=target.pk)
        self.change("library",copy.pk,"checkout",403,borrower=get_user_model().objects.get(username="student").pk)
        self.change("library",copy.pk,"receive",403)
        self.login("administrator");self.change("library",copy.pk,"receive")
        copy.refresh_from_db()
        self.assertEqual(copy.branch,target)
        self.assertEqual(copy.copytransfer_set.filter(status="Received").count(),1)

    def test_failed_swap_retains_original(self):
        self.login("student2")
        student=m.Student.objects.get(user__username="student2")
        old=m.Section.objects.get(kind="Lab")
        full=m.Section.objects.get(kind="Lecture")
        s.enrol(student.user,student,old.pk,"join")
        self.change("enrolment",full.pk,"swap",400,source=old.pk)
        self.assertTrue(m.Enrolment.objects.filter(student=student,section=old,status="Enrolled").exists())

    def test_grade_release_correction_and_progress(self):
        student=m.Student.objects.get(user__username="student")
        e=m.Enrolment.objects.filter(student=student,status="Enrolled",result__isnull=True).first()
        self.login("faculty");self.change("assessments",e.pk,"submit",mark="72")
        self.login("student")
        self.assertNotIn(e.pk,[r["id"] for r in self.rows("assessments")])
        self.login("registrar")
        for op in ("approve","release"): self.change("assessments",e.pk,op)
        self.change("assessments",e.pk,"correct",mark="74",reason="Moderated")
        self.login("student"); self.assertIn("Moderated",str(self.rows("assessments")))
        self.assertIn("Completed",str(self.rows("degree")))

    def test_leave_is_private(self):
        self.login("faculty")
        self.change("leave",0,"open",starts=str(localdate()),ends=str(localdate()),reason="Private reason")
        request=m.StaffLeave.objects.get()
        self.login("head");self.assertNotIn("Private reason",str(self.rows("leave")))
        self.login("hr");self.change("leave",request.pk,"approve")
        self.login("faculty"); self.assertIn("Approved",str(self.rows("leave")))

    def test_private_attachment_and_download(self):
        import base64
        self.login("applicant")
        app=m.Application.objects.get(applicant__username="applicant")
        self.change("admissions",app.pk,"upload",filename="statement.txt",file=base64.b64encode(b"Sample statement").decode())
        doc=m.ApplicationFile.objects.get()
        url=f"/api/v1/application-files/{doc.pk}/"
        self.assertEqual(self.client.get(url).content,b"Sample statement")
        self.change("admissions",app.pk,"upload",400,filename="wrong.pdf",file="YWJj")
        self.login("student2")
        self.assertEqual(self.client.get(url).status_code,404)
        self.change("admissions",app.pk,"read_file",403,file_id=doc.pk)
        self.login("registrar")
        self.assertEqual(self.client.get(url).content,b"Sample statement")

    def test_issued_transcript_keeps_original_mark(self):
        self.login("student")
        student=m.Student.objects.get(user__username="student")
        e=student.enrolment_set.filter(status="Enrolled",result__isnull=True).first()
        grade=m.Result.objects.create(enrolment=e,mark=62,status="Released")
        self.change("requests",0,"open",programme=m.Programme.objects.get(level="UG").pk,category="Transcript",note="Please issue")
        r=m.ServiceRequest.objects.get()
        self.login("head");self.change("requests",r.pk,"approve",note="Checked")
        self.login("registrar");self.change("requests",r.pk,"approve",note="Issued")
        self.change("assessments",e.pk,"correct",mark="65",reason="Moderated")
        grade.refresh_from_db()
        self.assertEqual(grade.mark,65)
        self.assertIn("62%",str(r.issuedrecord.snapshot))

    def test_fully_settled_payment_and_refund_retries(self):
        self.login("finance")
        invoice=m.Invoice.objects.first()
        amount=str(s.balance(invoice))
        for _ in range(2):
            self.change("finance",invoice.pk,"pay",amount=amount,reference="complete-payment")
        payment=m.Payment.objects.get(reference="complete-payment")
        for _ in range(2):
            self.change("finance",invoice.pk,"refund",amount=amount,payment=payment.pk,reference="complete-refund",reason="Reverse payment")
        self.assertEqual(str(s.balance(invoice)),amount)
        self.assertEqual(payment.refund_set.count(),1)

    def test_exam_schedule_and_personal_entry(self):
        from datetime import timedelta
        from django.utils.timezone import now
        enrol=m.Enrolment.objects.filter(student__user__username="student",status="Enrolled").first()
        section=enrol.section
        room=m.Room.objects.filter(campus=section.campus).first()
        start=now()+timedelta(days=20)
        fields={"section":section.pk,"room":room.pk,"starts":start.isoformat(),"ends":(start+timedelta(hours=2)).isoformat()}
        self.login("registrar");self.change("exams",0,"schedule",**fields)
        self.change("exams",0,"schedule",400,**fields)
        exam=m.ExamSession.objects.get()
        self.login("student");self.change("exams",exam.pk,"enter")
        self.assertIn("Registered",str(self.rows("exams")))
        self.login("finance");self.assertEqual(self.rows("exams"),[])
