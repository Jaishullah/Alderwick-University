from django.core.management import call_command
from django.test import Client, TestCase, override_settings


class FlutterAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed_demo", verbosity=0)

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    def csrf(self):
        return self.client.get("/api/v1/csrf/").json()["csrf_token"]

    def sign_in(self, username, token, password="Alderwick-Demo-2026"):
        return self.client.post("/api/v1/sign-in/", {"username": username, "password": password},
                                content_type="application/json", HTTP_X_CSRFTOKEN=token)

    def test_csrf_and_invalid_credentials(self):
        self.assertEqual(self.sign_in("registrar", "").status_code, 403)
        self.assertEqual(self.sign_in("registrar", self.csrf(), "wrong").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 403)

    def test_roles_dashboard_session_resume_and_sign_out(self):
        for username, metric, value in [("registrar", "Sections in your scope", 2),
                                        ("student", "Active term registrations", 1)]:
            with self.subTest(role=username):
                login = self.sign_in(username, self.csrf())
                self.assertEqual(login.status_code, 200)
                resumed = Client(enforce_csrf_checks=True)
                resumed.cookies.update(self.client.cookies)
                profile = resumed.get("/api/v1/me/").json()
                metrics = resumed.get("/api/v1/dashboard/").json()["metrics"]
                self.assertIn(username, profile["roles"])
                workspace = resumed.get("/api/v1/workspace/")
                self.assertEqual(workspace.json(), {"profile": profile, "metrics": metrics})
                self.assertIn("no-store", workspace.headers["Cache-Control"])
                counts = {metric["label"]: metric["value"] for metric in metrics}
                self.assertEqual(counts[metric], value)
                if username == "student":
                    self.assertNotIn("Unique enrolled students", counts)
                    self.assertEqual(counts["Applications you can view"], 0)
                self.assertEqual(self.client.post("/api/v1/sign-out/").status_code, 403)
                self.assertEqual(self.client.post("/api/v1/sign-out/", HTTP_X_CSRFTOKEN=login.json()["csrf_token"]).status_code, 204)
                self.assertEqual(resumed.get("/api/v1/dashboard/").status_code, 403)
                expired = resumed.get("/api/v1/workspace/")
                self.assertEqual(expired.status_code, 403)
                self.assertEqual(expired.json()["code"], "session_expired")

    def test_mobile_modules_and_roster_scope(self):
        from .models import Section
        section=Section.objects.first()
        for username,expected in [("registrar",200),("security",404),("student",404)]:
            self.sign_in(username,self.csrf())
            self.assertTrue(self.client.get("/api/v1/directory/").json()["people"])
            self.assertEqual(self.client.get("/api/v1/reports/").status_code,200)
            self.assertEqual(self.client.get(f"/api/v1/sections/{section.pk}/roster/").status_code,expected)
            self.client.logout()
