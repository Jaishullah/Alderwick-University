# Alderwick 0026 pilot acceptance

Verification uses fictional records on Windows. The reference ZIP matched SHA-256 `acc7cbf7e5840358244751b99fa25d47e9a127b9d696f47dfda73d2835d42630`. Its 40 artifact hashes passed and all 173 packaged files matched the starting workspace. Historical migrations 0001 through 0025 matched byte for byte. Migration 0026 adds registration operation records.

## Regression evidence

| Check | First observed failure on 0025 | 0026 verification |
| --- | --- | --- |
| Expiry during registration | After availability loaded and the server session was deleted, the rejected POST returned HTTP 403 and no `code`. The new test failed on `None != 'session_expired'`. | The API provides `session_expired` and gives an authenticated scope failure `permission_denied`. Chrome 158 at 390px passed confirmation expiry, removal of protected screens, Back and Forward, and same-tab account switching. Flutter tests cover a late response from a previous session. |
| Registration navigation | Chrome at 1280px and 390px rendered registration at `/app/` when the assertion expected `/app/#/registration`. A refresh consequently started at the workspace. | Chrome 158 passed UI search, roster refresh, Back and Forward, in-app return with the saved query, and an exact two-row CSV match at both widths. Real Django sign-in endpoints established those navigation fixtures. The separate session test signed in through the browser UI. Flutter tests cover campus, term, query, page and scroll offset together through a remount. |
| Registration reply deadline | The original app reported an unknown result as a timeout and had no operation lookup. | Chrome held a committed reply past the 10-second deadline. The app retrieved the result and showed the waitlist. A second test withheld an uncommitted request and confirmed that the deliberate retry reused its key and dropped the waitlist entry once. The database test checks a single join audit record on replay. |

The browser stores registration view settings in the current tab. Routes contain the registration path and roster section number. Protected API responses carry `Cache-Control: no-store`. Server-side roster permissions apply to JSON and CSV. Successful registration changes and their operation receipts commit together, so a repeated request with the same account, operation key and values receives the original result.

## 0026 acceptance matrix

| Check | Result | Repeat on fictional data |
| --- | --- | --- |
| SQLite regression and drift | 67 passed, four PostgreSQL-only skips. `makemigrations --check --dry-run` reported no changes. | Run `python manage.py test --noinput` and the drift check on SQLite. |
| PostgreSQL regression and drift | All 71 passed on PostgreSQL 17.12 with UTF-8, including the four row-lock tests. Django's system and migration drift checks passed against the restored database. | Run `python manage.py test --noinput` with the PostgreSQL development variables set. Run `python manage.py check` and `python manage.py makemigrations --check --dry-run` against the migrated copy. |
| Populated SQLite upgrade | A copied 0025 database migrated through 0026. All 394 original rows across 77 tables matched, including binary attachment values. | Copy a stopped, populated 0025 SQLite fixture, migrate the copy and compare it using `checks/compare_sqlite_upgrade.py`. |
| Populated PostgreSQL upgrade | Restored a custom-format dump of populated 0025 into a fresh database, applied 0026, and compared 394 original rows in 77 model tables. The new model added four Django permissions. | Record keys and field values on a disposable populated 0025 database, including bytes and award snapshots. Use `pg_dump -Fc` and `pg_restore` into a fresh database. Run `python manage.py migrate --noinput` on the copy and compare the original rows. |
| Flutter regression | 14 tests passed and one optional live-API test skipped. | Run `flutter test --reporter expanded` from `frontend`. |
| Admissions documents | Three Django tests ran the existing scan command with fictional files and controlled scanner responses. Pending files, a scanner timeout, scanner error and absent executable stayed unavailable. Clean files were delivered byte for byte to the authorized reviewer. Rejected files stayed unavailable. Reassignment removed the former reviewer's access while the former session was still active. | Run `python manage.py test campus.test_admissions_scan`. The scanner binary and signature test remains an Admissions IT staging check. The vendor download timed out after 140 seconds with 2,342,043 of 192,031,028 bytes received. |
| Android device journey | The isolated Django fixture was reachable from Windows. The read-only MyPhone emulator (`emulator-5568`, configured Android 14/API 34) started with WHPX and connected to ADB. It did not report `sys.boot_completed=1` within the three-minute cold-boot window. Installation, matching the installed APK hash, guest reachability at `http://10.0.2.2:8000` and the signed-in journey are unverified for 0026. | On a responsive test emulator, verify the APK hash before and after installation. Use `checks/android_device_acceptance.py` with a fresh fictional seed to join the full lecture, verify the registrar's view and authorized drop, refresh on Android, force-stop and restart, switch accounts and save the scoped CSV through the Android file picker. See START-HERE for setup. |

