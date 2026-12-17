from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase,override_settings
from django.utils.timezone import localdate
from . import models as m

class PhaseTwoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed_demo")
            call_command("seed_phase2")
    def login(self,name):
        self.client.force_login(get_user_model().objects.get(username=name))
    def change(self,**fields):
        return self.client.post("/api/v1/personnel/change/",fields,content_type="application/json")

    def test_end_only_one_appointment_and_restrict_history(self):
        self.login("hr")
        head=m.Staff.objects.get(user__username="head")
        row=head.appointment_set.get(title="Head of Department")
        self.assertEqual(self.change(operation="end",person=head.pk,appointment=row.pk,date=str(row.starts)).status_code,200)
        people=self.client.get("/api/v1/directory/").json()["people"]
        self.assertEqual([a["title"] for p in people if p["id"]==head.pk for a in p["appointments"]],["Professor"])
        history=self.client.get("/api/v1/directory/?history=1").json()["people"]
        self.assertEqual(len(next(p for p in history if p["id"]==head.pk)["appointments"]),2)
        self.login("security")
        self.assertEqual(self.client.get("/api/v1/directory/?history=1").status_code,403)
        self.assertEqual(self.change(operation="end").status_code,403)

    def test_cycle_and_expertise(self):
        self.login("hr")
        head=m.Staff.objects.get(user__username="head")
        faculty=m.Staff.objects.get(user__username="faculty")
        res=self.change(operation="assign",person=head.pk,title="Visiting professor",starts=str(localdate()),supervisor=faculty.pk)
        self.assertEqual(res.status_code,400)
        self.login("head")
        person=next(p for p in self.client.get("/api/v1/directory/").json()["people"] if p["id"]==faculty.pk)
        self.assertIn("AI",person["research"])
        self.assertIn("Data Structures",person["teaching"])
        self.assertFalse(person["available"])

    def test_counts_and_scope(self):
        self.login("registrar")
        report=self.client.get("/api/v1/reports/").json()
        self.assertEqual((report["total"],report["unique"]),(4,1))
        self.assertEqual(sum(s["enrolled"] for s in report["sections"]),3)
        self.login("head")
        for row in report["sections"]:
            code=200 if row["department"]=="Computer Science" else 404
            self.assertEqual(self.client.get(f"/api/v1/sections/{row['id']}/roster/").status_code,code)
            self.assertEqual(self.client.get(f"/reports/section/{row['id']}/?csv=1").status_code,code)
