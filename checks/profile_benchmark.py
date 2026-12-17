"""Time the default password check while running the unchanged fictional workload."""

from functools import wraps
from math import ceil
from pathlib import Path
from runpy import run_path
from statistics import median
from time import perf_counter, thread_time
from unittest.mock import patch

from django.contrib.auth.hashers import PBKDF2PasswordHasher, get_hasher
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import Resolver404, resolve


def timelog(label, measurements):
    values = sorted(measurements)
    print(
        label, "n", len(values),
        "p50 ms", round(median(values), 2),
        "p95 ms", round(values[ceil(len(values) * .95) - 1], 2),
        "p99 ms", round(values[ceil(len(values) * .99) - 1], 2),
    )


hasher = get_hasher()
if type(hasher) is not PBKDF2PasswordHasher:
    raise RuntimeError("Use the unmodified default Django PBKDF2 hasher.")

print("Default password hash", hasher.algorithm, "iterations", hasher.iterations, flush=True)
base_verify = PBKDF2PasswordHasher.verify
checks = []


@wraps(base_verify)
def timed_verify(self, password, encoded):
    wall_start, cpu_start = perf_counter(), thread_time()
    try:
        return base_verify(self, password, encoded)
    finally:
        checks.append(((perf_counter() - wall_start) * 1000, (thread_time() - cpu_start) * 1000))


with patch.object(PBKDF2PasswordHasher, "verify", timed_verify):
    result = run_path(str(Path("checks/benchmark.py")), run_name="alderwick_benchmark")

assert len(checks) == 20, "Expected one password verification per benchmark sign-in"
timelog("Password verification wall time", [wall for wall, _ in checks])
timelog("Password verification thread CPU time", [cpu for _, cpu in checks])
print("Normal hashing and ten enrolled/ten waitlisted invariant verified.")


def inspect_queries(label, client, paths):
    with CaptureQueriesContext(connection) as captured:
        for path in paths:
            response = client.get(path)
            assert response.status_code == 200, f"Unexpected {label} HTTP status {response.status_code}"
    grant_queries = sum('"campus_grant"' in query["sql"] for query in captured.captured_queries)
    print(label, "queries", len(captured), "queries touching the grant table", grant_queries)


student = Client(HTTP_HOST="localhost")
assert student.login(username="student2", password=result["demo_password"])
inspect_queries("Registration page probe", student, ("/api/v1/portal/enrolment/?q=Load+lab&page=2",))
inspect_queries("Legacy workspace request pair", student, ("/api/v1/me/", "/api/v1/dashboard/"))
try:
    resolve("/api/v1/workspace/")
except Resolver404:
    pass
else:
    inspect_queries("Combined workspace request", student, ("/api/v1/workspace/",))
