# Institutional Resource Booking System — Product Requirements

**Document:** `prod.md`  
**Status:** Product specification  
**Product type:** Internal institutional web application  
**Initial deployment context:** Single institution (Raman Research Institute is the intended example)  
**Primary users:** Employees, faculty, staff, resource coordinators and administrators

---

## 1. Product overview

The Institutional Resource Booking System is a centralized web application for discovering, scheduling, booking and administering shared institutional resources.

A resource may be a physical space, piece of equipment, vehicle, accommodation unit or another bookable institutional asset. Examples include auditoriums, conference halls, AV rooms, seminar rooms, projectors, laptops, vehicles and guest-house rooms.

The application must be **resource-type agnostic**. Administrators must be able to create, configure, activate, deactivate and manage any number of resource categories and resources through the application. Adding a resource must not require a code change or database schema change.

Users can discover resources, view availability, submit booking requests, track approvals and manage their own bookings. Authorized coordinators manage assigned resources, while administrators manage the institution-wide configuration.

## 2. Product goals

1. Provide one authoritative place to view institutional resource availability.
2. Reduce scheduling conflicts, manual coordination and duplicate bookings.
3. Make booking simple through a modern calendar-first interface.
4. Support different resource types without hardcoded categories.
5. Provide configurable approval workflows and resource-specific booking rules.
6. Maintain a complete, auditable history of booking and administrative actions.
7. Give administrators useful utilization and operational reports.
8. Keep the application maintainable and extensible within a Django monolith.

## 3. Non-goals for the initial release

The initial release will not include:

- Public, anonymous booking.
- Multi-tenant SaaS or multiple independent institutions.
- Payment processing, deposits or billing.
- Automatic LDAP/Active Directory authentication.
- Native Android/iOS applications.
- Mandatory external calendar synchronization.
- Background job infrastructure or message brokers.
- Automatic procurement or inventory accounting.
- Automatic check-in using access-control hardware.

These may be considered in later releases without compromising the core design.

## 4. User types and permissions

### 4.1 Normal user

A normal authenticated user can:

- View resources available to them.
- Browse resource categories and resource details.
- View availability calendars.
- See booking availability and permitted booking information.
- Create booking requests.
- View their own current, upcoming, past and cancelled bookings.
- Edit or cancel their own bookings subject to policy.
- View approval status and approval comments.
- Receive in-application notifications.
- Update permitted profile details and change their password.

A normal user cannot manage resources, resource rules, other users or approvals unless separately granted permission.

### 4.2 Resource coordinator

A coordinator is assigned responsibility for one or more resources.

They can:

- View bookings for assigned resources.
- Approve or reject requests when the resource's approval policy permits it.
- Add administrative blocks for maintenance or other authorized reasons.
- Manage resource-specific operational information where permitted.
- View utilization for assigned resources.
- Record operational notes and relevant booking outcomes.

A coordinator must not gain access to unrelated resources merely by holding the coordinator role.

### 4.3 Department administrator

A department administrator can manage permitted department-level information and view relevant department activity. Exact department-level booking authority must be configurable and must not implicitly grant institution-wide resource administration.

### 4.4 Super administrator

The super administrator can:

- Manage users, departments, roles and permissions.
- Create and manage resource categories.
- Create and manage resources.
- Configure resource schedules and booking rules.
- Assign coordinators.
- Configure approval requirements.
- View and manage all bookings.
- Create institutional closures and resource blocks.
- View reports and audit history.
- Configure application branding and general settings.

Django superuser status is a technical privilege. Application roles and permissions must still be checked in business views and services.

## 5. Authentication and account management

Initial authentication uses Django's built-in authentication system.

Requirements:

