# Changelog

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
