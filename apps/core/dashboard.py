"""Everything the dashboard shows, chosen by who is looking. Reads only; each block respects the
same visibility rules as the page it links to."""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.approvals import services as approvals
from apps.bookings.models import Booking
from apps.bookings.services import check_availability
from apps.notifications.models import Notification
from apps.resources.selectors import visible_resources
from apps.resources.services import can_manage_resources, operating_hours_for

S = Booking.Status
LIMIT = 5


def greeting(now):
    hour = timezone.localtime(now).hour
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"


def _mine(user):
    return Booking.objects.filter(Q(requester=user) | Q(beneficiary=user)).select_related("resource")


def _staff_scope(user):
    """Bookings on resources this person runs: everything for managers, assigned ones for coordinators."""
    qs = Booking.objects.select_related("resource", "requester", "beneficiary")
    if user.has_perm("bookings.manage_any_booking"):
        return qs
    return qs.filter(resource__coordinator_links__user=user)


def available_now(user, now, limit=6):
    """Active resources that are open right now with nothing booked or blocked for the next half hour."""
    local = timezone.localtime(now)
    out = []
    for r in (
        visible_resources(user).filter(is_active=True, booking_mode="TIME").prefetch_related("schedules")[:40]
    ):
        if not any(o <= local.time() < c for o, c in operating_hours_for(r, local.date())):
            continue
        bookings, blocks = check_availability(r, now, now + timedelta(minutes=30))
        if not bookings and not blocks:
            out.append(r)
        if len(out) == limit:
            break
    return out


def build(user, now=None):
    now = now or timezone.now()
    mine = _mine(user)
    upcoming = mine.filter(status=S.CONFIRMED, end_at__gt=now).order_by("start_at")
    pending = mine.filter(status=S.PENDING).order_by("start_at")
    unread = Notification.objects.filter(recipient=user, is_read=False)
    ctx = {
        "greeting": greeting(now),
        "roles": [g.name for g in user.groups.all()] + (["Superuser"] if user.is_superuser else []),
        "stats": [
            ("Upcoming bookings", upcoming.count(), "ticket", "my_bookings", ""),
            ("Awaiting approval", pending.count(), "hourglass", "my_bookings", "?tab=pending"),
            ("Unread notifications", unread.count(), "bell", "notification_list", "?unread=1"),
        ],
        "next_up": list(upcoming[:LIMIT]),
        "my_pending": list(pending[:LIMIT]),
        "notifications": list(Notification.objects.filter(recipient=user)[:LIMIT]),
        "available_now": available_now(user, now),
        "is_approver": False, "decisions": [], "today": [],
        "can_manage_resources": can_manage_resources(user),
        "can_report": user.has_perm("bookings.view_reports"),
    }  # fmt: skip
    if user.has_perm("approvals.approve_booking"):
        queue = approvals.pending_queryset(user)
        ctx["is_approver"] = True
        ctx["decisions"] = list(queue.order_by("start_at")[:LIMIT])
        ctx["stats"].append(("Awaiting your decision", queue.count(), "inbox", "approval_inbox", ""))
    if user.has_perm("bookings.manage_any_booking") or user.coordinator_links.exists():
        local = timezone.localtime(now)
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        today = _staff_scope(user).filter(
            status__in=[S.CONFIRMED, S.COMPLETED],
            start_at__lt=start + timedelta(days=1), end_at__gt=start,
        )  # fmt: skip
        ctx["today"] = list(today.distinct().order_by("start_at")[:8])
        ctx["stats"].append(("Bookings today", today.distinct().count(), "calendar-check", "calendar", ""))
    return ctx
