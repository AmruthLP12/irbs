# Institutional Resource Booking System — Essential Architecture

**Document:** `essential-architecture.md`  
**Purpose:** Core data model, relationships, booking lifecycle and concurrency guarantees  
**Database:** PostgreSQL  
**Application:** Django modular monolith

---

## 1. Core design rules

1. Resources and categories are database records, not hardcoded choices.
2. A resource can be any bookable institutional asset.
3. Every booking belongs to one resource in the initial design.
4. A resource has an explicit booking mode: time-based or date-based.
5. Resource schedules and booking rules are configurable.
6. Booking state transitions are performed through services.
7. A calendar availability result is not a reservation guarantee.
8. PostgreSQL is the final authority for exclusive time-slot conflict prevention.
9. Historical bookings must survive resource/category deactivation.
10. Audit records retain who performed important actions.

## 2. Entity relationship overview

```text
User ─────────────── Department
 │
 ├── ResourceCoordinatorAssignment ─── Resource
 │                                      │
 │                                      ├── ResourceCategory
 │                                      ├── ResourceFeature (M:N) ─ Feature
 │                                      ├── ResourceSchedule
 │                                      ├── ResourceBookingRule
 │                                      └── ResourceBlock
 │
 ├── Booking (requester / beneficiary)
 │       │
 │       ├── BookingParticipant
 │       ├── BookingApproval
 │       ├── BookingStatusHistory
 │       └── AuditLog
 │
 ├── Notification
 └── AuditLog

SiteBranding (institution-wide settings)
```

## 3. Organization and identity models

### 3.1 User

Use a custom Django user model derived from `AbstractUser`.

Suggested fields:

| Field | Type | Notes |
|---|---|---|
| username | Django field | Unique login identifier |
| email | EmailField | Institutional email; enforce uniqueness if policy requires |
| first_name / last_name | Django fields | Display identity |
| department | FK Department, nullable | Current department |
| employee_identifier | CharField, nullable | Optional institutional identifier |
| phone_number | CharField, nullable | Optional |
| display_name | CharField, nullable | Optional preferred display |
| is_active | Boolean | Django account activation |
| is_staff / is_superuser | Boolean | Django administrative flags |

Do not create a separate password field. Use Django's authentication implementation.

If email is the login identifier, explicitly configure and test the custom user manager and authentication behavior. Do not assume changing `USERNAME_FIELD` automatically configures every form and admin behavior.

### 3.2 Department

Fields:

- `name`
- `code` (unique, optional if not assigned)
- `description`
- `is_active`
- `created_at`
- `updated_at`

Relationships:

- One department has many users.
- One department may have many bookings.
- Department deactivation must not delete historical users/bookings.

### 3.3 Application roles

Use Django Groups and Permissions for role capabilities.

Possible groups:

- Normal User
- Resource Coordinator
- Department Administrator
- Resource Administrator

A user may belong to multiple groups. Resource-specific authority is represented separately by coordinator assignments.

Do not rely on a single `role` field on User to express all authorization.

## 4. Resource models

### 4.1 ResourceCategory

Fields:

- `name`
- `slug` (unique)
- `description`
- `icon`
- `display_order`
- `is_active`
- `created_at`
- `updated_at`

Relationships:

- One category has many resources.

Category names are administrator-defined. No fixed enum of Auditorium/AV Room/etc.

### 4.2 Resource

Fields:

- `name`
- `code` (unique)
- `category` (FK ResourceCategory)
- `description`
- `location_name`
- `building`
- `floor`
- `room_number`
- `capacity` (nullable positive integer)
- `image` (optional)
- `booking_mode` (TIME or DATE)
- `is_active`
- `display_order`
- `created_by` (FK User, nullable for system/import cases)
- `created_at`
- `updated_at`

Recommended constraints/indexes:

- Unique resource code.
- Index on category and active status.
- Index on active status and display order.
- Validate that the category is active for new resource assignment, while preserving existing relationships if it is later deactivated.

Deactivating a resource prevents new bookings but does not erase booking history.

### 4.3 ResourceFeature

Reusable feature catalog.

Fields:

- `name` (unique)
- `description`
- `icon`
- `is_active`