The Django regression suites used a faster password hasher inside their test processes. The PostgreSQL benchmarks and Chrome journeys used the standard hash settings.

## Rebuilt clients

- Web rebuilt with Flutter 3.24.3 and Dart 3.5.3. `main.dart.js` is 2,544,266 bytes with SHA-256 `5b8f8dcef06c0259072a867ebd4a9437f235683c43993b9a14ece4bbb2c386b6`. The build serves under `/app/` and uses the current origin. Roboto is bundled under its existing license for offline rendering.
- The 102,193,865-byte APK uses the x86_64 Flutter debug target and the Android emulator origin `http://10.0.2.2:8000`. SHA-256 is `ccc6798098da63d62b85372c5087d05ae022cc85949742b1b8877849f77fa406`. Android `apksigner` verified v1 and v2 signatures. The isolated build used Gradle 8.5 and Android Studio JBR 21 from the available toolchain. The source distribution retains the Gradle 8.3 pin.

For the Windows archive check, extract the ZIP to a fresh directory, verify every entry in `ARTIFACTS.sha256`, and start `Start-Alderwick.ps1 -Demo` from the extracted project. Use real Chrome to run `checks/registration_browser.py` and `checks/browser_sessions.py` against the launcher. The journey covers sign-in, search and registration, authorized scoped export, sign-out and same-tab account switching. Use `checks/browser_documents.py` for private document download and denial. Record the archive hash, size and outcomes with the delivery.

## Performance measurements

The Windows fixture used PostgreSQL 17.12 UTF-8 on an eight-logical-CPU host. Each run used four workers and 100 requests, with 1,000 fictional students, 101 sections, 2,000 preloaded enrolments and a 1,000-row roster added to a fresh demo clone. The table records p50, p95 and p99 in milliseconds with the query range. Each operation has 20 observations. These are Django request-processing times. Chrome sign-in timing separately covers the displayed workspace and its HTTP requests.

| Operation | 0025 repeat p50 / p95 / p99 | Queries | 0026 before tuning p50 / p95 / p99 | Queries | 0026 after tuning p50 / p95 / p99 | Queries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Registration | 784.40 / 1,444.0 / 1,853.5 | 33–40 | 1,131.0 / 1,778.2 / 1,958.6 | 33–40 | 1,018.35 / 2,832.9 / 3,879.4 | 29–36 |
| Report | 868.35 / 1,749.8 / 1,904.1 | 21 | 1,235.4 / 2,276.1 / 2,979.1 | 21 | 1,342.25 / 2,821.9 / 3,569.1 | 19 |
| CSV export | 462.05 / 946.6 / 967.4 | 8 | 712.85 / 1,704.3 / 3,536.1 | 8 | 691.90 / 1,740.1 / 1,954.5 | 6 |
| Sign-in POST | 5,715.95 / 7,699.1 / 8,162.3 | 9 | 7,229.35 / 9,212.0 / 9,384.5 | 9 | 7,253.05 / 9,682.7 / 10,050.2 | 9 |
| Scoped registration read | 979.10 / 1,731.4 / 1,941.1 | 15 | 1,281.75 / 1,961.0 / 2,329.1 | 15 | 1,296.10 / 3,309.7 / 4,162.0 | 11 |

All three runs recorded zero HTTP errors and exactly ten enrolled and ten waitlisted. PBKDF2-SHA256 used one million iterations and dominated the sign-in POST. Its wall time at p99 in the tuned run was 8,807.65 ms. Total sign-in p99 reached 10,050.2 ms, above the former 10-second per-request deadline. The credential POST now has a 20-second pilot deadline. Registration uses a 10-second deadline.

