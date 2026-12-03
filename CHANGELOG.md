# Changelog

## Unreleased — Dashboard, auth pages and README

- Dashboard is now a real home page: greeting and role, counts (upcoming, awaiting approval, unread, awaiting your decision, bookings today), your next bookings and pending requests, resources free right now, recent notifications, a decision queue for approvers, today's bookings on the resources you run, admin shortcuts.
- Password-reset pages share the two-column branded layout of the sign-in page (`registration/auth_base.html`).
- README rewritten: purpose, features, roles, stack, setup, configuration, commands, layout, docs index.
- Removed a stray empty `x.db` that an earlier smoke test had committed.

## Unreleased — Branding

- `branding` app: one settings page in the admin site (`/<ADMIN_URL>/branding/branding/`), no list/add/delete, every change audited (`branding.updated`).
  Brand name, slogan, logo, favicon, login welcome line, a complete theme (10 presets: light, dark, ocean, forest, sunset, royal, slate, high contrast, midnight, charcoal) that fills every colour, mode and font at once, then each of the 12 colours individually, heading and body fonts (system stacks or an uploaded `.woff2`), copyright holder, footer line, support e-mail.
- Colours are applied through generated `brand.css`; text on buttons and coloured areas is chosen automatically. Nothing blocks a colour choice; hard-to-read combinations only show a warning after saving.
- New dark theme (`irbs-dark`). Logos/favicons are validated images (SVG refused); fonts are checked for the WOFF2 signature.
- Sign-in and password-reset pages now have a navbar (brand mark and Sign in) and every page has a footer: (c) current year and the brand/holder name, optional line and support e-mail.
- Page titles, the sidebar, notification e-mail subjects and the password-reset e-mail use the brand name.

## Unreleased — Phase 8 (hardening and deployment)

- Login throttling: 5 failures per username / 30 per address in 15 minutes (before the password is checked, no account enumeration); password-reset requests limited per address. Stored in the database (`ThrottleEvent`), no cache server needed.
- Content-Security-Policy, Permissions-Policy and `X-Frame-Options`; all inline scripts and handlers moved to `static/js/app.js` (`data-dialog-open`, `data-confirm`, ...).
- Audit of sign-in, failed sign-in, lockout and password change (with client address; no secrets).
- Sessions last 8 hours (`SESSION_COOKIE_AGE`); `SECURE_HSTS_PRELOAD` is an explicit setting.
- Fixed production `collectstatic` (source-map references stripped from vendored files; Tailwind source moved to `assets/input.css`). `gunicorn` added.
- Tests: route-by-route anonymous access matrix, throttling and headers, structural accessibility checks, query-count (no N+1) tests.
- Docs: `docs/deployment.md` (nginx, systemd, cron, env, upgrades), backup script `deploy/backup.sh`, restore procedure (rehearsed on PostgreSQL, constraints survive), `docs/security-review.md`.

## Unreleased — Phase 7 (notifications and reports)

- `notifications` app: in-app notifications for request submitted, approved, rejected, cancelled, changed, resource unavailable (block) and upcoming-booking reminders. Unread badge in the sidebar, `/notifications/` list, mark read / mark all read, per-user email switch.
- People are never notified of their own actions; staff hear about owners' actions and owners about staff actions. A multi-day request is one notification.
- Notifications run in a savepoint and never fail a booking. Email is optional: `NOTIFICATION_EMAIL=True` plus SMTP settings and `SITE_URL`; sent after commit, errors only logged.
- `manage.py send_booking_reminders --hours 24` (run from cron); each booking is reminded once.
- `reports` app (`bookings.view_reports`; coordinators see only their resources): counts by status, utilization per resource, most/least used, by category/department/user, bookings in period.
  Utilization = booked hours / (opening hours - blocked hours); only confirmed and completed bookings starting in the period count.
- CSV export of bookings and resource utilization (formula-injection safe, audited as `report.exported`).

## Unreleased — Calendar and booking rework

