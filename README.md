# IRBS — Institutional Resource Booking System

A web application for booking shared institutional resources: meeting rooms, auditoriums, labs, vehicles,
equipment or anything else an institution lends out. People browse resources, see live availability on a
calendar, and book them. Where a resource needs sign-off, a coordinator approves or rejects the request.
Administrators manage resources, rules, people, reports and branding without touching code.

Built for a single institution (Raman Research Institute is the intended example) as a plain Django
monolith: **no Docker, Redis, Celery or JavaScript framework**.

## What it does

| Area | Highlights |
|---|---|
| **Resources** | Unlimited categories and resources created in the UI: capacity, location, features, photo, free-form attributes, weekly opening hours (including "open 24 hours" and split hours), booking rules, coordinators. A new resource appears in the directory and calendar with no code changes. |
| **Booking rules** | Per resource: approval required or automatic, minimum/maximum length, slot size, notice period, how far ahead, buffers before/after, cancellation cut-off, per-user limit, booking on behalf of others, how much the public calendar reveals. |
| **Calendar** | Pick a resource, see its calendar, book it on the same page. Day/Week/Month/List views, a switch between dates-across-the-top and dates-down-the-side, drag to fill the form (a form is always available, no drag required), hatched closed hours. Private details are hidden per viewer. |
| **No double booking** | Every write locks the resource row and re-checks; on PostgreSQL an exclusion constraint is the final guarantee. Real-thread race tests prove it. |
| **Multi-day events** | "Book every open day until…" or "whole opening hours" reserves a whole event in one step (all-or-nothing). |
| **Approvals** | Inbox, approve/reject with a mandatory reason, decision history, nobody decides their own request, multi-day requests decided together, managers skip approval for their own bookings. |
| **Notifications** | In-app (bell, list, mark read) for requests, decisions, cancellations, changes, blocked resources and upcoming bookings; optional email that never blocks a booking. |
| **Reports** | Utilization per resource (booked ÷ opening minus blocked hours), counts by status, category, department and user, most/least used, CSV export. |
| **Audit** | Append-only log of who did what: bookings, overrides, approvals, resource and rule changes, logins, lockouts, exports, branding changes. Secrets are never stored. |
| **Branding** | Brand name, slogan, logo, favicon, ready-made themes (colours, mode and fonts in one pick) with every colour adjustable, fonts, footer text — all edited in the admin site only. |
| **Dashboard** | Role-aware home page: your next bookings, requests waiting, what needs your decision, today on your resources, what is free right now. |
| **Security** | Login throttling, Content-Security-Policy, CSRF, object-level permissions, secure cookies, upload validation. See `docs/security-review.md`. |

## Who can do what (roles)

Roles are Django groups, created automatically on `migrate`. Authority over a *specific* resource also needs a
coordinator assignment, so a role alone never grants power over every resource.

| Role | Can |
|---|---|
| **Normal User** | Browse resources, book, edit/cancel own bookings, receive notifications. |
| **Resource Coordinator** | Plus, for resources they coordinate: approve/reject requests, edit hours and rules, block time, see full booking details and reports. |
| **Department Administrator** | View users and departments. |
| **Resource Administrator** | Manage all resources, rules, bookings, approvals, blocks, reports and the audit log. |
| **Super Administrator** | Everything, including users and roles. |

## Tech stack
Python 3.13 · Django 6.1 · PostgreSQL in production (SQLite for development; MySQL/MariaDB possible) ·
Tailwind CSS v4 + daisyUI 5 · HTMX · vanilla JavaScript · Lucide icons · EventCalendar 5 (MIT) ·
gunicorn + whitenoise · pytest + ruff. Packages managed with `uv` (Python) and `npm` (front-end build only).