Batched grant lookups reduced scoped page queries from 15 to 11, including a reduction from six grant-table queries to two. The workspace combines profile and dashboard in one authenticated request with 24 queries, compared with 30 across the original pair. The build and emulator processes were stopped for the samples. System CPU still varied from 89.1–100% for the 0025 repeat to 59.5–73.4% before tuning and 49.2–77.7% after tuning. Several latency tails rose across the samples. A quiet-host latency comparison remains open.

Chrome used seven fresh browser contexts per release at 1280px against equivalent seeded PostgreSQL fixtures. These are client timings with network, server and rendering time in the form-submit-to-workspace column. The credential POST and workspace GET columns use browser HTTP resource timings. Two 0026 journeys took longer than 10 seconds in total. All seven credential POSTs finished within 10 seconds in this browser sample. The 20-second pilot request deadline allows for the longer signed-in tails observed in the four-worker server workload.

| Chrome sign-in | Form submit to workspace p50 / p95 / p99 ms | Credential POST p50 / p95 / p99 ms | HTTP errors |
| --- | ---: | ---: | ---: |
| 0025, Chrome 158.0.8127.38 | 4,935.7 / 8,166.0 / 8,166.0 | 3,701.1 / 4,870.2 / 4,870.2 | 0 of 28 |
| 0026, Chrome 158.0.8127.107 | 5,711.1 / 13,426.8 / 13,426.8 | 4,362.5 / 9,277.5 / 9,277.5 | 0 of 21 |

The 0026 combined workspace GET measured 632.9 / 2,782.3 / 2,782.3 ms. All seven workspaces displayed with zero transport or readiness errors. The 0026 preflight CPU samples were 75.7%, 74.1% and 73.2% with project builds, tests and the emulator stopped. With seven observations both tail percentiles represent the observed maximum. Compare these measurements as pilot samples with different host loads and Chrome patches.

To repeat the server measurements, start from an independently seeded disposable PostgreSQL database. Set `ALDERWICK_DISPOSABLE_BENCHMARK=1` and `ALDERWICK_DEMO_PASSWORD` in that terminal, then run `python manage.py shell -c "import runpy; runpy.run_path('checks/profile_benchmark.py')"`. The benchmark creates fictional enrolments and profiles password verification at its normal cost. To measure Chrome against a separate seeded server, set `ALDERWICK_TEST_CHROME` to the Chrome executable and run `python checks/measure_sign_in.py http://127.0.0.1:8000 --runs 7 --combined-workspace`. It records time from form submission to the visible workspace, individual HTTP timings and statuses.

## External dependencies

| Owner | Missing dependency | Reproducible acceptance |
| --- | --- | --- |
| Release Engineering | A quiet Windows PostgreSQL test host and owner-approved latency targets | Run the same 100-request benchmark with four workers and the standard password hasher on two fresh clones. Capture host CPU throughout and compare p50, p95 and p99, query counts, HTTP errors and the ten-enrolled/ten-waitlisted invariant. |
| Device Acceptance | Responsive API 34 emulator or an authorized physical device with an APK built for its approved test origin | Match the signed file with the installed base APK and record the API origin, model and Android version. Run the registration, registrar, cold restart, account switch and system-picker CSV journey in `checks/android_device_acceptance.py`. |
| Admissions IT | Approved staging ClamAV binary with maintained signatures and an approved harmless detection fixture | Run `manage.py scan_attachments` against fictional clean and marked PDFs, confirm clean download and rejected denial, and verify pending files remain unavailable during scanner outage. Reassign the application and retry the former reviewer's file URL. |
| Messaging Operations | Authorized SMTP relay and test inbox | Queue one fictional reference and run `manage.py dispatch_reference_delivery`. Open the delivery in the approved test inbox and submit the reference once. |
| Identity Administration | Authorized test tenant and scoped test accounts | Switch accounts in the same browser and confirm the former account's registration and roster access have cleared. Confirm reviewer reassignment with a retained former-reviewer session. |
| Platform Operations | Approved HTTPS origin and certificate | Sign in through the deployment proxy, verify the session cookie attributes, request a private document, and confirm that an expired session cannot retrieve it. |

## Archived 0025 acceptance

