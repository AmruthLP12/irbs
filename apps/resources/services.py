"""Resource business operations and object-level permission helpers."""

from datetime import time

from django.conf import settings
from django.db import transaction

from apps.audit import services as audit

from .models import Resource, ResourceBookingRule, ResourceCoordinatorAssignment, ResourceSchedule


# --- permissions -----------------------------------------------------------------------
def can_manage_resources(user):
    return user.is_authenticated and user.has_perm("resources.manage_resource")


def is_coordinator(user, resource):
    return user.is_authenticated and resource.coordinator_links.filter(user=user).exists()


def approvers_for(resource):
    """Active users who may decide booking requests for this resource: the approve permission AND
    (global booking authority OR assigned coordinator). Mirrors approvals.services.can_approve."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    candidates = get_user_model().objects.filter(is_active=True).filter(
        Q(is_superuser=True)
        | Q(coordinator_links__resource=resource)
        | Q(groups__permissions__codename="manage_any_booking")
        | Q(user_permissions__codename="manage_any_booking")
    ).distinct()  # fmt: skip
    return [
        u for u in candidates
        if u.has_perm("approvals.approve_booking")
        and (u.has_perm("bookings.manage_any_booking") or is_coordinator(u, resource))
    ]  # fmt: skip


def can_view_resource(user, resource):
    if not user.is_authenticated:
        return False
    return resource.is_active or can_manage_resources(user) or is_coordinator(user, resource)


def can_manage_blocks(user, resource):
    return can_manage_resources(user) or (
        user.is_authenticated
        and user.has_perm("bookings.manage_resource_blocks")
        and is_coordinator(user, resource)
    )


def can_edit_schedule(user, resource):
    return can_manage_resources(user) or (
        user.has_perm("resources.manage_resource_schedule") and is_coordinator(user, resource)
    )


def can_edit_rules(user, resource):
    return can_manage_resources(user) or (
        user.has_perm("resources.manage_resource_rules") and is_coordinator(user, resource)
    )


# --- operations ------------------------------------------------------------------------
RESOURCE_FIELDS = (
    "name", "code", "category", "description", "location_name", "building", "floor", "room_number",
    "capacity", "booking_mode", "attributes", "display_order", "is_active",
)  # fmt: skip
RULE_FIELDS = [
    "approval_mode", "minimum_duration_minutes", "maximum_duration_minutes", "slot_interval_minutes",
    "minimum_notice_minutes", "maximum_advance_days", "buffer_before_minutes", "buffer_after_minutes",
    "allow_recurring", "allow_booking_on_behalf", "cancellation_cutoff_minutes",
    "max_active_bookings_per_user", "calendar_visibility",
]  # fmt: skip


def _changed(before, after):
    return {k: v for k, v in after.items() if before.get(k) != v}, {
        k: before.get(k) for k in after if before.get(k) != after[k]
    }


def sync_coordinators(resource, users):
    wanted = {u.pk for u in users}
    have = set(resource.coordinator_links.values_list("user_id", flat=True))
    resource.coordinator_links.exclude(user_id__in=wanted).delete()
    ResourceCoordinatorAssignment.objects.bulk_create(
        ResourceCoordinatorAssignment(resource=resource, user_id=pk) for pk in wanted - have
    )
    return sorted(have), sorted(wanted)


@transaction.atomic
def save_resource(*, actor, form):
    """Create or update a resource from a validated ResourceForm.
    New resources get a default booking rule and default opening hours."""
    creating = form.instance.pk is None
    before = None if creating else audit.snapshot(Resource.objects.get(pk=form.instance.pk), RESOURCE_FIELDS)
    resource = form.save(commit=False)
    if creating:
        resource.created_by = actor
    resource.save()
    form.save_m2m()
    old_coords, new_coords = sync_coordinators(resource, form.cleaned_data["coordinator_users"])
    after = audit.snapshot(resource, RESOURCE_FIELDS)
    if creating:
        ResourceBookingRule.objects.create(resource=resource)
        opens, closes = (time.fromisoformat(t) for t in settings.DEFAULT_OPENING_HOURS)
        ResourceSchedule.objects.bulk_create(
            ResourceSchedule(resource=resource, weekday=d, opens_at=opens, closes_at=closes)
            for d in settings.DEFAULT_OPENING_WEEKDAYS
        )
        audit.record(actor=actor, action="resource.created", obj=resource,
                     summary=f"Created resource {resource.name} ({resource.code})", after=after)  # fmt: skip
    else:
        new, old = _changed(before, after)
        if new:
            deactivated = before["is_active"] and not after["is_active"]
            audit.record(actor=actor, action="resource.deactivated" if deactivated else "resource.updated",
                         obj=resource, summary=f"Updated resource {resource.name}: {', '.join(new)}",
                         before=old, after=new)  # fmt: skip
    if old_coords != new_coords:
        audit.record(actor=actor, action="resource.coordinators_changed", obj=resource,
                     summary=f"Coordinators changed for {resource.name}",
                     before={"user_ids": old_coords}, after={"user_ids": new_coords})  # fmt: skip
    return resource


def _schedule_rows(resource):
    return [
        f"{s.get_weekday_display()} {s.opens_at:%H:%M}-{s.closes_at:%H:%M}"
        + (f" from {s.valid_from}" if s.valid_from else "")
        + (f" until {s.valid_until}" if s.valid_until else "")
        for s in resource.schedules.all()
    ]


@transaction.atomic
def save_schedule(*, actor, resource, formset):
    before = _schedule_rows(resource)
    formset.save()
    after = _schedule_rows(resource)
    if before != after:
        audit.record(actor=actor, action="resource.schedule_changed", obj=resource,
                     summary=f"Operating hours changed for {resource.name}",
                     before={"hours": before}, after={"hours": after})  # fmt: skip


@transaction.atomic
def save_rules(*, actor, resource, form):
    before = audit.snapshot(ResourceBookingRule.objects.get(pk=form.instance.pk), RULE_FIELDS)
    rule = form.save()
    new, old = _changed(before, audit.snapshot(rule, RULE_FIELDS))
    if new:
        audit.record(actor=actor, action="resource.rules_changed", obj=resource,
                     summary=f"Booking rules changed for {resource.name}: {', '.join(new)}",
                     before=old, after=new)  # fmt: skip
    return rule


def operating_hours_for(resource, day):
    """Open intervals [(opens, closes)] for a date. Uses prefetched schedules if present."""
    return sorted((s.opens_at, s.closes_at) for s in resource.schedules.all() if s.applies_on(day))


# --- interval rules (no conflict checks; those belong to the booking engine) ---------------
def closed_periods(resource, first_day, last_day):
    """Aware (start, end) periods in [first_day, last_day] when the resource is closed."""
    from datetime import datetime, timedelta
    from datetime import time as dtime

    from django.utils import timezone

    tz = timezone.get_current_timezone()
    out = []
    day = first_day
    while day <= last_day:
        cursor = dtime.min
        for opens, closes in operating_hours_for(resource, day):
            if opens > cursor:
                out.append((day, cursor, day, opens))
            cursor = closes
        end_day = day + timedelta(days=1)
        if cursor < dtime(23, 59, 59):  # a 24-hour day leaves no closed tail
            out.append((day, cursor, end_day, dtime.min))  # last gap runs to the next midnight
        day = end_day
    return [
        (
            timezone.make_aware(datetime.combine(d1, t1), tz),
            timezone.make_aware(datetime.combine(d2, t2), tz),
        )
        for d1, t1, d2, t2 in out
        if (d1, t1) != (d2, t2)
    ]


def validate_interval(resource, start, end, *, now=None, lead_time=True):
    """Return a list of human-readable rule violations for a requested time interval
    (empty list = within the resource's rules). Does NOT check conflicts with other bookings.
    lead_time=False skips notice/advance-window rules (used when an approver decides later) but
    still rejects start times in the past."""
    from datetime import time as dtime
    from datetime import timedelta

    from django.utils import timezone

    errors = []
    if not resource.is_active:
        return ["This resource is not open for new bookings."]
    if resource.booking_mode != resource.BookingMode.TIME:
        return ["This resource is booked by date, not by time."]
    if start >= end:
        return ["The end must be after the start."]
    now = now or timezone.now()
    rule = getattr(resource, "rule", None)
    ls, le = timezone.localtime(start), timezone.localtime(end)

    opens = operating_hours_for(resource, ls.date())
    # Ending exactly at the next midnight means "until the end of the day" (24-hour resources).
    midnight_end = le.time() == dtime.min and le.date() == ls.date() + timedelta(days=1)
    le_date, le_time = (ls.date(), dtime(23, 59, 59)) if midnight_end else (le.date(), le.time())
    same_day = le_date == ls.date()
    if not same_day:
        errors.append("A booking must start and end on the same day.")
    elif not any(o <= ls.time() and le_time <= c for o, c in opens):
        errors.append("The requested time is outside the resource's operating hours.")

    if rule:
        minutes = (end - start).total_seconds() / 60
        if rule.minimum_duration_minutes and minutes < rule.minimum_duration_minutes:
            errors.append(f"The minimum booking length is {rule.minimum_duration_minutes} minutes.")
        if rule.maximum_duration_minutes and minutes > rule.maximum_duration_minutes:
            errors.append(f"The maximum booking length is {rule.maximum_duration_minutes} minutes.")
        step = rule.slot_interval_minutes
        if step:
            from_midnight = ls.hour * 60 + ls.minute
            if from_midnight % step or minutes % step or ls.second or le.second:
                errors.append(f"Bookings must start and end on {step}-minute slots.")
        if start < now:
            errors.append("The start time is in the past.")
        elif lead_time and start < now + timedelta(minutes=rule.minimum_notice_minutes):
            errors.append(f"Bookings need at least {rule.minimum_notice_minutes} minutes' notice.")
        if (
            lead_time
            and rule.maximum_advance_days
            and start > now + timedelta(days=rule.maximum_advance_days)
        ):
            errors.append(f"Bookings can be made at most {rule.maximum_advance_days} days ahead.")
    elif start < now:
        errors.append("The start time is in the past.")
    return errors
