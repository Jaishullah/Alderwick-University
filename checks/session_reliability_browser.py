"""Verify session expiry and registration recovery on a fresh fictional demo."""

import os
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from browser_sessions import origin, sign_in, signed_in_page
from registration_browser import button, open_registration, registration_response, section_row


def listing(page):
    response = page.request.get(f"{origin}/api/v1/portal/enrolment/?page=1")
    assert response.ok, response.status
    return next(row for row in response.json()["records"] if "lecture A" in row["title"])


def open_action(page, section, label):
    title = section_row(page, section["title"])
    action = button(page, label)
    if not action.is_visible():
        title.click()
    action.click()
    return button(page, label).last


def expire_confirmation(browser):
    page = signed_in_page(browser, "student2", 390)
    try:
        open_registration(page)
        section = listing(page)
        confirm = open_action(page, section, "Join section")
        page.get_by_label("Alert").get_by_text("Expected outcome: Waitlisted", exact=True).wait_for()
        # Invalidate the server session independently of the app's logout handler.
        token = page.request.get(f"{origin}/api/v1/csrf/").json()["csrf_token"]
        logout = page.request.post(f"{origin}/api/v1/sign-out/", headers={"X-CSRFToken": token})
        assert logout.status == 204, logout.status
        with page.expect_response(lambda response: registration_response(response, "POST")) as expired:
            confirm.click()
        assert expired.value.json()["code"] == "session_expired", expired.value.status
        button(page, "Sign in").wait_for()
        expect(page.get_by_label("Alert")).to_have_count(0)
        expect(section_row(page, section["title"])).to_have_count(0)
        page.go_back()
        button(page, "Sign in").wait_for()
        expect(section_row(page, section["title"])).to_have_count(0)
        page.go_forward()
        button(page, "Sign in").wait_for()
        sign_in(page, "student")
        page.go_back()
        assert page.request.get(f"{origin}/api/v1/me/").json()["username"] == "student"
        assert listing(page)["details"]["Your registration"] == "Enrolled"
        print("Confirmation expiry, protected page clearing, Back/Forward, and same-tab account switch passed at 390px.", flush=True)
    finally:
        page.close()


def recover_submission(browser):
    page = signed_in_page(browser, "student2", 390)
    pattern = "**/api/v1/portal/enrolment/"
    try:
        open_registration(page)
        section = listing(page)
        committed_key = []

        def after_commit(route):
            if route.request.method != "POST":
                route.continue_()
                return
            committed_key.append(route.request.post_data_json["values"]["operation_key"])
            accepted = route.fetch()
            assert accepted.ok, accepted.status
            # Hold the response beyond the Flutter registration deadline.
            page.wait_for_timeout(11_000)
            route.abort("timedout")

        confirm = open_action(page, section, "Join section")
        page.get_by_label("Alert").get_by_text("Expected outcome: Waitlisted", exact=True).wait_for()
        page.route(pattern, after_commit, times=1)
        with page.expect_response(lambda response: "/enrolment/operations/" in response.url, timeout=35_000) as checked:
            confirm.click()
        assert checked.value.json()["state"] == "committed"
        assert committed_key[0] in urlsplit(checked.value.url).path
        assert listing(page)["details"]["Your registration"] == "Waitlisted"

        attempts = []

        def deliberately_retry(route):
            if route.request.method != "POST":
                route.continue_()
                return
            attempts.append(route.request.post_data_json)
            if len(attempts) == 1:
                page.wait_for_timeout(11_000)
                route.abort("timedout")
            else:
                route.continue_()

        # Wait for the join's page refresh before using the new Drop action.
        section = listing(page)
        confirm = open_action(page, section, "Drop section")
        page.route(pattern, deliberately_retry)
        confirm.click()
        retry = button(page, "Retry same request")
        retry.wait_for(timeout=35_000)
        with page.expect_response(lambda response: registration_response(response, "POST")) as updated:
            retry.click()
        assert updated.value.ok, updated.value.status
        assert len(attempts) == 2 and attempts[0] == attempts[1]
        assert listing(page)["details"]["Your registration"] == "Dropped"
        print("Committed join recovered after its response deadline and deliberate drop retry reused its operation key.", flush=True)
    finally:
        page.unroute_all(behavior="wait")
        page.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("ALDERWICK_TEST_CHROME") or None)
        expire_confirmation(browser)
        recover_submission(browser)
        browser.close()
