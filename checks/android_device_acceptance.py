"""Run on an authorized test device against a fresh fictional pilot database."""

import argparse
import csv
from io import StringIO
import os
from pathlib import Path
import re
import subprocess
from time import monotonic, sleep
from xml.etree import ElementTree


SERIAL = os.environ.get("ALDERWICK_ANDROID_SERIAL")
ADB = os.environ.get("ALDERWICK_ANDROID_ADB") or (
    Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk" / "platform-tools" / "adb.exe"
)
PACKAGE = "edu.alderwick.alderwick_university"
ACTIVITY = f"{PACKAGE}/.MainActivity"
UI_PATH = "/data/local/tmp/alderwick-0026-ui.xml"


def adb(*args, timeout=30):
    command = [ADB, "-s", SERIAL, *map(str, args)]
    result = subprocess.run(command, text=True, encoding="utf-8", capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"adb exited {result.returncode}")
    return result.stdout


def snapshot():
    transport = adb("shell", "uiautomator", "dump", UI_PATH, timeout=15)
    if "dumped to" not in transport:
        raise RuntimeError(transport.strip() or "No fresh UIAutomator snapshot")
    xml = adb("shell", "cat", UI_PATH, timeout=5)
    return [node.attrib for node in ElementTree.fromstring(xml).iter("node")]


def labels(node):
    return "\n".join(node.get(key, "") for key in ("text", "content-desc", "hint")).strip()


def visible_text(nodes):
    return "\n".join(labels(node) for node in nodes if node.get("password") != "true")


def await_ui(predicate, description, seconds=60):
    deadline = monotonic() + seconds
    last = ""
    system_dialogs = []
    while monotonic() < deadline:
        try:
            nodes = snapshot()
            last = visible_text(nodes)
            overlay = next((label for label in last.splitlines() if "isn't responding" in label), None)
            if overlay:
                system_dialogs.append(overlay)
                print(f"Android reported a timeout dialog: {overlay}.", flush=True)
                if len(system_dialogs) >= 3:
                    break
                wait_controls = [node for node in nodes if labels(node) == "Wait" and node.get("clickable") == "true"]
                if wait_controls:
                    tap(wait_controls[0])
                    continue
            if predicate(nodes):
                return nodes
        except (RuntimeError, subprocess.TimeoutExpired, ElementTree.ParseError) as error:
            last = str(error)
        sleep(1)
    raise AssertionError(
        f"Timed out waiting for {description}. System dialogs: {system_dialogs}. "
        f"Last non-password screen content: {last[-2000:]}"
    )