## Quick start (development)
Requirements: Python 3.13 with [`uv`](https://docs.astral.sh/uv/), Node 20+.
```bash
uv sync                          # Python dependencies
npm install
npm run build                    # vendors JS/CSS into static/vendor and builds static/css/output.css
cp .env.example .env             # then set SECRET_KEY
uv run python manage.py migrate  # creates tables and the standard roles
uv run python manage.py createsuperuser
uv run python manage.py runserver
```
Open http://localhost:8000, sign in, then:
1. **Administration** (sidebar, opens in a new tab) → create a resource category and users, or use **Resources → Add**.
2. Set a resource's **operating hours** and **booking rules**, and assign **coordinators**.
3. Change the look in **Administration → Branding**.
4. Use **Calendar** to book.

`npm run dev` watches the Tailwind source (`assets/input.css`) while you work on styles.
Re-run `npm run build` after changing templates that use new Tailwind classes.

## Configuration (`.env`)
See `.env.example`; the main settings are:

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Required. |
| `DEBUG`, `ALLOWED_HOSTS` | Development defaults; production uses `conf.settings.prod`. |
| `DATABASE_URL` | Any Django-supported database. Default is SQLite `irbs_dev.sqlite3`. |
| `TIME_ZONE` | Institution timezone, default `Asia/Kolkata`. |
| `ADMIN_URL` | Path of the admin site, default `admin`. |
| `EMAIL_*`, `NOTIFICATION_EMAIL`, `SITE_URL` | Optional email copies of notifications. |
| `LOGIN_MAX_FAILURES`, `LOGIN_LOCKOUT_MINUTES`, `TRUST_X_FORWARDED_FOR`, `SESSION_COOKIE_AGE` | Security tuning. |
| `STATIC_ROOT`, `MEDIA_ROOT` | Where collected static files and uploads live. |

## Databases
- **Development:** SQLite. Convenient, but it has no database-level overlap guarantee.
- **Production:** PostgreSQL recommended. Its exclusion constraints make double booking impossible even if
  application code has a bug. MySQL/MariaDB works (`uv add mysqlclient`) without that final guard.
- **Concurrency tests** need PostgreSQL: `DATABASE_URL=postgres:///irbs_test uv run pytest`.

## Everyday commands
```bash
uv run pytest                                 # tests (PostgreSQL-only ones are skipped on SQLite)
uv run ruff check . && uv run ruff format .   # lint and format
uv run python manage.py check                 # Django system checks
uv run python manage.py complete_past_bookings     # mark finished bookings completed (run hourly)
uv run python manage.py send_booking_reminders --hours 24   # remind owners (run daily)
deploy/backup.sh /path/to/backups             # database + uploads backup
```

## Project layout
```
apps/
  accounts/       custom user, roles, login throttling, user management UI
  organization/   departments
  resources/      categories, resources, hours, rules, coordinators, directory
  bookings/       booking engine, blocks, calendar JSON endpoints, booking UI
  approvals/      approval inbox, decisions, history
  notifications/  in-app notifications, optional email, reminders command
  reports/        utilization and booking reports, CSV export
  audit/          append-only audit log
  branding/       admin-edited brand settings and generated brand CSS
  core/           dashboard, security headers middleware, shared tests
assets/input.css  Tailwind + daisyUI themes (source of static/css/output.css)
static/js/        app.js, calendar scripts (no inline scripts anywhere: CSP)
templates/        all page templates
conf/             settings (base/dev/prod), urls, wsgi
deploy/           backup script
docs/             specifications, deployment, security review
```
Business rules live in each app's `services.py`; views stay thin. Permissions are enforced in services,
not just templates.

## Documentation
- `docs/prod.md` — product requirements and phases
- `docs/architecture.md`, `docs/essential-architecture.md` — design and data model (with "as built" notes)
- `docs/deployment.md` — production install, nginx/systemd, cron, backup and restore, upgrades
- `docs/security-review.md` — controls, findings, accepted risks
- `CHANGELOG.md` — what changed, phase by phase

## Production
Short version: PostgreSQL, `conf.settings.prod`, gunicorn behind nginx with HTTPS, cron for the two
management commands, nightly `deploy/backup.sh` copied off the server. The full, tested procedure
(including restore and upgrades) is in `docs/deployment.md`.

## Licence and credits
Calendar rendering uses [EventCalendar](https://github.com/vkurko/calendar) (MIT). Icons by Lucide.
