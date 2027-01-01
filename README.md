# EventKit — College Event Equipment Management System

EventKit manages college societies, equipment inventory, and borrowing requests.
It is implemented with Django 6.1, Django Templates, SQLite for local development,
HTML, CSS, and vanilla JavaScript. Render and Railway deployments use PostgreSQL.

## Problem statement

College societies need a clear process for discovering available event equipment,
submitting borrowing requests, obtaining approval, and retaining a traceable
borrowing history.

## Features

- Role-based authentication for Admin, Equipment In-charge, and Society Coordinator.
- Society management and coordinator assignment.
- Equipment category and inventory management.
- Borrowing request creation with multiple equipment items.
- Pending reservations and approved reservations.
- Inclusive date-overlap availability validation.
- Approval, rejection, and cancellation workflows.
- Society-level request isolation.
- Real database-driven dashboard summaries.
- Read-only CSV validation command.
- Public landing page and pending coordinator signup.
- Equipment issue, return, overdue and borrowing-history views.

## Technology stack

- Python 3.13
- Django 6.1
- SQLite
- Django Templates
- HTML5
- CSS3
- Vanilla JavaScript

React, Tailwind, Bootstrap, and Django REST Framework are not used.

## Architecture

- `accounts/`: authentication, roles, permissions, profiles.
- `societies/`: college society records.
- `inventory/`: categories and equipment stock.
- `borrowing/`: borrowing requests, request items, availability service.
- `core/`: dashboards and shared project pages.
- `templates/`: Django HTML templates.
- `static/css/`: existing green-and-white stylesheet.
- `static/js/`: sidebar, confirmation, filtering, and request-row JavaScript.

See `docs/architecture.md`, `docs/workflows.md`, and `docs/setup.md`.

## Database models

### Existing models

- `UserProfile`: one-to-one profile with Django `User`; optional society assignment.
- `Society`: society details and active status.
- `Category`: equipment category.
- `Equipment`: inventory quantities, maintenance quantity, condition, and location.

### Borrowing models

- `BorrowingRequest`: society, requester, event, dates, status, review and cancellation fields.
- `BorrowingRequestItem`: equipment, requested quantity, approved quantity, and future
  issuance/return quantity fields.

`pending` and `approved` requests reserve quantity. `rejected` and `cancelled` requests
do not reserve quantity. Availability uses inclusive overlap:

```text
existing_start <= requested_end
and existing_end >= requested_start
```

## Setup

Open PowerShell in the EventKit project root, then run:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py check
```

Apply migrations only after reviewing the migration plan:

```powershell
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Create the initial Admin once with `createsuperuser` for a new database. After
signing in, an authorized Admin can create additional Admin, In-charge, and
Coordinator accounts from **User Accounts → Create User**; those accounts do not
need public Coordinator approval. Public signups remain Coordinator-only and
inactive until an Admin assigns a society and approves them.

## Render test deployment

The root `render.yaml` defines a free Render web service and a free PostgreSQL
database. The free web service can sleep and has an ephemeral filesystem; the free
database expires after 30 days and has no backups. This is suitable for a temporary
test, not reliable production use. Choose paid persistent services before relying on
the hosted application.

The Render database is separate from local `db.sqlite3`. Deploy migrations create
the schema only; they do not copy local users, equipment, societies, or borrowing
records. No local data export or import is performed by this project setup.

To deploy, push the intended project files to GitHub yourself, then create a Render
Blueprint from the repository and apply its `render.yaml`. Render generates
`SECRET_KEY` and supplies `DATABASE_URL`; the service uses `DEBUG=False` and derives
its host and HTTPS origin from Render's runtime hostname. No commit, push, or Render
deployment is performed by this setup.

Free Render services do not provide a service Shell. To create the first Admin
without changing local SQLite, run the bootstrap command once from a local
PowerShell terminal after the Render deployment has created the PostgreSQL schema.
Use the Render PostgreSQL **external** connection URL. The command refuses to run
with `DEBUG=True` or a non-PostgreSQL database, and validates a new password using
Django's configured password validators:

