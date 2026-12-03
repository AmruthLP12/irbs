"""Booking and block operations. Views call these; they own rules, locking and transitions.

Concurrency protocol: every write path first locks the resource row (SELECT … FOR UPDATE),
re-checks conflicts, then writes. On PostgreSQL the exclusion constraint is the final guarantee
for bookings and for block/block overlap; booking/block overlap relies on this lock protocol
(a booking-only constraint cannot cover blocks). SQLite uses IMMEDIATE transactions instead.
"""

from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.notifications.services import booking_event
from apps.resources import services as resource_services
from apps.resources.models import Resource

from .exceptions import BookingConflict, BookingError
from .models import Booking, BookingStatusHistory, ResourceBlock

S = Booking.Status
ALLOWED_TRANSITIONS = {
    S.PENDING: {S.CONFIRMED, S.REJECTED, S.CANCELLED},
    S.CONFIRMED: {S.CANCELLED, S.COMPLETED, S.PENDING},  # PENDING = edit requiring re-approval
    S.REJECTED: set(),
    S.CANCELLED: set(),
    S.COMPLETED: set(),
}
EXCLUSION_VIOLATION = "23P01"


# --- permissions -----------------------------------------------------------------------------
def can_manage_booking(user, booking):
    """Staff-side authority: global permission, or coordinator of this booking's resource."""
    return user.is_authenticated and (
        user.has_perm("bookings.manage_any_booking")
        or resource_services.is_coordinator(user, booking.resource)
    )


def can_view_booking(user, booking):
    return user.is_authenticated and (
        user.pk in (booking.requester_id, booking.beneficiary_id) or can_manage_booking(user, booking)
    )


can_manage_blocks = resource_services.can_manage_blocks


# --- intervals & availability ----------------------------------------------------------------
def reserved_interval(resource, start, end):
    rule = getattr(resource, "rule", None)
    before = timedelta(minutes=rule.buffer_before_minutes if rule else 0)
    after = timedelta(minutes=rule.buffer_after_minutes if rule else 0)
    return start - before, end + after


def check_availability(resource, start, end, *, exclude_booking=None):
    """Return (bookings, blocks) that collide with the candidate. Pure read; the caller decides
    whether that is acceptable. Half-open intervals: touching end/start do not collide."""
    r_start, r_end = reserved_interval(resource, start, end)
    bookings = Booking.objects.filter(
        resource=resource, status__in=Booking.BLOCKING_STATUSES,
        reserved_start_at__lt=r_end, reserved_end_at__gt=r_start,
    ).select_related("requester")  # fmt: skip
    if exclude_booking is not None:
        bookings = bookings.exclude(pk=exclude_booking.pk)
    blocks = ResourceBlock.objects.filter(
        resource=resource, is_active=True, start_at__lt=r_end, end_at__gt=r_start
    )
    return list(bookings), list(blocks)


def _lock(resource):
    # of=("self",): lock only the resource row. The joined 1:1 rule is an outer join, which
    # PostgreSQL refuses to lock.
    qs = Resource.objects.select_for_update(of=("self",)).select_related("category", "rule")
    return qs.get(pk=resource.pk)


def _transition(booking, to_status, actor, comment=""):
    if to_status not in ALLOWED_TRANSITIONS[booking.status]:
        raise BookingError(
            f"A {booking.get_status_display().lower()} booking cannot become {to_status.lower()}."
        )
    old = booking.status
    booking.status = to_status
    BookingStatusHistory.objects.create(
        booking=booking, from_status=old, to_status=to_status, actor=actor, comment=comment
    )


def _ensure_free(resource, start, end, exclude_booking=None):
    bookings, blocks = check_availability(resource, start, end, exclude_booking=exclude_booking)
    if bookings or blocks:
        what = "an existing booking" if bookings else "a resource block"
        raise BookingConflict(
            f"That time is no longer available: it overlaps {what}"
            f"{' (including buffer time)' if bookings else ''}.",
            bookings, blocks,
        )  # fmt: skip


def _save(booking):
    """Persist, turning the PostgreSQL exclusion violation into a user-friendly conflict."""
    try:
        with transaction.atomic():
            booking.save()
    except IntegrityError as e:
        if getattr(e.__cause__, "sqlstate", None) == EXCLUSION_VIOLATION:
            raise BookingConflict("That time was just taken by another booking.") from e
        raise


def _times(b):
    return {"start": b.start_at, "end": b.end_at, "status": b.status}


def _audit_booking(actor, action, booking, summary, *, before=None, after=None, reason="", override=False):
    audit.record(actor=actor, action=action, obj=booking, summary=summary, before=before, after=after,
                 reason=reason, is_override=override)  # fmt: skip


