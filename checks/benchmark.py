"""Run via manage.py shell only on a disposable, fully seeded PostgreSQL copy."""
import math
import os
import platform
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from time import perf_counter

from django.contrib.auth import get_user_model
from django.db import connection, connections, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from campus import models as m
from campus import services

if os.getenv("ALDERWICK_DISPOSABLE_BENCHMARK") != "1" or connection.vendor != "postgresql":
    raise RuntimeError("Requires a disposable PostgreSQL demo database and ALDERWICK_DISPOSABLE_BENCHMARK=1.")
with transaction.atomic():
    base=m.Section.objects.get(kind="Lecture")
    users=get_user_model().objects.bulk_create([get_user_model()(username=f"load-{i}",password="!") for i in range(1000)])
    students=m.Student.objects.bulk_create([m.Student(user=u,name=f"Test {i}",institutional_id=f"LOAD-{i}") for i,u in enumerate(users)])
    sections=m.Section.objects.bulk_create([m.Section(name=f"Load lab {i}",term=base.term,course=base.course,
        instructor=base.instructor,kind="Lab",campus=base.campus,capacity=1000) for i in range(100)])
    # A common large section provides a 1000-row export. Other sections overlap.
    m.Enrolment.objects.bulk_create([m.Enrolment(student=s,section=sections[0],status="Enrolled") for s in students]+[
        m.Enrolment(student=s,section=sections[1+i%99],status="Enrolled") for i,s in enumerate(students)])
    cohort=m.Programme.objects.get(name="BSc Computer Science")
    m.Affiliation.objects.bulk_create([m.Affiliation(student=s,programme=cohort,starts=base.term.starts) for s in students])
    m.Registration.objects.bulk_create([m.Registration(student=s,term=base.term,active=True) for s in students])
    target=m.Section.objects.create(name="Registration opening",capacity=10,course=base.course,
        instructor=base.instructor,kind="Lab",campus=base.campus,term=base.term)

actions = ("register", "report", "export", "sign-in", "scoped-read")
demo_password = os.environ["ALDERWICK_DEMO_PASSWORD"]


def run(i):
    client=Client(HTTP_HOST="localhost")
    try:
        action = actions[i % len(actions)]
        if action != "sign-in":
            user = users[i] if action in ("register", "scoped-read") else get_user_model().objects.get(username="registrar")
            client.force_login(user)
        start=perf_counter()
        with CaptureQueriesContext(connection) as queries:
            if action=="register":
                response=client.post("/api/v1/portal/enrolment/",{"id":target.pk,"operation":"join","values":{}},content_type="application/json")
            elif action=="report":
                response=client.get("/api/v1/reports/")
            elif action == "export":
                response=client.get(f"/reports/section/{sections[0].pk}/?csv=1")
                assert len(response.content.splitlines())==1001
            elif action == "sign-in":
                response = client.post("/api/v1/sign-in/", {"username": "student2", "password": demo_password},
                                       content_type="application/json")
            else:
                response = client.get("/api/v1/portal/enrolment/", {"q": "Load lab", "page": 2})
                assert len(response.json()["records"]) == 25
        return action,round((perf_counter()-start)*1000,1),len(queries),response.status_code
    finally:
        connections.close_all()
with ThreadPoolExecutor(max_workers=4) as pool:
    rows = list(pool.map(run, range(100)))
print(platform.machine(), "logical CPUs visible", os.cpu_count(), "four workers, 100 requests, 1000 fictional added students, 101 sections, 2000 preloaded enrolments")
for action in actions:
    group=[r for r in rows if r[0]==action]
    times=sorted(r[1] for r in group)
    print(action, "n", len(group), "p50 ms", median(times), "p95 ms", times[math.ceil(len(times)*.95)-1],
          "p99 ms", times[math.ceil(len(times)*.99)-1], "queries min/max", min(r[2] for r in group),
          max(r[2] for r in group), "errors", sum(r[3] != 200 for r in group))
assert target.enrolment_set.filter(status="Enrolled").count()==10
assert target.enrolment_set.filter(status="Waitlisted").count()==10
assert all(row[3] == 200 for row in rows)
