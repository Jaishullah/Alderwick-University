import csv
from datetime import timedelta
from io import StringIO
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase,override_settings
from django.utils.timezone import now,localdate
from . import models as m,services


class InstitutionalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed_demo")
            call_command("seed_phase2")

    def login(self,name):
        user=get_user_model().objects.get(username=name)
        self.client.force_login(user)
        return user

    def act(self,module,pk,op,code=200,**fields):
        response=self.client.post(f"/api/v1/portal/{module}/",{"id":pk,"operation":op,"values":fields},content_type="application/json")
        self.assertEqual(response.status_code,code,response.content)

    def test_paginated_library_is_stable_and_searches_barcode(self):
        self.login("student")
        item=m.Copy.objects.first()
        for n in range(31):
            m.Copy.objects.create(book=item.book,branch=item.branch,barcode=f"SEARCH-{n:03}",shelf="D")
        url="/api/v1/portal/library/?q=SEARCH-&page="
        a=self.client.get(url+"1").json();b=self.client.get(url+"2").json()
        self.assertTrue(a["has_next"]);self.assertFalse(b["has_next"])
        self.assertEqual(len({r["id"] for r in a["records"]+b["records"]}),31)

    def test_partner_aggregate_without_roster(self):
        user=self.login("head")
        section=m.Section.objects.get(kind="Lecture")
        partner=section.partners.get()
        m.Grant.objects.filter(user=user).update(department=partner)
        response=self.client.get("/api/v1/reports/").json()
        self.assertEqual(response["total"],1)
        self.assertEqual(response["sections"],[])
        metric=response["department_metrics"][0]
        self.assertEqual(metric["Students taught"],1)
        csv_rows=list(csv.DictReader(StringIO(self.client.get("/api/v1/reports/?export=csv").content.decode())))
        self.assertEqual(csv_rows[0]["Students taught"],str(metric["Students taught"]))
        self.assertEqual(self.client.get(f"/reports/section/{section.pk}/?csv=1").status_code,404)

    @override_settings(INDEPENDENT_REFUNDS=True)
    def test_independent_finance_approval(self):
        self.login("finance")
        inv=m.Invoice.objects.get()
        self.act("finance",inv.pk,"pay",reference="payment",amount="40")
        pay=inv.payment_set.get(reference="payment")
        fields=dict(payment=pay.pk,amount="10",reference="refund",reason="Duplicate charge")
        self.act("finance",inv.pk,"refund",403,**fields)
        self.act("finance",inv.pk,"propose",**fields)
        req=m.RefundReview.objects.get()
        self.act("finance",inv.pk,"authorize",403,review=req.pk)
        self.login("administrator");self.act("finance",inv.pk,"authorize",review=req.pk)
        self.assertEqual(m.Refund.objects.get().amount,10)

    def test_specialist_case_private_to_team(self):
        self.login("student")
        prog=m.Programme.objects.get(level="UG")
        self.act("campus-services",0,"open",programme=prog.pk,team="accessibility",description="Demo accommodation")
        case=m.CampusCase.objects.get()
        officer=self.login("head")
        self.act("campus-services",case.pk,"resolve",403,outcome="Denied")
        self.assertNotContains(self.client.get("/api/v1/portal/campus-services/"),"Demo accommodation")
        m.Grant.objects.create(user=officer,role="accessibility",department=prog.department)
        self.act("campus-services",case.pk,"resolve",outcome="Arrangements confirmed")
        self.login("student")
        self.assertContains(self.client.get("/api/v1/portal/campus-services/"),"Arrangements confirmed")

    def test_conditions_block_onboarding_until_verified(self):
        registrar=self.login("registrar")
        app=m.Application.objects.get()
        app.status="In review";app.save()
        self.act("admissions",app.pk,"condition",name="Final qualification",deadline=str(localdate()))
        self.act("admissions",app.pk,"offer")
        self.login("applicant");self.act("admissions",app.pk,"accept")
        self.login("registrar");self.act("admissions",app.pk,"clear",400)
        cond=app.offercondition_set.get()
        self.act("admissions",app.pk,"verify",condition=cond.pk)
        self.act("admissions",app.pk,"clear");self.act("admissions",app.pk,"onboard")
        self.assertEqual(m.Student.objects.filter(user=app.applicant).count(),1)

    def test_examiner_private_review_and_viva(self):
        student=m.Student.objects.get(user__username="student")
        programme=m.Programme.objects.get(level="PG")
        m.Affiliation.objects.create(student=student,programme=programme,starts=localdate())
        supervisor=m.Staff.objects.get(user__username="faculty")
        supervisor.available=True;supervisor.save(update_fields=["available"])
        examiner=m.Staff.objects.get(user__username="head")
        self.login("registrar");self.act("research",0,"assign",student=student.pk,supervisor=supervisor.pk,topic="Research demo")
        r=m.ResearchReview.objects.get()
        self.login("student");self.act("research",r.pk,"submit",evaluation="Checkpoint")
        self.login("faculty");self.act("research",r.pk,"release",feedback="Continue")
        self.login("student");self.act("research",r.pk,"thesis",manuscript="Fictional repository reference 210")
        self.login("faculty");self.act("research",r.pk,"recommend",recommendation="Ready")
        self.login("registrar");self.act("research",r.pk,"examiner",examiner=examiner.pk)
        self.login("head");self.act("research",r.pk,"examine",review="Confidential examiner notes")
        self.login("student");self.assertNotContains(self.client.get("/api/v1/portal/research/"),"Confidential examiner notes")
        self.login("registrar");self.act("research",r.pk,"viva",when=(now()+timedelta(days=2)).isoformat())
        m.ThesisAttempt.objects.filter(review=r).update(viva=now()-timedelta(minutes=1))
        self.login("head");self.act("research",r.pk,"outcome",decision="Passed",feedback="Final public feedback")
        self.login("student");self.assertContains(self.client.get("/api/v1/portal/research/"),"Final public feedback")

    def test_quarantined_binary_access(self):
        import base64
        from unittest.mock import patch
        from subprocess import CompletedProcess
        self.login("applicant")
        app=m.Application.objects.get()
        doc_bytes=b"%PDF-1.4\nFictional document for quarantine testing"
        self.act("admissions",app.pk,"upload",filename="example.pdf",file=base64.b64encode(doc_bytes).decode())
        doc=m.ApplicationFile.objects.get()
        url=f"/api/v1/application-files/{doc.pk}/"
        self.assertEqual(self.client.get(url).status_code,404)
        self.act("admissions",app.pk,"read_file",403,file_id=doc.pk)
        with patch("campus.management.commands.scan_attachments.subprocess.run",return_value=CompletedProcess([],0)):
            call_command("scan_attachments")
        self.assertEqual(self.client.get(url).content,doc_bytes)
        self.login("student2");self.assertEqual(self.client.get(url).status_code,404)

    def test_expertise_approval_and_linked_position(self):
        self.login("hr")
        prof=m.Staff.objects.get(user__username="faculty")
        head=m.Staff.objects.get(user__username="head")
        position=head.appointment_set.get(title="Head of Department")
        self.act("expertise",0,"approve",person=prof.pk,category="Teaching",subject="Algorithms",capacity="0",**{"from":"2026-01-01","to":"2027-01-01"})
        response=self.client.post("/api/v1/personnel/change/",{"operation":"assign","person":prof.pk,"starts":str(localdate()),"title":"Research coordinator","supervisor":head.pk,"supervisor_position":position.pk},content_type="application/json")
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(prof.appointment_set.get(title="Research coordinator").supervisor_position_id,position.pk)
        self.login("student")
        self.act("expertise",0,"approve",403,person=prof.pk)

    def test_historical_group_filters_roster_csv_and_metrics(self):
        self.login("registrar")
        m.Registration.objects.filter(student__user__username="student").update(cohort="2025-entry",class_year=2)
        section=m.Section.objects.get(kind="Lecture")
        group="?cohort=2025-entry&class_year=2"
        report=self.client.get("/api/v1/reports/"+group).json()
        self.assertEqual(report["unique"],1)
        self.assertEqual(self.client.get(f"/api/v1/sections/{section.pk}/roster/"+group).json()["rows"][0]["student__name"],"Maya Chen")
        wrong=self.client.get("/api/v1/reports/?cohort=absent").json()
        self.assertEqual(wrong["unique"],0)
        self.assertEqual(next(x for x in wrong["sections"] if x["id"]==section.pk)["seats"],0)
        csvrows=list(csv.reader(StringIO(self.client.get(f"/reports/section/{section.pk}/?csv=1&cohort=absent").content.decode())))
        self.assertEqual(len(csvrows),1)

    def test_ledger_funding_and_instalments(self):
        self.login("finance")
        inv=m.Invoice.objects.get()
        before=services.balance(inv)
        for _ in range(2):
            self.act("finance",inv.pk,"adjust",kind="Scholarship",amount="100",reference="DEMO-AWARD",reason="Merit award")
        self.assertEqual(services.balance(inv),before-100)
        self.act("finance",inv.pk,"instalment",amount="80",due=str(localdate()))
        self.assertEqual(services.balance(inv),before-100)
        self.login("student")
        self.assertContains(self.client.get("/api/v1/portal/finance/"),"Merit award")
        self.act("finance",inv.pk,"adjust",403,kind="Scholarship",amount="1",reference="X",reason="Forbidden")

    def test_degree_audit_and_confirmed_award(self):
        a=m.CurriculumAssignment.objects.get(student__user__username="student")
        a.curriculum.credits=15;a.curriculum.ceremony="Winter graduation";a.curriculum.save()
        self.login("student");self.act("degree",a.pk,"graduate")
        self.login("registrar");self.act("degree",a.pk,"award",403,decision="Premature")
        course=a.curriculum.curriculumrequirement_set.first().course
        self.act("degree",a.pk,"recognise",kind="Transfer credit",course=course.pk,reason="Approved equivalent")
        self.act("degree",a.pk,"award",decision="Award confirmed after review")
        self.login("student");self.act("degree",a.pk,"book")
        self.assertEqual(a.graduation.ceremony,"Winter graduation")
        self.assertEqual(a.graduation.snapshot["Distinct credits applied"],15)