### 4.4 ResourceFeatureAssignment

Many-to-many association between Resource and ResourceFeature.

Fields:

- `resource`
- `feature`
- optional `quantity` or `notes`

Unique constraint on `(resource, feature)`.

### 4.5 ResourceAttributeDefinition and ResourceAttributeValue (optional extensibility)

Use only if administrators need configurable typed metadata fields.

Definition fields:

- `name`
- `key`
- `data_type` (text, number, boolean, date, choice)
- `category` or applicable resource scope (optional)
- `is_required`
- `options` for choice values
- `is_active`
- `display_order`

Value fields:

- `resource`
- `definition`
- `value_text` or a validated normalized value representation

Unique constraint on `(resource, definition)`.

Do not use custom attributes for core fields such as resource identity, booking mode, capacity, schedule or authorization.

For a simpler MVP, start with a validated JSON metadata field and add typed definitions only when a genuine admin-configurable requirement exists. Keep security-sensitive logic out of metadata.

## 5. Schedule and rule models

### 5.1 ResourceSchedule

Represents recurring weekly opening intervals.

Fields:

- `resource` (FK)
- `weekday` (0–6, documented convention)
- `opens_at`
- `closes_at`
- `is_closed`
- `valid_from` (optional)
- `valid_until` (optional)
- `created_at`
- `updated_at`

A resource/day can have multiple intervals, such as 09:00–12:00 and 13:00–17:00.

Validation:

- `opens_at < closes_at` for an open interval.
- No overlapping intervals for the same resource and weekday within the same validity period.
- Overnight schedules require explicit support and should not be silently represented by a closing time earlier than opening time. If overnight availability is not required initially, reject it.

### 5.2 ResourceBookingRule

One-to-one or versioned configuration associated with a Resource.

Fields:

- `resource` (OneToOne FK)
- `approval_mode` (AUTO or REQUIRED)
- `minimum_duration_minutes` (nullable)
- `maximum_duration_minutes` (nullable)
- `slot_interval_minutes` (nullable)
- `minimum_notice_minutes`
- `maximum_advance_days` (nullable)
- `buffer_before_minutes`
- `buffer_after_minutes`
- `allow_recurring`
- `allow_booking_on_behalf`
- `cancellation_cutoff_minutes` (nullable)
- `max_active_bookings_per_user` (nullable)
- `pending_holds_slot` (boolean; default false)
- `created_at`
- `updated_at`

Validation must ensure values are non-negative and minimum duration does not exceed maximum duration.

Rule changes should be auditable. Consider snapshotting relevant rule values on a booking if later policy changes must not alter the interpretation of old bookings.

### 5.3 ResourceClosure

Represents a resource-specific closure or exception.

Fields:

- `resource` (FK)
- `start_at` / `end_at` for time-based closures, or date range for date-based closures
- `reason`
- `closure_type`
- `created_by`
- `created_at`
- `updated_at`
- `is_active`

### 5.4 ResourceBlock

Represents an operational block such as maintenance, setup or institutional reservation.

Fields:

- `resource`
- `start_at`
- `end_at`
- `reason`
- `status`
- `created_by`
- `created_at`
- `updated_at`

Blocks must be checked against bookings and other active blocks. If blocks are exclusive, protect them with a database overlap constraint as well. If administrators must be able to create a block over an existing booking, require an explicit conflict-resolution workflow; never silently create the block and leave the booking apparently valid.

For date-based resources, use date-range fields and a separate conflict strategy.

## 6. Booking models

### 6.1 Booking

One booking reserves one resource in the initial release.

Core fields:

| Field | Type | Purpose |
|---|---|---|
| reference | UUID or generated unique code | Public-safe booking reference |
| resource | FK Resource | Reserved resource |
| requester | FK User | User who created the request |
| beneficiary | FK User, nullable | Person booking is for, if different |
| department | FK Department, nullable | Relevant department |
| title | CharField | Booking/event title |
| purpose | TextField | Reason/details |
| booking_mode | Choice | Snapshot of resource mode at booking creation |
| start_at | DateTimeField, nullable | Time-based start |
| end_at | DateTimeField, nullable | Time-based end |
| start_date | DateField, nullable | Date-based start |
| end_date | DateField, nullable | Date-based end |
| participant_count | PositiveIntegerField, nullable | Expected attendance |
| contact_name | CharField, nullable | Operational contact |
| contact_email | EmailField, nullable | Optional contact |
| notes | TextField, blank | Additional notes |
| status | Choice | Pending, confirmed, rejected, cancelled, completed |
| cancellation_reason | TextField, blank | Cancellation explanation |
| created_at | DateTimeField | Creation timestamp |
| updated_at | DateTimeField | Last update |

Important rules:

- Exactly one booking mode's date fields must be populated.
- Time-based bookings require aware `start_at` and `end_at`, with `start_at < end_at`.
- Date-based bookings require `start_date <= end_date`.
- The booking mode should be snapshotted so changing a resource's future booking mode does not corrupt old bookings.
- Requester and beneficiary must remain distinct.
- Do not delete bookings as part of normal cancellation.

For a first release, consider separate `TimeBooking` and `DateBooking` models if enforcing nullable-field consistency becomes unwieldy. The conceptual booking lifecycle can still be shared through a common interface/service layer.

### 6.2 BookingParticipant

Fields:

- `booking`
- `user` (nullable if external participant support is needed)
- `display_name`
- `email` (optional)
- `participant_type`
- `created_at`

Use either a linked user or an external participant identity; validate the selected form. Do not expose participant data in public/shared calendar feeds without permission.

### 6.3 BookingApproval

Fields:

- `booking`
- `approver` (FK User)
- `stage` (positive integer; default 1)
- `decision` (PENDING, APPROVED, REJECTED, SKIPPED)
- `comment`
- `decided_at`
- `created_at`

Constraints:

- Unique `(booking, stage, approver)` where appropriate.
- Approval actor must be authorized for that resource/stage.
- Rejection requires a reason.
- A booking cannot be confirmed until all required approval stages are satisfied.

If only a single approval stage is required initially, keep the model capable of multiple stages without prematurely building a complex workflow engine.

### 6.4 BookingStatusHistory

Fields:

- `booking`
- `from_status` (nullable for initial creation)
- `to_status`
- `actor` (nullable for system action)
- `reason` or `comment`
- `created_at`

This records lifecycle transitions independently from the current status field.

## 7. Booking on behalf of another user

When a booking is made for someone else:

- `requester` is the logged-in actor.
- `beneficiary` is the person the booking is for.
- `reason_for_booking_on_behalf` is required.
- Audit entry records the action.

Do not replace requester with beneficiary. The audit trail must preserve the actual actor.

## 8. Notification model

### Notification

Fields:

- `recipient` (FK User)
- `notification_type`
- `title`
- `message`
- `target_type` / `target_id` or a safe explicit relation
- `is_read`
- `created_at`
- `read_at`

Use a safe target reference strategy and enforce permission checks when opening a linked object. A notification must not grant access to its target.

## 9. Audit model

### AuditLog

Fields:

- `actor` (nullable FK User for system action)
- `action`
- `object_type`
- `object_id`
- `summary`
- `before_data` (JSON, optional)
- `after_data` (JSON, optional)
- `reason` (optional)
- `ip_address` (optional, subject to policy)
- `created_at`

Audit entries should be append-oriented. Normal application users must not edit or delete audit entries.

Do not include passwords, authentication tokens, session identifiers or unnecessary sensitive data in audit JSON.

## 10. Site branding model

### SiteBranding

Institution-wide configuration, normally a singleton managed by administrators.

Fields:

- `institution_name`
- `logo`
- `favicon`
- `logo_position` (LEFT or RIGHT)
- `primary_color` or theme identifier (optional)
- `updated_at`

Enforce one active branding record through service/admin validation or a database constraint strategy.

## 11. Booking status lifecycle

Suggested lifecycle:

```text
                    ┌───────────────┐
                    │    Pending    │
                    └───────┬───────┘
                            │
               ┌────────────┼────────────┐
               v            v            v
          Confirmed      Rejected     Cancelled
               │
               v
           Completed
```

Additional transitions:

- Pending -> Cancelled by requester/authorized administrator.
- Confirmed -> Cancelled according to cancellation policy or authorized override.
- Confirmed -> Completed through an authorized operational action or scheduled/manual process.
- Rejected and Cancelled are terminal for the original request; a new request should be created rather than reactivating old history, unless an explicit amendment workflow is designed.

All transitions must go through services and create `BookingStatusHistory` and `AuditLog` entries.

## 12. Conflict semantics

### 12.1 Time interval convention

Use half-open intervals:

`[start_at, end_at)`

Two bookings overlap when:

`existing.start_at < new.end_at AND existing.end_at > new.start_at`

Therefore, a booking ending at 11:00 and another beginning at 11:00 do not overlap, before buffers.

### 12.2 Buffer time

Effective reserved interval:

- `effective_start = start_at - buffer_before`
- `effective_end = end_at + buffer_after`

Conflict checks compare effective intervals, not just the user-visible event times.

A simpler alternative is to expand the new candidate interval by its own buffers and compare against existing reservations expanded by their buffers. Be consistent and document whether buffer values come from the resource's current rules or a booking-time snapshot.

### 12.3 Which statuses block a resource?

Define a single authoritative set of blocking statuses in domain code and use the same policy in availability queries and database constraints.

Recommended default:

- Confirmed: blocks.
- Pending: does not block when `pending_holds_slot=False`.
- Pending: blocks when `pending_holds_slot=True`.
- Rejected: does not block.
- Cancelled: does not block.
- Completed: does not block future time; historical interval remains.
- Active ResourceBlock: blocks.

Do not implement one status policy in the UI and another in the database.

## 13. PostgreSQL overlap protection

Application-level pre-checks alone are insufficient. Two concurrent requests can both observe a slot as free and then both attempt to reserve it.

For time-based bookings, PostgreSQL range exclusion constraints are the preferred final safeguard.

### 13.1 Required extension

Use PostgreSQL's `btree_gist` extension to combine equality on resource identity with overlap on a timestamp range.

Create the extension through a Django migration using `BtreeGistExtension` where supported.

### 13.2 Conceptual exclusion constraint

For exclusive resources, enforce:

- Same `resource_id` must not overlap.
- The range is `[start_at, end_at)`.
- Only blocking booking statuses participate.

