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

Open http://127.0.0.1:8000. The initial login is stored in the ignored local file `data/admin-login.txt`. To create another admin interactively, pass `-CreateAdmin`.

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

For a family account, create a Django user and add a **Portal access** entry for each linked student. A student link supports homework submissions, and a guardian link provides read access. Both can view published results, their own fee history and attendance, and class activities from the [family portal](http://127.0.0.1:8000/portal/). Public applications live at [Admissions](http://127.0.0.1:8000/admissions/).

The project records payments and payroll status locally. Live payment settlement, bank transfers, SMS/email delivery and video-class integrations require external services and are outside this implementation.

Module scope was informed by the [Frappe Education documentation](https://docs.frappe.io/education/introduction) and the [Fedena module catalog](https://fedena.com/feature-tour).
