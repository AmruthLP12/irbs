# Security review (Phase 8)

Scope: the application code in this repository, reviewed against `docs/prod.md` §19. Method: read every
view/service/template for authorization and injection, automated route matrix, targeted tests, production-settings
check, live browser check under the Content-Security-Policy.

## Controls and where they are enforced
| Requirement | Control | Evidence |
|---|---|---|
| Authentication on all pages/APIs | `@login_required` / JSON 401; only login and password-reset flows are public | `apps/core/test_security_matrix.py` walks every route as an anonymous user (GET and POST) |
| Server-side permission checks | role permissions + object-level authority (coordinator assignment) in services, never only in templates | `apps/*/tests` (roles, approvals, calendar privacy, block permissions) |
| IDOR | booking, notification, resource and approval lookups go through ownership/authority checks (404/403) | tests for other-user booking, other-user notification (404), approver on own request (denied) |
| CSRF | Django middleware on all POSTs; htmx sends the token header; state-changing routes refuse GET (405) | matrix test + `test_state_changing_routes_refuse_get` |
| Input validation | Django forms and service rules; image uploads checked (type, size, content) | resource image tests |
| Output encoding | Django autoescape; calendar JS uses `textContent`; one `|safe` (form help text written by developers) | grep of `|safe`/`mark_safe` |
| Content-Security-Policy | no inline scripts or handlers anywhere; `script-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`, `form-action 'self'`; `Permissions-Policy`; `X-Frame-Options: DENY`; `nosniff` | `apps/accounts/tests/test_security.py`, browser run with zero violations |
| Sessions/cookies | secure + HttpOnly + SameSite=Lax cookies, 8 h session, HSTS in production | `check --deploy` |
| Password handling | Django hashers and validators; no password in logs or audit data (scrubber) | `test_login_events_audited_without_passwords` |
| Brute force | per-username (5/15 min) and per-address (30/15 min) lockout before the password is checked; unknown users throttled identically (no enumeration); reset e-mail requests limited to 10/hour per address | `apps/accounts/tests/test_security.py` |
| Double booking | row lock + PostgreSQL exclusion constraints; real-thread race tests | `apps/bookings/tests/test_postgres.py`, `apps/approvals/tests/test_postgres.py` |
| Calendar privacy | per-event shaping in `selectors.py`; hidden fields never serialized | `apps/bookings/tests/test_calendar.py` |
| Audit | append-only `AuditLog` (read-only in admin); logins, failures, lockouts, password changes, overrides, exports | `apps/audit`, auth tests |
| Secrets | environment variables only; `.env` not committed | `.env.example` |
| Admin portal | staff only; path configurable (`ADMIN_URL`) | matrix test |

## Findings and changes made in this phase
1. **No login throttling** → added `ThrottleEvent` model and `ThrottledLoginView` (fixed).
2. **Password-reset form could be used to spam e-mail** → per-address hourly limit (fixed).
3. **No Content-Security-Policy; inline scripts/handlers in templates** → moved to `static/js/app.js`, added CSP and `Permissions-Policy` middleware (fixed).
4. **Security events not audited** (login, failure, lockout, password change) → added, with client address (fixed).
5. **`collectstatic` failed in production** (source-map reference in vendored JS; Tailwind source file inside `static/`) → source maps stripped at vendor time; `input.css` moved to `assets/` (fixed; would have blocked deployment).
6. **Session length** was Django's two weeks → 8 hours, configurable (fixed).
7. `SECURE_HSTS_PRELOAD` now an explicit opt-in setting rather than an unexplained warning.

## Accepted risks / residual items
- `style-src 'unsafe-inline'`: required because the calendar library sets inline styles. Script injection remains blocked.
- Login throttling is per username and per address; a distributed attack can still try many usernames slowly. Use strong passwords (validators enforce length and common-password checks) and consider fail2ban on the nginx log for stronger protection.
- MySQL/MariaDB deployments lack the database overlap guarantee (documented).
- No two-factor authentication or SSO in this release (the custom user model and `AUTHENTICATION_BACKENDS` allow adding LDAP/SSO later).
- Uploaded images are validated and renamed but not virus-scanned; they are served from a separate path with a restrictive CSP in the nginx example.
- Email is plain SMTP configured by the operator; use TLS to your mail relay.

## How to re-run the checks
```bash
uv run pytest                                  # includes security matrix, throttling, headers, accessibility, query-count tests
DATABASE_URL=postgres:///irbs_test uv run pytest   # adds the real-concurrency tests
DJANGO_SETTINGS_MODULE=conf.settings.prod uv run python manage.py check --deploy
```
