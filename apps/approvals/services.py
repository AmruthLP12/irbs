"""Approval authority and decisions. State changes are delegated to bookings.services
(which re-checks availability under the resource lock); this module decides WHO may decide,
records the decision and audits it, all in one transaction."""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.audit import services as audit
from apps.bookings import services as booking_services
from apps.bookings.models import Booking
from apps.notifications.services import booking_event
from apps.resources import services as resource_services

from .models import BookingApproval


def can_approve(user, booking):
    """approve_booking permission AND (assigned to this resource OR global booking authority),
    and never your own request (requester or beneficiary)."""
    if not user.is_authenticated or user.pk in (booking.requester_id, booking.beneficiary_id):
        return False
    if not user.has_perm("approvals.approve_booking"):
        return False
    return user.has_perm("bookings.manage_any_booking") or resource_services.is_coordinator(
        user, booking.resource
    )


def series_pending(booking):
    """The booking plus its still-pending days when it came from a multi-day request. A multi-day
    request is decided as a whole, all-or-nothing."""
    if not booking.series:
        return [booking]
    days = Booking.objects.filter(series=booking.series, status=Booking.Status.PENDING)
    return list(days.select_related("resource").order_by("start_at")) or [booking]


@transaction.atomic
def approve_booking(*, actor, booking, comment=""):
    if not can_approve(actor, booking):
        raise PermissionDenied
    first, group = None, series_pending(booking)
    days_n = len(group)
    for day in group:
        confirmed = booking_services.confirm_booking(actor=actor, booking=day, comment=comment.strip())
        BookingApproval.objects.create(
            booking=confirmed,
            approver=actor,
            decision=BookingApproval.Decision.APPROVED,
            comment=comment.strip(),
        )
        audit.record(actor=actor, action="booking.approved", obj=confirmed, reason=comment.strip(),
                     summary=f"Approved '{confirmed.title}' for {confirmed.resource.code}",
                     before={"status": "PENDING"}, after={"status": "CONFIRMED"})  # fmt: skip
        first = first or confirmed
    booking_event("approved", first, actor, days=days_n, note=comment.strip())
    return first


@transaction.atomic
def reject_booking(*, actor, booking, reason):
    if not can_approve(actor, booking):
        raise PermissionDenied
    first, group = None, series_pending(booking)
    days_n = len(group)
    for day in group:
        rejected = booking_services.reject_booking(actor=actor, booking=day, reason=reason)
        BookingApproval.objects.create(
            booking=rejected,
            approver=actor,
            decision=BookingApproval.Decision.REJECTED,
            comment=reason.strip(),
        )
        audit.record(actor=actor, action="booking.rejected", obj=rejected, reason=reason.strip(),
                     summary=f"Rejected '{rejected.title}' for {rejected.resource.code}",
                     before={"status": "PENDING"}, after={"status": "REJECTED"})  # fmt: skip
        first = first or rejected
    booking_event("rejected", first, actor, days=days_n, note=reason.strip())
    return first


def pending_queryset(user):
    """PENDING bookings this user may decide (never their own)."""
    qs = Booking.objects.filter(status=Booking.Status.PENDING).select_related(
        "resource", "requester", "beneficiary"
    )
    if not user.is_authenticated or not user.has_perm("approvals.approve_booking"):
        return qs.none()
    if not user.has_perm("bookings.manage_any_booking"):
        qs = qs.filter(resource__coordinator_links__user=user)
    return qs.exclude(requester=user).exclude(beneficiary=user)