FIELDS = (
    "title",
    "purpose",
    "participant_count",
    "contact_name",
    "contact_email",
    "notes",
    "department",
)


# --- booking operations ----------------------------------------------------------------------
@transaction.atomic
def create_booking(
    *, actor, resource, start, end, data, beneficiary=None, on_behalf_reason="", series=None, notify=True
):
    """Create a booking: PENDING if the resource needs approval, else CONFIRMED."""
    resource = _lock(resource)
    if not resource.is_active:
        raise BookingError("This resource is not open for new bookings.")
    if not resource_services.can_view_resource(actor, resource):
        raise PermissionDenied
    errors = resource_services.validate_interval(resource, start, end)
    if errors:
        raise BookingError(errors)
    rule = resource.rule
    if beneficiary and beneficiary != actor:
        if not (actor.has_perm("bookings.book_on_behalf") and rule.allow_booking_on_behalf):
            raise PermissionDenied("Booking on behalf of another user is not permitted here.")
        if not on_behalf_reason.strip():
            raise BookingError("Give a reason for booking on behalf of someone else.")
    else:
        beneficiary, on_behalf_reason = None, ""
    owner = beneficiary or actor
    if rule.max_active_bookings_per_user:
        mine = Q(requester=owner) | Q(beneficiary=owner)
        active = Booking.objects.filter(
            mine, resource=resource, status__in=[S.PENDING, S.CONFIRMED], end_at__gt=timezone.now()
        )
        if active.count() >= rule.max_active_bookings_per_user:
            raise BookingError(f"You already have the maximum of {rule.max_active_bookings_per_user} "
                               "active bookings for this resource.")  # fmt: skip

    _ensure_free(resource, start, end)  # a pending request for a taken slot could never be approved
    # Managers (superusers, resource admins, this resource's coordinators) are the approvers, so
    # their own bookings need no second approval.
    manager = actor.has_perm("bookings.manage_any_booking") or resource_services.is_coordinator(
        actor, resource
    )
    needs_approval = rule.approval_mode != rule.ApprovalMode.AUTO
    status = S.PENDING if needs_approval and not manager else S.CONFIRMED
    r_start, r_end = reserved_interval(resource, start, end)
    booking = Booking(
        resource=resource, requester=actor, beneficiary=beneficiary, on_behalf_reason=on_behalf_reason,
        series=series, booking_mode=resource.booking_mode, start_at=start, end_at=end,
        reserved_start_at=r_start, reserved_end_at=r_end, status=status,
        **{f: data.get(f) for f in FIELDS if f in data},
    )  # fmt: skip
    _save(booking)
    BookingStatusHistory.objects.create(
        booking=booking,
        to_status=status,
        actor=actor,
        comment="Created; approval skipped (booked by a manager)"
        if needs_approval and manager
        else "Created",
    )
    _audit_booking(actor, "booking.created", booking, f"Booking '{booking.title}' for {resource.code} "
                   f"({booking.get_status_display().lower()})", after=_times(booking))  # fmt: skip
    if beneficiary:
        _audit_booking(actor, "booking.on_behalf", booking, f"Booked on behalf of {beneficiary.username}",
                       reason=on_behalf_reason)  # fmt: skip
    if notify and booking.status == S.PENDING:
        booking_event("submitted", booking, actor)
    return booking


MAX_SERIES_DAYS = 62


@transaction.atomic
def create_booking_series(*, actor, resource, first_day, last_day, data, start_time=None, end_time=None,
                          whole_day=False, beneficiary=None, on_behalf_reason=""):  # fmt: skip
    """One booking per open day from first_day to last_day, all-or-nothing, so an event that runs
    several days is reserved in one step. Closed days are skipped. whole_day uses each day's full
    opening hours instead of start_time/end_time."""
    import uuid
    from datetime import datetime, time

    if last_day < first_day:
        raise BookingError("The last day cannot be before the first day.")
    if (last_day - first_day).days >= MAX_SERIES_DAYS:
        raise BookingError(f"A multi-day booking can cover at most {MAX_SERIES_DAYS} days.")
    tz = timezone.get_current_timezone()
    resource = Resource.objects.prefetch_related("schedules").select_related("rule").get(pk=resource.pk)
    series, made, day = uuid.uuid4(), [], first_day
    while day <= last_day:
        hours = resource_services.operating_hours_for(resource, day)
        if hours:
            if whole_day:
                opens, closes = hours[0][0], hours[-1][1]
                end_day = day + timedelta(days=1) if closes >= time(23, 59, 59) else day
                closes = time.min if end_day != day else closes
            else:
                opens, closes, end_day = start_time, end_time, day
            start = timezone.make_aware(datetime.combine(day, opens), tz)
            end = timezone.make_aware(datetime.combine(end_day, closes), tz)
            try:
                made.append(create_booking(
                    actor=actor, resource=resource, start=start, end=end, data=data,
                    beneficiary=beneficiary, on_behalf_reason=on_behalf_reason, series=series, notify=False,
                ))  # fmt: skip
            except BookingError as e:
                label = day.strftime("%a %d %b")
                raise BookingError([f"{label}: {m}" for m in e.messages]) from e
        day += timedelta(days=1)
    if not made:
        raise BookingError("The resource is closed on every day in that range.")
    if made[0].status == S.PENDING:
        booking_event("submitted", made[0], actor, days=len(made))
    return made


