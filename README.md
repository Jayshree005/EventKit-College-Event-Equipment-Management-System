# EventKit — College Event Equipment Management System

A beginner-friendly Django web application to manage college event equipment, societies, borrowing requests, coordinator approvals, issue/return tracking, overdue detection, borrowing history, dashboard statistics, and CSV reporting.

## Tech Stack
- **Backend:** Python 3.13, Django 6.1.x
- **Database:** SQLite
- **Frontend:** HTML5, CSS3, Vanilla JavaScript, Django Templates
- **Version Control:** Git & GitHub

> No React, Tailwind CSS, Node.js, or Django REST Framework are used.

## Local Setup (Windows PowerShell)

```powershell
# 1. Open the project folder
cd C:\Users\HP\.gemini\antigravity\scratch\eventkit

# 2. Activate the virtual environment
.\.venv\Scripts\Activate.ps1

# 3. Apply database migrations
python manage.py migrate

# 4. Create your first admin / coordinator account
python manage.py createsuperuser

# 5. Start the development server
python manage.py runserver
```

Then visit `http://127.0.0.1:8000/`.

## Milestones
1. Project Setup & Git *(in progress / complete)*
2. Core Layout & Styling
3. Accounts & Roles
4. Societies Management
5. Equipment Inventory
6. Borrowing Requests & Validation
7. Approval, Issue & Return Flow
8. Overdue Detection & History
9. Dashboard Statistics
10. CSV Report Command, Tests & GitHub Polish

## Data Policy
This repository does not include fake college records or fake fieldwork data. Create real records through the app/admin interface or supply your own `data.csv` for the CSV report command.