Conceptual SQL:

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE bookings_booking
ADD CONSTRAINT no_overlapping_active_time_bookings
EXCLUDE USING gist (
    resource_id WITH =,
    tstzrange(start_at, end_at, '[)') WITH &&
)
WHERE (
    booking_mode = 'TIME'
    AND status IN ('CONFIRMED')
);
```

This is illustrative SQL. Adapt table/column names, status representation and nullability to the actual Django schema. If pending requests hold slots, include the pending status in the predicate. If multiple booking modes share a table, ensure date-based rows cannot enter the time-range constraint.

### 13.3 Important buffer limitation

A basic exclusion constraint on `[start_at, end_at)` does not automatically enforce arbitrary per-resource before/after buffer intervals.

Options:

1. Store effective reservation start/end fields on each time booking, computed and snapshotted transactionally from the applicable rules, and constrain those fields.
2. Use a database expression/trigger strategy that safely derives effective ranges.
3. If rules are guaranteed immutable for active reservations, use a carefully designed database constraint on persisted effective fields.

Recommended: persist `reserved_start_at` and `reserved_end_at` for time bookings. They represent the conflict interval including buffer. Recompute them whenever an authorized booking edit occurs. Ensure they are not user-editable.

Then exclusion constraint:

```sql
EXCLUDE USING gist (
    resource_id WITH =,
    tstzrange(reserved_start_at, reserved_end_at, '[)') WITH &&
)
WHERE (
    booking_mode = 'TIME'
    AND status IN ('CONFIRMED')
);
```

This also makes buffer policy auditable and avoids a rule change silently changing old booking intervals. When resource rules change, administrators must decide whether existing reservations retain their snapshots or are recalculated through an explicit conflict-checked operation.

### 13.4 Pending requests that hold slots

If pending bookings hold a slot, include `PENDING` in the exclusion predicate and define:

- When a pending request expires.
- Who can release it.
- Whether approvers can reject it.
- How expired requests are transitioned.
- How the expiry process runs without a permanent worker.

For a low-complexity initial release, default to pending requests not holding slots. On approval, recheck and attempt the confirmed transition inside a transaction. If another booking has won the slot, approval must fail with a conflict.

### 13.5 Resource blocks

Use an equivalent PostgreSQL exclusion constraint for active time-based resource blocks if blocks must not overlap each other.

To prevent booking/block overlap robustly, choose one of these designs:

- Represent both confirmed bookings and blocks in a shared reservation-interval table with a single exclusion constraint; or
- Use a transactionally locked resource row plus a database constraint for booking-booking conflicts, and ensure every block-creation path locks the same resource row and checks bookings/other blocks before insertion.

The shared reservation-interval design provides the strongest single constraint boundary but adds model complexity. For the initial implementation, a resource-row locking protocol may be used for both booking and block writes, provided every write path follows it and concurrency tests verify it. Do not claim that a booking-only exclusion constraint also prevents block overlap.

## 14. Transactional booking workflow

### Create request

1. Authenticate user.
2. Load resource and booking rules.
3. Check user permission.
4. Validate resource active and booking mode.
5. Validate schedule, notice, advance window, duration and buffers.
6. Check active blocks.
7. Determine initial status: `PENDING` if approval required; otherwise attempt `CONFIRMED`.
8. Start `transaction.atomic()`.
9. Lock resource row using `select_for_update()` to serialize application-level writes for that resource.
10. Re-check relevant conflicts inside the transaction.
11. Insert booking and effective reservation interval.
12. Let PostgreSQL exclusion constraint reject a conflicting confirmed reservation.
13. Create status history, audit and in-app notifications.
14. Commit.
15. Optionally send email after commit.

### Approve request

1. Authenticate approver.
2. Verify resource-specific approval authority.
3. Start transaction.
4. Lock resource and booking rows in a consistent order.
5. Verify booking is still pending and approvable.
6. Re-check schedules, blocks, buffers and current conflicts.
7. Change status to confirmed.
8. Let exclusion constraint protect the final write.
9. Record approval decision, status history and audit.
10. Create notifications.
11. Commit.

If the exclusion constraint rejects the operation, roll back and report that the slot is no longer available. Do not mark the approval as successful.

### Reschedule/edit

1. Check owner/administrator permission.
2. Validate new interval.
3. Lock resource and booking.
4. Exclude the current booking from pre-check.
5. Recalculate effective interval.
6. Save and let exclusion constraint validate.
7. If confirmed booking edits require reapproval, move it to the configured pending state and record history rather than silently keeping it confirmed.

### Cancel

1. Check permission and cancellation policy.
2. Lock booking and resource.
3. Validate transition.
4. Set status to cancelled.
5. Record reason, status history and audit.
6. Commit.

A cancelled booking no longer participates in the active exclusion constraint, releasing its interval.

## 15. Date-based reservation conflict strategy

Date-based bookings should not be forced into midnight timestamps without a clearly documented timezone policy.

Use `start_date` and `end_date` with an explicit inclusive/exclusive convention. For accommodation, a common convention is check-in date inclusive and check-out date exclusive.

Conflict rule for half-open date ranges:

`existing.start_date < new.end_date AND existing.end_date > new.start_date`

Use a PostgreSQL `daterange` exclusion constraint for exclusive date-based resources, or a dedicated reservation-interval table. Ensure the resource equality condition is included.

If a resource supports capacity greater than one, simple exclusion is not sufficient. Capacity-aware resources require allocation/occupancy logic and transactional enforcement. The initial exclusive-resource model should not pretend to support pooled capacity.

## 16. Resource capacity semantics

`Resource.capacity` is descriptive capacity (for example, auditorium seating for 200), not the number of simultaneous bookings.

Initial behavior: one active reservation per resource at a time.

If the institution later wants bookable pools (e.g. 20 identical projectors), model either:

- Each physical unit as an individual resource; or
- A capacity-managed resource with allocation quantities and transactional capacity checks.

Do not use the room's seating capacity as booking concurrency capacity.

## 17. Indexes

Add indexes based on actual query patterns:

- Resource `(is_active, category_id)`.
- Resource `(code)`, unique.
- Booking `(resource_id, status)`.
- Booking `(requester_id, status)`.
- Booking `(start_at, end_at)` for time queries.
- Booking `(start_date, end_date)` for date queries.
- Approval `(approver_id, decision)`.
- Notification `(recipient_id, is_read, created_at)`.
- Audit `(object_type, object_id, created_at)`.
- ResourceBlock `(resource_id, is_active, start_at, end_at)`.

Exclusion constraints create supporting GiST indexes. Avoid redundant indexes without query evidence.

## 18. Deletion and retention policy

- Prefer deactivation/soft-retirement for resources and categories.
- Do not cascade-delete historical bookings when a resource is retired.
- Protect users with historical bookings from destructive deletion; deactivate accounts instead.
- Keep audit records append-only for normal application users.
- Define institutional retention policy before implementing scheduled purging.
- Use `PROTECT` or `SET_NULL` deliberately for historical relationships; document each choice.

## 19. Critical test matrix

| Scenario | Expected result |
|---|---|
| Same resource, adjacent reservations | Allowed if no buffer conflict |
| Same resource, overlapping confirmed reservations | Database rejects one |
| Different resources, same time | Allowed |
| Pending request, default policy | Does not block |
| Pending request with hold enabled | Blocks until released/expired |
| Rejected/cancelled reservation | Does not block |
| Buffer intervals overlap | Rejected |
| Resource outside opening hours | Rejected |
| Resource block overlaps booking | Rejected or requires explicit resolution |
| Two simultaneous approvals for same slot | At most one succeeds |
| Reschedule into occupied slot | Rejected |
| Unauthorized user edits another booking | Forbidden |
| Deactivated resource receives new booking | Rejected |
| Historical booking for deactivated resource | Remains viewable according to permissions |
| Date-based overlapping reservations | Rejected |
| Resource capacity field is 200 | Still only one reservation unless pooled capacity is explicitly implemented |

Run concurrency tests against PostgreSQL, not only SQLite.

## 20. Implementation order

1. Custom user and department.
2. Resource category and resource.
3. Resource features, schedules and booking rules.
4. Time-based booking model and status history.
5. PostgreSQL extension and exclusion migration.
6. Availability service.
7. Booking create/edit/cancel services.
8. Approval model and transactional approval service.
9. Resource blocks and closures.
10. Calendar JSON endpoints.
11. EventCalendar UI integration.
12. Notifications, audit and reports.
13. Date-based reservation support and further resource modes.

The first calendar proof of concept should use dynamic resources and sample time-based events, but the production booking engine must be designed around the database guarantees described above.

## 21. Implementation notes (as built, Phase 5)

- `ResourceBlock`, `Booking` and `BookingStatusHistory` live in the `bookings` app (availability and
  conflict logic stays in one place); `resources` owns categories, schedules, rules and coordinators.
- Only `CONFIRMED` bookings block a slot. `pending_holds_slot` is stored but not honoured or editable
  until a hold/expiry mechanism is designed (§13.4).
- Block/booking exclusivity is enforced by the resource-row locking protocol (§13.5, option 2),
  verified by concurrency tests; block/block and booking/booking overlap also have PostgreSQL
  exclusion constraints.
- Non-PostgreSQL engines (SQLite dev, MySQL/MariaDB) rely on the locking protocol alone; MySQL is untested.
- `BookingParticipant`, date-based bookings and `ResourceClosure` are not implemented yet.


### Phase 6 notes (as built)

- `BookingApproval` rows are written only at decision time; pending requests have no approval row.
- Single approval stage (`stage=1`); multi-stage is deferred.
- `pending_holds_slot` remains deferred: only CONFIRMED bookings hold a slot.

### Phase 7 notes (as built)

- Notification targets are a booking reference; the link goes through the booking view's own permission check.
- `bookings.view_reports` gates reports; scope is all resources for managers, assigned resources for coordinators.
- Reminders are a management command (no worker): `send_booking_reminders`.