- Administrators create user accounts initially.
- No public self-registration in the first release.
- Login and logout.
- Secure password hashing using Django defaults.
- Password change.
- Password reset flow, subject to configured email delivery.
- User activation and deactivation.
- Department assignment.
- Role and permission assignment.
- Profile details such as display name, institutional email, employee identifier (optional), department and contact number (optional).
- Last-login display for administrators.
- Session expiry and secure cookie configuration for production.
- Protection against brute-force login attempts through appropriate rate limiting at the application or deployment layer.

Keep the authentication integration replaceable so LDAP/Active Directory can be introduced later. Do not implement LDAP now.

## 6. Dynamic resource management

### 6.1 Resource categories

Administrators can create any number of categories, for example:

- Facilities
- Rooms
- Equipment
- Vehicles
- Accommodation
- Other

Category fields:

- Name
- Slug
- Description
- Icon identifier
- Display order
- Active/inactive status
- Created and updated timestamps

Categories are data, not fixed Python choices. Deactivating a category must not delete its resources or historical bookings.

### 6.2 Resources

Administrators can create any number of resources within a category.

Core fields:

- Resource name
- Unique resource code
- Category
- Description
- Location/building/floor/room details
- Capacity (optional)
- Featured image (optional)
- Facilities/features (configurable)
- Active/inactive status
- Booking mode
- Default approval policy
- Assigned coordinator(s)
- Display order
- Created by and timestamps

Resource examples include Main Auditorium, Conference Hall A, AV Room, Projector 01, Vehicle 03 and Guest House Room 101.

A resource can be hidden from new bookings without deleting historical booking records.

### 6.3 Configurable resource attributes

The application should support resource-specific descriptive attributes without requiring a new database column for every possible property. Use a controlled attribute-definition/value approach or structured JSON for non-critical descriptive metadata.

Examples:

- Seating layout
- Display type
- Microphone count
- Vehicle registration reference
- Room type
- Accessibility features

Do not put core scheduling or authorization rules in unvalidated JSON.

### 6.4 Resource facilities and features

Administrators can define reusable facilities/features and associate multiple features with resources.

Examples: projector, whiteboard, microphone, video conferencing, wheelchair access, air conditioning and sound system.

## 7. Booking modes

A resource must have a configured booking mode. Initial supported modes:

1. **Time-based:** a start and end date/time, suitable for rooms, equipment and vehicles.
2. **Date-based:** whole-day or date-range reservation, suitable for accommodation or resources that are booked by day.

The initial calendar proof of concept may focus on time-based resources. Date-based booking must still be represented in the product and data design so the application can expand without treating every resource as a meeting room.

The system must not pretend that every resource type has identical rules. Resource-specific validation must be applied according to its booking mode.

## 8. Resource availability and booking rules

Each resource can have its own configurable rules:

- Booking mode.
- Approval required or automatic confirmation.
- Minimum booking duration.
- Maximum booking duration.
- Booking interval or slot granularity.
- Minimum advance notice.
- Maximum advance booking window.
- Buffer time before and/or after bookings.
- Operating hours.
- Operating days.
- Allowed booking date range.
- Maximum active bookings per user (optional).
- Cancellation deadline (optional).
- Whether recurring bookings are allowed.
- Whether booking on behalf of another user is allowed.
- Whether the resource is currently available for new bookings.

Rules must be validated on the server. Frontend controls are not authoritative.

### 8.1 Operating schedules

Administrators can configure weekly opening hours for each resource. Support:

- Multiple open intervals on a day.
- Closed days.
- Exceptions and special operating hours.
- Institutional holidays/closures.
- Date-specific resource closures.

A resource can have different hours on different days.

### 8.2 Buffer time

Buffer time prevents reservations from being scheduled too close together when setup, cleaning or handover is required. The system must apply buffer rules consistently during availability checks and final booking validation.

### 8.3 Resource blocks

Authorized administrators/coordinators can block a resource for:

- Maintenance.
- Institutional events.
- Cleaning/setup.
- Safety restrictions.
- Other administrative reasons.

A block has a start and end, reason, creator, status and timestamps. It must participate in conflict validation.

## 9. Calendar and availability experience

