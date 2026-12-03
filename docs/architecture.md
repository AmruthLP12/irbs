# Institutional Resource Booking System — Django Architecture

**Document:** `architecture.md`  
**Status:** Architecture decision record  
**Architecture style:** Modular Django monolith  
**Initial deployment:** One institution, one application

---

## 1. Architecture decision summary

Build a server-rendered Django application with a modular internal app structure. Django owns authentication, permissions, validation, booking workflows, reporting and persistence. The browser uses Django Templates, Tailwind CSS, daisyUI, HTMX and vanilla JavaScript. EventCalendar provides the interactive resource calendar.

Do not introduce a separate React/Vue frontend, REST framework, GraphQL layer, microservices, Docker or background-job system for the initial release.

### 1.1 Selected stack

| Area | Decision |
|---|---|
| Language | Current supported stable Python version, pinned for deployment |
| Web framework | Current stable Django release compatible with deployment environment |
| Database | PostgreSQL recommended (only engine with the exclusion-constraint guarantee); SQLite and MySQL/MariaDB allowed, relying on application-level locking |
| UI rendering | Django Templates |
| Styling | Tailwind CSS v4 + daisyUI |
| Calendar | EventCalendar by vkurko, MIT-licensed build |
| Dynamic interactions | HTMX |
| Calendar interactions | EventCalendar + vanilla JavaScript |
| Icons | Lucide icons |
| Authentication | Django built-in authentication |
| Static assets | Django staticfiles; WhiteNoise only if appropriate for deployment |
| Media | Django media storage, local filesystem initially |
| Tests | Django TestCase / pytest-django if selected consistently |
| Code quality | Ruff, formatting/linting and Django system checks |

Before implementation, verify current stable package versions and compatibility. Pin exact dependency versions in the project's dependency file. Do not copy stale version numbers from this document.

## 2. Architecture principles

1. **Django monolith first:** one deployable application and one primary database.
2. **Server is authoritative:** all permissions, booking rules and conflict checks are enforced by Django and PostgreSQL.
3. **Dynamic configuration:** categories, resources, schedules and booking rules are database-driven.
4. **Domain services:** booking transitions and availability logic live in service modules, not scattered across templates or signal handlers.
5. **Thin views:** views authenticate, authorize, validate request shape, call services and render/return responses.
6. **Explicit permissions:** use Django permissions plus object-level checks.
7. **No hidden infrastructure:** no Redis, Celery, Kafka, microservices or mandatory external services.
8. **Progressive enhancement:** normal server-rendered pages remain useful even if JavaScript is unavailable; calendar interactions enhance them.
9. **Auditable operations:** important state changes have explicit audit records.
10. **Test concurrency:** database constraints and transaction handling are tested under concurrent booking attempts.

## 3. High-level component architecture

```text
Browser
  |
  | HTTPS
  v
Django URL routing
  |
  +-- Authentication / session middleware
  +-- Permission and request middleware
  |
  v
Django views
  |
  +-- Template views
  +-- JSON endpoints for EventCalendar
  +-- Form endpoints / HTMX fragments
  |
  v
Application services
  |
  +-- Resource service
  +-- Availability service
  +-- Booking service
  +-- Approval service
  +-- Cancellation service
  +-- Notification service
  +-- Reporting service
  |
  v
Django ORM / PostgreSQL
  |
  +-- Users / departments
  +-- Categories / resources / schedules
  +-- Bookings / approvals / blocks
  +-- Notifications / audit records
```

### Browser responsibilities

- Render pages and forms.
- Render EventCalendar views.
- Fetch calendar resource/event data from Django.
- Submit user actions.
- Display server validation and conflict responses.
- Never decide that a booking is valid or confirmed independently.

### Django responsibilities

- Authentication and session management.
- Object and action authorization.
- Resource and category management.
- Booking mode and rule validation.
- Availability calculation.
- Approval and cancellation workflows.
- Database transaction management.
- Audit and notifications.
- Calendar JSON generation with privacy filtering.

## 4. Django project structure

Recommended structure:

```text
resource_booking/
├── manage.py
├── pyproject.toml
├── .env.example
├── .gitignore
├── README.md
│
├── config/
│   ├── __init__.py
│   ├── settings/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── development.py
│   │   └── production.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
│
├── apps/
│   ├── accounts/
│   │   ├── models.py
│   │   ├── forms.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── selectors.py
│   │   ├── services.py
│   │   └── tests/
│   │
│   ├── organization/
│   │   ├── models.py
│   │   ├── admin.py
│   │   └── tests/
│   │
│   ├── resources/
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── category.py
│   │   │   ├── resource.py
│   │   │   ├── schedule.py
│   │   │   └── rules.py
│   │   ├── forms.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── selectors.py
│   │   ├── services.py
│   │   └── tests/
│   │
│   ├── bookings/
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── booking.py
│   │   │   ├── occurrence.py
│   │   │   └── participant.py
│   │   ├── forms.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── selectors.py
│   │   ├── services/
│   │   │   ├── create.py
│   │   │   ├── update.py
│   │   │   ├── cancel.py
│   │   │   └── availability.py
│   │   └── tests/
│   │
│   ├── approvals/
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── views.py
│   │   └── tests/
│   │
│   ├── notifications/
│   │   ├── models.py
│   │   ├── services.py
│   │   └── tests/
│   │
│   ├── reports/
│   │   ├── views.py
│   │   ├── services.py
│   │   └── tests/
│   │
│   ├── audit/
│   │   ├── models.py
│   │   ├── services.py
│   │   └── tests/
│   │
│   └── site_branding/
│       ├── models.py
│       ├── context_processors.py
│       └── admin.py
│
├── templates/
│   ├── base.html
│   ├── includes/
│   ├── accounts/
│   ├── dashboard/
│   ├── resources/
│   ├── bookings/
│   ├── approvals/
│   └── reports/
│
├── static/
│   ├── src/
│   │   └── css/
│   ├── dist/
│   ├── js/
│   │   ├── calendar/
│   │   └── app/
│   └── images/
│
├── media/
│
├── prod.md
├── architecture.md
└── essential-architecture.md
```

This is a logical organization, not a requirement to create empty files for every possible module on day one. Keep model modules cohesive and avoid unnecessary fragmentation.

## 5. Django apps and ownership

### `accounts`

Owns the custom user model, profile, account forms, login/logout and account administration.

Use a custom user model from the beginning, based on `AbstractUser`, even though authentication is initially ordinary Django authentication. Set `AUTH_USER_MODEL` before the first migration.

Do not implement LDAP now. Keep authentication-specific logic behind a small service/backend boundary so a future LDAP backend can be added without rewriting booking ownership.

### `organization`

Owns departments and institutional organizational structure.

### `resources`

Owns resource categories, resources, features, schedules, booking rules and resource coordinator assignments.

### `bookings`

Owns booking records, participants, booking forms, booking services and availability/conflict logic.

### `approvals`

Owns approval assignments/decisions and approval workflow services. Booking status changes must be orchestrated through booking/approval services rather than arbitrary model saves.

### `notifications`

Owns in-app notification records and delivery service. Email is optional and uses Django's configured email backend.

### `reports`

Owns reporting queries, exports and utilization calculations.

### `audit`

Owns append-oriented audit records and audit service helpers.

### `site_branding`

Owns institution name, logo, favicon and basic visual configuration.

## 6. Authentication and authorization architecture

Use Django sessions and built-in authentication views/forms where practical.

- Custom `User(AbstractUser)`.
- Admin-created accounts initially.
- `is_active` controls account access.
- Department is a nullable/optional foreign key as appropriate.
- Use Django Groups and permissions for coarse-grained capabilities.
- Add explicit object-level authorization helpers for resource assignments and booking ownership.
- Do not treat a role string from the browser as authorization.
- Do not rely on hidden buttons as security.
- Check permissions in HTML views and JSON endpoints alike.

Suggested permission concepts:

- `view_all_resource`
- `manage_resource`
- `manage_resource_schedule`
- `manage_resource_rules`
- `view_booking_details`
- `create_booking`
- `manage_own_booking`
- `manage_any_booking`
- `approve_booking`
- `manage_resource_blocks`
- `view_resource_reports`
- `manage_users`
- `manage_organization`

Use Django's standard add/change/delete/view permissions where they fit, supplemented by explicit service-level checks.

## 7. Frontend architecture

### 7.1 Django Templates

Django Templates render the primary page structure and initial data. Use reusable template includes/components for:

- Navigation.
- Sidebar.
- Breadcrumbs.
- Page headers.
- Resource cards.
- Status indicators.
- Forms.
- Modal shells.
- Empty states.
- Tables.
- Pagination.

### 7.2 Tailwind CSS v4 + daisyUI

Use Tailwind CSS v4 and a compatible daisyUI version. Confirm compatibility and current stable versions before installation.

- Use CSS-first Tailwind v4 configuration.
- Do not create a legacy `tailwind.config.js` unless a documented compatibility need exists.
- Keep design tokens and theme definitions centralized.
- Avoid Bootstrap.
- Do not style the entire product as a generic Django admin.

### 7.3 HTMX

Use HTMX for small server-rendered interactions:

- Search/filter updates.
- Approval action fragments.
- Booking form validation fragments where appropriate.
- Notification list updates.
- Resource detail panels.
- Pagination.

