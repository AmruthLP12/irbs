# IRBS deployment, operations, backup and recovery

Single-institution deployment on one Linux server: **nginx → gunicorn → Django**, PostgreSQL for data.
No Docker, Redis or Celery. Everything below was exercised on a clean database (migrate, collectstatic,
gunicorn serving pages with whitenoise, backup and restore of a PostgreSQL database including the
overlap constraint).

## 1. Server prerequisites
- Linux, Python 3.13 (via `uv`), PostgreSQL 15+, nginx, Node 20+ (only to build CSS once), a TLS certificate.
- A system user `irbs` that owns the app directory; the web server must not run as root.

## 2. Install
```bash
sudo -u irbs git clone <repo> /srv/irbs && cd /srv/irbs
uv sync --frozen
npm ci && npm run build            # builds static/css/output.css and vendors JS/CSS
createdb irbs                      # as the postgres/irbs user; role needs CREATE on the database
```
Create `/srv/irbs/.env` (mode 600, owner `irbs`) from `.env.example`:

| Variable | Production value |
|---|---|
| `SECRET_KEY` | long random string: `python -c "import secrets;print(secrets.token_urlsafe(64))"` |
| `ALLOWED_HOSTS` | `irbs.example.org` |
| `CSRF_TRUSTED_ORIGINS` | `https://irbs.example.org` |
| `DATABASE_URL` | `postgres://irbs:PASSWORD@localhost/irbs` (use a socket URL without a password if you can) |
| `DJANGO_SETTINGS_MODULE` | `conf.settings.prod` (wsgi/asgi already default to it) |
| `STATIC_ROOT`, `MEDIA_ROOT` | e.g. `/srv/irbs/staticfiles`, `/srv/irbs-data/media` (media is **data**: back it up) |
| `ADMIN_URL` | something other than `admin`, e.g. `office-console` |
| `TRUST_X_FORWARDED_FOR` | `True` (nginx below appends the client address) |
| `EMAIL_BACKEND` and `EMAIL_*`, `DEFAULT_FROM_EMAIL` | your SMTP server (optional) |
| `NOTIFICATION_EMAIL`, `SITE_URL` | `True` / `https://irbs.example.org` to email notifications (optional) |
| `SECURE_HSTS_PRELOAD` | leave `False` unless you intend to join the browser preload list |
| `LOGIN_MAX_FAILURES`, `LOGIN_LOCKOUT_MINUTES` | defaults 5 failures per username / 15 min |

```bash
export DJANGO_SETTINGS_MODULE=conf.settings.prod
uv run python manage.py migrate
uv run python manage.py collectstatic --noinput
uv run python manage.py createsuperuser
uv run python manage.py check --deploy       # expect only the HSTS-preload note
```
`migrate` also creates the PostgreSQL extension and exclusion constraints that make double booking impossible.
The database role therefore needs permission to `CREATE EXTENSION btree_gist` (a superuser can run it once:
`CREATE EXTENSION btree_gist;` in the `irbs` database).
MySQL/MariaDB is possible (`uv add mysqlclient`) but has **no database-level overlap guarantee**; the
application's row lock still prevents races in normal use.

## 3. Processes
`/etc/systemd/system/irbs.service`
```ini
[Unit]
Description=IRBS (gunicorn)
After=network.target postgresql.service

[Service]
User=irbs
WorkingDirectory=/srv/irbs
EnvironmentFile=/srv/irbs/.env
Environment=DJANGO_SETTINGS_MODULE=conf.settings.prod
ExecStart=/srv/irbs/.venv/bin/gunicorn conf.wsgi --workers 3 --bind unix:/run/irbs/irbs.sock --access-logfile -
RuntimeDirectory=irbs
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```
`/etc/nginx/sites-available/irbs` (TLS certificate paths are yours)
```nginx
server {
    listen 80;  server_name irbs.example.org;  return 301 https://$host$request_uri;
}
server {
    listen 443 ssl http2;  server_name irbs.example.org;
    ssl_certificate     /etc/ssl/irbs/fullchain.pem;
    ssl_certificate_key /etc/ssl/irbs/privkey.pem;
    client_max_body_size 3m;                       # image uploads are capped at 2 MB by the app

    location /media/ { alias /srv/irbs-data/media/; add_header Content-Security-Policy "default-src 'none'"; }
    location / {
        proxy_pass http://unix:/run/irbs/irbs.sock;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $remote_addr;   # overwrite, never append client-supplied values
    }
}
```
Static files are served by whitenoise from gunicorn; no nginx rule is needed for `/static/`.
`X-Forwarded-For $remote_addr` matters: login throttling trusts that header when `TRUST_X_FORWARDED_FOR=True`.
Never set that flag if gunicorn is reachable without nginx in front.