The calendar is a core feature, not an optional report.

### 9.1 Calendar library

Use **EventCalendar by vkurko**, subject to verifying the selected version's license, documentation and resource plugins during implementation. Use the MIT-licensed project and do not use paid commercial scheduler components.

Official project: https://github.com/vkurko/calendar  
Documentation/demo: https://vkurko.github.io/calendar/

### 9.2 Required calendar experiences

- Resource Time Grid Day.
- Resource Time Grid Week.
- Resource Timeline Week.
- Month overview.
- List/upcoming bookings view.

The exact available views must be verified against the chosen EventCalendar version. If a view is not supported by the selected version, do not silently substitute a paid plugin.

### 9.3 Calendar interactions

- Navigate to previous/next date range.
- Jump to today.
- Switch views.
- Filter by resource category.
- Select one or more resources.
- Show all resources where practical.
- Visually distinguish confirmed, pending, rejected/cancelled where appropriate, blocked and unavailable periods.
- Click an event to see permitted details.
- Select a time range to begin a booking request.
- Drag/drop and resize events only where authorized and only after server-side validation.
- Show clear feedback when a selected time is unavailable.
- Responsive layout for desktop, tablet and mobile.

### 9.4 Calendar privacy

All authenticated users may be allowed to see that a resource is occupied, but booking details must respect permissions and institutional policy.

Support configurable visibility:

- Availability only.
- Basic booking information.
- Full booking details for authorized users.

Do not expose sensitive event titles, purpose, participant lists or contact details to users who lack permission. The calendar API must enforce the same visibility rules as detail pages.

### 9.5 Dynamic resources

The calendar must load resources from Django endpoints. No resource names, categories or resource counts may be hardcoded in JavaScript.

Adding or deactivating a resource through administration must be reflected in the calendar on the next data refresh.

## 10. Booking workflow

### 10.1 Create booking

A user:

1. Opens the resource directory or calendar.
2. Selects a resource.
3. Chooses a date and available time range.
4. Enters booking details.
5. Reviews the request.
6. Submits the request.
7. Receives a clear confirmation that the request is pending or confirmed.

Booking fields:

- Resource.
- Requested by.
- Booking title.
- Purpose/description.
- Start and end date/time or date range according to booking mode.
- Expected participant count (optional).
- Department (where applicable).
- Contact details or event contact (optional).
- Required facilities/equipment (optional).
- Additional notes.
- Status.
- Created and updated timestamps.

The user must not be able to set the status to approved/confirmed by submitting crafted form data.

### 10.2 Approval policy

Approval is configurable per resource:

- Automatic confirmation.
- Approval required.

For resources requiring approval:

- New requests enter pending state.
- Authorized approvers can approve or reject.
- Rejection requires a reason.
- Approval/rejection is recorded with actor and timestamp.
- Users can see the current status.
- Pending requests must not be treated as confirmed reservations unless the institution explicitly configures a temporary hold policy.

A configurable approval workflow can be extended to multiple stages later. The initial implementation may use one or more assigned approvers with a clear, auditable decision process.

### 10.3 Booking status

Use explicit statuses, at minimum:

- Pending
- Confirmed
- Rejected
- Cancelled
- Completed (optional operational transition)

Status transitions must be controlled by domain services. Historical status changes must be retained.

### 10.4 Edit and cancellation

- Users can edit their own pending requests.
- Confirmed booking edits must follow configured policy and may require reapproval.
- Users can request cancellation or cancel directly according to policy.
- Coordinators/administrators can cancel bookings with a recorded reason.
- Cancellation must release the reserved time when the booking is no longer active.
- Cancellation history must remain available.
- A user must not edit another user's booking without explicit permission.

### 10.5 Recurring bookings

Recurring bookings are a later-phase feature unless explicitly prioritized. The design should allow recurrence rules and individual occurrence records. Do not implement recurrence by storing one opaque event and ignoring conflicts on individual dates.