HTMX is not the source of truth for data or permissions.

### 7.4 Vanilla JavaScript

Use plain JavaScript for calendar initialization, EventCalendar event handling and small browser interactions. Avoid a frontend framework solely to initialize a calendar.

## 8. EventCalendar integration

Use the MIT-licensed EventCalendar project: https://github.com/vkurko/calendar

Before committing to the implementation:

1. Select and pin a release.
2. Inspect the actual package license and bundled assets.
3. Verify the required resource plugins exist in that release.
4. Confirm resource time-grid and timeline views work in a minimal prototype.
5. Confirm the intended build can be self-hosted.
6. Record attribution/license notices as required by the project.

Do not assume every example from the project's documentation belongs to every package build. Do not use commercial add-ons.

### 8.1 Dynamic resource endpoint

Example endpoint:

`GET /api/calendar/resources/?start=...&end=...&category=...`

Return only resources the requesting user is allowed to view.

Example response shape:

```json
[
  {
    "id": "resource-uuid",
    "title": "Main Auditorium"
  },
  {
    "id": "resource-uuid-2",
    "title": "Conference Hall A"
  }
]
```

IDs must be stable database identifiers, not list indexes.

### 8.2 Event endpoint

Example:

`GET /api/calendar/events/?start=...&end=...&resources=...`

Return only events within the requested date range and only details the user is allowed to see.

Keep event color/status metadata consistent and do not leak protected booking information.

### 8.3 Event actions

Calendar drag/drop, resize or click actions must call Django endpoints. The endpoint must re-check:

- Authentication.
- Object-level permission.
- Booking status and edit policy.
- Resource active status.
- Booking mode.
- Operating hours.
- Buffer time.
- Resource blocks.
- Existing bookings.
- Database-level conflict constraint.

If the server rejects a change, the UI must revert the optimistic calendar change and display a useful message.

### 8.4 Calendar fallback

Provide normal resource detail pages and list-based booking views. On small screens or when a resource timeline is too dense, use day/list views and filters instead of forcing an unusable wide scheduler.

## 9. Booking service architecture

Views must not implement booking conflict logic directly.

Suggested service API:

```python
create_booking(*, actor, data)
update_booking(*, actor, booking, data)
submit_booking(*, actor, booking)
approve_booking(*, actor, booking, decision, comment="")
reject_booking(*, actor, booking, reason)
cancel_booking(*, actor, booking, reason="")
check_availability(*, resource, start, end, exclude_booking=None)
create_resource_block(*, actor, resource, start, end, reason)
```

Use typed service inputs or validated forms/serializers internal to the app. Do not add Django REST Framework solely for these internal endpoints.

Services should:

1. Validate the actor's permissions.
2. Validate resource state and booking mode.
3. Validate schedule and resource rules.
4. Validate date/time ordering and timezone awareness.
5. Check blocks and conflicting bookings.
6. Use `transaction.atomic()` for state-changing operations.
7. Use database constraints as the final protection.
8. Create approval/audit/notification records as appropriate.
9. Return a clear domain result or raise defined domain exceptions.

## 10. Availability and concurrency architecture

Availability shown on a calendar is advisory. It can become stale as soon as another user submits a request.

The final booking write must be protected by PostgreSQL.

For exclusive time-based resources, prefer PostgreSQL range exclusion constraints using `tstzrange` and `btree_gist` where the selected model supports it. The exclusion should prevent overlapping active reservation intervals for the same resource.

Important design issue: pending requests need a deliberate policy.

- If pending requests do not hold the slot, only confirmed reservations and active blocks prevent another confirmation.
- If pending requests temporarily hold the slot, pending requests must also participate in the conflict constraint, with a defined expiry/withdrawal mechanism.
- Do not let a pending request accidentally block a resource forever.

A practical first-release policy is: pending requests do not reserve the resource; approval performs a transactionally protected final availability check. If another request has already been confirmed, the approval must fail with a conflict and require the approver/requester to choose another slot.

For workflows where a pending slot must be held, design a dedicated hold/expiry mechanism and test it explicitly.

For date-based reservations, use a separate overlap validation/constraint strategy appropriate to date ranges. Do not mix date-only and time-based semantics into one ambiguous field.

## 11. Transactions and model lifecycle

- Use `transaction.atomic()` for create, approve, cancel, block and reschedule operations.
- Lock relevant rows with `select_for_update()` where appropriate.
- Do not assume row locking alone prevents overlapping inserts; use database exclusion constraints for the final guarantee.
- Catch PostgreSQL integrity violations at the service boundary and translate them into user-friendly conflicts.
- Keep model `save()` methods free of complex workflow side effects.
- Avoid signals for core booking lifecycle logic.
- Use `transaction.on_commit()` for optional email dispatch after successful database commits.
- Do not send email before a transaction is committed.