- Calendar page: choose one resource first; its calendar, opening hours, rules and the booking form then appear on the same page (no page change). Slot drag fills the form; a booking refreshes the calendar.
- Orientation switch: dates across the top (default) or dates down the side with hours across. The choice is remembered.
- Fixed the empty "Today" button in the toolbar.
- Multi-day bookings: "Book every open day until" and "Whole opening hours" create one booking per open day, all-or-nothing (`Booking.series`). A multi-day approval request is decided as a whole.
- Operating hours: "Open 24 hours" checkbox per row; a booking may end at midnight on such resources.
- Admin portal link opens in a new tab; its path comes from `ADMIN_URL` in `.env` (default `admin`).
- Sign-out asks for confirmation.
- Managers (superusers, `manage_any_booking`, the resource's coordinators) skip approval for their own bookings.

## Unreleased — Phase 6 (approvals and audit)

- `approvals` app: inbox of pending requests, approve / reject (reason required), decision history. HTMX row actions with plain-POST fallback.
- Authority: `approve_booking` permission AND (`manage_any_booking` OR assigned coordinator); nobody decides their own request.
- Managers (superusers, `manage_any_booking`, the resource's coordinators) skip approval for their own bookings; history records it.
- Approve re-validates rules (notice window skipped) and re-checks availability under the resource lock, so two approvers or an approval racing a block cannot double-book.
- `audit` app: append-only `AuditLog` written in the same transaction, secrets scrubbed, read-only admin and `/audit/` list (`audit.view_auditlog`).
- Audited: bookings (create/reschedule/cancel/complete/override), blocks, resource, schedule, rules and coordinator changes, approvals.
- Tests: 166 pass on SQLite (20 PostgreSQL-only skipped), 186 on PostgreSQL.

## Unreleased — Phase 5 (booking engine)
- `bookings` models: `Booking` (reference UUID, requester/beneficiary kept distinct, persisted
  `reserved_start_at/reserved_end_at` including buffers), `BookingStatusHistory`, `ResourceBlock`.
  DB check constraints on every interval.
- **PostgreSQL exclusion constraints** (migration `0002`, a no-op on other engines):
  confirmed bookings per resource cannot overlap on the reserved range; active blocks cannot
  overlap each other. `btree_gist` is created by the migration.
- Services (`bookings/services.py`): `create_booking`, `update_booking` (reschedule),
  `cancel_booking`, `complete_past_bookings` (+ management command), `create_resource_block`,
  `deactivate_resource_block`, `check_availability`. Explicit transition map; every transition
  writes history. Approve/reject arrive in Phase 6.
- Locking protocol: every write locks the resource row (`FOR UPDATE OF resource`), re-checks, writes.
  Needed for booking-vs-block safety, which no single constraint covers; SQLite uses IMMEDIATE
  transactions. Exclusion violations (SQLSTATE 23P01) become a friendly "just taken" conflict.
- Blocks over confirmed bookings require an explicit "cancel the affected bookings" confirmation;
  nothing is silently invalidated. Buffers count for booking-vs-block checks.
- Pending requests never hold a slot (a pending request for an already-taken slot is rejected at
  submit). **`pending_holds_slot` is removed from the rule form**: holding needs an expiry mechanism
  that is not built yet (column kept for later).
- UI: My bookings (tabs), booking form (prefilled from a calendar selection; "Continue to booking"
  link added to the slot verdict), booking detail with history, edit/reschedule, cancel with reason,
  block management page. Calendar now shows bookings and blocks.
- **Calendar privacy** is enforced per event in the selector: owners and managers (global permission
  or assigned coordinator) see full detail; others see confirmed bookings only, shaped by
  `calendar_visibility` (availability only → "Booked"; basic → title; full → title, requester,
  purpose). Block reasons are visible to block managers only. Pending items are visible to
  owner/managers only. Pending shows a "Pending:" title prefix and a dashed outline.
- Permissions: `bookings.manage_any_booking`, `bookings.book_on_behalf`,
  `bookings.manage_resource_blocks`; roles seeded accordingly. Coordinators act only on assigned resources.
- **Tests:** 142 pass on PostgreSQL (15 PostgreSQL-only tests are skipped elsewhere), including
  real-thread concurrency: 2 and 8 simultaneous overlapping requests (exactly one wins), adjacent
  requests (all win), booking vs block ×5, concurrent reschedules. Removing the row lock makes the
  booking-vs-block race fail 5/5, so the test has teeth. PostgreSQL also caught a bug SQLite hid
  (`FOR UPDATE` on an outer-joined row), fixed with `of=("self",)`.
- **Deviations / deferred:** no `BookingParticipant` table (`participant_count` only); no date-based
  bookings yet (no date fields added until implemented); `ResourceClosure` and institutional closures
  deferred; calendar drag/drop editing not enabled (rescheduling uses the edit form); audit log arrives
  with the audit app; notifications in Phase 7.

## Unreleased — Phase 4 (calendar)
- **EventCalendar 5.22.0 (MIT) verified** from the published bundle and in the browser: Resource
  Time Grid Day/Week, Resource Timeline Week, Month, List all render with Django data and no console
  errors. Single self-hosted bundle (`npm run vendor`); no paid add-ons. The working calendar page
  served as the proof of concept.
- New `bookings` app (no models yet): `/calendar/` page and JSON endpoints
  `/api/calendar/{resources,events,check}/`. Resources and events are always loaded from Django;
  anonymous API calls get 401 JSON; unknown/inactive resources are 404.
- Events currently = closed-hours background shading from real schedules (hatched, with legend).
  Bookings and blocks join in Phase 5, filtered by `ResourceBookingRule.calendar_visibility`.
- `resources.services.validate_interval` (hours, same-day, min/max duration, slot grid, notice,
  advance window, past, inactive, date-mode) is the shared rule check; Phase 5 adds conflict checks.
- Selecting a slot (drag) or using the keyboard-accessible "Check a time" form asks the server for
  a verdict. It is advisory; no booking is created. The "continue to booking" step lands in Phase 5.
- Category/resource filters, per-resource calendar on the detail page, mobile fallback (Day + List,
  two resources by default). Drag/drop/resize editing is not enabled (nothing to edit yet).
- Server and calendar share the institution timezone; naive input is read as institution time.

## Unreleased — Phase 3 (dynamic resources)
- New `resources` app: `ResourceCategory`, `ResourceFeature`, `Resource` (time/date booking mode,
  location, capacity, validated image upload, descriptive `attributes`), `ResourceSchedule`
  (weekday 0=Mon; no rows = closed; split hours; validity dates), `ResourceBookingRule`
  (all rule fields from essential-architecture §5.2 plus `calendar_visibility`),
  `ResourceCoordinatorAssignment`.
- Category/feature/resource management screens; creating a resource seeds a default rule and
  Mon–Fri 09:00–17:00 hours (`DEFAULT_OPENING_*` settings).
- Directory with search, category/location/capacity filters, sorting and HTMX updates; detail page
  with hours, rules, features and (for authorised users) coordinators.
- Object-level permissions: a coordinator edits hours/rules only for assigned resources AND with the
  role permission; neither alone is enough. Identity/category/coordinators are admin-only.
- Booking mode is locked after creation; new resources need an active category, existing ones keep
  a later-deactivated category.
- Roles: Resource Administrator gets `resources.*`; Coordinator gets schedule/rules permissions.
- **Fix:** page `{% block content %}` lived inside an `{% include %}` and was silently dropped;
  the shell is now inline in `base.html` (regression test added).
- **Deviations from essential-architecture.md:** features use a plain M2M (no quantity/notes
  through-model yet); `ResourceClosure`/`ResourceBlock` and institutional closures are deferred to
  Phase 5, where they take part in conflict checks; audit logging arrives with the audit app.

## Unreleased — Phase 2 (organization and permissions)
- Roles are Django Groups (`apps/accounts/roles.py`), seeded and kept in sync on `migrate`
  (additive only; later phases append permissions to `ROLES`). Custom permissions:
  `accounts.manage_users`, `organization.manage_organization`.
- Purpose-built user management (search, department/status filters, create, edit, activate/
  deactivate, role assignment) and department management screens; role-aware sidebar.
- Guards: only superusers can assign the Super Administrator group or edit privileged users;
  `is_staff`/`is_superuser` are never editable here; users cannot deactivate themselves.
- Department Administrator currently has read-only department/user access; department-scoped
  booking authority is deferred until bookings exist (configurable per prod.md §23).

## Unreleased — Phase 1 (foundation)
- Settings split into `conf/settings/{base,dev,prod}.py`, env-driven (`.env.example`).
- Custom `accounts.User` (before first migration), `organization.Department`.
- Login, logout (POST), password change/reset, profile; admin user management.
- Tailwind v4 + daisyUI 5 theme, HTMX, Lucide, EventCalendar 5.22.0 vendored to `static/vendor`.
- Responsive app shell; auth tests.
- **Decision:** database is chosen via `DATABASE_URL`; no engine is enforced. SQLite (dev), MySQL/MariaDB and PostgreSQL are all allowed.
  The DB-level overlap constraint is PostgreSQL-only; other engines rely on application-level locking and checks.
- Dev DB is `irbs_dev.sqlite3`; the old `db.sqlite3` (migrated with the default user model) is unused.
