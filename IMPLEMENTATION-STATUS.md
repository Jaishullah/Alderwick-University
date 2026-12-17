# Current pilot 0026

Pilot 0026 adds registration history, session-expiry handling and an outcome lookup for a registration response lost after a commit. Read `RELEASE-ACCEPTANCE.md` for the Windows verification and integration status.

## Separate milestones

- Timetable recurrence and exam scheduling.
- Academic document correction and recipient-specific reissue.
- Library and finance expansion, including approved settlement sandbox work.
- Wider institutional identity, provider and production integration.

## Archived pilot 0025

See RELEASE-ACCEPTANCE.md for the current release. The results below are previous milestones.

Migrations 0023–0025 add committed external reference delivery, approved supervisor-only continuity and versioned degree policies. The rebuilt Flutter Web and emulator Android clients support scoped registration paging, roster return and an availability preview. The 0022 calculation remains the default for existing curriculum assignments. Read the active acceptance matrix for observed results and the work assigned to each owner.

# Release 0019 verification

| Check | Result |
|---|---|
| Django `manage.py test`, PostgreSQL 16.2 UTF-8 | 41 passed. |
| Django `manage.py test`, SQLite | 40 passed. One PostgreSQL concurrency test skipped. |
| Upgrade and restore | Migrated a populated 0017 PostgreSQL database to 0019 and compared original column values across 365 campus and auth rows. Restored the upgraded backup into a separate database and compared all 381 rows in scope, including private file bytes. |
| Flutter 3.24.3 | Static analysis passed. Four Flutter tests passed, including live Django session tests using an in-memory substitute for Android secure storage. |
| Flutter Web release build | Passed. The compiled app is included under frontend/build/web. Django served it under /app/. |
| Headless Chrome | Registrar and student each signed in at 1280px and 390px, restored the session on reload, fetched their own role and dashboard, signed out and received a 403 on the protected profile. Registrar opened the directory, chart and reports at both widths. Widget tests exercised chart and report drill-down. |
| Android debug build | Flutter produced a universal APK for the emulator backend. APK v2 RSA signature, signed payload digest and ZIP integrity checked. |
| Android runtime | No emulator or physical device was available for installation. Android Keystore persistence, device file pick/save, native restart, roster denial on-device and sign-out require device acceptance. Live client tests covered equivalent API requests. |
| Staging and wider journeys | Windows PowerShell, PostgreSQL 17, public HTTPS, PWA installation, browser file downloads, complete multi-role journeys and external integrations await acceptance. |

The 0019 changes add four backend tests covering reference privacy and assignment scope, reserved seats, hold expiry and loan rules, and atomic cohort imports. Other institutional gaps below remain open unless specifically superseded here.

## Archived 0017 assessment

The following evidence and pending items describe the earlier source-only release.

# Institutional backend milestone through migration 0017

Input archive SHA-256: fc4c638bcfcac199aa52167e179e15cb5e27e26f7da19b13ec1d4c1a8a20abdb. Migrations 0001–0010 are unchanged. All test and benchmark data were fictional.

## Verification by environment

| Environment | Result |
|---|---|
| Supplied source, PostgreSQL 16.2 UTF8 | 26/26 passed |
| Supplied source, SQLite | 25 passed, one PostgreSQL row-lock test skipped |
| Delivered source, PostgreSQL 16.2 UTF8 | 37/37 passed in 19.933 seconds |
| Delivered source, SQLite | 36 passed, one PostgreSQL row-lock test skipped |
| Database upgrade and restore | Fresh 0010 database migrated to 0017. Compared original columns of all 308 original campus/auth rows. Restored 365 upgraded rows in those tables, including private file bytes, issued snapshot and receipt. Both comparisons passed. Additional rows include generated Django permissions and institutional demo records. |
| PostgreSQL 17, Windows and Docker | Compose targets 17. The available PostgreSQL runtime was 16.2. Docker Desktop and Windows were unavailable. |
| Flutter and Dart | Shared source and screen test included. No Flutter or Dart SDK executable in this environment. pub get, flutter analyze, widget tests, Web compilation and APK compilation could not run on the delivered source. No previous bundle is included. |
| Browser, PWA, Android | No current bundle or APK to install. Current sign-in, reload/restart, downloads, account switching, screen reader, deep-link navigation and home-screen installation remain unverified. Actual MyPhone and physical devices were unavailable. |
| Deployment and integrations | Configuration only for Caddy/Gunicorn HTTPS. No deployed hostname, identity provider, payment provider, Koha/LMS contract, external delivery credentials, or running malware scanner was provided. Scanner adapter acceptance was exercised with a test double. |