Verification date is 2026-12-02 in Asia/Kabul. Windows tests used fictional accounts, a disposable SQLite database, and a local PostgreSQL 17.12 cluster initialized with UTF-8. The release adds migrations 0023 through 0025 and retains migrations 0001 through 0022.

| Journey | Database and automated checks | Desktop Chrome 1280px | Phone-width Chrome 390px | Installed Android | External staging |
| --- | --- | --- | --- | --- | --- |
| Registration search, filters, page three and return from a roster | Scoped 61-section fixture, stable IDs across three pages, invalid filter rejection and legacy unpaged GET. Flutter widgets exercise late responses and scroll restoration at 390px. | Exercise `checks/registration_browser.py` on the clean extraction. | Exercise `checks/registration_browser.py` on the clean extraction. | Verify the same flow on MyPhone using the packaged APK. | Staging origin required |
| Seat reservations, waitlist and swap | Capacity 3, enrolled 2, empty 1, personally available 0 and waitlisted 1. Release, blocked eligibility, replay, a changed preview and failed swap retain authoritative counts. PostgreSQL exercises concurrent release workers. | Use student2 and a separate registrar profile. The registrar checks the same status and downloads the scoped CSV. | Student2 sees waitlist status and the current preview. | Use the MyPhone journey in START-HERE. | Staging origin required |
| Department and roster reporting | Exact cross-list fixture checks 1 course, 2 sections, 3 meetings, 2 distinct students taught, 3 active rows and 1 home student. A cohort filter keeps physical occupancy at 2. Scoped Django screen, JSON and CSV use one query. | Scoped roster export through Windows Chrome. | Same-tab account switch and direct roster denial in the browser check. | Open the CSV picker and compare parsed rows. | Staging origin required |
| Supervisor succession and acting authority | The historical chart retains the prior supervisor. An explicitly approved grant follows a supervisor-only successor within its original scope and dates. July 1 retains authorised teaching without head-only roster or CSV access. | Directory and reports open in the session check. Dated change is covered by API tests. | Directory and reports open in the session check. Dated change is covered by API tests. | HR mutation and roster checks pending | HR sign-off required |
| Confidential references | Forced rollback, transport outage, bounded retries, resend, revoke, late acknowledgement, duplicate delivery and one-time submission use the local test transport. PostgreSQL exercises two workers and concurrent submissions. | Existing application document privacy check. Reference delivery is verified in database tests. | Existing application document privacy check. Reference delivery is verified in database tests. | Reference and file operations pending | Test mailbox and scanner required |
| Academic progress and frozen awards | Best mark 68 earns 10 credits. Latest mark 44 earns 0. An unreleased 85 is excluded. Waiver and substitution fixture yields 20 of 30 credits. PG fixture requires the assigned thesis. Existing awards and 0022 degree outcomes survive the upgrade. | Degree calculations verified at API level. Registrar and adviser review still required. | Degree calculations verified at API level. | Academic record journey pending | Policy and document delivery sign-off required |
| Session privacy and sign-out | Protected profile and file access are checked on the server. The client clears visible login input and the role context on sign-out or when session reconciliation requires a new login. Flutter's native API test uses in-memory secure storage. | `checks/browser_sessions.py` and `checks/browser_documents.py` use real Chrome sessions and check file bytes. | Same-tab account switch checks that the preceding account's registration and direct roster access are unavailable. | Use separately observed MyPhone evidence for force-stop, restore and account switching. Native picker acceptance is separate. | Identity tenant and HTTPS origin required |
| Upgrade and restore | Original 0022 PostgreSQL fixture restored in 22.06 seconds. All original 390 rows across 76 tables and two degree outcomes matched after each additive migration through 0025. | Fresh seeded startup exercised from an isolated extraction. | Same server and Web build at phone width. | Local Android origin is 10.0.2.2:8000. | Recovery objectives and staging backup destination required |

## Reproducible checks

