# Alderwick University | Combined pilot 0022

Open START-HERE.md for this package. Its emulator APK is under artifacts/android/. RELEASE-ACCEPTANCE.md records current results.

## Product demo

[![Watch the 60-second Alderwick University demo](artifacts/demo/demo-preview.webp)](artifacts/demo/alderwick-university-demo.mp4)

The [60-second walkthrough](artifacts/demo/alderwick-university-demo.mp4) shows the web student workspace, an Android student joining the waitlist for a full lecture, and the same registration appearing in the web registrar roster. The recordings and screenshots use fictional demo records.

### Web screenshots

| Student workspace | Degree progress |
| --- | --- |
| [![Student dashboard with university services and personal metrics](artifacts/demo/web-student-workspace.webp)](artifacts/demo/web-student-workspace.webp) | [![Expanded degree progress for the BSc Computer Science curriculum](artifacts/demo/web-degree-progress.webp)](artifacts/demo/web-degree-progress.webp) |
| **Library catalogue** | **Registrar roster** |
| [![Library catalogue with an expanded book copy and availability](artifacts/demo/web-library-catalogue.webp)](artifacts/demo/web-library-catalogue.webp) | [![Registrar roster showing the student's waitlisted registration](artifacts/demo/web-registrar-roster.webp)](artifacts/demo/web-registrar-roster.webp) |

### Android screenshots

| Student workspace | Waitlist preview | Confirmed registration |
| --- | --- | --- |
| [![Alderwick student workspace on Android](artifacts/demo/android-workspace.webp)](artifacts/demo/android-workspace.webp) | [![Full lecture preview showing zero available seats and the expected waitlist outcome](artifacts/demo/android-waitlist-preview.webp)](artifacts/demo/android-waitlist-preview.webp) | [![Course registration showing the student is waitlisted](artifacts/demo/android-waitlist-confirmation.webp)](artifacts/demo/android-waitlist-confirmation.webp) |

[Download the Android emulator APK](artifacts/android/Alderwick-Emulator-Debug.apk).

## Run locally

Open the folder containing `manage.py` in VS Code. For a fresh local SQLite demo, install Python 3.12 and run the following in PowerShell. The distribution ZIP includes the compiled web app. From a GitHub clone, install Flutter so the launcher can build the web app on first run.

```powershell
.\Start-Alderwick.ps1 -Demo
```

Open http://127.0.0.1:8000/app/ in Chrome. Sign in as `hr`, `dean`, `head`, `registrar` or `student` using the fictional demo password `Alderwick-Demo-2026`. Django Admin is at /admin/. Stop Django with Ctrl+C. On subsequent starts run `.\Start-Alderwick.ps1`. Use `-RebuildWeb` after editing Dart. Existing databases should be backed up and migrated without the fresh demo flag.

## Install the supplied APK on MyPhone

Leave Django running. In a second PowerShell terminal, use the bundled APK and run the following. Wait for MyPhone to finish booting. Substitute the device ID reported by adb if it differs.

```powershell
flutter emulators --launch MyPhone
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
& $adb devices -l
& $adb -s emulator-5554 install -r .\artifacts\android\Alderwick-Emulator-Debug.apk
& $adb -s emulator-5554 shell am start -n edu.alderwick.alderwick_university/.MainActivity
```

The supplied APK targets http://10.0.2.2:8000 on the emulator. For device restart acceptance, sign in, press Home, then run the next two commands. Confirm the account returns, sign out, and check the protected roster again.

```powershell
& $adb -s emulator-5554 shell am force-stop edu.alderwick.alderwick_university
& $adb -s emulator-5554 shell am start -n edu.alderwick.alderwick_university/.MainActivity
```

Django prints requests in its terminal. To watch Android runtime errors, run `& $adb -s emulator-5554 logcat -s AndroidRuntime:E`. Stop logging with Ctrl+C. If a locally built version is already installed under a different debug key, Android can reject an update. Preserve any local app data you need before removing that installation.

## Changes since 0017

This version adds assigned admissions review and confidential referee responses, programme seat reservations, copy-specific loan policies and hold expiry. The catalogue pagination fix and CSV download controls are included in the shared frontend. For term registrations, prepare a UTF-8 CSV with the exact headers `student_id,term_id,cohort,class_year`. The student ID is the institutional ID. Run the preview first.

```powershell
.\.venv\Scripts\python.exe manage.py import_cohorts .\cohorts.csv
.\.venv\Scripts\python.exe manage.py import_cohorts .\cohorts.csv --apply
```

See IMPLEMENTATION-STATUS.md for current verification and outstanding device and institutional checks.

To exercise the new services, sign in as applicant and save a draft. Attach a UTF-8 .txt statement, submit, and switch to registrar to review and offer. Return as applicant to accept, then as registrar to clear conditions and onboard. The student can register for sections and submit a transcript request. Head and registrar decisions appear in the student's timeline. The issued demo transcript preserves the released marks and revision numbers at issuance.

## Staff management and class reports

Open the extracted Alderwick-University folder in VS Code. With Docker Desktop running, use the following commands in PowerShell. If upgrading an existing database, apply migrations and omit both seed commands unless you specifically want demo records. The original demo seed requires an empty database.

```powershell
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_demo
docker compose exec web python manage.py seed_phase2
docker compose exec web python manage.py seed_institutional
cd frontend
flutter pub get
flutter analyze
flutter test
flutter build web --base-href /app/ --pwa-strategy=none
Start-Process http://localhost:8000/app/
```

For SQLite, use the Python environment instructions below, run the same migrate, seed_demo and seed_phase2 commands with the virtual environment's python.exe, and start manage.py runserver. Use hr, dean, head or registrar with the fictional password Alderwick-Demo-2026.

- HR: open Staff directory, create a profile, expand the person to assign an appointment or edit expertise. Use an appointment's menu to change its supervisor or end it. The end date is inclusive. A supervisor change after the start date creates a dated successor appointment. New accounts have unusable passwords until an administrator provisions access. Central HR and system administrators can view history and change staff records. Department or campus HR grants alone do not confer central HR authority.
- Head or dean: browse the organization within the assigned department or campus. Enter Specialist search and select research, teaching, specialization or supervision to search one field. Expand Directory filters to combine campus, faculty, department and title. The extended seed preserves existing expertise notes and demonstrates separate research, teaching and availability.
- Registrar: open Department reports, choose a term, campus, programme or section type, then expand campus, faculty, department and programme to reach the roster. The Web roster CSV uses the existing authenticated Django CSV route. Personal duties are available from the dashboard.
- Programme filters use explicit section-to-programme links. Existing sections without mappings appear under Programme unassigned. The demo extension sets sample mappings. Cohort and class year use explicit per-term registration values. Blank historical values stay unknown. Group filters restrict student counts and roster rows. Capacity and seats remaining include the full class. Date ranges apply to meeting counts only. Home headcount uses active registration and a programme affiliation effective at term end. Sections and enrolled people are distinct at university scope. Workload counts distinct assigned sections within the selected report filters. A student in multiple offerings appears once in the overall unique count. Roster and CSV rows retain each enrolment status.

## Flutter Web and Android

Use Flutter 3.24.3, JDK 17 and Android Studio with Android SDK tools. The project root contains manage.py. Use VS Code PowerShell from this directory. The Windows web instructions below apply to the shared Flutter frontend. PostgreSQL remains the default with Docker Compose. The commands here use the SQLite development option.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
# First run on an empty development database only
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py seed_phase2
$env:DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1,10.0.2.2"
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

In a second VS Code terminal:

```powershell
cd frontend
flutter pub get
flutter analyze
flutter build web --base-href /app/ --pwa-strategy=none
Start-Process http://localhost:8000/app/
flutter emulators --launch MyPhone
flutter devices
# Substitute the emulator ID shown by flutter devices when different.
flutter run -d emulator-5554 --dart-define=API_BASE_URL=http://10.0.2.2:8000
```

To build and install a standalone debug APK, stop flutter run with q, then run from frontend:

```powershell
flutter build apk --debug --dart-define=API_BASE_URL=http://10.0.2.2:8000
Copy-Item build\app\outputs\flutter-apk\app-debug.apk Alderwick-University-Android-Debug.apk
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" -s emulator-5554 install -r Alderwick-University-Android-Debug.apk
```

For a physical phone, find your PC's Wi-Fi IPv4 address with ipconfig. On a trusted private network, add that address to DJANGO_ALLOWED_HOSTS, start Django on 0.0.0.0:8000, allow that port on the private firewall profile, and use the PC address in API_BASE_URL. The existing Docker configuration binds to loopback. Use the SQLite instructions above for LAN testing or deliberately configure the Compose web port and host allowlist for that network.

For a deployed service, host Web at /app/ on the Django API origin. Build Android with the same backend origin, for example `flutter build apk --release --dart-define=API_BASE_URL=https://campus.example.edu`. Configure institutional release signing before distributing a release. Android debug allows local HTTP. Other builds require HTTPS.

Android uses Django session and CSRF cookies. Its client stores cookies per server origin in app-private preferences encrypted with an Android Keystore AES-GCM key. The app restores the session by fetching the profile on startup. Django invalidates the session on sign-out. Browser cookies continue to be managed by the browser. App installation, Keystore behavior and device restart checks require a device or emulator.

For device acceptance, sign in as registrar, search Cybersecurity, expand the organization chart, open a department report and section roster, then close and reopen the app. Verify the registrar identity before signing out. Sign in as student and check that section rosters outside the account's scope are inaccessible. Demo password: Alderwick-Demo-2026.



## Phase 1 | Flutter Web and Django REST API

Open the extracted **Alderwick-University** folder in VS Code and use PowerShell. Install Python 3.12 and Flutter (this project supports Flutter 3.24.3 and Dart 3.5 or later). Verify they are on your PATH with `py -3.12 --version` and `flutter --version`.

### Start with PostgreSQL

Start Docker Desktop. From the project root:

```powershell
docker compose up --build -d
docker compose logs web
docker compose exec web python manage.py seed_demo
```

Wait until the web logs show the development server before seeding. Seed once for a new database only.

### Or start with SQLite

From the project root, run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py seed_phase2
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Keep the server running. Skip the seed step if this is an existing populated database.

### Build Flutter and open it

In a separate VS Code PowerShell terminal:

```powershell
Set-Location frontend
flutter pub get
flutter analyze
flutter build web --base-href /app/ --pwa-strategy=none
Start-Process 'http://localhost:8000/app/'
```

The Django development server serves the compiled frontend and the API from the same origin. For Docker, Compose mounts the Flutter directory read-only. Build on the host, then refresh the browser. Repeat the build command after changing Dart code. This workflow uses Flutter builds and browser refresh, without a separate Flutter dev-server origin. Django Admin is at [http://localhost:8000/admin/](http://localhost:8000/admin/) and the original Django workflow screens are at [http://localhost:8000/](http://localhost:8000/).

Try **registrar** and **student** with the fictional password **Alderwick-Demo-2026**. The registrar sees authorized section and application counts. The student sees only personal registration, enrolment, and loan counts. Sign out before switching accounts.

The Flutter client uses Django session cookies and obtains a masked CSRF token from `/api/v1/csrf/`. Sign-in and sign-out use POST with `X-CSRFToken`. Protected GET endpoints use the existing Django account and access rules. For deployment, serve compiled Flutter files at `/app/` and forward `/api/` to Django on the same HTTPS origin. The built-in asset view is development-only.

### Stop and test

Run `docker compose exec web python manage.py test` for PostgreSQL, or `.\.venv\Scripts\python.exe manage.py test` for SQLite from the project root. Stop with `docker compose down` or Ctrl+C in the SQLite server terminal.

## Existing Django workflows

A runnable Django development release for a fictional university. It reuses the Alderwick visual identity and campus image from the original ZIP. The application stores data in a shared database, with PostgreSQL as the Docker Compose default and SQLite available for local development.

## Windows PowerShell in VS Code

Extract the ZIP and open the **Alderwick-University** folder. From its VS Code terminal, run:

```powershell
docker compose up -d --build
docker compose logs web
docker compose exec web python manage.py seed_demo
```

The web logs should show the Django development server after migrations. Visit [http://localhost:8000](http://localhost:8000). Run tests or stop the app with:

```powershell
docker compose exec web python manage.py test
docker compose down
```

Stopping Compose retains the PostgreSQL data volume. To erase and rebuild the **disposable development data only**, start Compose and run `docker compose exec web python manage.py seed_demo --reset`. This erases all application records in that database before seeding.

### Local run without Docker

Use Python 3.12 or later. The commands below run on PowerShell without activating a virtual environment.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py seed_phase2
.\.venv\Scripts\python.exe manage.py runserver
```

To run the test suite, use `.\.venv\Scripts\python.exe manage.py test`. Press Ctrl+C to stop the server. SQLite data stays in the extracted folder. The PostgreSQL concurrency test skips on SQLite.

## Demo accounts

The password for all fictional demo accounts is **Alderwick-Demo-2026**.

| Username | Workflow |
| --- | --- |
| applicant | Start an application or accept the seeded offer |
| registrar | Review offers, clear onboarding conditions, onboard an applicant, review results, and view department reports |
| student / student2 | Register for sections, reserve library copies, and view personal results and invoices |
| faculty | View assigned sections and submit marks for current enrolments |
| head / dean | View department or campus reports within the seeded assignment |
| librarian | Manage circulation for the North Library |
| finance | Record fictional payments against invoices |
| security | View personal duty assignments |
| hr / leader | View staff directory and appointments |
| administrator | Use Django Admin to manage institutional master data and permissions |

### Try the core workflows

1. Accept the seeded offer as `applicant`. Sign in as `registrar`, clear the conditions, and onboard the applicant. Sign back in as the applicant and visit Courses and enrolment.
2. Register `student` and then `student2` for the one-seat Data Structures lecture. Drop `student` and check the result as `student2`.
3. After enrolling a student, submit a mark as `faculty`. Approve and release it as `registrar`, then check the result from the student's account.
4. Check out North Library copy ALD-01-01 to `student` as `librarian`. Reserve it as `student2`, then return it as `librarian`.
5. As `finance`, post a partial payment against Maya Chen's invoice. Repeat it with the same reference and amount, then verify that the balance changed once.

## Reporting definitions

Department reports count distinct catalogue courses, distinct sections, recorded meetings, unique students taught, and distinct section instructors. Home students have active registration and the relevant programme affiliation at the end of the selected term. Only enrolled records contribute to students taught. A cross-listed section can appear for more than one authorized department, while the overall section and student counts deduplicate records. The dates filter meeting counts. Department-to-section links expose rosters only when the account has permission. CSV exports include the registration status so waitlists and drops can be distinguished from active enrolments.

## Workflow references

- Oxford [Student Self Service](https://www.ox.ac.uk/students/academic/guidance/student-self-service)
- Cambridge [CamSIS student records](https://www.cambridgestudents.cam.ac.uk/process/manage-your-student-information/student-record-camsis)
- Harvard [Academic Advising Report](https://registrar.fas.harvard.edu/academic-advising-report-aar)
- Stanford [Student Services](https://studentservices.stanford.edu/)

## Development scope and production work

This release supports basic section registration, recorded class meetings, offer-to-student onboarding, directory and reporting, assessment release, copy-level library circulation, charges and partial payments, calendar events and personal security duties. Some master data is maintained through Django Admin. Registration checks active term registration, holds, campus, published registration dates, meeting overlaps, and seat availability. More granular institutional rules need validation and implementation.

Pending items include prerequisite and consent policies, reserved seats, credit limits, recurring scheduling, exam entries, safe grade corrections, degree audit, transcripts, research progression, private files and referee submissions, international onboarding, leave and onboarding queues for staff, library transfers and item-specific fine policies, full finance reconciliation and refunds, notifications, and the broader campus-service modules. Institutional SSO, MFA, payments, LMS, Koha, and email are future integrations. For Koha, decide which system owns borrowers, holdings, and circulation before implementing an authenticated connector.

Before any institutional deployment, configure separate environment-based secrets, HTTPS and approved hosts, a production WSGI server and static files, scoped SSO and MFA, secure document storage, reviewed retention rules, operational logging, and recovery procedures. Use PostgreSQL with restricted roles and review concurrent scheduling and registration before real data is enrolled. Example local PostgreSQL backup and restore commands for a disposable database:

```powershell
docker compose exec db pg_dump -U alderwick -d alderwick -Fc -f /tmp/alderwick.dump
docker compose cp db:/tmp/alderwick.dump ./alderwick.dump
docker compose cp ./alderwick.dump db:/tmp/alderwick.dump
docker compose exec db createdb -U alderwick alderwick_restore
docker compose exec db pg_restore -U alderwick -d alderwick_restore /tmp/alderwick.dump
```

## Upgrade an existing SQLite installation

Stop Django with Ctrl+C. From the previous project folder in PowerShell, use the actual extracted destination path below. Preserve your original installation until the upgrade is verified.

```powershell
$upgrade = 'D:\Alderwick-Pilot\Alderwick-University'
Copy-Item db.sqlite3 "$upgrade\db.sqlite3" -ErrorAction Stop
Set-Location $upgrade
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py runserver
```

For PostgreSQL, take the dump above, verify it in the restore database, then run the new source against the existing volume and run migrate. Keep the original Compose project name or explicitly select it with docker compose -p YOUR_EXISTING_PROJECT. A new project name selects a different volume.

## HTTPS deployment candidate

Use a DNS hostname pointing to the host and allow ports 80 and 443. From the project root in PowerShell with Docker Desktop running, set the hostname, database password and Django key in the shell. Keep the same database password on subsequent starts. Use a secret manager for persistent deployments.

```powershell
$env:CAMPUS_HOST = Read-Host 'Public DNS hostname'
$env:POSTGRES_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'Database password' -AsSecureString)).Password
$env:DJANGO_SECRET_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Django secret key' -AsSecureString)).Password
docker compose -f deploy/compose.yaml up --build -d
docker compose -f deploy/compose.yaml logs web gateway
Start-Process "https://$env:CAMPUS_HOST/app/"
docker compose -f deploy/compose.yaml down
```

This deployment uses a separate PostgreSQL volume. The web container migrates and collects static files. Caddy serves the locally built Flutter assets, forwards API and Django routes to Gunicorn, and obtains the certificate. Test TLS, cache behavior and routing on your hostname before pilot use.

## Signed Android release

Use JDK 17 with Gradle wrapper 8.3, Android Gradle Plugin 8.1.0 and Kotlin 1.8.22. Install the Android SDK platform requested by Flutter 3.24.3 and Android SDK command-line tools using Android Studio. Run flutter doctor -v and flutter doctor --android-licenses. The app minimum is API 23. MyPhone API 34 is suitable for the local test procedure above. From frontend in PowerShell, use an existing private signing key stored outside the project.

```powershell
$env:ALDERWICK_KEYSTORE = (Resolve-Path (Read-Host 'External keystore path')).Path
$env:ALDERWICK_KEY_ALIAS = Read-Host 'Key alias'
$env:ALDERWICK_STORE_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'Store password' -AsSecureString)).Password
$env:ALDERWICK_KEY_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'Key password' -AsSecureString)).Password
$origin = Read-Host 'HTTPS backend origin'
flutter build apk --release "--dart-define=API_BASE_URL=$origin"
Remove-Item Env:ALDERWICK_STORE_PASSWORD, Env:ALDERWICK_KEY_PASSWORD
```

A release build requires all four signing variables. For debug builds use the earlier debug command. Stop an interactive Flutter run with q and close MyPhone from Device Manager. If Android cannot connect, check that the emulator browser can open http://10.0.2.2:8000/ and that Django allows that host. If Flutter Web shows 404, verify frontend/build/web/index.html exists and use /app/ with its trailing slash.

## Pilot policies and new workflows

- On an upgraded fictional database, run `python manage.py seed_institutional` to add operational units and period-specific expertise examples. The command can be repeated. Back up existing databases before migrations. The original `seed_demo` is for a fresh development database.
- HR can choose a specific supervisor appointment and a campus operational unit. Use **Expertise approvals** for dated research, teaching, supervision or qualification records. Use the Django Admin registration record to enter a verified term-specific cohort and class year.
- Heads see aggregate counts for cross-listed sections in their participating department. Individual roster access follows the existing home department, registrar, dean and instructor rules. Exported department totals honor the active filters.
- Registrar staff can add dated offer conditions while reviewing an application and record verification. PDF, JPEG and PNG admissions attachments up to 1 MiB are held in the database pending a scan. A text statement is limited to 64 KiB. The scanner command requires ClamAV and up-to-date signatures on the worker. Run `python manage.py scan_attachments`. On scanner failure, files stay quarantined. A private GET or read action checks both scope and scan status.
- In production, the default refund workflow requires one finance user to propose and a different authorized user to approve. To enable it locally, set `$env:INDEPENDENT_REFUNDS='1'` before starting Django. In Docker, set the variable in the web service environment. A demo finance user and a different authorized demo administrator can exercise the workflow. Scholarships, sponsor contributions, fee waivers and additional charges use exact GBP amounts and references. Instalments schedule due dates without posting a second charge.
- Assign an adviser to a curriculum assignment in Django Admin. Configure elective groups and an optional ceremony on the curriculum. The demo counts the highest released mark per course, applies recognized credit once per course, and uses a 50% threshold for elective courses. The registrar approves credit decisions and awards separately. The institution must review elective overlap, pass thresholds and credit policies before pilot use.
- For a thesis workflow, use a student with an active postgraduate affiliation and an available supervisor. Registrar assigns a distinct examiner. The examiner can release a decision after the scheduled viva. The thesis reference identifies a manuscript held in the university's chosen repository.
- Campus service staff require an explicit `accessibility`, `housing` or `careers` grant at the appropriate campus or department. A `security_supervisor` grant can cover a campus duty roster. Grant administration is restricted to authorized Django administrators.

## Environment verification

Use two VS Code PowerShell terminals. Keep Django running in terminal 1. In terminal 2, run these from the extracted folder:

```powershell
Set-Location frontend
flutter --version
flutter doctor -v
flutter pub get
flutter analyze
flutter test
flutter build web --base-href /app/ --pwa-strategy=none
Start-Process http://127.0.0.1:8000/app/
flutter emulators --launch MyPhone
flutter devices
flutter run -d emulator-5554 --dart-define=API_BASE_URL=http://10.0.2.2:8000
```

10.0.2.2 reaches the development PC from the Android emulator. For a phone outside that network, build against the deployed HTTPS origin. If login fails, open the same origin's /health/ready/ and inspect `docker compose logs --tail=100 web` or the Django terminal. For production Compose use `docker compose -f deploy/compose.yaml logs --tail=100 gateway web db`. Stop a Flutter run with q and Django with Ctrl+C. Use `docker compose down` to stop the local stack while retaining its database volume.
