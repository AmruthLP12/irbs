"""Read queries behind the calendar. Everything here is permission-aware: callers pass the user.
Phase 5 adds bookings and blocks as events, filtered by ResourceBookingRule.calendar_visibility."""

from datetime import timedelta

from django.utils import timezone

from apps.resources.models import ResourceBookingRule
from apps.resources.selectors import visible_resources
from apps.resources.services import closed_periods

from .models import Booking, ResourceBlock

MAX_RESOURCES = 200
MAX_RANGE_DAYS = 100


def calendar_resources(user, category=None, ids=None):
    qs = visible_resources(user).filter(is_active=True, category__is_active=True)
    if category:
        qs = qs.filter(category_id=category)
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    return list(qs.order_by("category__display_order", "display_order", "name")[:MAX_RESOURCES])


def calendar_events(user, resources, start, end):
    """Events for [start, end) as EventCalendar plain objects. Currently: closed periods as
    background events (real data from schedules). Timed ones show in time grids; fully closed
    days also get an all-day background event so month views can show them."""
    events = []
    last_day = (end - timedelta(seconds=1)).date()
    for r in resources:
        for s, e in closed_periods(r, start.date(), last_day):
            if e <= start or s >= end:
                continue
            events.append({
                "id": f"closed-{r.pk}-{s:%Y%m%d%H%M}",
                "resourceIds": [str(r.pk)],
                "start": s.isoformat(),
                "end": e.isoformat(),
                "display": "background",
                "title": "Closed",
                "classNames": ["ec-closed"],
                "extendedProps": {"kind": "closed"},
            })  # fmt: skip
    events += _booking_events(user, resources, start, end)
    events += _block_events(user, resources, start, end)
    return events


def _staff_resource_ids(user, resources):
    """Resources whose bookings this user may see in full (global permission or coordinator)."""
    if user.has_perm("bookings.manage_any_booking"):
        return {r.pk for r in resources}
    return set(user.coordinator_links.filter(resource__in=resources).values_list("resource_id", flat=True))


def _booking_events(user, resources, start, end):
    """Privacy is enforced HERE, per event. Others never receive hidden fields at all.
    Own bookings and bookings on resources you manage: full detail.
    Everyone else sees confirmed/completed only, shaped by the resource's calendar_visibility:
    AVAILABILITY → "Booked"; BASIC → booking title; FULL → title, requester and purpose."""
    staff = _staff_resource_ids(user, resources)
    qs = Booking.objects.filter(
        resource__in=resources, start_at__lt=end, end_at__gt=start,
        status__in=[Booking.Status.PENDING, Booking.Status.CONFIRMED, Booking.Status.COMPLETED],
    ).select_related("resource__rule", "requester", "beneficiary")  # fmt: skip
    out = []
    Vis = ResourceBookingRule.Visibility
    for b in qs:
        own = user.pk in (b.requester_id, b.beneficiary_id)
        manager = b.resource_id in staff
        if b.status == Booking.Status.PENDING and not (own or manager):
            continue
        rule = getattr(b.resource, "rule", None)
        level = Vis.FULL if (own or manager) else (rule.calendar_visibility if rule else Vis.AVAILABILITY)
        title = "Booked" if level == Vis.AVAILABILITY else b.title
        if b.status == Booking.Status.PENDING:
            title = f"Pending: {title}"
        props = {"kind": "booking", "status": b.get_status_display()}
        if level == Vis.FULL:
            props |= {"requester": b.owner.name, "purpose": b.purpose}
        if own or manager:
            props["url"] = f"/bookings/{b.reference}/"
        out.append({
            "id": f"booking-{b.reference}", "resourceIds": [str(b.resource_id)],
            "start": b.start_at.astimezone(timezone.get_current_timezone()).isoformat(),
            "end": b.end_at.astimezone(timezone.get_current_timezone()).isoformat(),
            "title": title, "classNames": [f"ec-booking-{b.status.lower()}"],
            "editable": False, "extendedProps": props,
        })  # fmt: skip
    return out


def _block_events(user, resources, start, end):
    from apps.resources.services import can_manage_blocks

    managed = {r.pk for r in resources if can_manage_blocks(user, r)}
    out = []
    for bl in ResourceBlock.objects.filter(
        resource__in=resources, is_active=True, start_at__lt=end, end_at__gt=start
    ):
        props = {"kind": "block"}
        if bl.resource_id in managed:
            props["reason"] = bl.reason
        out.append({
            "id": f"block-{bl.pk}", "resourceIds": [str(bl.resource_id)],
            "start": timezone.localtime(bl.start_at).isoformat(),
            "end": timezone.localtime(bl.end_at).isoformat(),
            "title": f"Unavailable: {bl.get_block_type_display()}",
            "classNames": ["ec-block"], "editable": False, "extendedProps": props,
        })  # fmt: skip
    return out
