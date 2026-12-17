"""Disposable seeded demo. Verify a real browser upload and the authorized download bytes."""
import re
from pathlib import Path
from playwright.sync_api import sync_playwright
from browser_sessions import origin, os, signed_in_page

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("ALDERWICK_TEST_CHROME") or None)
    applicant=signed_in_page(browser,"applicant",1280)
    applicant.get_by_role("button",name="Applications and offers",exact=True).click()
    applicant.get_by_text(re.compile("Amira Rahman")).first.click()
    content=b"Fictional admissions statement for acceptance testing."
    with applicant.expect_file_chooser() as event:
        applicant.get_by_role("button",name="Attach document",exact=True).click()
    event.value.set_files({"name":"demo-proof.txt","mimeType":"text/plain","buffer":content})
    with applicant.expect_response(lambda r: "/portal/admissions/" in r.url and r.request.method=="POST") as response:
        applicant.get_by_role("button",name="Attach document",exact=True).last.click()
    assert response.value.status==200
    recs=applicant.request.get(f"{origin}/api/v1/portal/admissions/").json()["records"]
    ids=[int(k.split()[1]) for row in recs for k,v in row["details"].items() if k.startswith("Attachment ") and "demo-proof" in v]
    url=f"{origin}/api/v1/application-files/{max(ids)}/"
    # Exercise an ordinary browser link and check the resulting file.
    with applicant.expect_download() as download:
        applicant.evaluate("(url) => { const a=document.createElement('a');a.href=url;a.click() }",url)
    assert Path(download.value.path()).read_bytes()==content
    other=signed_in_page(browser,"student",390)
    assert other.request.get(url).status==404
    applicant.context.clear_cookies()
    assert applicant.request.get(url).status==403
    applicant.reload()
    from browser_sessions import enable_semantics
    enable_semantics(applicant)
    applicant.get_by_role("button",name="Sign in",exact=True).wait_for()
    browser.close()
    print("Web file chooser, upload, authenticated browser download, denied other user, and loss of session passed.")
