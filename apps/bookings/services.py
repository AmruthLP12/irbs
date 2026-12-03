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
def create_booking(*, actor, resource, start, end, data, beneficiary=None, on_behalf_reason=""):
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
    status = S.CONFIRMED if rule.approval_mode == rule.ApprovalMode.AUTO else S.PENDING
    r_start, r_end = reserved_interval(resource, start, end)
    booking = Booking(
        resource=resource, requester=actor, beneficiary=beneficiary, on_behalf_reason=on_behalf_reason,
        booking_mode=resource.booking_mode, start_at=start, end_at=end,
        reserved_start_at=r_start, reserved_end_at=r_end, status=status,
        **{f: data.get(f) for f in FIELDS if f in data},
    )  # fmt: skip
    _save(booking)
    BookingStatusHistory.objects.create(booking=booking, to_status=status, actor=actor, comment="Created")
    return booking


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
    _transition(booking, S.CANCELLED, actor, reason)
    booking.cancellation_reason = reason
    booking.save()  # leaves the exclusion constraint's predicate: the interval is released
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
    return block


@transaction.atomic
def deactivate_resource_block(*, actor, block):
    resource = _lock(block.resource)
    if not can_manage_blocks(actor, resource):
        raise PermissionDenied
    block = ResourceBlock.objects.select_for_update().get(pk=block.pk)
    block.is_active = False
    block.save()
    return block