## 11. Booking on behalf of another user

This capability should be permission-controlled and initially restricted to administrators or explicitly authorized coordinators.

When a booking is made on behalf of someone else, store:

- Actual requester/creator.
- Beneficiary/booking owner.
- Reason for acting on their behalf.
- Timestamp and audit entry.

Never overwrite the creator with the beneficiary.

## 12. Notifications

Initial in-application notifications:

- Booking request submitted.
- Booking approved.
- Booking rejected.
- Booking cancelled.
- Booking changed.
- Booking approaching (optional).
- Resource block affecting a relevant booking (requires handling/notification policy).

Email notifications can be enabled when SMTP is configured. The core application must continue to work if email delivery is unavailable.

No Celery, Redis or separate background worker is required initially. Use synchronous notifications and a management command or deployment scheduler for optional periodic reminders if needed later.

## 13. Dashboard

### User dashboard

- Upcoming bookings.
- Pending requests.
- Recently completed bookings.
- Booking actions.
- Quick resource search.
- Resource availability summary.

### Coordinator dashboard

- Pending approvals for assigned resources.
- Today's reservations.
- Current occupancy.
- Upcoming resource blocks.
- Assigned-resource utilization summary.

### Administrator dashboard

- Total active resources.
- Today's bookings.
- Pending approvals.
- Current occupancy.
- Upcoming bookings.
- Resource/category management shortcuts.
- Recent administrative activity.
- Utilization summaries.

Dashboard metrics must be computed from actual data, with clearly defined date/time boundaries.

## 14. Resource directory and detail page

Directory capabilities:

- Search by name/code/description.
- Filter by category, location, capacity and active status.
- Sort by name, category or location.
- Display resource cards/list.
- Show image, location, capacity, features and availability summary.
- Open resource detail and calendar.
- Start a booking from the resource page.

Resource detail page:

- Description and images.
- Location.
- Capacity.
- Features/facilities.
- Booking mode and relevant user-facing rules.
- Operating hours.
- Availability calendar.
- Coordinator/contact information only where policy permits.

## 15. Administration

Admin interfaces must support:

- Users and roles.
- Departments.
- Resource categories.
- Resources.
- Resource features.
- Resource schedules.
- Booking rules.
- Resource coordinator assignments.
- Resource blocks.
- Booking approvals and overrides.
- Institutional closures.
- Branding/settings.
- Audit history.

Use Django Admin for trusted administrative data operations where appropriate, but build purpose-designed application screens for frequent resource and booking workflows.

## 16. Reports

Initial reports:

- Booking list by date range.
- Bookings by resource.
- Bookings by category.
- Bookings by department.
- Bookings by user.
- Pending/rejected/cancelled booking counts.
- Resource utilization hours.
- Most-used and least-used resources.
- Resource downtime/blocked time.
- CSV export for authorized users.

Define utilization carefully: booked time divided by configured available time, excluding closures and blocks according to the selected reporting policy. Do not label raw booking counts as utilization.

## 17. Audit trail

Record important actions:

- Resource created/updated/deactivated.
- Booking created/edited/submitted.
- Booking approved/rejected/cancelled.
- Booking made on behalf of another user.
- Resource block created/modified/removed.
- Schedule or booking rule changed.
- Coordinator assignment changed.
- Administrative override.

Audit entries should include actor, action, target object, timestamp and relevant before/after details where appropriate. Avoid storing passwords, session secrets or unnecessary sensitive information.

## 18. UI/UX requirements

The interface must be modern, professional, responsive and suitable for institutional use.

Design principles:

- Clear visual hierarchy.
- Strong calendar usability.
- Distinctive dashboard rather than generic admin templates.
- Consistent spacing, typography, iconography and color tokens.
- Accessible contrast and keyboard focus.
- Responsive navigation.
- Useful empty states and loading states.
- Clear form validation and error messages.
- Confirmation for destructive actions.
- No reliance on color alone to communicate booking status.