The project targets Flutter 3.24.3 / Dart 3.5, JDK 17, Gradle 8.3, AGP 8.1.0 and Kotlin 1.8.22. Android minSdk is 23. No Flutter version increase was introduced. The execution host provided JDK 21, without an Android SDK or adb. An earlier environment's Flutter invocation was stopped by automatic approval review after an unexpected cloud metadata access. It supplies no evidence about this version's UI.

## Phase results and remaining work

| Phase | Changes and verification | Remaining work or dependency |
|---|---|---|
| 0 Foundation | Confirmed the supplied archive, dual database baseline and fresh/upgrade paths. Kept external Android signing, same-origin sessions, private cache policy and PWA manifest. Development server recognizes HTML navigation under /app/. | Build both clients; exercise secure same-origin staging, deep links, installation and real session persistence. |
| 1 Portal and APIs | Flutter role-context selector filters service navigation. Database-side barcode/title/author/subject/ISBN/branch search and 25-copy pagination. Legacy unpaged route retained. Tested stable two-page results. | Dedicated screens for remaining generic modules, broader pagination and search, WCAG 2.2 AA review and assistive-technology testing. |
| 2 Staff | Dated operational units, optional supervisor appointment, structured dated expertise and supervision capacity, explicit security-supervisor roster scope. Central HR can select a position and record an approval. Existing staff and notes preserved. | Complete activation/invitation lifecycle, period-specific allocation against capacity, supervisor succession policy and wider HR scoping. |
| 3 Reporting | Shared grouped source for totals, API and aggregate CSV. Partner department gets aggregate visibility without roster access. Numeric department_metrics alongside legacy fields. Term registration carries explicit cohort and class year. Date limits affect meetings. Full occupancy determines seats remaining even when filtering students. Tested filtered roster/CSV and restricted direct access. | Institution must populate historical cohort/year. Larger concurrent acceptance and aggregate-only policy review. |
| 4 Admissions and requests | Named offer conditions with deadlines and verification required before clearing conditions. Up to ten private TXT/PDF/PNG/JPEG files per application. Binary files remain inaccessible until a scanner returns clean. Approved downloads check scope. | Assigned admission reviewers, confidential referees, international/sponsorship roles, official retention, check-in and configurable multi-step petitions. Deploy current signatures and a monitored scan worker. |
| 5 Academics | Section-specific registration window, authorized cross-registration and linked-section rules share eligibility logic with promotion. Adviser-scoped versioned audits, elective credit groups, course recognition, graduation application, registrar award confirmation with frozen decision snapshot and configured ceremony booking. Original scheduling, grade revisions and frozen transcripts retained. | Reserved seats, recurrence/exceptions, reschedule notifications, exam accommodations, full institutional repeat, substitution and exception semantics, authenticated official document delivery. |
| 6 Library and finance | Catalogue pagination, transfer receipt token for repeat requests; private ledger adds scholarship, sponsor, waiver, charge and instalment records. Independent refund proposal/approval when configured. Tests confirm no self-approval, credit replay safety and unchanged balance on scheduling instalments. | Lost/damaged item charges and extended loan policies, Koha contract, provider settlement import, callbacks and currency-localization policies. Local ledger uses GBP. |
| 7 Research and campus | Student milestone, thesis repository reference, supervisor recommendation, distinct examiner assignment, private review, viva scheduling, correction/resubmission and released outcome. Accessibility, housing and careers cases use designated grants, student submission and outcome. | Actual manuscript repository, LMS, multilingual UI and reviewed RTL translations, alumni casework and external notification delivery. |
| 8 Deployment | Repeated PostgreSQL backup/restore with private data checks; measured report, export and catalogue reads. Role and record boundaries exercised in tests. | PostgreSQL 17 and HTTPS staging, identity provisioning/revocation, production secrets, device acceptance, concurrency/load targets and institutional sign-off. |