## 4. Scheduled jobs (cron for user `irbs`)
```cron
# mark finished confirmed bookings as completed (hourly)
5 * * * *  cd /srv/irbs && .venv/bin/python manage.py complete_past_bookings
# remind owners of bookings starting within 24 h (every morning)
0 7 * * *  cd /srv/irbs && .venv/bin/python manage.py send_booking_reminders --hours 24
# nightly backup, keep 14 days
30 2 * * * cd /srv/irbs && deploy/backup.sh /srv/irbs-backups && find /srv/irbs-backups -maxdepth 1 -mtime +14 -type d -exec rm -rf {} +
```
The application works without these jobs; bookings just stay "confirmed" after they end and no reminders are sent.

## 5. Backup
`deploy/backup.sh [root]` writes `root/YYYYmmdd-HHMMSS/` containing `db.dump` (PostgreSQL custom format) or
`db.sqlite3`, `media.tar.gz` and `SHA256SUMS`. It reads `DATABASE_URL` and `MEDIA_ROOT` from `.env`.
- Copy the backup folder **off the server** (another machine or storage) at least daily; a backup on the same disk is not a backup.
- Protect backups like the database: they contain personal data. `chmod 700` the backup root.
- Keep `.env` (secrets) in your password manager or configuration store, **not** in the backup folder.
- Verify monthly: restore into a scratch database (section 6) and check the page loads.

## 6. Restore / disaster recovery
1. Provision the server (sections 1–3) but do not start `irbs.service`.
2. Create an empty database and restore:
   ```bash
   createdb irbs
   pg_restore --no-owner -d irbs /path/to/backup/db.dump       # SQLite: copy db.sqlite3 into place
   mkdir -p /srv/irbs-data/media && tar -xzf /path/to/backup/media.tar.gz -C /srv/irbs-data/media
   sha256sum -c /path/to/backup/SHA256SUMS                       # run inside the backup folder first
   ```
3. `uv run python manage.py migrate` (applies any migrations newer than the backup; a no-op if equal).
4. `uv run python manage.py check --deploy`, then start `irbs.service` and nginx.
5. Verify: sign in, open the calendar, open a recent booking, check `/audit/` shows the last actions before the incident.

Recovery point = time of the last backup (up to 24 h with the nightly job). For a smaller window enable
PostgreSQL WAL archiving (`archive_mode`) and use point-in-time recovery; that is outside this application.
Restoring the database from a backup also restores the exclusion constraints (verified).

## 7. Upgrades
```bash
deploy/backup.sh /srv/irbs-backups          # always first
git pull && uv sync --frozen && npm ci && npm run build
uv run python manage.py migrate && uv run python manage.py collectstatic --noinput
sudo systemctl restart irbs
```
Roll back by checking out the previous release and restoring the pre-upgrade backup if a migration was applied.

## 8. Operational checklist
- [ ] `DEBUG` is off (prod settings), `SECRET_KEY` unique, `.env` mode 600.
- [ ] HTTPS only; `check --deploy` clean apart from the HSTS preload note.
- [ ] `ADMIN_URL` changed; superuser count minimal; users deactivated (not deleted) when staff leave.
- [ ] Backups run, are copied off-site, and a restore has been rehearsed.
- [ ] Cron jobs installed; `journalctl -u irbs` and nginx logs are rotated.
- [ ] PostgreSQL is the database (the overlap constraint is the final double-booking guard).
- [ ] Email tested if `NOTIFICATION_EMAIL=True` (failures are logged, never block bookings).

## 9. Accessibility notes (manual checks done)
Keyboard operation of navigation, forms, dialogs and the calendar form alternative; visible `:focus-visible` outline;
status shown by icon and text, not colour alone; contrast of text and badges measured at or above 4.5:1 on the main pages;
calendar has Day/Week/Month/List views and a form-based way to book (no drag required); automated structural checks
(language, one `h1`, one `main`, labelled controls) run in `apps/core/test_accessibility.py`.

## 10. Branding
Edit the institution's name, slogan, logo, favicon, colours, theme, fonts and footer in the admin site:
`/<ADMIN_URL>/branding/branding/`. Logo, favicon and font uploads are stored under `MEDIA_ROOT/brand/` (included in the backup).
After changing the theme colours of the built-in palette in `assets/input.css`, run `npm run build`.