Use Tailwind CSS v4 and daisyUI components, with custom design work where needed. Avoid Bootstrap.

## 19. Security and privacy requirements

- All booking pages and APIs require authentication unless explicitly public.
- Enforce permissions server-side on every read and write.
- Use CSRF protection for state-changing requests.
- Validate all input server-side.
- Prevent IDOR by checking object-level access.
- Use secure session and cookie settings in production.
- Use Django password hashing and password validators.
- Apply rate limits to login and sensitive endpoints.
- Keep secrets in environment variables.
- Restrict uploaded file types and sizes.
- Avoid exposing private booking information in calendar JSON.
- Log security-relevant actions without logging secrets.
- Use HTTPS in production.

## 20. Accessibility and responsiveness

- Keyboard-operable navigation and forms.
- Visible focus indicators.
- Accessible labels and error descriptions.
- Responsive resource directory and dashboards.
- Calendar should remain usable on small screens; provide a list/day fallback when dense resource views cannot fit.
- Avoid relying exclusively on drag-and-drop; provide form-based booking and editing alternatives.

## 21. Phased delivery

### Phase 0 — Foundation and proof of concept
- Create project skeleton.
- Establish documentation and coding standards.
- Verify EventCalendar version, MIT license and resource-view capabilities.
- Build a standalone Django-backed calendar prototype with dynamic resources and sample events.
- Test resource time grid and timeline on target browsers and mobile.

### Phase 1 — Authentication and organization
- Django authentication.
- User profiles.
- Departments.
- Roles and permissions.
- Admin-created accounts.

### Phase 2 — Dynamic resources
- Categories.
- Resources.
- Features.
- Resource detail and directory.
- Schedules and booking rules.

### Phase 3 — Availability calendar
- Dynamic EventCalendar integration.
- Calendar data endpoints.
- Filters and view switching.
- Privacy-aware event details.

### Phase 4 — Booking engine
- Booking forms.
- Server-side availability checks.
- Database conflict protection.
- Booking lifecycle.
- Cancellation and editing.

### Phase 5 — Approvals and resource administration
- Approval policies.
- Coordinator assignments.
- Approval inbox.
- Resource blocks and closures.
- Administrative overrides.

### Phase 6 — Notifications and reports
- In-app notifications.
- Optional email.
- Reports and CSV export.
- Utilization metrics.

### Phase 7 — Hardening and deployment
- Security review.
- Accessibility review.
- Concurrency tests.
- Performance tests.
- Backup/restore procedure.
- Production deployment documentation.

## 22. Acceptance criteria

The product is ready for initial institutional use when:

1. An administrator can create unlimited categories and resources through the UI.
2. A new resource appears in the directory and calendar without code changes.
3. Resource-specific schedules and booking rules are enforced.
4. Users can view availability and submit requests.
5. Unauthorized users cannot see protected booking details.
6. Two concurrent requests cannot both confirm overlapping bookings for the same exclusive resource.
7. Pending, confirmed, rejected and cancelled states behave consistently.
8. Approval actions are permission-checked and audited.
9. Resource blocks prevent conflicting bookings.
10. Calendar data is generated dynamically from Django.
11. Calendar functionality uses the verified free MIT-licensed EventCalendar build, without paid scheduler dependencies.
12. The application remains usable without email delivery or background workers.
13. Key user and administrative workflows are covered by automated tests.
14. Production deployment includes secure settings, backups and documented recovery steps.

## 23. Product decisions to keep configurable

Do not hardcode these until the institution confirms its policies:

- Whether all authenticated users can see booking titles/details.
- Whether users can book on behalf of others.
- Which resources need approval.
- Who may approve each resource.
- Default operating hours.
- Maximum advance booking period.
- Cancellation/edit deadlines.
- Whether pending requests temporarily hold a slot.
- Whether recurring reservations are permitted.
- Whether department administrators have booking authority.
- Whether email reminders are enabled.