def tap(node):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node["bounds"]))
    adb("shell", "input", "tap", (x1 + x2) // 2, (y1 + y2) // 2)


def find(nodes, value, *, interactive=True):
    return [node for node in nodes if value.casefold() in labels(node).casefold()
            and (not interactive or node.get("clickable") == "true")]


def tap_text(value):
    nodes = await_ui(lambda nodes: bool(find(nodes, value)), value)
    tap(find(nodes, value)[-1])


def wait_text(value):
    return await_ui(lambda nodes: value.casefold() in visible_text(nodes).casefold(), value)


def fields(nodes):
    return [node for node in nodes if node.get("class") == "android.widget.EditText"]


def sign_in(account, name):
    nodes = await_ui(lambda nodes: len(fields(nodes)) >= 2, "username and password fields", seconds=90)
    username, password = fields(nodes)[:2]
    tap(username)
    adb("shell", "input", "text", account)
    tap(password)
    adb("shell", "input", "text", os.environ["ALDERWICK_DEMO_PASSWORD"])
    adb("shell", "input", "keyevent", "66")
    wait_text(name)
    print(f"Android signed in as {account}; {name} rendered.", flush=True)


def lecture():
    tap_text("Course registration")
    tap_text("lecture A")


def start():
    adb("shell", "am", "start", "-n", ACTIVITY)


def register():
    start()
    sign_in("student2", "Omar Farouk")
    lecture()
    tap_text("Join section")
    preview = wait_text("Seats available to you: 0")
    text = visible_text(preview)
    assert all(fact.casefold() in text.casefold() for fact in (
        "Capacity: 1", "Enrolled: 1", "Physically empty seats: 0", "Expected outcome: Waitlisted",
    )), text
    print("Android preview showed capacity 1, enrolled 1, empty 0, personally available 0, and a waitlist outcome.", flush=True)
    matches = find(preview, "Join waitlist") or find(preview, "Join section")
    assert matches, text
    tap(matches[-1])
    wait_text("Your registration: Waitlisted")
    print("Android submitted the join and displayed Waitlisted.", flush=True)


def verify_waitlist_and_promote():
    from playwright.sync_api import sync_playwright
    from registration_browser import button, open_registration, origin, registration_response
    from registration_browser import section_row, signed_in_page

    with sync_playwright() as playwright:
        with playwright.chromium.launch(executable_path=os.getenv("ALDERWICK_TEST_CHROME") or None) as browser:
            registrar = signed_in_page(browser, "registrar", 1280)
            section = next(row for row in open_registration(registrar) if "lecture A" in row["title"])
            details = section["details"]
            assert (details["Capacity"], details["Enrolled"], details["Physically empty"]) == ("1", "1", "0"), details
            roster_url = f"{origin}/api/v1/sections/{section['id']}/roster/"
            section_row(registrar, section["title"]).click()
            button(registrar, "View roster").click()
            registrar.get_by_text(re.compile(r"STU-DEMO2.*Waitlisted")).wait_for()
            print("Registrar Chrome showed Android's waitlist row for the full section.", flush=True)

            holder = signed_in_page(browser, "student", 1280)
            assert holder.request.get(roster_url).status == 404
            open_registration(holder)
            section_row(holder, section["title"]).click()
            button(holder, "Drop section").click()
            with holder.expect_response(lambda response: registration_response(response, "POST")) as dropped:
                button(holder, "Drop section").last.click()
            assert dropped.value.ok, dropped.value.text()

            response = registrar.request.get(roster_url)
            assert response.ok, response.status
            statuses = {row["student__institutional_id"]: row["status"] for row in response.json()["rows"]}
            assert statuses == {"STU-DEMO1": "Dropped", "STU-DEMO2": "Enrolled"}, statuses
            print("The enrolled student dropped their own seat. Registrar verified the waitlisted student was promoted.",
                  flush=True)


def restart_and_switch(expected_status):
    # Reopen registration in the existing session before testing cold recovery.
    adb("shell", "input", "keyevent", "4")
    lecture()
    wait_text(f"Your registration: {expected_status}")
    print(f"Reopening registration refreshed Android's status to {expected_status}.", flush=True)

    adb("shell", "am", "force-stop", PACKAGE)
    start()
    wait_text("Omar Farouk")
    lecture()
    wait_text(f"Your registration: {expected_status}")
    print(f"After force-stop and relaunch, Android restored Omar Farouk and showed {expected_status}.", flush=True)
    adb("shell", "input", "keyevent", "4")
    tap_text("Sign out")
    nodes = await_ui(lambda nodes: len(fields(nodes)) >= 2, "fresh sign-in fields")
    account, password = fields(nodes)[:2]
    text = visible_text(nodes)
    assert "Omar Farouk" not in text and "student2" not in text, text
    assert account.get("text", "") in ("", "Username"), "Previous account remained in username field"
    assert not password.get("text", "") or password["text"] == "Password", "Previous password remained in password field"
    adb("shell", "am", "force-stop", PACKAGE)
    start()
    sign_in("student", "Maya Chen")
    assert "Omar Farouk" not in visible_text(snapshot())
    tap_text("Sign out")
    print("Android sign-out cleared the previous display and login fields, and the second account signed in independently.", flush=True)


def save_roster_csv():
    start()
    sign_in("registrar", "Elena Morgan")
    lecture()
    tap_text("View roster")
    wait_text("Omar Farouk")
    tap_text("Export roster CSV")
    nodes = wait_text("Save")
    if not find(nodes, "Downloads", interactive=False):
        open_roots = find(nodes, "Show roots")
        assert open_roots, "Could not identify a local Downloads folder in the Android file picker"
        tap(open_roots[0])
        tap_text("Downloads")
    nodes = await_ui(lambda nodes: bool(fields(nodes)), "Android document filename field")
    from time import time_ns

    filename = f"Alderwick-0026-acceptance-{time_ns()}.csv"
    field = fields(nodes)[0]
    tap(field)
    adb("shell", "input", "keyevent", "KEYCODE_MOVE_END")
    adb("shell", "input", "keyevent", *(["KEYCODE_DEL"] * len(field.get("text", ""))))
    adb("shell", "input", "text", filename)
    nodes = await_ui(lambda nodes: any(node.get("text") == filename for node in nodes), "test CSV filename")
    saves = [node for node in nodes if labels(node).casefold() == "save" and node.get("clickable") == "true"]
    assert saves, "Could not identify the Android document picker's Save button"
    tap(saves[0])
    wait_text("Export roster CSV")
    saved = adb("shell", "cat", f"/sdcard/Download/{filename}")
    rows = list(csv.DictReader(StringIO(saved.lstrip("\ufeff"))))
    actual = {(row["Student ID"], row["Student"], row["Status"]) for row in rows}
    assert len(rows) == 2 and actual == {
        ("STU-DEMO1", "Maya Chen", "Dropped"), ("STU-DEMO2", "Omar Farouk", "Enrolled"),
    }, actual
    print(f"Saved scoped roster CSV through Android DocumentsUI to local Downloads and parsed its two expected rows: {sorted(actual)}.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("all", "register", "registrar", "restart", "inspect", "csv"),
                        nargs="?", default="all")
    arguments = parser.parse_args()
    if not SERIAL:
        parser.error("Set ALDERWICK_ANDROID_SERIAL to the explicitly authorized test device.")
    if arguments.stage in ("all", "register"):
        register()
    if arguments.stage in ("all", "registrar"):
        verify_waitlist_and_promote()
    if arguments.stage in ("all", "restart"):
        restart_and_switch("Enrolled")
    if arguments.stage in ("all", "csv"):
        save_roster_csv()
    if arguments.stage == "inspect":
        print(visible_text(snapshot()))
