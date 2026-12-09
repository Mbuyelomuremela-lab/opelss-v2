# OPELSS

**OPELSS** is a Flask web app for the UNISA College of Education ODeL Acceleration Unit. It runs the day-to-day work of the support hubs, e-learning labs, teacher centres, regional offices and HQ: assets, visitors, micro-teaching bookings, enquiries, events, tasks and staff attendance, with role-based permissions throughout.

The app has two sides:

- **Student site** (`/students`, no login) for students visiting a hub or booking a micro-teaching session.
- **Staff site** (`/staff`, login required) for interns, hub staff, lab staff and HQ.

---

## Table of contents

- [Features](#features)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Quick start with Docker (recommended)](#quick-start-with-docker-recommended)
- [Local setup without Docker](#local-setup-without-docker)
- [Configuration](#configuration)
- [CLI commands](#cli-commands)
- [First steps as admin](#first-steps-as-admin)
- [Business rules built in](#business-rules-built-in)
- [File storage](#file-storage)
- [Deploying on Vercel](#deploying-on-vercel)
- [Database migrations](#database-migrations)
- [Upgrading](#upgrading)
- [E-mail and SMS](#e-mail-and-sms)
- [Troubleshooting](#troubleshooting)
- [Notes](#notes)

---

## Features

### Student site (no login)

| Feature | What it does |
| --- | --- |
| Track an enquiry | Look up an escalated enquiry and see its full, time-stamped status timeline. |
| Visitor register | Sign the visitor register when visiting a support hub, lab or regional office. |
| Micro-teaching slots | Browse available micro-teaching lessons, at a venue or online on Microsoft Teams, with places remaining. |
| Book / change / cancel | Book a micro-teaching slot, then change or cancel it. Every action is confirmed with a one-time PIN sent by e-mail. |

### Staff site (login required)

| Area | What it does |
| --- | --- |
| Dashboard | Overview of open items for the user's site (or all sites for HQ). |
| Assets | Asset register with tag, serial number, photo, condition and status; records who created, updated and verified each asset, with a full change history. |
| Facility faults | Report non-functional assets and facility problems and track them to resolution. |
| Asset requests | Request to take an available asset out of the office; approval puts it *on loan* until returned. |
| Visitors | View and manage the visitor register for labs, hubs and regional offices. |
| Micro-teaching | Create slots (at a venue, or online with a Microsoft Teams link), manage bookings, mark attendance (attended / absent), grant extra reschedule chances. |
| Enquiries | Log enquiries at a hub, escalate to HQ, assign, and move them through their status timeline. |
| Events & campaigns | Plan events, submit for approval, approve / decline with comments, run and complete them; book equipment for events. |
| Tasks | Assign tasks to staff and track their status. |
| Attendance | Clock in / clock out (location-checked for site-based roles), early clock-out reasons, monthly timesheet as a PDF in the UNISA internship layout; managers can also export Excel. |
| Off-site work | Staff ask for a period away from their site (workshop, training, event) with an optional attachment; an approver approves or declines it, and during the approved days the location and clock-out time checks are switched off. |
| Reports & exports | Export assets, faults, asset requests, visitors, attendance, bookings, booking history, slots, enquiries, events and tasks to Excel (`.xlsx`) or CSV, filtered by site and date. |
| Profile | Personal details, workplace, addresses, qualifications, profile picture and password change. |
| Administration | Sites & regions (HQ, centres and regional offices, with GPS point and login radius), roles & permissions, staff accounts (create, activate / deactivate), per-user permission grants, audit log. |

### Security

- Role- and permission-based access on every action, with per-site data scoping.
- CSRF protection on every form.
- Location (geofence) check on login and clock in / out for site-based roles.
- Temporary passwords that must be changed on first login.
- Self-service password reset with a single-use, rate-limited code sent by e-mail (or SMS once a gateway is set up); administrators can't reset passwords.
- Session timeout after 30 minutes of inactivity, with an on-screen warning a minute before; secure cookies in production.
- Uploaded files are stored outside the static folder and only served to logged-in staff.

---

## Tech stack

- **Python 3.12+**, **Flask 3**
- **PostgreSQL** via SQLAlchemy 2 and psycopg 3
- Flask-Login, Flask-WTF (CSRF), Flask-Migrate (Alembic)
- openpyxl for Excel exports, ReportLab for PDF timesheets
- HTML e-mails over SMTP; SMS through SMSPortal, BulkSMS or Twilio
- Bootstrap front end (Jinja2 templates)
- Gunicorn + Docker / Docker Compose for deployment

---

## Project structure

```
opelss/
├── app/
│   ├── __init__.py          # app factory, template helpers, error handlers, CLI commands
│   ├── config.py            # settings read from environment variables
│   ├── extensions.py        # db, migrate, login manager, csrf
│   ├── models/              # SQLAlchemy models (users, sites, assets, bookings, events, ...)
│   ├── routes/              # blueprints: student, auth, dashboard, assets, bookings, ...
│   ├── services/            # permissions, mailer, e-mail layout, SMS, OTP, password reset, off-site, timesheet PDF
│   ├── utils/               # helpers, security, time formatting
│   ├── templates/           # Jinja2 templates (email/ holds the e-mail layout)
│   └── static/              # css, js, images
├── migrations/              # Alembic migrations
├── instance/uploads/        # uploaded files (created at runtime, not committed)
├── Dockerfile
├── docker-compose.yml
├── docker-entrypoint.sh     # waits for the DB, runs migrations, starts gunicorn
├── requirements.txt
├── .env.example
└── run.py                   # development entry point
```

---

## Quick start with Docker (recommended)

**Requirements:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine with the Compose plugin).

The Compose setup runs two containers: `web` (the Flask app under gunicorn) and `db` (PostgreSQL 16). Database data and uploads are kept in named volumes, so they survive restarts and rebuilds.

### 1. Clone and configure

```powershell
git clone https://github.com/Mbuyelomuremela-lab/opelss-v2.git opelss
cd opelss
copy .env.example .env
```

Edit `.env` and set at least:

```ini
SECRET_KEY=<a long random string>
FLASK_ENV=production
```

Generate a secret key with:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

You do **not** need to set `DATABASE_URI` or `PORT` for Docker — Compose points the app at its own `db` container and serves it on port 8000. To change the database credentials, add `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB` to `.env` (before the first start).

### 2. Build and start

```powershell
docker compose up -d --build
```

On every start the container waits for the database, runs `flask db upgrade` and `flask sync-permissions`, then starts gunicorn.

### 3. Create the admin account (first run only)

```powershell
docker compose exec web flask init-system
```

This creates the permissions, default roles, the HQ site and the admin account. It asks for the admin e-mail and password.

### 4. Open the app

- Home: <http://localhost:8000>
- Student site: <http://localhost:8000/students>
- Staff login: <http://localhost:8000/auth/login>

### Everyday Docker commands

| Task | Command |
| --- | --- |
| Start | `docker compose up -d` |
| Stop | `docker compose down` |
| Rebuild after code changes | `docker compose up -d --build` |
| Follow the logs (incl. OTP e-mails) | `docker compose logs -f web` |
| Run a Flask command | `docker compose exec web flask <command>` |
| Open a shell in the app container | `docker compose exec web sh` |
| Open `psql` (default credentials) | `docker compose exec db psql -U opelss -d opelss` |
| Back up the database | `docker compose exec db pg_dump -U opelss -f /tmp/backup.sql opelss` then `docker compose cp db:/tmp/backup.sql backup.sql` |
| Delete everything, **including data** | `docker compose down -v` |

Optional settings for the Compose setup (in `.env`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `WEB_PORT` | `8000` | Port on your machine the app is published on |
| `GUNICORN_WORKERS` | `3` | Number of gunicorn worker processes |
| `RUN_MIGRATIONS` | `1` | Set to `0` to skip migrations on start |

### Running the image without Compose

If you already have a PostgreSQL server:

```powershell
docker build -t opelss .
```

```powershell
docker run -d --name opelss -p 8000:8000 --env-file .env -e PORT=8000 -e DATABASE_URI="postgresql+psycopg://user:pass@host:5432/opelss" -v opelss_uploads:/app/instance/uploads opelss
```

---

## Local setup without Docker

**Requirements:** Python 3.12+, PostgreSQL 14+.

### 1. Create the database

```sql
CREATE USER opelss WITH PASSWORD 'opelss';
CREATE DATABASE opelss OWNER opelss;
```

### 2. Install

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`: set `PORT` (e.g. `5000`), `SECRET_KEY`, `DATABASE_URI` (e.g. `postgresql+psycopg://opelss:opelss@localhost:5432/opelss`) and `FLASK_ENV=development`.

### 3. Initialise

```powershell
$env:FLASK_APP = "run.py"     # bash: export FLASK_APP=run.py
flask db upgrade
flask init-system
```

### 4. Run

```powershell
python run.py
```

The development server runs with debug on, at `http://localhost:<PORT>`.

---

## Configuration

All settings come from environment variables (loaded from `.env`). See [.env.example](.env.example).

| Variable | Required | Default | Meaning |
| --- | --- | --- | --- |
| `SECRET_KEY` | yes | – | Signs sessions and CSRF tokens. Use a long random value. |
| `DATABASE_URI` | yes (local) | – | SQLAlchemy URI, e.g. `postgresql+psycopg://user:pass@host:5432/db`. Set automatically by Compose. |
| `PORT` | no | `3000` | Port for `python run.py` (Docker uses 8000). |
| `FLASK_ENV` | no | – | `production` turns on secure (HTTPS-only) cookies. |
| `DATABASE_URL` | no | – | Accepted instead of `DATABASE_URI` (the name Vercel and the previous app use). `postgres://` URLs are converted and remote hosts get `sslmode=require`. |
| `AZURE_STORAGE_CONNECTION_STRING` | on Vercel | – | Store uploads in Azure Blob storage. Empty = the local `UPLOAD_FOLDER`. See [File storage](#file-storage). |
| `AZURE_STORAGE_CONTAINER` | no | `uploads` | Blob container for uploads. |
| `STORAGE_LIMIT_GB` | no | `4.5` | Uploads are refused once stored files would pass this. |
| `STORAGE_MONTHLY_WRITE_LIMIT` | no | `9000` | Uploads per calendar month before uploads are refused. |
| `STORAGE_MONTHLY_READ_LIMIT` | no | `18000` | File downloads per month; only warned about, never blocked. |
| `UPLOAD_FOLDER` | no | `instance/uploads` | Local folder for uploads when Azure Blob storage is not configured. |
| `MAX_UPLOAD_MB` | no | `15` (`4` on Vercel) | Largest upload allowed, in MB. Photos are shrunk to 1600 px before storing. |
| `BEHIND_PROXY` | no | on for Vercel | Trust `X-Forwarded-*` headers so e-mail links use the public https address. |
| `DEFAULT_GEOFENCE_RADIUS_M` | no | `200` | Login radius (metres) used when a site has none set. |
| `OTP_TTL_MINUTES` | no | `30` | Minutes an e-mailed one-time code (student PIN, password reset) stays valid. |
| `MAIL_BACKEND` | no | `console` | `console` prints e-mails to the server log; `smtp` sends them. See [E-mail and SMS](#e-mail-and-sms). |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USE_SSL` | for `smtp` | –, `587`, `true`, `false` | The SMTP server and how to connect to it. |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | for `smtp` | – | SMTP login. |
| `MAIL_DEFAULT_SENDER`, `MAIL_REPLY_TO` | for `smtp` | – | From address (e.g. `OPELSS <noreply@yourdomain>`) and an optional Reply-To (leave empty for no-reply). |
| `MAIL_TIMEOUT` | no | `15` | Seconds to wait for the mail server. |
| `MAIL_REDIRECT_TO` | no | – | Testing: every e-mail goes to this address instead. |
| `SMS_BACKEND` | no | `console` | `console`, `smsportal`, `bulksms` or `twilio`. |
| `SMS_USERNAME`, `SMS_PASSWORD`, `SMS_SENDER` | for a gateway | – | Gateway credentials and sender (see below). |
| `SMS_COUNTRY_CODE` | no | `27` | Put in front of local numbers like `071 234 5678`. |
| `SMS_REDIRECT_TO` | no | – | Testing: every SMS goes to this number instead. |
| `TIMESHEET_PROGRAMME`, `TIMESHEET_DEPARTMENT`, `TIMESHEET_DIRECTORATE` | no | `UNISA INTERNSHIP PROGRAMME`, `OAU`, `HRD` | Header of the PDF timesheet. |
| `YOUTUBE_CHANNEL_ID`, `YOUTUBE_CHANNEL_HANDLE` | no | TippyTube channel | Channel whose videos appear on the home page. |

---

## CLI commands

Run with `flask <command>` locally, or `docker compose exec web flask <command>` in Docker.

| Command | What it does |
| --- | --- |
| `flask init-system` | Creates permissions, the six default roles, the HQ site and the admin account. Run again any time to reset the admin password. Options: `--email`, `--name`, `--password`, `--reset-role-permissions` (puts the default permissions back on the built-in roles). |
| `flask sync-permissions` | Adds new permission codes after an upgrade, keeping existing role assignments. |
| `flask storage-status` | Shows stored bytes and this month's uploads and downloads against the limits. |
| `flask storage-sync` | Counts the files already in storage (run once after upgrading an install with uploads). |
| `flask test-email <address>` | Sends a test e-mail with the current `MAIL_*` settings. |
| `flask test-sms <number>` | Sends a test SMS with the current `SMS_*` settings. |
| `flask db upgrade` | Applies database migrations. |
| `flask db migrate -m "message"` | Generates a new migration after changing models. |

---

## First steps as admin

1. **Sites & regions**: create the regions, then add every centre (support hub / e-learning lab / teacher centre) and regional office under its region; HQ belongs to no region. Add the physical address of every site that holds in-person micro-teaching lessons. Set its GPS point (stand inside the building and press *Use my current location*) and the login radius (default 200 m).
2. **Roles & permissions**: review the six default roles. Every action in the app is a permission. Give permissions to a role, or to one account on its *Staff accounts* page.
   - `scope.all_sites`: see every site's data (HQ). Without it, a user only sees their own site.
   - `permissions.grant`: hand out permissions the user holds themself. `permissions.delegate`: also hand out the right to grant.
3. **Staff accounts**: create accounts. A temporary password is shown once; the person must change it when they first log in.

---

## Business rules built in

| Area | Rule |
| --- | --- |
| Login | Roles with *login location check* (Intern: Support Hub / Lab / Centre) can only log in, clock in and clock out within their site's radius. Refused attempts are written to the audit log. |
| Off-site work | Nobody approves their own request; approvers see their own site unless they have `scope.all_sites`. Requests start today or later, last at most 31 days and can't overlap. Ending early keeps today covered. Requests are never deleted, and every decision is in the audit log. |
| Attendance | Clocking out before 15:45 needs a reason (not on approved off-site days). Interns download their monthly timesheet (this or any earlier month) as a PDF; managers can also export Excel. |
| Assets | Records who created, last updated and verified each asset, with dates, photo, tag and serial number, plus a full history. Only roles with `assets.delete` (HQ by default) can delete. |
| Asset requests | Only *available*, working assets can be requested. Approval puts the asset *on loan*. Equipment booked for an event is *booked* and can't be requested until it is returned. |
| Micro-teaching | One booking per student number. After being marked absent, a student can choose a new date / venue 3 times; HQ (`bookings.override`) can grant extra chances. Every change is in the booking history. Lab interns only see bookings at their own site. A lesson is held *at the venue* (the site's physical address is required and shown to students) or *online* on Microsoft Teams (run by a centre; the Teams link is shown only to booked students, on their booking page and in their e-mails). When staff change a booked slot's date, time, venue, delivery, Teams link or notes, the booked students are e-mailed the new details. |
| Enquiries | Hub staff can edit or delete an enquiry only while it is *open*. Once HQ assigns it, it is locked. Each status change is time-stamped and kept in the timeline the student sees. |
| Events | Plans go draft → awaiting approval → approved / declined (with a comment) → in progress → completed. |

---

## File storage

Uploads (asset and fault photos, profile pictures, event and task documents, off-site attachments) go to
**Azure Blob storage** when `AZURE_STORAGE_CONNECTION_STRING` is set, otherwise to `UPLOAD_FOLDER`.

Every file is counted in the `stored_files` table and every month's operations in `storage_months`, so the
app stays inside Azure's free allowance (5 GB stored, about 10,000 writes and 20,000 reads a month):

* an upload is refused when it would take storage past `STORAGE_LIMIT_GB` (4.5 GB) or the month past
  `STORAGE_MONTHLY_WRITE_LIMIT` (9,000 uploads). Users see a clear message; the rest of the app keeps working;
* admins get an e-mail when storage or the month's operations reach 80%, 90% and 100%, and a notice on
  their dashboard from 80%;
* files are served with a one-year private browser cache and an ETag, so a picture someone has already
  seen is not downloaded from Azure again; downloads are counted but never blocked;
* photos larger than 400 KB are shrunk to 1600 px before storing.

Admins see the figures under **Management > File storage**, where they can also remove unused files
(stored, but no longer used by any record) and recount the stored files. From the command line:
`flask storage-status`, and `flask storage-sync` to count files that were stored before this feature
(run it once after upgrading an install that already has uploads).

## Deploying on Vercel

Vercel runs the app as a Python function from `wsgi.py` (a Flask object named `app`); `.python-version`
picks Python 3.14. There is no build or start command to set and no Docker.

1. Environment variables in the Vercel project: `SECRET_KEY`, `DATABASE_URL` (or `DATABASE_URI`),
   `AZURE_STORAGE_CONNECTION_STRING`, the `MAIL_*` / `SMS_*` settings, and `FLASK_ENV=production`.
   `VERCEL=1` is set by Vercel itself: it switches on small database pools, secure cookies, proxy headers
   and the 4 MB upload limit.
2. Vercel cannot run migrations. Run them from your own computer against the same database before
   deploying a version that needs them:
   `flask db upgrade` then `flask sync-permissions` (with `DATABASE_URI` pointing at that database).
3. Vercel's disk is temporary: without Azure Blob storage, uploads would disappear.

## Database migrations

After changing a model:

```powershell
flask db migrate -m "describe the change"
flask db upgrade
```

Commit the new file in `migrations/versions/`. In Docker, migrations are applied automatically when the `web` container starts.

---

## Upgrading

Local:

```powershell
git pull
pip install -r requirements.txt
flask db upgrade
flask sync-permissions
```

Docker:

```powershell
git pull
docker compose up -d --build
```

---

## E-mail and SMS

The app sends e-mail for student one-time PINs, booking confirmations and changes (including Teams links and slot updates), password reset codes, and off-site requests and decisions, and SMS for password reset codes. E-mails use one branded HTML layout (`app/templates/email/message.html`, built by `app/services/emails.py`) with a matching plain-text version. With `MAIL_BACKEND=console` / `SMS_BACKEND=console` (the default) the messages are only printed in the server console; in Docker, read them with `docker compose logs -f web`.

**Real e-mail (SMTP).** Set `MAIL_BACKEND=smtp` and the server details in `.env`, then restart the app:

| Provider | `MAIL_SERVER` | Port / security | Login |
| --- | --- | --- | --- |
| Office 365 / UNISA mailbox | `smtp.office365.com` | 587, `MAIL_USE_TLS=true` | The mailbox address and its password (SMTP AUTH must be allowed for the mailbox by IT) |
| Gmail / Google Workspace | `smtp.gmail.com` | 587, `MAIL_USE_TLS=true` | The address and a Google *app password* |
| SendGrid | `smtp.sendgrid.net` | 587, `MAIL_USE_TLS=true` | `apikey` / the API key |

`MAIL_DEFAULT_SENDER` must be an address the server lets you send as (usually the login mailbox or a verified sender).

**Real SMS.** Set `SMS_BACKEND` and the credentials from the gateway's dashboard:

| `SMS_BACKEND` | `SMS_USERNAME` | `SMS_PASSWORD` | `SMS_SENDER` |
| --- | --- | --- | --- |
| `smsportal` | API Client ID | API secret | – |
| `bulksms` | API token ID | API token secret | optional sender ID |
| `twilio` | Account SID | Auth token | your Twilio number or Messaging Service SID (required) |

Numbers are sent in international form: a local `071 234 5678` becomes `+27712345678` (`SMS_COUNTRY_CODE`).

**Testing safely.** `MAIL_REDIRECT_TO` and `SMS_REDIRECT_TO` send every message to your own address / number instead of the real recipient. Try the setup with:

```powershell
flask test-email you@example.org
flask test-sms 0712345678
```

A message that can't be sent never breaks the page: the error is written to the server log, the student is asked to try again, and a failed password-reset code is recorded in the audit log (`password.reset_send_failed`).

---

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Server error when logging in or submitting a form right after setup | Check that `SECRET_KEY` is set in `.env`, then restart (`docker compose up -d`). |
| Can't stay logged in over plain HTTP on a server | `FLASK_ENV=production` makes cookies HTTPS-only. Put the app behind an HTTPS reverse proxy, or use `FLASK_ENV=development` for testing. (`http://localhost` works in most browsers.) |
| Location check always fails | Browser GPS only works over HTTPS or on `localhost`, and the user must allow location access. Check the site's GPS point and radius. |
| "Form expired" | The CSRF token is older than the session. Refresh the page and submit again. |
| `web` container keeps restarting | Run `docker compose logs web`. Usually the database is not reachable or a migration failed; the log shows which. |
| Port 8000 already in use | Set `WEB_PORT=8080` (or any free port) in `.env` and run `docker compose up -d`. |

---

## Notes

- Uploaded files are stored in `instance/uploads/` (not committed; a Docker volume in Compose) and are only served to logged-in staff.
- The location check relies on the browser's GPS reading, which a determined user can fake. It also only works over HTTPS (or on localhost).