@transaction.atomic
def update_booking(*, actor, booking, start, end, data):
    """Edit details and/or reschedule. Owners may edit their own PENDING or CONFIRMED bookings
    before they start; a confirmed booking on an approval-required resource drops back to
    PENDING (re-approval) when its time changes, unless a manager makes the change."""
    resource = _lock(booking.resource)
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    booking.resource = resource
    manager = can_manage_booking(actor, booking)
    if not (manager or actor.pk in (booking.requester_id, booking.beneficiary_id)):
        raise PermissionDenied
    if booking.status not in (S.PENDING, S.CONFIRMED):
        raise BookingError("Only pending or confirmed bookings can be edited.")
    if not manager and booking.start_at <= timezone.now():
        raise BookingError("A booking that has started can no longer be edited.")
    errors = resource_services.validate_interval(resource, start, end)
    if errors:
        raise BookingError(errors)
    changed_time = (start, end) != (booking.start_at, booking.end_at)
    before = _times(booking)
    if changed_time:
        _ensure_free(resource, start, end, exclude_booking=booking)
        booking.start_at, booking.end_at = start, end
        booking.reserved_start_at, booking.reserved_end_at = reserved_interval(resource, start, end)
    for f in FIELDS:
        if f in data:
            setattr(booking, f, data[f])
    if changed_time and booking.status == S.CONFIRMED and not manager:
        if resource.rule.approval_mode == resource.rule.ApprovalMode.REQUIRED:
            _transition(booking, S.PENDING, actor, "Rescheduled; re-approval required")
    _save(booking)
    if changed_time:
        BookingStatusHistory.objects.create(
            booking=booking, from_status=booking.status, to_status=booking.status, actor=actor,
            comment=(
                f"Rescheduled to {timezone.localtime(start):%Y-%m-%d %H:%M}"
                f"–{timezone.localtime(end):%H:%M}"
            ),
        )  # fmt: skip
    owner = actor.pk in (booking.requester_id, booking.beneficiary_id)
    _audit_booking(actor, "booking.rescheduled" if changed_time else "booking.updated", booking,
                   f"Booking '{booking.title}' {'rescheduled' if changed_time else 'edited'}",
                   before=before, after=_times(booking), override=manager and not owner)  # fmt: skip
    resubmitted = changed_time and booking.status == S.PENDING and not manager
    booking_event("submitted" if resubmitted else "changed", booking, actor)
    return booking


@transaction.atomic
def cancel_booking(*, actor, booking, reason=""):
    resource = _lock(booking.resource)
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    booking.resource = resource
    manager = can_manage_booking(actor, booking)
    owner = actor.pk in (booking.requester_id, booking.beneficiary_id)
    if not (manager or owner):
        raise PermissionDenied
    if booking.status not in (S.PENDING, S.CONFIRMED):
        raise BookingError("This booking can no longer be cancelled.")
    reason = reason.strip()
    if manager and not owner and not reason:
        raise BookingError("Give a reason when cancelling someone else's booking.")
    cutoff = getattr(resource, "rule", None) and resource.rule.cancellation_cutoff_minutes
    if not manager and cutoff and booking.status == S.CONFIRMED:
        if timezone.now() > booking.start_at - timedelta(minutes=cutoff):
            raise BookingError(f"Bookings can only be cancelled at least {cutoff} minutes before they start.")
    old_status = booking.status
    _transition(booking, S.CANCELLED, actor, reason)
    booking.cancellation_reason = reason
    booking.save()  # leaves the exclusion constraint's predicate: the interval is released
    _audit_booking(actor, "booking.cancelled", booking, f"Booking '{booking.title}' cancelled",
                   before={"status": old_status}, after={"status": booking.status}, reason=reason,
                   override=manager and not owner)  # fmt: skip
    booking_event("cancelled", booking, actor, note=reason)
    return booking


def _lock_pending(booking):
    resource = _lock(booking.resource)
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    booking.resource = resource
    if booking.status != S.PENDING:
        raise BookingError("This request is no longer pending; it may already have been decided.")
    return resource, booking