## 12. Timezone policy

- Enable Django timezone support.
- Store time-based booking datetimes as timezone-aware values.
- Configure the institution's timezone centrally; use `Asia/Kolkata` for the intended India deployment unless institution policy specifies otherwise.
- Display dates/times in the institution timezone.
- Treat user-submitted local times carefully and convert them to aware datetimes.
- Reject ambiguous or invalid local times where relevant.
- Use half-open intervals `[start, end)` so one booking can end exactly when another begins, subject to buffer rules.
- Define date-based bookings using explicit inclusive/exclusive semantics and test them.

## 13. Notifications architecture

Use a database-backed in-app notification model.

Initial delivery is synchronous and transaction-aware. Create notifications after successful operations, preferably within the same transaction when they represent durable business events.

Optional email can be sent through Django's email backend. For a low-complexity first release, synchronous email after commit is acceptable if latency is modest. If email volume or reliability later requires a worker, that is a separate architecture decision.

No Celery/Redis is required initially.

## 14. File and image handling

- Store resource images and optional attachments using Django's storage abstraction.
- Use local media storage initially if deployment permits.
- Validate content type, extension and file size.
- Generate safe filenames.
- Do not serve private uploads as public static files.
- Back up media alongside the database.
- Keep the storage interface replaceable if object storage is introduced later.

## 15. Configuration and environments

Use environment variables for:

- Secret key.
- Debug flag.
- Allowed hosts.
- Database connection.
- Email backend settings.
- Institution timezone.
- Static/media paths.
- Trusted origins and security settings.

Provide `.env.example` with placeholders only. Never commit production secrets.

Separate base, development and production settings. Production must set `DEBUG=False`, use HTTPS, secure cookies and appropriate host/CSRF configuration.

## 16. Testing strategy

### Unit tests

- Resource rule validation.
- Schedule calculations.
- Buffer-time calculations.
- Booking status transitions.
- Approval policy.
- Permission helpers.
- Utilization calculations.

### Integration tests

- Login and logout.
- Resource creation and visibility.
- Calendar resource/event endpoints.
- Booking create/edit/cancel.
- Approval and rejection.
- Resource blocks.
- Audit entries.
- Email failure behavior.

### Database tests

Use PostgreSQL in the test environment for PostgreSQL-specific exclusion constraints. SQLite tests alone cannot validate the production concurrency guarantees.

Test:

- Two simultaneous overlapping confirmed reservations.
- Adjacent reservations.
- Buffer overlap.
- Approval racing another confirmation.
- Rescheduling into an occupied slot.
- Block creation overlapping a confirmed booking.
- Cancellation releasing a reservation.
- Pending-request policy.

### Browser tests

Use a browser automation tool if available to verify:

- Calendar rendering.
- Resource filters.
- Date navigation.
- Slot selection.
- Drag/drop and resize behavior.
- Error/revert behavior.
- Responsive fallback.

## 17. Performance

- Paginate resource directories and reports.
- Restrict calendar event queries to requested date ranges.
- Prefetch/select related objects to avoid N+1 queries.
- Index resource/date/status lookup paths.
- Cache only safe, non-sensitive data where useful.
- Do not cache authorization-sensitive calendar payloads without a deliberate cache-key and invalidation design.
- Avoid loading every historical event into the browser.
- Keep resource lists and event payloads bounded by the visible date range and selected filters.

## 18. Deployment approach

Deploy as a conventional Django application using the institution's supported Linux/web-server environment.

- PostgreSQL database.
- WSGI or ASGI deployment according to the chosen server.
- Static collection and serving configured for production.
- Media storage and backup.
- HTTPS.
- Database migrations executed as a controlled release step.
- No Docker requirement.
- No background worker requirement for the initial release.

Document the actual production server setup separately once the target host and deployment method are confirmed.

## 19. Architecture decisions to revisit only with evidence

- Add LDAP backend when institutional integration is approved.
- Add external calendar sync if users need it.
- Add a background worker only if delivery volume/reliability justifies it.
- Add an API framework only if a separate client or third-party integration requires a formal API.
- Add multi-institution tenancy only if the product scope changes.
- Add object storage if local media storage becomes operationally unsuitable.

## 20. Definition of done

A feature is complete only when:

- Business rules are in services, not only in templates/JavaScript.
- Permissions are enforced server-side.
- Database migrations are included.
- Tests cover success, failure and permission boundaries.
- PostgreSQL-specific guarantees are tested on PostgreSQL.
- Templates are responsive and accessible.
- User-visible errors are understandable.
- Documentation and changelog are updated.
- No paid EventCalendar scheduler component or unapproved dependency is introduced.
