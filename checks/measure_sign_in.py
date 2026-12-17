"""Measure Chrome sign-in against an isolated, seeded release fixture."""

import argparse
import json
import os
from math import ceil
from statistics import median
from time import perf_counter
from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError, sync_playwright

from browser_sessions import enable_semantics, enter_credentials


def summarize(values):
    values = sorted(values)
    if not values:
        return {}
    return {
        "n": len(values),
        "p50_ms": round(median(values), 1),
        "p95_ms": values[ceil(0.95 * len(values)) - 1],
        "p99_ms": values[ceil(0.99 * len(values)) - 1],
    }


def measure(browser, origin, width, expected, run):
    page = browser.new_page(viewport={"width": width, "height": 850})
    responses = []
    transport_failures = []

    def log_response(response):
        path = urlsplit(response.url).path
        if path.startswith("/api/v1/"):
            responses.append((path, response.status))

    def log_failed_request(request):
        path = urlsplit(request.url).path
        if path.startswith("/api/v1/"):
            transport_failures.append((path, request.failure))

    try:
        page.goto(f"{origin}/app/", wait_until="commit")
        enable_semantics(page)
        enter_credentials(page, "student2")
        page.evaluate("performance.clearResourceTimings()")
        page.on("response", log_response)
        page.on("requestfailed", log_failed_request)
        started = perf_counter()
        page.keyboard.press("Enter")
        outcome = "ready"
        try:
            page.get_by_role("button", name="Sign out").wait_for(timeout=60_000)
        except TimeoutError:
            outcome = "workspace_not_ready"
        elapsed = (perf_counter() - started) * 1000
        resources = page.evaluate("""() => performance.getEntriesByType('resource').flatMap(entry => {
            const path = new URL(entry.name).pathname;
            return path.startsWith('/api/v1/') ? [[path, entry.duration]] : [];
        })""")
        timings = {path.strip("/").split("/")[-1]: round(ms, 1) for path, ms in resources}
        if outcome == "ready" and not expected <= timings.keys():
            outcome = "missing_expected_requests"
        return {
            "run": run,
            "outcome": outcome,
            "journey_ms": round(elapsed, 1),
            "requests_ms": timings,
            "http_statuses": responses,
            "transport_failures": transport_failures,
        }
    finally:
        page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--combined-workspace", action="store_true",
                        help="Expect the combined workspace endpoint after sign-in.")
    args = parser.parse_args()
    if urlsplit(args.origin).hostname not in ("127.0.0.1", "localhost"):
        parser.error("Use a disposable local pilot.")
    if args.runs < 1:
        parser.error("Use at least one run.")
    expected = {"csrf", "sign-in", "workspace"} if args.combined_workspace else {
        "csrf", "sign-in", "me", "dashboard",
    }
    samples = []
    with sync_playwright() as playwright:
        with playwright.chromium.launch(executable_path=os.getenv("ALDERWICK_TEST_CHROME") or None) as browser:
            print(json.dumps({"chrome": browser.version, "viewport_css_px": args.width}), flush=True)
            for run in range(1, args.runs + 1):
                sample = measure(browser, args.origin.rstrip("/"), args.width, expected, run)
                samples.append(sample)
                print(json.dumps(sample), flush=True)
    successful = [sample for sample in samples if sample["outcome"] == "ready"]
    statuses = [status for sample in samples for _, status in sample["http_statuses"]]
    summary = {
        "client_journey": summarize([sample["journey_ms"] for sample in successful]),
        "resource_timings": {name: summarize([sample["requests_ms"][name] for sample in successful])
                             for name in sorted(expected)},
        "http_responses": len(statuses),
        "http_errors": sum(status >= 400 for status in statuses),
        "transport_errors": sum(len(sample["transport_failures"]) for sample in samples),
        "client_errors": len(samples) - len(successful),
    }
    print(json.dumps(summary, indent=2), flush=True)
    return int(any(summary[key] for key in ("http_errors", "transport_errors", "client_errors")))


if __name__ == "__main__":
    raise SystemExit(main())
