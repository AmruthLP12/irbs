# IRBS — Institutional Resource Booking System

Django monolith. Specs: `docs/prod.md`, `docs/architecture.md`, `docs/essential-architecture.md`.

## Setup
```bash
uv sync
npm install
npm run build          # (Tailwind source: assets/input.css) copies vendor JS/CSS to static/vendor and builds Tailwind + daisyUI
cp .env.example .env   # then set SECRET_KEY
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
```
`npm run dev` watches Tailwind during development.

## Databases
- **Development:** SQLite by default (`irbs_dev.sqlite3`). Convenient, but it has **no
  double-booking database guarantee**; the overlap exclusion constraint (Phase 5) is PostgreSQL-only.
- **Production:** any Django-supported database via `DATABASE_URL` (PostgreSQL recommended; MySQL/MariaDB needs `uv add mysqlclient`).
- **Concurrency tests** must run against PostgreSQL: `DATABASE_URL=postgres:///irbs_test uv run pytest`.

## Commands
```bash
uv run pytest          # tests
uv run ruff check .    # lint
uv run python manage.py check
```
Production deployment, backup and restore: `docs/deployment.md`. Security review: `docs/security-review.md`.

Settings: `conf.settings.dev` (manage.py default), `conf.settings.prod` (wsgi/asgi default).