```powershell
$python = ".\.venv\Scripts\python.exe"
$secureDatabaseUrl = Read-Host "Render external database URL" -AsSecureString
$secureBootstrapPassword = Read-Host "Initial Admin password" -AsSecureString
try {
    $env:DEBUG = "False"
    $env:SECRET_KEY = & $python -c "import secrets; print(secrets.token_urlsafe(64))"
    $env:DATABASE_URL = [System.Net.NetworkCredential]::new("", $secureDatabaseUrl).Password
    $env:BOOTSTRAP_ADMIN_USERNAME = Read-Host "Initial Admin username"
    $env:BOOTSTRAP_ADMIN_EMAIL = Read-Host "Initial Admin email"
    $env:BOOTSTRAP_ADMIN_PASSWORD = [System.Net.NetworkCredential]::new("", $secureBootstrapPassword).Password
    & $python manage.py create_initial_admin
    if ($LASTEXITCODE -ne 0) {
        throw "Initial Admin bootstrap failed; review the error above."
    }
}
finally {
    Remove-Item Env:DEBUG, Env:SECRET_KEY, Env:DATABASE_URL, `
        Env:BOOTSTRAP_ADMIN_USERNAME, Env:BOOTSTRAP_ADMIN_EMAIL, `
        Env:BOOTSTRAP_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    $secureDatabaseUrl.Dispose()
    $secureBootstrapPassword.Dispose()
}
```

The database URL and initial password are entered as secure prompts, not typed in
the command history. The temporary environment variables are removed in `finally`,
including if the command fails. Run this from the project root with the virtual
environment available, keep the external URL private, and do not share terminal
output containing operational details. The command writes only to the configured
Render PostgreSQL database; it never imports or modifies local SQLite data.

`.env.example` lists configuration names and placeholders; Django does not load that
file automatically. Set environment variables in your shell or hosting dashboard.
Password-reset email uses Django's console backend until an email provider is
configured; reset links are written to service logs, not emailed. Treat those logs as
sensitive and configure a provider/API path supported by Render before relying on
password resets. The free Render service blocks outbound SMTP on ports 25, 465, and
587. Do not expose mail credentials in source control.

## Railway Free deployment

