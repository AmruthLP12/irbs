"""Read queries behind the calendar. Everything here is permission-aware: callers pass the user.
Phase 5 adds bookings and blocks as events, filtered by ResourceBookingRule.calendar_visibility."""

from datetime import timedelta

from apps.resources.selectors import visible_resources
from apps.resources.services import closed_periods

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
    return events