## Acceptance journeys

| Journey | Backend evidence | Web browser | Android runtime |
|---|---|---|---|
| A Admissions | Draft/upload/privacy, conditions and onboarding covered across multiple tests. Binary quarantine/download tested using simulated scan result. | Pending | Pending |
| B Student academic record | Registration, failed swap rollback, exam, released marks, credit progress, request and frozen issuance covered in separate tests. | Pending | Pending |
| C Staff | Multi-appointment history/cycles, position selection, structured approvals, reporting and staff privacy checks. No single end-to-end UI run. | Pending | Pending |
| D Reports | Cohort counts, filtered exports, full occupancy and direct roster denial passed. | Pending | Pending |
| E Circulation | Loan/hold scope and transfer-in-transit/receipt covered. Token-aware duplicate receipt implemented; complete borrower-to-destination journey on a client pending. | Pending | Pending |
| F Finance | Partial payment, duplicate references, refund postings, independent authorization, credits and instalments passed. Provider settlement reconciliation pending. | Pending | Pending |
| G Research | Milestone → released feedback → thesis reference → examiner review → viva decision passed; student could not see private review. | Pending | Pending |
| H Sessions | Django session, profile, role, logout and CSRF tests passed. | Pending | Pending, including Keystore |
| I Upgrade | Fresh tests, original row comparison and restored upgraded snapshot passed. | Database check | Database check |

## Measured workload

PostgreSQL 16.2 UTF8 on the local test host. Added 300 synthetic sections and 1,000 copies to the demo, giving 304 sections and 1,006 copies. Authenticated registrar, Django test client, five sequential reads per URL, median elapsed wall time. The timetable was the registrar's personal view. These are local read measurements, not an institutional peak-load trial.

| Read | SQL queries | Median |
|---|---:|---:|
| Department report JSON | 21 | 66.8 ms |
| Department aggregate CSV | 17 | 49.7 ms |
| First barcode-search page, 25 copies | 8 | 10.5 ms |
| Staff directory | 5 | 9.1 ms |
| Personal timetable | 3 | 4.7 ms |

## Reproduction and operations

Django commands executed on both engines: `python manage.py test`. Schema check: `python manage.py makemigrations --check --dry-run`. PostgreSQL was initialized with `initdb --encoding=UTF8 --locale=C` and verified with `SELECT current_setting('server_version'), current_setting('server_encoding')`. Upgrade drill: migrate the original source, seed_demo, seed_phase2, insert a fictional private file, issued record and receipt, point upgraded source at the same disposable database, migrate, compare rows, run seed_institutional twice, pg_dump -Fc, createdb, pg_restore --exit-on-error, compare restored records. Database backups contain private documents and must inherit the same access controls. Restore into a separate database, verify, then switch the service. Keep a pre-upgrade source/database pair available for recovery.

For local and production commands use README.md. Set up staging with an institutional hostname and separate secrets, then check /health/ready/, /app/, Django Admin and /api/v1/me/ before and after authentication. Verify identity linking against an immutable provider identifier, scoped role provisioning, MFA, deprovisioning, expired sessions and logout using two test accounts before enabling institutional sign-in. The identity owner must supply provider choice, test tenant, client registration, redirect URLs, group mappings and revocation policy.

Institutional decisions remain with the registrar (admissions conditions, credit and award rules), HR (directory visibility, reporting lines, supervision capacity), finance (approval thresholds, funding categories and settlement), library (holding/charging rules), IT and privacy officers (SSO, scanning, retention, recovery and accessibility). No live institutional service was used.
