"""Check the released app in Chrome against a fresh fictional demo database."""

import csv
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from browser_sessions import enable_semantics, origin, sign_in, signed_in_page


REGISTRATION_API = "/api/v1/portal/enrolment/"
REGISTRATION_URL = f"{origin}/app/#/registration"


def button(page, label):
    return page.get_by_role("button", name=label, exact=True)


def section_row(page, title):
    # Flutter exposes the expanded tile's title and subtitle as one tappable node.
    return page.locator("flt-semantics[flt-tappable]").filter(has_text=title)


def registration_response(response, method="GET"):
    return urlsplit(response.url).path == REGISTRATION_API and response.request.method == method


def page_one(page):
    # Flutter also mirrors this live region in its announcements overlay.
    page.locator("flt-semantics").get_by_text("Page 1", exact=True).wait_for()


def open_registration(page):
    with page.expect_response(registration_response) as captured:
        button(page, "Course registration").click()
    response = captured.value
    assert response.ok, response.status
    expect(page).to_have_url(REGISTRATION_URL)
    data = response.json()
    assert data["page"] == 1 and len(data["records"]) <= data["page_size"], data
    page_one(page)
    return data["records"]


def search_field(page):
    return page.get_by_role("textbox", name="Search course registration", exact=True)


def search_registration(page, query):
    # Click the field's canvas location and deliver real keyboard input to Flutter.
    # DOM fill on its semantics overlay can skip the framework's editing callbacks.
    search = search_field(page)
    search.click(force=True)
    page.keyboard.type(query)
    assert search.input_value() == query
    with page.expect_response(registration_response) as captured:
        button(page, "Search").click()
    response = captured.value
    assert response.ok, response.status
    requested = parse_qs(urlsplit(response.url).query)
    assert (requested["page"], requested["q"]) == (["1"], [query]), requested
    expect(page).to_have_url(REGISTRATION_URL)
    page_one(page)
    return response.json()["records"]


def sign_out(page):
    button(page, "Sign out").click()
    button(page, "Sign in").wait_for()
    assert page.request.get(f"{origin}/api/v1/me/").json()["code"] == "session_expired"


def join_waitlist(browser):
    page = signed_in_page(browser, "student2", 390)
    page.set_default_timeout(60_000)
    try:
        section = next(row for row in open_registration(page) if "lecture A" in row["title"])
        assert section["can_view_roster"] is False
        assert (section["details"]["Capacity"], section["details"]["Enrolled"]) == ("1", "1")
        assert section["details"]["Your registration"] != "Waitlisted", "Use a fresh seeded demo."
        roster_path = f"/api/v1/sections/{section['id']}/roster/"
        assert page.request.get(f"{origin}{roster_path}").status == 404

        section_row(page, section["title"]).click()
        button(page, "Join section").click()
        page.get_by_text("Physically empty seats: 0", exact=True).wait_for()
        page.get_by_text("Seats available to you: 0", exact=True).wait_for()
        page.get_by_label("Alert").get_by_text("Expected outcome: Waitlisted", exact=True).wait_for()
        with page.expect_response(lambda response: registration_response(response, "POST")) as captured:
            button(page, "Join section").last.click()
        assert captured.value.ok, captured.value.status
        result = captured.value.json()
        assert result["status"] == "Waitlisted", result
        assert captured.value.request.post_data_json["values"]["expected_status"] == "Waitlisted"
        page.get_by_text(result["message"], exact=True).first.wait_for()

        with page.expect_response(registration_response) as captured:
            page.reload()
        enable_semantics(page)
        expect(page).to_have_url(REGISTRATION_URL)
        page_one(page)
        persisted = next(row for row in captured.value.json()["records"] if row["id"] == section["id"])
        assert persisted["details"]["Your registration"] == "Waitlisted", persisted
        button(page, "Back").click()
        sign_out(page)
        print("390px student joined the full section and the waitlist persisted through refresh.", flush=True)
        return section, roster_path
    finally:
        page.close()


def check_roster_navigation(browser, section, roster_path, width):
    page = signed_in_page(browser, "registrar", width)
    page.set_default_timeout(60_000)
    roster_url = f"{REGISTRATION_URL}/sections/{section['id']}/roster"
    waitlist = page.get_by_text(re.compile(r"STU-DEMO2.*Waitlisted"))
    query = "lecture A"

    def roster_get(response):
        return urlsplit(response.url).path == roster_path and "export=" not in response.url

    def check_return():
        expect(page).to_have_url(REGISTRATION_URL)
        page_one(page)
        search = search_field(page)
        # CanvasKit applies the current controller value when the editing field gains focus.
        search.click(force=True)
        expect(search).to_have_value(query)

    try:
        open_registration(page)
        matches = search_registration(page, query)
        staff_section = next(row for row in matches if row["id"] == section["id"])
        assert staff_section["can_view_roster"] and staff_section["details"]["Enrolled"] == "1"
        section_row(page, section["title"]).click()
        with page.expect_response(roster_get) as captured:
            button(page, "View roster").click()
        assert captured.value.ok, captured.value.status
        expect(page).to_have_url(roster_url)
        waitlist.wait_for()
        rows = captured.value.json()["rows"]

        with page.expect_download() as download:
            button(page, "Export roster CSV").click()
        with Path(download.value.path()).open(encoding="utf-8-sig", newline="") as file:
            exported = list(csv.reader(file))[1:]
        expected = [[row["student__institutional_id"], row["student__name"], row["status"]] for row in rows]
        assert sorted(exported) == sorted(expected)

        with page.expect_response(roster_get) as captured:
            page.reload()
        assert captured.value.ok, captured.value.status
        enable_semantics(page)
        expect(page).to_have_url(roster_url)
        waitlist.wait_for()
        page.go_back(wait_until="commit")
        check_return()
        with page.expect_response(roster_get) as captured:
            page.go_forward(wait_until="commit")
        assert captured.value.ok, captured.value.status
        expect(page).to_have_url(roster_url)
        waitlist.wait_for()
        button(page, "Back").click()
        check_return()
        print(f"{width}px searched, opened and refreshed the authorized roster, then returned via browser Back and Forward with the search retained and {len(rows)} matching CSV rows.", flush=True)

        button(page, "Back").click()
        sign_out(page)
        assert page.request.get(f"{origin}{roster_path}").json()["code"] == "session_expired"
        page.go_back(wait_until="commit")
        button(page, "Sign in").wait_for()
        expect(waitlist).to_have_count(0)
        assert page.evaluate("sessionStorage.getItem('alderwick.registration-view')") is None
        page.go_forward(wait_until="commit")
        sign_in(page, "student")
        alternate = next(row for row in open_registration(page) if row["id"] == section["id"])
        assert alternate["details"]["Your registration"] == "Enrolled"
        assert search_field(page).input_value() == ""
        with page.expect_response(roster_get) as captured:
            page.goto(roster_url, wait_until="commit")
        assert captured.value.status == 404, captured.value.status
        expect(waitlist).to_have_count(0)
        print(f"{width}px sign-out and account switch discarded previous registration state and denied the old roster route.", flush=True)
    finally:
        page.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        with playwright.chromium.launch(executable_path=os.getenv("ALDERWICK_TEST_CHROME") or None) as browser:
            print(f"Chrome {browser.version} against {origin}", flush=True)
            section, roster_path = join_waitlist(browser)
            for width in (1280, 390):
                check_roster_navigation(browser, section, roster_path, width)
