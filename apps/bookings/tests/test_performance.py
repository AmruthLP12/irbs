"""Query counts must not grow with data volume (no N+1) on the busiest read paths."""

from datetime import date, timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts import roles
from apps.bookings import services
from apps.reports import services as report_services

from .conftest import DATA, MON, at, mkresource, mkuser


def make_bookings(res, n, offset=0):
    for i in range(offset, offset + n):
        user = mkuser(f"u{res.code}{i}")
        day = (date.fromisoformat(MON) + timedelta(days=i // 8)).isoformat()
        start = f"{9 + i % 8:02d}:00"
        services.create_booking(actor=user, resource=res, start=at(day, start),
                                end=at(day, f"{10 + i % 8:02d}:00"), data=DATA)  # fmt: skip


def count(fn):
    with CaptureQueriesContext(connection) as ctx:
        fn()
    return len(ctx)


def test_calendar_events_query_count_is_flat(client, db):
    res = mkresource("PERF")
    admin = mkuser("adm", roles.RESOURCE_ADMIN)
    client.force_login(admin)
    q = {"start": MON, "end": "2030-01-14", "resources": str(res.pk)}
    make_bookings(res, 4)
    few = count(lambda: client.get(reverse("calendar_events"), q))
    make_bookings(res, 30, offset=4)  # more bookings (by new users) on the same resource
    many = count(lambda: client.get(reverse("calendar_events"), q))
    assert many <= few + 1, (few, many)


def test_report_query_count_is_flat(db):
    admin = mkuser("adm", roles.RESOURCE_ADMIN)
    a, b = mkresource("PA"), mkresource("PB")
    make_bookings(a, 3)
    args = {"start": date(2030, 1, 7), "end": date(2030, 1, 20)}
    few = count(lambda: report_services.build(admin, **args))
    make_bookings(a, 20, offset=3)
    make_bookings(b, 20)
    many = count(lambda: report_services.build(admin, **args))
    assert many <= few + 3, (few, many)  # a second resource adds a constant, not per-booking, work
