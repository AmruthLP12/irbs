"""Resource business operations and object-level permission helpers."""

from datetime import time

from django.conf import settings
from django.db import transaction

from .models import ResourceBookingRule, ResourceCoordinatorAssignment, ResourceSchedule


# --- permissions -----------------------------------------------------------------------
def can_manage_resources(user):
    return user.is_authenticated and user.has_perm("resources.manage_resource")


def is_coordinator(user, resource):
    return user.is_authenticated and resource.coordinator_links.filter(user=user).exists()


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
def sync_coordinators(resource, users):
    wanted = {u.pk for u in users}
    resource.coordinator_links.exclude(user_id__in=wanted).delete()
    have = set(resource.coordinator_links.values_list("user_id", flat=True))
    ResourceCoordinatorAssignment.objects.bulk_create(
        ResourceCoordinatorAssignment(resource=resource, user_id=pk) for pk in wanted - have
    )


@transaction.atomic
def save_resource(*, actor, form):
    """Create or update a resource from a validated ResourceForm.
    New resources get a default booking rule and default opening hours."""
    creating = form.instance.pk is None
    resource = form.save(commit=False)
    if creating:
        resource.created_by = actor
    resource.save()
    form.save_m2m()
    sync_coordinators(resource, form.cleaned_data["coordinator_users"])
    if creating:
        ResourceBookingRule.objects.create(resource=resource)
        opens, closes = (time.fromisoformat(t) for t in settings.DEFAULT_OPENING_HOURS)
        ResourceSchedule.objects.bulk_create(
            ResourceSchedule(resource=resource, weekday=d, opens_at=opens, closes_at=closes)
            for d in settings.DEFAULT_OPENING_WEEKDAYS
        )
    return resource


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


def validate_interval(resource, start, end, *, now=None):
    """Return a list of human-readable rule violations for a requested time interval
    (empty list = within the resource's rules). Does NOT check conflicts with other bookings."""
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
    same_day = le.date() == ls.date()
    if not same_day:
        errors.append("A booking must start and end on the same day.")
    elif not any(o <= ls.time() and le.time() <= c for o, c in opens):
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
        if start < now + timedelta(minutes=rule.minimum_notice_minutes):
            if start < now:
                errors.append("The start time is in the past.")
            else:
                errors.append(f"Bookings need at least {rule.minimum_notice_minutes} minutes' notice.")
        if rule.maximum_advance_days and start > now + timedelta(days=rule.maximum_advance_days):
            errors.append(f"Bookings can be made at most {rule.maximum_advance_days} days ahead.")
    elif start < now:
        errors.append("The start time is in the past.")
    return errors
