import csv
import io
from datetime import date, time

from django.urls import reverse

from apps.accounts import roles
from apps.approvals.tests.conftest import *  # noqa: F403
from apps.audit.models import AuditLog
from apps.bookings import services as bookings
from apps.bookings.tests.conftest import DATA, MON, at, mkresource, mkuser
from apps.reports import services

PERIOD = {"start": MON, "end": "2030-01-13"}  # Mon-Sun: 5 open days x 8h = 40h


def run(user, **kw):
    return services.build(user, start=date(2030, 1, 7), end=date(2030, 1, 13), **kw)


def book(user, res, s="10:00", e="12:00", day=MON, data=DATA):
    return bookings.create_booking(actor=user, resource=res, start=at(day, s), end=at(day, e), data=data)


def test_utilization_is_hours_over_net_opening_hours(db):
    admin = mkuser("adm", roles.RESOURCE_ADMIN)
    res, user = mkresource("U1"), mkuser("u")
    book(user, res)  # 2h confirmed
    row = run(admin)["resources"][0]
    assert (row["used"], row["booked_h"], row["available_h"], row["utilization"]) == (1, 2.0, 40.0, 5.0)
    bookings.create_resource_block(actor=admin, resource=res, start=at(MON, "13:00"), end=at(MON, "17:00"),
                                   reason="Repairs", block_type="MAINTENANCE")  # fmt: skip
    row = run(admin)["resources"][0]
    assert row["blocked_h"] == 4.0 and row["utilization"] == round(100 * 2 / 36, 1)


def test_only_confirmed_and_completed_count_as_use(room, requester, coord, admin):
    pending(requester, room)  # noqa: F405
    d = run(admin)
    assert (
        d["totals"]["Pending"] == 1
        and d["resources"][0]["used"] == 0
        and d["resources"][0]["utilization"] == 0.0
    )


def test_24_hour_resource_counts_full_days(db):
    from apps.resources.models import ResourceSchedule

    admin = mkuser("adm", roles.RESOURCE_ADMIN)
    res = mkresource("H24", days=())
    for d in range(7):
        ResourceSchedule.objects.create(resource=res, weekday=d, opens_at=time(0), closes_at=time(23, 59, 59))
    assert run(admin)["resources"][0]["available_h"] == 168.0


def test_coordinator_sees_only_their_resources(db):
    from apps.resources.models import ResourceCoordinatorAssignment

    a = mkresource("A")
    mkresource("B")
    c = mkuser("co", roles.COORDINATOR)
    ResourceCoordinatorAssignment.objects.create(resource=a, user=c)
    assert [r["resource"].code for r in run(c)["resources"]] == ["A"]


def test_report_page_permission_and_csv_export_audited(client, db):
    res, user = mkresource("P1"), mkuser("plain")
    admin = mkuser("adm", roles.RESOURCE_ADMIN)
    client.force_login(user)
    assert client.get(reverse("report")).status_code == 403
    book(user, res, data={"title": '=HYPERLINK("http://x")'})
    client.force_login(admin)
    assert client.get(reverse("report"), PERIOD).status_code == 200
    r = client.get(reverse("report"), {**PERIOD, "export": "bookings"})
    assert r["Content-Type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.content.decode())))
    assert rows[1][3].startswith("'=")  # formula neutralised
    assert AuditLog.objects.filter(action="report.exported").count() == 1
    assert (
        client.get(reverse("report"), {**PERIOD, "end": "2029-01-01"}).status_code == 200
    )  # form error, no crash
