# Start Alderwick on Windows

Extract the entire ZIP before starting. Open the `Alderwick-University` folder containing `manage.py` in VS Code and select **Terminal → New Terminal → PowerShell**. Install Python 3.12 with the Windows `py` launcher. The first start needs access to PyPI, or a local directory with the pinned dependencies. The archive includes the compiled Flutter Web app and an emulator debug APK.

### Fresh demo and restart

```powershell
.\Start-Alderwick.ps1 -Demo
```

If Windows blocks the script in this terminal, set the execution policy for the current process and run the launcher again. An existing Python 3.12 executable can also be passed explicitly.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\Start-Alderwick.ps1 -Demo -PythonExecutable 'C:\path\to\python.exe'
```

Open http://127.0.0.1:8000/app/ and sign in as student, student2, registrar, hr, dean, head, applicant or librarian. All fictional accounts use Alderwick-Demo-2026. Django Admin at /admin/ uses the administrator demo account. Press Ctrl+C to stop. For an ordinary restart:

```powershell
.\Start-Alderwick.ps1
```

| Demo role | First task |
| --- | --- |
| `student` | Open Degree progress and compare your released results with the assigned curriculum. |
| `student2` | Open Course registration, search for Data Structures and preview the lecture. Join its waitlist. |
| `registrar` | Open the lecture roster in a separate browser profile, check the status for STU-DEMO2, and download the scoped CSV. |
| `head` and `dean` | Compare the department report with the rosters permitted by each account's grant. |
| `hr` | Inspect the reporting line in the organization chart and compare historical dates with `/api/v1/directory/?as_of=YYYY-MM-DD`. |
| `faculty` | Review teaching sections and available result actions. |
| `applicant` | Open Applications and offers to review the fictional offer and its conditions. |
| `librarian` | Search the catalogue and inspect copy availability by branch. |
| `administrator` | Inspect configurable policy in Django Admin. Use only the fictional database for changes. |

To open two independent Chrome sessions on Windows while the launcher is running:

```powershell
$chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (!$chrome) { throw 'Set $chrome to the path of your installed Google Chrome.' }
& $chrome "--user-data-dir=$env:TEMP\Alderwick-Chrome-Registrar" 'http://127.0.0.1:8000/app/'
& $chrome "--user-data-dir=$env:TEMP\Alderwick-Chrome-Student" 'http://127.0.0.1:8000/app/'
```

### Upgrade an existing SQLite installation

Stop the old server first. Extract 0026 into a new folder and open that folder in VS Code. Supply the actual path to the previous database. These commands retain the old folder and create a timestamped backup before migrating a copy.

```powershell
$old = Read-Host 'Full path to existing db.sqlite3'
if (Test-Path .\db.sqlite3) { throw 'Use a fresh extraction for the upgrade.' }
Copy-Item -LiteralPath $old -Destination (Join-Path (Split-Path $old) ("alderwick-backup-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".sqlite3"))
Copy-Item -LiteralPath $old -Destination .\db.sqlite3
.\Start-Alderwick.ps1
```

After shutting down the upgraded server, compare the original values against the upgraded copy. Use the path produced by the backup step if the old installation has been restarted.

```powershell
.\.venv\Scripts\python.exe .\checks\compare_sqlite_upgrade.py $old .\db.sqlite3
```

For PostgreSQL, retain the original volume and credentials. Back up the database using the README recovery procedure, restore a disposable copy, and run migrations with the new application pointed to that copy before a production change. Compose uses PostgreSQL 17. To try a fresh PostgreSQL demo from the project root:

```powershell
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_demo
docker compose exec web python manage.py seed_phase2
docker compose exec web python manage.py seed_institutional
docker compose logs -f web
```

Seed only a new fictional database. Stop logs with Ctrl+C. Stop the services with `docker compose down`.

### MyPhone emulator

Keep the SQLite launcher running. In a second terminal in the same project root:

```powershell
flutter emulators --launch MyPhone
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
& $adb devices -l
$device = Read-Host 'Emulator serial shown above, for example emulator-5554'
& $adb -s $device install -r .\artifacts\android\Alderwick-Emulator-Debug.apk
& $adb -s $device shell am start -n edu.alderwick.alderwick_university/.MainActivity
```

This signed debug APK targets the x86_64 emulator at http://10.0.2.2:8000. Use a clean emulator profile if Android reports that the installed copy uses a different signing certificate. With the fresh seed, sign in as student2 and open Data Structures — lecture A. The single seat is occupied. Check that the preview separates physical capacity, available seats and the waitlist outcome. Join, then open the same section as registrar on Web and confirm STU-DEMO2 is waitlisted. Force-stop and reopen the app to check persistence. Sign out, switch accounts and reopen Course registration. Check that the previous account's record and protected routes are unavailable.

To complete the device acceptance, have the enrolled student drop the lecture from a separate session. Verify that student2 is promoted on the Android registration page after refresh. Sign in as the registrar on Android, export the same roster through the Android file picker, and compare the CSV rows with the registrar's scoped roster on Web.

For the repeatable check, start with a fresh fictional seed and a responsive test emulator. Keep the installed app signed out. Use Chrome and a Python environment with Playwright installed. Compare the installed `base.apk` SHA-256 with `ARTIFACTS.sha256`, then run from the project root:

```powershell
$env:ALDERWICK_ANDROID_SERIAL = $device
$env:ALDERWICK_TEST_ORIGIN = 'http://127.0.0.1:8000'
$env:ALDERWICK_TEST_CHROME = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$env:ALDERWICK_DEMO_PASSWORD = Read-Host 'Fictional pilot password'
python .\checks\android_device_acceptance.py
```

The check joins the full lecture on Android and verifies the waitlisted row in Chrome as registrar. It drops the existing enrolment in the enrolled student's Chrome session and verifies promotion, Android refresh, force-stop recovery, account switching, and the two scoped rows in a CSV saved through the Android file picker.

```powershell
& $adb -s $device shell am force-stop edu.alderwick.alderwick_university
& $adb -s $device shell am start -n edu.alderwick.alderwick_university/.MainActivity
& $adb -s $device logcat -s AndroidRuntime:E
```

### Physical phone and deployed HTTPS

Use a private LAN with both devices on the same network. From the project root after the first demo setup, stop the old server, then run:

```powershell
$ip = Read-Host 'Wi-Fi IPv4 address of this PC from ipconfig'
$env:DJANGO_ALLOWED_HOSTS = "localhost,127.0.0.1,10.0.2.2,$ip"
.\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```

Allow port 8000 on the Windows private network if required. In a second terminal, use the actual physical device ID and the same PC address:

```powershell
cd frontend
flutter pub get
flutter devices
$phone = Read-Host 'Physical Android device ID'
$ip = Read-Host 'Same PC IPv4 address'
flutter run -d $phone "--dart-define=API_BASE_URL=http://${ip}:8000"
```

A deployed Android release requires HTTPS and external signing. Follow the README sections on HTTPS deployment and signed Android release. For an HTTPS test using a debug device:

```powershell
cd frontend
$origin = Read-Host 'Deployed HTTPS origin, e.g. https://campus.example.edu'
$device = Read-Host 'Android device ID'
flutter run -d $device "--dart-define=API_BASE_URL=$origin"
```

Open /app/ on the same deployed origin for Web. Django request logs appear in the launcher terminal; never publish them with personal records. Press q to stop flutter run. Stop Django with Ctrl+C.

### Pilot features and policies

- **Registration history.** In Course registration, choose campus and term, search, and open a roster. Use Chrome Back or Forward or reload the roster URL. The app restores registration filters and scroll within the signed-in browser tab. The roster always loads under the current account's server permissions.
- **A delayed registration change.** The app asks the server for the outcome when a registration reply times out. If the server has yet to confirm it, use **Retry same request** to keep the same registration operation. An expired session returns to sign-in and clears the protected screens.

- **Automatic seat release.** In Django Admin, enable automatic release on each applicable seat reservation. Existing records use manual release on the next registration action. At or after the release date the worker takes the section lock, checks eligibility and capacity, and promotes students in queue order. Every promotion commits the notice and audit together. On a demo, run `.\.venv\Scripts\python.exe manage.py release_reserved_seats`. For the HTTPS Compose deployment, start the optional worker with `docker compose -f deploy/compose.yaml --profile seat-release up -d --build` after migration. It repeats every 60 seconds.
- **Temporary authority.** Administrators can set inclusive start/end dates on a grant and link it to the holder's appointment. Expired linked appointments cease granting access. Existing standalone grants retain their scopes until administrators review them. HR can inspect an as-of organization snapshot via /api/v1/directory/?as_of=YYYY-MM-DD.
- **External references.** Configure the trusted relay with `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` and `DEFAULT_FROM_EMAIL`. Set `REFERENCE_PORTAL_ORIGIN` to the approved HTTPS origin and `REFERENCE_EMAIL_ENABLED=1`. A separate `REFERENCE_DELIVERY_KEY` can be set on both web and worker processes. Keep the key stable while deliveries are queued. After migration, run `python manage.py dispatch_reference_delivery` against the same database or start the `reference-delivery` profile with `docker compose -f deploy/compose.yaml --profile reference-delivery up -d --build`. Review delivery status under Applications and offers. Use only a test mailbox for acceptance.
- **Degree rules.** Existing assignments keep the Alderwick 0022 legacy calculation. Create a new curriculum version before changing the attempt rule, elective allocation or entry cohort. Versioned policies retain the exact chosen attempt or approval in each frozen award. `python manage.py test campus.test_degree_policy` exercises the fictional examples with an adviser and registrar.
- **Cohort imports.** Use the import_cohorts preview and apply commands in README. Correct all listed line numbers in the CSV, rerun preview, then apply. The importer commits all changes together.
- **Checksums.** ARTIFACTS.sha256 lists the current Web bundle, Flutter source files, and emulator APK. On Windows, `Get-FileHash .\artifacts\android\Alderwick-Emulator-Debug.apk` prints its SHA-256.

Verify the manifest from the extracted root:

```powershell
Get-Content .\ARTIFACTS.sha256 | ForEach-Object {
    $expected, $relative = $_ -split '  ', 2
    if ((Get-FileHash -LiteralPath $relative -Algorithm SHA256).Hash -ine $expected) {
        throw "SHA-256 mismatch for $relative"
    }
}
```

### Repeat the browser checks

Use a fresh fictional database for each registration script. Install the optional `playwright` Python package in the test environment and set `ALDERWICK_TEST_CHROME` to the installed Chrome executable. The packaged launcher and normal demo settings suffice for the local HTTP checks.

```powershell
$env:ALDERWICK_TEST_ORIGIN = 'http://127.0.0.1:8000'
$env:ALDERWICK_DEMO_PASSWORD = 'Alderwick-Demo-2026'
.\.venv\Scripts\python.exe checks\registration_browser.py
# Run against a separate fresh fictional seed for the next check.
.\.venv\Scripts\python.exe checks\session_reliability_browser.py
.\.venv\Scripts\python.exe checks\browser_documents.py
```
