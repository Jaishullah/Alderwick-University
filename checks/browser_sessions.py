"""Run against a disposable seeded development server. Requires Playwright."""
import os

from playwright.sync_api import sync_playwright


origin = os.getenv("ALDERWICK_TEST_ORIGIN", "http://127.0.0.1:8000")
password = os.environ["ALDERWICK_DEMO_PASSWORD"]


def enable_semantics(page):
    placeholder = page.locator("flt-semantics-placeholder")
    placeholder.wait_for(state="attached")
    placeholder.evaluate("(element) => element.click()")


def signed_in_page(browser, username, width):
    page = browser.new_page(viewport={"width": width, "height": 850})
    page.goto(f"{origin}/app/", wait_until="commit")
    enable_semantics(page)
    sign_in(page, username)
    return page


def enter_credentials(page, username):
    for index, value in enumerate((username, password)):
        field = page.get_by_role("textbox").nth(index)
        for _ in range(3):
            field.click()
            field.fill(value)
            page.wait_for_timeout(200)
            if field.input_value() == value:
                break
        else:
            raise AssertionError("Chrome did not retain the entered sign-in field.")


def sign_in(page, username):
    enter_credentials(page, username)
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Sign out").wait_for(timeout=60_000)


def verify_session(browser, username, width):
    page = signed_in_page(browser, username, width)
    page.reload()
    enable_semantics(page)
    page.get_by_role("button", name="Sign out").wait_for()
    profile = page.request.get(f"{origin}/api/v1/me/").json()
    assert profile["username"] == username and username in profile["roles"]
    assert page.request.get(f"{origin}/api/v1/dashboard/").json()["metrics"]
    if username == "registrar":
        for module in ("Staff directory", "Organization chart", "Department reports"):
            page.get_by_role("button", name=module, exact=True).click()
            page.get_by_role("button", name="Back").click()
    page.get_by_role("button", name="Sign out").click()
    page.get_by_role("button", name="Sign in", exact=True).wait_for()
    username_field = page.get_by_role("textbox").first
    username_field.click()
    assert username_field.input_value() == "", "The previous login name must clear on sign-out."
    assert page.request.get(f"{origin}/api/v1/me/").status == 403
    page.close()
    print(f"Passed {username} at {width}px", flush=True)


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.getenv("ALDERWICK_TEST_CHROME") or None
        )
        for width in (1280, 390):
            for account in ("registrar", "student"):
                verify_session(browser, account, width)
        browser.close()
