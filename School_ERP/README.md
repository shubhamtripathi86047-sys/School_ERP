# School ERP

Django school administration app backed by MariaDB. The dashboard provides the student directory, attendance, fees and exam scheduling. Django Admin also supports academic years, classes, sections, subjects, guardians, staff, enrollments, teaching assignments and exam results.

## Run on Windows

Use Python 3.13 and a running MariaDB server. With Docker Desktop, the included Compose file provisions a local MariaDB database. Run these commands from PowerShell:

```powershell
py -3.13 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
$env:DB_PASSWORD = Read-Host "Choose a password for the school_erp database user"
docker compose up -d --wait
& $python manage.py migrate
& $python manage.py createsuperuser
& $python manage.py runserver 127.0.0.1:3000
```

Open http://127.0.0.1:3000 and sign in with the superuser. Use http://127.0.0.1:3000/admin/ to manage every model. If an earlier server is already using port 3000, stop it or choose another port.

For an existing MariaDB installation, skip Docker. Create a database and an application user with permissions on that database, then set `DB_PASSWORD` and any overrides before migrating. The defaults are database and user `school_erp`, host `127.0.0.1`, and port `3306`.

## Import the old project

Stop writes in the old app. After applying migrations and before adding records in Django, run:

```powershell
& $python manage.py import_legacy data/school.sqlite
```

The command reads the old SQLite file without modifying it and imports students, guardians, attendance, fee charges, paid status and exams in one transaction. The previous app stored paid status without payment timestamps, so imported payments use the import time.

## Tests

Run `python manage.py test --settings=school.test_settings` for an isolated test run. With MariaDB configured and a database user permitted to create a test database, run `python manage.py test` to exercise the MariaDB backend.

## Restart this workspace

