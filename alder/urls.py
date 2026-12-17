from campus.health import health
from django.contrib import admin
from django.urls import include,path
from campus import views as v
from campus.flutter_web import flutter_web

from campus.external_references import submit as submit_external_reference

urlpatterns = [
    path("reference/", submit_external_reference),
    path("health/ready/", health),
    path("app/", flutter_web), path("app/<path:asset>", flutter_web),
    path("api/v1/", include("campus.api")),
    path("admin/",admin.site.urls),path("accounts/",include("django.contrib.auth.urls")),
    path("",v.home,name="home"),path("staff/",v.staff,name="staff"),
    path("reports/",v.reports,name="reports"),path("reports/section/<int:pk>/",v.roster,name="roster"),
    path("admissions/",v.admissions,name="admissions"),path("admissions/apply/",v.apply),
    path("admissions/<int:pk>/",v.admission_action),path("sections/",v.sections,name="sections"),
    path("sections/<int:pk>/",v.section_action),path("library/",v.library,name="library"),
    path("library/<int:pk>/",v.library_action),
    path("results/",v.results,name="results"),path("results/<int:pk>/",v.result_action),
    path("finance/",v.finance,name="finance"),path("finance/<int:pk>/",v.finance_action),
    path("calendar/",v.calendar,name="calendar"),path("duties/",v.duties,name="duties"),
]
