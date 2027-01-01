# EventKit Setup and Troubleshooting

## Windows setup

Open PowerShell in the EventKit project root, then run:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py check
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Create the initial Admin for a new database with `python manage.py createsuperuser`.
Afterwards, an authorized Admin can create additional Admin accounts from
**User Accounts → Create User**; these accounts do not go through the public
Coordinator approval workflow. Public signups remain pending and inactive until an
Admin assigns a society and approves the Coordinator registration.

## Migration status

Do not apply migrations to an existing database until the migration set is reviewed.
Review `accounts/migrations/0003_*` and `borrowing/migrations/0002_*` before
applying them to an existing SQLite database.

Local development uses `db.sqlite3` when `DATABASE_URL` is unset. The Render
`build.sh` applies migrations only when `DATABASE_URL` is explicitly set; never point
it at the existing development database unless you intentionally want to migrate
that database.

For Render deployment, see the `render.yaml` Blueprint and the Render test deployment
section in the root README. The free Render PostgreSQL database expires after 30 days,
and the hosted database is not populated from local SQLite automatically.

## Common issues

- **Anonymous redirect:** sign in and use the role dashboard.
- **403 Forbidden:** the account lacks the required role or permission.
- **No society assigned:** an Admin must assign an active society to the coordinator.
- **Borrowing unavailable:** quantity may be reserved by pending or approved requests
  for an overlapping inclusive date range.
- **Past date:** borrowing start dates must be today or later.
- **Duration:** inclusive start and end dates may not exceed 14 calendar days.