The provisioned Windows workspace can start its local MariaDB instance and Django together with:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run-local.ps1
```

Open http://127.0.0.1:8000/ to see the public homepage, then choose Admin / Staff Login or Parent / Student Login. Both workspaces have a Logout button. The initial admin login is stored in the ignored local file `data/admin-login.txt`. To create another admin interactively, pass `-CreateAdmin`.

## ERP modules

Open **All modules** from the dashboard. The module directory shows the records and CSV reports available to the signed-in staff account.

| Module | Workflows |
| --- | --- |
| Admissions | Enable applications for an academic year. Review applications in Admin, set accepted ones to Accepted, then run **Enroll accepted applicants** to create the student, guardian and enrollment together. |
| Academics | Maintain years, terms, courses, classes, staff teaching assignments, classrooms and weekly timetables. Schedule exams, enter marks and publish results. |
| Homework | Create work for a teaching assignment. Linked students submit responses through the family portal. Staff review submissions and enter feedback in Admin. |
| Fees and finance | Create class fee plans and run **Generate charges for enrolled students**. Record full payments, log expenses and export the fee ledger. |
| HR and payroll | Maintain departments, employment records, staff attendance and leave. Create a payroll run on the first date of the month and choose **Create monthly payslips**. Enter allowances, deductions and a paid date as applicable. |
| Library | Add books and barcoded copies, record loans, and use **Mark selected loans returned today** when copies come back. |
| Transport and hostel | Set up routes, stops, vehicles, hostels and rooms, then allocate seats and beds for the academic year. |
| Inventory | Add suppliers and inventory items. Enter positive receipts or negative issues as stock movements. Review balances, reorder indicators and CSV reports. |
| Campus operations | Publish announcements, create calendar events, track discipline and visitors, and open printable student certificates. |

### Staff and family access

Run `python manage.py setup_erp_roles` after migrating to provision the nine ERP staff groups. Set **Staff status** on staff accounts and assign the groups they need in Django Admin. The combined dashboard requires view permissions for all records it displays. Staff with narrower access use the module directory.

As a superuser, open **Create account** to set a User ID and password for a Parent, Student, Staff or Administrator. Parent and Student accounts require a linked student. Additional children can be added to a family account through **Portal access** in Django Admin. A student link supports homework submissions, and a guardian link provides read access. Both can view published results, their own fee history and attendance, and class activities from the [family portal](http://127.0.0.1:8000/portal/). Public applications live at [Admissions](http://127.0.0.1:8000/admissions/).

The project records payments and payroll status locally. Live payment settlement, bank transfers, SMS/email delivery and video-class integrations require external services and are outside this implementation.

Module scope was informed by the [Frappe Education documentation](https://docs.frappe.io/education/introduction) and the [Fedena module catalog](https://fedena.com/feature-tour).

## Optional face attendance kiosk

Install the optional recognition dependencies, download the checksummed model files and apply the attendance migration:

```powershell
& $python -m pip install -r requirements-face.txt
& $python manage.py setup_face_attendance
& $python manage.py migrate
```

Open **Attendance → Face attendance**. An authorized staff member opens **Manage face enrollment**, selects the student, verifies their identity and guardian consent, enters the consent record reference, starts the camera and captures enrollment. At check-in, staff select the section and the student looks at the camera and selects **Mark my attendance**. The check-in writes today's local register once. A low-confidence or ambiguous match requires manual marking, and a prior staff-marked absence is sent back to staff for review.

Use a supervised kiosk and a dedicated staff account with **Can operate the face attendance kiosk**. Enrollment requires **Can add face profile** plus **Can view student**. Removal requires **Can delete face profile** plus **Can view student**. Parents or students can opt for manual attendance. The browser needs camera permission on localhost or HTTPS. This implementation uses still-image comparison and cannot reliably distinguish a live person from a photograph or replay. Validate matching performance across your student population and lighting before any school deployment.

Only encrypted numeric templates and enrollment metadata are retained. Camera frames are processed in memory and are excluded from the database, file storage and application logs. **Remove face profile** withdraws enrollment immediately. Profiles expire after one year. Schedule `python manage.py purge_expired_face_profiles` to remove expired profiles and apply the same retention policy to backups.

The local development key and model files are under ignored `data/face-attendance/`. For a deployed instance, use `FACE_ATTENDANCE_ENABLED=1`, supply a Fernet key through `FACE_ATTENDANCE_KEY` in your secret manager, and serve the kiosk over HTTPS. Keep the same key across processes and backups or affected students must re-enroll. An optional `FACE_ATTENDANCE_MODEL_DIR` overrides the model location. Give the kiosk a shared Django cache when running multiple workers so its scan rate limit applies consistently. Keep request bodies out of reverse-proxy and monitoring logs.

Models: [OpenCV YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and [OpenCV SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface).

## PowerSchool reference coverage

This ERP uses the [PowerSchool product catalog](https://www.powerschool.com/products/) and [SIS overview](https://www.powerschool.com/solutions/student-information-system/powerschool-sis/) as functional references. The application has its own interface and keeps the existing Django, MariaDB and Indian school workflows.

| Product area | Available in this ERP | Remaining scope |
| --- | --- | --- |
| SIS and enrollment | Student record pages, enrollment history, admissions, returning-student requests, daily/period attendance, timetable, dashboard and CSV reports | Multi-school tenant isolation, document workflow, registration form builder, master scheduling and board submission exports |
| Teaching and assessment | Teacher workspace, roster, points-based gradebook, published scores, feedback, curriculum units, homework, exams and parent progress view | Standards-based aggregation, CBSE/ICSE/State Board report card rules, assessment banks, quizzes, rubric grading and native LMS |
| Family engagement | Linked family accounts, notices, homework, progress, office requests and replies | Real-time teacher chat, delivery integrations, automated attendance outreach and native mobile apps |
| Student success | 30-day attendance watch, restricted tiered support plans and review history, discipline records | Automated interventions, outcome evaluation, dedicated special-program case management and external reporting |
| Career readiness | Student goals, pathways, next steps and target dates | Counselor workflows, institution search, application and transcript tracking |
| ERP and talent | Fee charges, payments, expenses, staff registers, leave and payslips | Hosted payments, double-entry accounting, budgeting, statutory payroll, recruiting and onboarding |
| Analytics | School dashboard, reports and attendance watch | Forecasting, warehouse, longitudinal analytics and district dashboards |

### Using the classroom and family workflows

1. In Admin, configure an academic year, term, staff record, teaching assignment and class enrollments. Existing demo students without an enrollment do not appear in a classroom roster until enrolled.
2. Link the teacher's staff record to their user account. In **Teaching**, the teacher can open assigned classes, create draft coursework, enter scores and publish saved scores. For period attendance, add timetable entries and use the period register.
3. Parents and students can use **Grades, progress and school requests** in the family portal. Guardians can request re-enrollment for open future academic years. Staff set a target section and approve in Django Admin. Approval creates the future enrollment and does not change the current section ahead of that academic year.
4. Review attendance patterns in **Attendance watch**. The report uses marked days from the last 30 days and flags students below 75% after five recorded days. It is an operational review aid. Use Django Admin for support plans, support reviews and school office replies.