- Run `python manage.py test --noinput` on SQLite and UTF-8 PostgreSQL 17, followed by `python manage.py makemigrations --check --dry-run`. The unchanged 0022 code's Windows result includes a `PermissionError [Errno 13]` in `test_cohort_import_preview_and_atomic_apply`. The original test reopened an active temporary file handle. The 0025 fixture closes it before invoking the importer.
- The 0025 Windows SQLite suite passed 61 tests and skipped four requiring PostgreSQL row locks. The full rerun used a faster Django password hasher only inside the test process. Browser sign-in used the application's normal settings. The migration drift and Django system checks passed.
- `python manage.py test campus.test_registration_paging campus.test_registration_availability` exercises scope, student availability and waitlist invariants. Original 0022 returned HTTP 200 for an invalid campus and returned a section from the excluded term. The original Flutter fixture sent `q` without `page` and had no campus filter. Run `flutter test test/registration_portal_test.dart` from `frontend`.
- `python manage.py test campus.test_reference_delivery campus.test_pilot.ExternalRefereeTests` exercises simulated delivery. The original rollback test returned HTTP 400 with zero invitation rows after the test transport accepted one message. In 0025 both the invitation and delivery intent roll back and the test outbox stays empty.
- `python manage.py test campus.test_supervisor_continuity campus.test_phase2 campus.test_institutional` checks the staff policy. The original chart continued to point to the ended position on June 15, June 16, June 30 and July 1. The continuity policy uses a dated successor link. Each carried grant has a separate approval and audit entry. Unticked grants stay on their original appointment.
- `python manage.py test campus.test_degree_policy campus.test_department_fixture` checks calculation against the fictional fixtures. To compare a copied SQLite installation, use `checks/compare_sqlite_upgrade.py` against the stopped original and migrated files.
- Build prerequisites documented by the 0022 distribution were Flutter 3.24.3, Dart 3.5, JDK 17, Gradle 8.3, Android SDK API 34, AGP 8.1.0 and Kotlin 1.8.22. The Windows 0025 Web build used Flutter 3.24.3 and Dart 3.5.3. The Android build used the available Gradle 8.5 and Android Studio JBR 21 in an isolated build directory after the pinned tool downloads timed out. The distributed source retains its Gradle 8.3 pin.
- Web `main.dart.js` SHA-256 is `370b43d692bc2d301f98494bcfdb2511908cba4190b6b546136951f0a22b9a5d`. Build command from `frontend` is `flutter build web --no-pub --base-href /app/ --pwa-strategy=none --dart2js-optimization O2` after resolving the locked packages. The Web app uses the current origin.
- The 115,171,286-byte debug APK targets x86_64 and `http://10.0.2.2:8000`. Its SHA-256 is `289da5657de0b0e4eaf2ca2ebdc222e4a604279297839ac4a2f695455b2c9652`. Check the signed APK and Web files against `ARTIFACTS.sha256` after extraction. Package `edu.alderwick.alderwick_university` is version 1.0.0 code 1, min API 23 and target API 34.
- The supplied 0022 ZIP was 87,494,937 bytes and matched SHA-256 `cc4a01f4ea2a5227a592965703e952babff7646dab3f666106279b88f82361c3`. All 39 entries in its manifest matched. Its original APK installed and opened on Android 14 MyPhone `emulator-5554`. Django was unavailable during that launch. The original Web sign-in, registration and scoped download later passed against the seeded 0022 server. The archived 0019 lineage is the provenance recorded by 0022.
- Windows Flutter 3.24.3 and Dart 3.5.3 passed seven tests with one conditional live-API test skipped. A separate run with `--dart-define=LIVE_API=true --dart-define=API_BASE_URL=http://127.0.0.1:8015 test/native_session_test.dart` passed against local Django with in-memory secure storage.

## Pilot policy decisions

