from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from . import models as m


@override_settings(DEBUG=True)
class RegistrationPagingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo")
        cls.template = m.Section.objects.get(kind="Lecture")
        cls.other_campus = m.Campus.objects.create(name="Restricted campus")
        cls.other_term = m.Term.objects.create(
            name="Previous term", academic_year="2024/25", starts=cls.template.term.starts,
            ends=cls.template.term.ends, registration_opens=cls.template.term.registration_opens,
            registration_closes=cls.template.term.registration_closes,
        )
        fields = dict(course=cls.template.course, instructor=cls.template.instructor, capacity=12, kind="Lab")
        cls.visible = m.Section.objects.bulk_create([
            m.Section(name="Paging Studio", term=cls.template.term, campus=cls.template.campus, **fields)
            for _ in range(61)
        ])
        m.Section.objects.create(name="Paging Studio", term=cls.other_term, campus=cls.template.campus, **fields)
        m.Section.objects.create(name="Paging Studio", term=cls.template.term, campus=cls.other_campus, **fields)

    def setUp(self):
        self.client.force_login(get_user_model().objects.get(username="student"))

    def fetch(self, **parameters):
        return self.client.get("/api/v1/portal/enrolment/", parameters)

    def test_scoped_search_has_stable_order_and_page_metadata(self):
        filters = {"q": "  paging studio ", "campus": self.template.campus_id, "term": self.template.term_id}
        pages = [self.fetch(page=page, **filters).json() for page in (1, 2, 3)]
        self.assertEqual([row["id"] for page in pages for row in page["records"]], [row.pk for row in self.visible])
        self.assertEqual([len(page["records"]) for page in pages], [25, 25, 11])
        self.assertEqual([page["has_next"] for page in pages], [True, True, False])
        self.assertEqual([page["has_previous"] for page in pages], [False, True, True])
        self.assertEqual([page["page_size"] for page in pages], [25, 25, 25])
        self.assertEqual([page["page"] for page in pages], [1, 2, 3])
        self.assertEqual(pages[0], self.fetch(page=1, **filters).json())
        self.assertEqual(pages[0]["filters"]["campuses"], [
            {"id": str(self.template.campus_id), "label": self.template.campus.name},
        ])
        self.assertIn({"id": str(self.other_term.pk), "label": self.other_term.name}, pages[0]["filters"]["terms"])
        self.assertEqual(self.fetch(page=1, campus=self.other_campus.pk, q="Paging Studio").json()["records"], [])
        self.assertFalse(any(row["can_view_roster"] for row in pages[0]["records"]))
        self.client.force_login(get_user_model().objects.get(username="registrar"))
        self.assertTrue(all(row["can_view_roster"] for row in self.fetch(page=1, **filters).json()["records"]))

    def test_invalid_filters_are_rejected_and_legacy_get_remains_unpaged(self):
        self.assertEqual(self.fetch(page="2.5").status_code, 400)
        self.assertEqual(self.fetch(page=1, campus="none").status_code, 400)
        self.assertEqual(self.fetch(page=1, term=0).status_code, 400)
        legacy = self.fetch(q="Paging Studio").json()
        self.assertEqual(set(legacy), {"records"})
        self.assertEqual(len(legacy["records"]), 62)
