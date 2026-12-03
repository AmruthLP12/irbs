# Changelog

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