- Capacity is the section limit. Physical occupancy counts all `Enrolled` rows. Physically empty seats subtract that occupancy and clamp to zero. Personally available seats also apply the student's eligibility, reserved seats and the ordering of eligible waitlisted requests. Waiting and dropped rows are distinct. Cohort and class year limit student measures and roster rows. Reports group scheduled meeting start dates in the configured `Europe/London` time zone. Courses and sections use catalogue and section identifiers respectively. Home students have an active term registration and affiliation at term end. Students taught deduplicates each department's enrolled people across its sections. The instructor total counts distinct assigned instructors.
- A reference is requested until submission, revocation or the end of its inclusive deadline. `Queued` means the intent committed and is waiting for a worker. A worker claims it for two minutes. `Accepted` means the mail transport acknowledged the attempt. A failed attempt retries after 1, 5 and 30 minutes. Four attempts without recorded acceptance produce terminal `Failed`. A reviewer can resend once the relay is healthy. Credential rotation occurs on explicit resend. A retry reuses the same code and message identifier. Acceptance can be recorded once even when the transport delivers a duplicate. [Django transaction documentation](https://docs.djangoproject.com/en/5.2/topics/db/transactions/)
- A supervisor-only change preserves the appointment's holder and scope. Only grants with **Carry forward on supervisor change** checked by an authorised grant administrator can continue. The successor uses the original grant's scope and overlapping effective dates. A departure or other authority change requires an independent approval.
- Use new curriculum versions for later cohorts. The `UG Best 2025` example selects the highest released attempt. `UG Latest 2026` selects the latest released attempt by term start and then result ID. `UG Exclusive 2025` allocates a source to the first qualifying elective group that still needs credits, using configured group creation order and course code. `PG Thesis 2026` requires taught credits and the student's designated thesis review. A waiver satisfies its requirement with zero credit. Transfer equivalence and substitution use the approval and its evidence. Each source counts once toward the total. The application and adviser report use the frozen award after confirmation.
- The session is cleared when signing out. The platform clears private account data held by the app and disables protected routes until a new session is created. Files the user intentionally saved belong to the browser or operating-system download area and remain under the user's control.

## Outstanding acceptance and implementation

| Owner | Dependency or remaining work | Acceptance check |
| --- | --- | --- |
| Admissions IT and admissions owner | Approved SMTP relay, a real test mailbox, staging malware scanner and attachment retention decisions. Extend sponsor/international steps and petitions once routes are approved. | Send one fictional reference through the relay, open it in the mailbox and submit once. Exercise clean, pending, rejected and unavailable scanner states and verify file authorisation after reviewer reassignment. |
| Identity team and privacy owner | Selected tenant, stable identity link, MFA/recovery policy, account merge and leaver processes. | Activate a fictional dual-affiliation user, revoke the account, then try the old sessions and direct file links on both clients. |
| Registrar, adviser and HR | Approve institutional credit and succession policies, dates, delegated authority and workload. Extend programme changes, allocation and academic petitions after approval. | Reconcile the fixture by hand, review a later cohort with a separate policy, and verify as-of authority before and after appointment changes. |
| Student services and accessibility lead | Remaining dashboard actions, refresh-safe deep links and an available screen reader. | Complete a registration and staff approval using a keyboard and a screen reader at 390px and larger text. Confirm focus, errors and same-tab expiry. [WCAG 2.2](https://www.w3.org/TR/WCAG22/) |
| Timetable and exam operations | Recurring meetings and holiday exceptions, cross-campus time zones, exam adjustments, allocation and publication policy. | Move one occurrence across a daylight-saving boundary and reconcile an adjusted examination entry with the invigilator list. |
| Library, finance and research owners | Loss and damage rules, settlement sandbox, provider contracts and protected manuscript storage. | Reconcile one damaged or waived loan, a partial refund down to the currency unit, and the exact thesis revision under examination. |
| Integrations and language owners | Authoritative system choices for LMS, Koha, finance and people. Reviewed translations and locales if adopted. | Replay a signed event twice in an approved sandbox and check the ledger or roster. Run right-to-left data entry and document export with reviewed text. |
| IT operations | Authorized staging DNS, TLS and test accounts, defined load targets, monitored workers, and a timed operational recovery drill. | Deploy Caddy/Gunicorn/PG17 under HTTPS and repeat the two-client journey. Restart workers, restore private bytes and snapshots, and compare latency and row invariants to the institution's targets. |
| Device acceptance owner | A reachable LAN or staging origin, signing certificate for release and Android file pick/save acceptance. | Build for the actual origin, install by matching digest, then compare a saved CSV and validate force-stop, network loss and account switching. |
| Academic records and privacy owners | Official recipient delivery and a correction/reissue policy. | Correct one released mark after an award and verify a new issuance retains the original snapshot and recipient history. |

The workflow references are examples of student outcomes. Alderwick uses its own interface and pilot rules. [Oxford Student Self Service](https://www.ox.ac.uk/students/academic/guidance/student-self-service) · [Harvard GSE Academic Advising Report](https://registrar.gse.harvard.edu/teaching/academic-advising-report) · [Stanford enrolment troubleshooting](https://studentservices.stanford.edu/my-academics/enroll-classes/enrollment-troubleshooting) · [NUS CourseReg](https://www.nus.edu.sg/coursereg/about_coursereg.html)

## Windows PostgreSQL exploratory benchmark

PostgreSQL 17.12 UTF-8 on AMD64 Windows, eight visible logical CPUs. Four threads made 100 requests with 1,000 added fictional students, 101 added sections, 2,000 preloaded enrolments and a 1,000-row roster. Tests and device setup were also using the host. Institution traffic, latency and recovery targets are pending.

| Operation | Requests | p50 ms | p95 ms | p99 ms | SQL queries | HTTP errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Opening registration | 20 | 1,119.45 | 3,817.9 | 6,954.4 | 33–40 | 0 |
| Department report | 20 | 842.95 | 5,141 | 5,279.9 | 21 | 0 |
| 1,000-row roster CSV | 20 | 452.3 | 1,901.5 | 2,678.2 | 8 | 0 |
| Sign-in | 20 | 5,550.3 | 11,416.4 | 12,661.8 | 9 | 0 |
| Scoped registration read | 20 | 1,798.4 | 7,422.8 | 8,246.2 | 15 | 0 |

Exactly ten opening requests enrolled and ten waitlisted. Every export contained the header and 1,000 rows. To reproduce, use a separate freshly seeded PostgreSQL database and set the benchmark opt-in and demo password in that terminal. Run `python manage.py shell -c "exec(open('checks/benchmark.py', encoding='utf-8').read())"`. The benchmark writes fictional data.

## Archived Alderwick 0022 acceptance

Database migrations 0020–0022 extend release 0019. Every migration through 0019 and the Flutter client sources, compiled Web assets and emulator APK are byte-identical to the delivered 0019 versions. This release changes Django, dynamic portal actions, deployment settings, checks and documentation. No new Flutter build or device installation is claimed. Gradle identifies the included Android variant as debug, version 1.0.0 (code 1), package edu.alderwick.alderwick_university. Its APK v2 RSA/SHA-256 signature and payload matched the Android Debug certificate. The build-time origin is http://10.0.2.2:8000. ARTIFACTS.sha256 provides per-file hashes.

| Journey | Backend | Desktop Chrome 1280px | Phone-width Chrome 390px | Installed Android | External staging |
|---|---|---|---|---|---|
| Sign-in, private dashboard, reload, sign-out | 0019 baseline and current Django suite | Registrar and student passed | Registrar and student passed | Pending | Pending |
| Registration and reporting | Concurrent final seat, reserved seat, cohort totals and access control passed | Registrar independently saw the changed student and downloaded a CSV matching API values | Student2 opened timetable, joined full section, refreshed and retained registration; direct restricted roster denied | Pending | Pending |
| Staff | Two appointments, historical view, dated reporting authority and direct CSV denial tested | Directory, chart and reports opened | Same three screens opened | Pending | Pending |
| Admissions and confidential references | Scope, original account references, external invite, resend, revoke, expiry, replay denial and privacy passed using Django test email backend | Applicant used Flutter file picker; browser downloaded matching authorized bytes | Another signed-in student denied access | Pending | Real SMTP/scanner pending |
| Library, finance, grades, degree and thesis | Existing 0019 regression journeys included in current suites | Full journeys pending | Full journeys pending | Pending | Providers and operational acceptance pending |
| Session expiry | Protected downloads denied after cookies cleared | Clearing cookies and reloading returned to sign-in | Sign-out and profile denial passed | Keystore, restart and account switching pending | IdP and TLS pending |

### Commands and evidence

- Baseline 0019: `python manage.py test` on UTF-8 PostgreSQL 17.12 passed all 41. SQLite passed 40 with one PostgreSQL-only skip. Previous release recorded PostgreSQL 16.2 independently.
- 0022: same command, PostgreSQL 17.12 passed all 48; SQLite passed 46 with both row-lock concurrency tests skipped. `python manage.py makemigrations --check --dry-run` reported no drift. New tests include concurrent scheduled releases versus a live enrolment, disabled policy, credential rotation, application privacy, historical grant cutoff and stable section pagination.
- Upgrade and recovery: seeded 0019 on PostgreSQL 17.12. Included representative attachments with binary bytes, a released grade, payment, loan, award snapshot and issued transcript. Compared original field values and primary keys for all 384 campus/auth rows after migration. Copied the cleanly stopped disposable PostgreSQL cluster, started the independent restored copy, and compared all 388 upgraded rows and their values. The four added rows are permissions for external references. Source checks excluded sessions and framework migration timestamps.
- Browser: Google Chrome for Testing 158, headless. `checks/browser_sessions.py`, `checks/registration_browser.py` and `checks/browser_documents.py` run against a disposable seeded Django server serving the packaged Flutter bundle. Registration test consumes the fresh section/queue state. Document test checks bytes after a real browser download via the authorized URL. User impersonation and browser cookie injection were not used for client sign-in.
- Flutter 0019 evidence: analysis and 4 tests passed, Web and APK compilation passed. Native client session tests used in-memory secure storage. This release keeps the identical Dart/Kotlin sources and binaries; Flutter tests and builds were not repeated. The Windows launcher requires Windows PowerShell for platform acceptance. Its server, pip requirements, migrate, seed and Web sign-in operations were exercised on Linux.

### Concurrent pilot sample

PostgreSQL 17.12 UTF-8, isolated x86-64 host, 9 visible logical CPUs. Added 1,000 fictional students, 101 sections and 2,000 enrolments, including a 1,000-row roster. Four threads ran 60 interleaved requests through Django's request stack with server-side permissions and PostgreSQL storage. Login was outside measured time. This sample excludes network and device rendering time.

| Operation | Requests | Median ms | P95 ms | SQL queries | HTTP errors |
|---|---:|---:|---:|---:|---:|
| Register at opening | 20 | 157.2 | 292.0 | 31–38 | 0 |
| Report | 20 | 123.35 | 167.7 | 21 | 0 |
| Download 1,000-row section CSV | 20 | 72.45 | 125.7 | 8 | 0 |

The opening admitted exactly ten and waitlisted ten. To repeat, restore a disposable fully seeded PostgreSQL copy, set ALDERWICK_DISPOSABLE_BENCHMARK=1 and run checks/benchmark.py via manage.py shell. This benchmark writes data. Production capacity targets require institutional dataset and traffic assumptions.

### Open acceptance and implementation work

| Area | Remaining work or dependency |
|---|---|
| Devices | This host had no attached Android device, MyPhone AVD, Android runtime, USB device or KVM. Real installation, native back, Keystore, selecting/saving files, Android confirmation of registrar changes, LAN routing and same-origin deployed HTTPS remain untested. |
| Browser and accessibility | Full nested page deep linking and restoring each selected filter, browser history, switching users in one live tab, PWA installation, keyboard and screen-reader audits, reviewed RTL text and WCAG acceptance remain open. |
| Staff and identity | Real identity provider, MFA, invitation/activation, revocation and recovery integration; full succession policy, workload allocation against approved teaching and thesis capacity for a term. The dated grants ship in Django Admin; review existing explicit grants. |
| Academic operations | Timetable recurrence, exceptions and controlled notification on reschedule, exam accommodations, repeated-course and programme-change audit rules, recipient-specific official document delivery. |
| Admissions and petitions | Test real mail delivery, quarantine worker and file retention policy. Configurable petition stages, international sponsor steps and integrated account activation remain open. |
| Library, finance and research | Lost/damaged disputes, fine-free rules, provider settlement import and discrepancies, versioned private manuscript repository, alumni eligibility, LMS and Koha integrations. Confirm external interfaces and operating policies before connecting. |
| Production | Windows installer execution, public DNS/TLS, live Caddy deployment, identity tenant, monitored job operation, accessibility sign-off, realistic peak-load acceptance and a timed operational recovery rehearsal remain open. |

Workflow references used for comparison include Oxford Student Self Service, Harvard GSE Academic Advising Report, Stanford Enrollment Components and Troubleshooting, and NUS CourseReg. Alderwick uses its own registrations, queue order and access rules. Institutional owners must approve policy, retention, integration ownership and production release.