Railway can run EventKit as a Django web service with a separate PostgreSQL service.
Railway Free costs $0 and does not require a payment card, but its $5 monthly usage
credit is shared by the services. Services sleep when idle and stop when the credit
is exhausted. A new account starts with a 30-day trial; Railway documents that
trial-created volumes may be deleted 30 days after the trial credit expires. Do not
upgrade or add a payment method if the required spend is ₹0. See the
[Free plan and trial terms](https://docs.railway.com/pricing/free-plan).

The steps below are preparation instructions only; no Railway account, service,
GitHub connection, or deployment is created by this project.

1. **Back up before hosting.** Keep the local SQLite database and its verified
   out-of-project backup. Do not upload either file. Railway migrations create a
   PostgreSQL schema; they do not copy local accounts, societies, inventory,
   requests, issues, or returns.
2. **Connect an approved source.** After the repository has passed its separate
   source-safety review, create a Railway project from the approved source. Do not
   upload `.env` files, database files, backups, or private data exports.
3. **Add PostgreSQL.** Add a PostgreSQL service and reference its private connection
   string from the web service. For a database service named `Postgres`, set
   `DATABASE_URL` to `${{Postgres.DATABASE_URL}}`; adjust `Postgres` if the service
   has a different name. Do not expose the database publicly.
4. **Set web-service variables:**

   | Variable | Value |
   | --- | --- |
   | `DEBUG` | `False` |
   | `SECRET_KEY` | A newly generated secret, entered only in Railway's private variable settings |
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (private PostgreSQL URL) |

   Generate a secret locally with
   `python -c "import secrets; print(secrets.token_urlsafe(64))"` and paste it
   directly into Railway's variable settings. Never commit or share the generated
   value. Railway supplies `RAILWAY_PUBLIC_DOMAIN` automatically; Django adds that
   hostname to `ALLOWED_HOSTS` and its HTTPS origin to `CSRF_TRUSTED_ORIGINS`.
   Railway supplies `PORT` for the web process. The existing settings enable secure
   proxy handling and HTTPS cookie/redirect settings when `DEBUG=False`.
5. **Set the Railway service commands** (Railpack installs packages from
   `requirements.txt`):

   - Build: `python manage.py collectstatic --no-input`
   - Pre-deploy: `python manage.py migrate --noinput`
   - Start: `python -m gunicorn config.wsgi:application --bind 0.0.0.0:$PORT`

   Keep migrations in the pre-deploy step; do not use `build.sh` as Railway's build
   command. `build.sh` and `render.yaml` remain Render-specific and unchanged.
6. **Transfer records later, as a separate approved step.** Work from a verified
   SQLite backup, export related EventKit records including users and role
   assignments, and import them once into a fresh Railway PostgreSQL database.
   Compare record counts and key relationships before switching to the hosted
   database. Keep the original SQLite database untouched. Do not assume `migrate`
   or Railway deployment imports local records.
7. **Protect data across the trial.** Before trial credit expires, export the Railway
   PostgreSQL data to a secure local backup and verify that it can be restored.
   Keep that export and the original SQLite backup outside the repository. Do not
   rely on a trial volume surviving the transition to Free; restore the verified
   export to the Free database if needed. Free plan volumes are limited, and
   scheduled database backups are not enabled by default on Free.

## Roles

- **Admin:** full account, society, inventory, and borrowing access.
- **Equipment In-charge:** inventory and borrowing review/approval access.
- **Society Coordinator:** submits and views requests for the assigned society only.

## Main workflows

1. An administrator creates societies and assigns coordinators.
2. A coordinator opens the equipment list and creates a borrowing request.
3. The request reserves stock temporarily while pending.
4. An Admin or Equipment In-charge approves or rejects it.
5. Cancellation releases the reservation.
6. Authorized staff issue approved quantities.
7. Returns may be complete or partial and update the request status.
8. Damaged or lost returns move quantity into maintenance.

## CSV processing

Admins can use **System → CSV Validation** in the sidebar to upload a CSV file
(up to 2 MiB) and review row-level validation results. This page and the
`process_data_csv` command are validation-only and never change database records.

The separate **System → CSV Import** page imports valid new equipment records.
Existing asset codes are skipped without being updated, missing categories are
created in the same transaction, and any write failure rolls back the batch.
The import report lists created, skipped, and failed rows.

The CSV command validates an actual file without adding records to the database:

```powershell
python manage.py process_data_csv --file data.csv
```

Default equipment columns are:

- `asset_code`
- `name`
- `category`
- `total_quantity`
- `maintenance_quantity`
- `condition`
- `storage_location`
- `is_active`

Custom required columns can be supplied:

```powershell
python manage.py process_data_csv --file data.csv --required-columns asset_code name total_quantity
```

The command reports missing headers, missing values, invalid quantities, invalid
conditions/statuses, duplicate asset codes, and a row summary. It does not create
fake records or import valid rows. No `data.csv` is included until actual field-collected
data is supplied.

## Testing

```powershell
python manage.py check
python manage.py test
python manage.py test borrowing
```

Tests use Django's isolated test database. Existing `db.sqlite3` records are not
modified by test runs.

## Known limitations

- SQLite does not provide row-level locking through Django `select_for_update()`.
  Availability is rechecked transactionally, but database-level concurrency guarantees
  are limited on SQLite.
- The CSV command validates and summarizes data but does not import it.
- No real field-collected records are included.

## Screenshots

Place approved screenshots in `docs/screenshots/`.

## Screen recording

Screen-recording link: `[https://drive.google.com/file/d/1f9n71aiP9VtTiuPTwntBfM5xiVD7YQ5B/view?usp=drive_link]`
