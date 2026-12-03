"""Report numbers. Pure reads; views decide who may call them.

Utilization policy (stated on the page too): booked hours / (configured opening hours minus
blocked hours), counting CONFIRMED and COMPLETED bookings that START in the period. Closed days
and blocks reduce the denominator; pending, rejected and cancelled bookings never count as use.
"""

import csv
from collections import defaultdict
from datetime import datetime, timedelta

from django.utils import timezone

from apps.bookings.models import Booking, ResourceBlock
from apps.resources.models import Resource
from apps.resources.services import operating_hours_for

S = Booking.Status
USED = (S.CONFIRMED, S.COMPLETED)
MAX_DAYS = 366


def resources_in_scope(user):
    """Everything for global managers; only coordinated resources for coordinators."""
    qs = Resource.objects.select_related("category").prefetch_related("schedules")
    if user.has_perm("bookings.manage_any_booking") or user.has_perm("resources.add_resource"):
        return qs
    return qs.filter(coordinator_links__user=user)


def _aware(day, extra_days=0):
    return timezone.make_aware(datetime.combine(day + timedelta(days=extra_days), datetime.min.time()))


def _hours(delta):
    return round(delta.total_seconds() / 3600, 2)


def _open_intervals(resource, first, last):
    """[(start, end)] aware opening intervals for each day in [first, last]."""
    out, day = [], first
    while day <= last:
        for opens, closes in operating_hours_for(resource, day):
            end = _aware(day, 1) if closes.second == 59 and closes.hour == 23 else None
            out.append((
                timezone.make_aware(datetime.combine(day, opens)),
                end or timezone.make_aware(datetime.combine(day, closes)),
            ))  # fmt: skip
        day += timedelta(days=1)
    return out


def _overlap(a_start, a_end, b_start, b_end):
    return max(timedelta(0), min(a_end, b_end) - max(a_start, b_start))


def build(user, *, start, end, category=None, resource=None, department=None):
    """start/end are inclusive dates. Returns everything the report page and CSVs need."""
    frm, to = _aware(start), _aware(end, 1)
    resources = list(
        resources_in_scope(user)
        .filter(**({"category_id": category} if category else {}), **({"pk": resource} if resource else {}))
        .distinct()
    )
    bookings = Booking.objects.filter(resource__in=resources, start_at__gte=frm, start_at__lt=to)
    if department:
        bookings = bookings.filter(department_id=department)
    bookings = list(bookings.select_related("resource__category", "requester", "beneficiary", "department"))
    blocks = list(
        ResourceBlock.objects.filter(resource__in=resources, is_active=True, start_at__lt=to, end_at__gt=frm)
    )

    rows = {}
    for r in resources:
        opening = _open_intervals(r, start, end)
        available = sum((e - s for s, e in opening), timedelta(0))
        mine = [b for b in blocks if b.resource_id == r.pk]
        blocked = sum((_overlap(b.start_at, b.end_at, s, e) for b in mine for s, e in opening), timedelta(0))
        rows[r.pk] = {"resource": r, "used": 0, "pending": 0, "rejected": 0, "cancelled": 0,
                      "booked": timedelta(0), "available": available, "blocked": blocked}  # fmt: skip
    totals = defaultdict(int)
    by_category, by_department, by_user = (defaultdict(lambda: [0, timedelta(0)]) for _ in range(3))
    for b in bookings:
        totals[b.status] += 1
        row = rows[b.resource_id]
        if b.status in USED:
            row["used"] += 1
            row["booked"] += b.end_at - b.start_at
            for table, key in ((by_category, b.resource.category.name),
                               (by_department, b.department.name if b.department else "No department"),
                               (by_user, b.owner.name)):  # fmt: skip
                table[key][0] += 1
                table[key][1] += b.end_at - b.start_at
        elif b.status == S.PENDING:
            row["pending"] += 1
        elif b.status == S.REJECTED:
            row["rejected"] += 1
        elif b.status == S.CANCELLED:
            row["cancelled"] += 1
    table = []
    for row in rows.values():
        net = row["available"] - row["blocked"]
        table.append({
            **row, "booked_h": _hours(row["booked"]), "available_h": _hours(row["available"]),
            "blocked_h": _hours(row["blocked"]),
            "utilization": round(100 * row["booked"] / net, 1) if net > timedelta(0) else None,
        })  # fmt: skip
    table.sort(key=lambda r: r["resource"].name)
    ranked = sorted((r for r in table if r["utilization"] is not None), key=lambda r: -r["utilization"])

    def rank(d):
        return [(k, v[0], _hours(v[1])) for k, v in sorted(d.items(), key=lambda kv: -kv[1][1])]

    return {
        "totals": {s.label: totals[s] for s in S}, "resources": table,
        "bookings": sorted(bookings, key=lambda b: b.start_at),
        "most_used": ranked[:3], "least_used": ranked[::-1][:3] if len(ranked) > 3 else [],
        "by_category": rank(by_category), "by_department": rank(by_department), "by_user": rank(by_user)[:15],
        "blocked_total": _hours(sum((r["blocked"] for r in rows.values()), timedelta(0))),
    }  # fmt: skip


def _safe(value):
    """Spreadsheet formula injection guard: cells starting with = + - @ are prefixed."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def write_bookings_csv(out, data):
    w = csv.writer(out)
    w.writerow(["Reference", "Resource", "Category", "Title", "Booked by", "Department", "Status",
                "Start", "End", "Hours"])  # fmt: skip
    for b in data["bookings"]:
        w.writerow([_safe(x) for x in (
            b.reference, b.resource.name, b.resource.category.name, b.title, b.owner.name,
            b.department.name if b.department else "", b.get_status_display(),
            f"{timezone.localtime(b.start_at):%Y-%m-%d %H:%M}",
            f"{timezone.localtime(b.end_at):%Y-%m-%d %H:%M}",
            _hours(b.end_at - b.start_at),
        )])  # fmt: skip


def write_resources_csv(out, data):
    w = csv.writer(out)
    w.writerow(["Resource", "Category", "Bookings used", "Pending", "Rejected", "Cancelled", "Booked hours",
                "Opening hours", "Blocked hours", "Utilization %"])  # fmt: skip
    for r in data["resources"]:
        w.writerow([_safe(x) for x in (
            r["resource"].name, r["resource"].category.name, r["used"], r["pending"], r["rejected"],
            r["cancelled"], r["booked_h"], r["available_h"], r["blocked_h"],
            "" if r["utilization"] is None else r["utilization"],
        )])  # fmt: skip
