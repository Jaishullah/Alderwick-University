from urllib.parse import urlencode

from django.apps import apps
from django.contrib import admin
from django import forms
from django.db.models import Count
from django.urls import reverse
from django.utils.html import format_html

from . import models as m

admin.site.site_header = "Alderwick University"
admin.site.site_title = "Alderwick University Admin"
admin.site.index_title = "Campus administration"
admin.site.site_url = "/app/"

class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

class SectionCapacityForm(forms.ModelForm):
    def clean_capacity(self):
        capacity = self.cleaned_data["capacity"]
        if self.instance.pk:
            section = m.Section.objects.select_for_update().get(pk=self.instance.pk)
            enrolled = section.enrolment_set.filter(status="Enrolled").count()
            if capacity < enrolled:
                raise forms.ValidationError(f"Capacity cannot be lower than the {enrolled} enrolled students.")
        return capacity


class SectionAdmin(admin.ModelAdmin):
    form = SectionCapacityForm
    list_display = ("name", "course", "campus", "term", "instructor", "capacity")
    search_fields = ("name", "course__name", "course__code")
    list_filter = ("term", "campus", "kind")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.enrolment_set.exists():
            return ("course","campus","term")
        return ()


class CourseAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "department", "credits", "section_count")
    search_fields = ("name", "code")
    list_filter = ("department",)
    readonly_fields = ("registration_sections",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(offering_count=Count("section"))

    @admin.display(description="Sections", ordering="offering_count")
    def section_count(self, course):
        return course.offering_count

    @admin.display(description="Course registration")
    def registration_sections(self, course):
        if not course.pk:
            return "Save the course first to add a section for a term."
        section_list = reverse("admin:campus_section_changelist")
        section_add = reverse("admin:campus_section_add")
        existing = urlencode({"course__id__exact": course.pk})
        initial = urlencode({"course": course.pk, "campus": course.department.faculty.campus_id})
        return format_html(
            'Students find this course through its sections. '
            '<a href="{}?{}">View sections</a> or <a href="{}?{}">add a section</a>.',
            section_list, existing, section_add, initial,
        )


admin.site.register(m.Course, CourseAdmin)
for model in apps.get_app_config("campus").get_models():
    if model is m.Course:
        continue
    restricted = (m.ExternalReference,m.ReferenceDelivery,m.ReferenceInvitation,m.ApplicationReviewer,m.Graduation,m.CreditRecognition,m.LedgerAdjustment,m.Instalment,m.ThesisAttempt,m.CampusCase,m.OfferCondition,m.RefundReview,m.Audit,m.Application,m.Enrolment,m.Loan,m.Hold,m.Result,m.Payment,m.ApplicationFile,m.IssuedRecord,m.Refund,m.CopyTransfer,m.GradeRevision,m.RequestDecision,m.Notice,m.ApplicationEvidence,m.ResearchReview,m.StaffLeave,m.ServiceRequest)
    admin.site.register(model, ReadOnly if model in (*restricted, m.RegistrationOperation) else SectionAdmin if model == m.Section else admin.ModelAdmin)