@transaction.atomic
def confirm_booking(*, actor, booking, comment=""):
    """PENDING → CONFIRMED. Re-validates rules and availability under the resource lock, so an
    approval can never double-book. Authority is checked by the caller (approvals app)."""
    resource, booking = _lock_pending(booking)
    errors = resource_services.validate_interval(resource, booking.start_at, booking.end_at, lead_time=False)
    if errors:
        raise BookingError(errors)
    _ensure_free(resource, booking.start_at, booking.end_at, exclude_booking=booking)
    booking.reserved_start_at, booking.reserved_end_at = reserved_interval(
        resource, booking.start_at, booking.end_at
    )
    _transition(booking, S.CONFIRMED, actor, comment)
    _save(booking)
    return booking


@transaction.atomic
def reject_booking(*, actor, booking, reason):
    resource, booking = _lock_pending(booking)
    if not reason.strip():
        raise BookingError("A reason is required to reject a request.")
    _transition(booking, S.REJECTED, actor, reason.strip())
    booking.save()
    return booking


def complete_past_bookings(now=None):
    """Mark confirmed bookings that have ended as COMPLETED (run from a scheduler)."""
    done = 0
    for b in Booking.objects.filter(status=S.CONFIRMED, end_at__lte=now or timezone.now()):
        with transaction.atomic():
            b = Booking.objects.select_for_update().get(pk=b.pk)
            if b.status == S.CONFIRMED:
                _transition(b, S.COMPLETED, None, "Ended")
                b.save()
                _audit_booking(None, "booking.completed", b, f"Booking '{b.title}' completed")
                done += 1
    return done


# --- resource blocks -------------------------------------------------------------------------
@transaction.atomic
def create_resource_block(
    *, actor, resource, start, end, reason, block_type, cancel_conflicting_bookings=False
):
    """Create a block. If confirmed bookings overlap it, nothing happens unless the caller
    explicitly asks to cancel them (the conflicting bookings are returned in the exception)."""
    resource = _lock(resource)
    if not can_manage_blocks(actor, resource):
        raise PermissionDenied
    if start >= end:
        raise BookingError("The block must end after it starts.")
    if not reason.strip():
        raise BookingError("Give a reason for the block.")
    clash_blocks = ResourceBlock.objects.filter(
        resource=resource, is_active=True, start_at__lt=end, end_at__gt=start
    )
    if clash_blocks.exists():
        raise BookingConflict("This overlaps an existing block on the same resource.", blocks=clash_blocks)
    # Bookings' reserved intervals include buffers, so a block may not touch a buffer either.
    clash = list(
        Booking.objects.filter(
            resource=resource, status__in=Booking.BLOCKING_STATUSES,
            reserved_start_at__lt=end, reserved_end_at__gt=start,
        ).select_related("requester")
    )  # fmt: skip
    if clash and not cancel_conflicting_bookings:
        raise BookingConflict(
            f"{len(clash)} confirmed booking(s) overlap this block. Resolve them explicitly to continue.",
            bookings=clash,
        )
    for b in clash:
        _transition(b, S.CANCELLED, actor, f"Cancelled for resource block: {reason.strip()}")
        b.cancellation_reason = f"Resource unavailable: {reason.strip()}"
        b.save()
        _audit_booking(actor, "booking.cancelled", b, f"Booking '{b.title}' cancelled by a resource block",
                       reason=reason.strip(), override=True)  # fmt: skip
        booking_event("blocked", b, actor, note=reason.strip())
    block = ResourceBlock(
        resource=resource, block_type=block_type, start_at=start, end_at=end,
        reason=reason.strip(), created_by=actor,
    )  # fmt: skip
    try:
        with transaction.atomic():
            block.save()
    except IntegrityError as e:
        if getattr(e.__cause__, "sqlstate", None) == EXCLUSION_VIOLATION:
            raise BookingConflict("This overlaps an existing block on the same resource.") from e
        raise
    audit.record(
        actor=actor, action="block.created", obj=block, reason=block.reason,
        summary=f"{block.get_block_type_display()} block on {resource.code}",
        after={"start": block.start_at, "end": block.end_at, "cancelled_bookings": len(clash)},
    )  # fmt: skip
    return block


@transaction.atomic
def deactivate_resource_block(*, actor, block):
    resource = _lock(block.resource)
    if not can_manage_blocks(actor, resource):
        raise PermissionDenied
    block = ResourceBlock.objects.select_for_update().get(pk=block.pk)
    block.is_active = False
    block.save()
    audit.record(
        actor=actor, action="block.removed", obj=block, summary=f"Block removed on {resource.code}",
        before={"start": block.start_at, "end": block.end_at},
    )  # fmt: skip
    return block
