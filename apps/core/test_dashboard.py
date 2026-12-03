from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.approvals.tests.conftest import *  # noqa: F403 - fixtures: room, requester, coord, admin
from apps.bookings import services as bookings
from apps.bookings.tests.conftest import mkresource, mkuser


def page(client, user):
    client.force_login(user)
    r = client.get(reverse("dashboard"))
    assert r.status_code == 200
    return r.content.decode()


def test_new_user_sees_empty_states_and_no_staff_blocks(client, db):
    html = page(client, mkuser("newbie"))
    assert "Welcome back, newbie" in html and "No upcoming bookings" in html
    assert "Needs your decision" not in html and "Today on your resources" not in html
    assert "Administration shortcuts" not in html


def test_user_sees_own_bookings_and_pending_not_others(client, room, requester, coord):
    pending(requester, room)  # noqa: F405
    other = mkuser("other")
    html = page(client, requester)
    assert "Waiting for approval" in html and "Team meeting" in html
    assert "Team meeting" not in page(client, other)


def test_approver_sees_decision_queue_and_count(client, room, requester, coord):
    pending(requester, room)  # noqa: F405
    html = page(client, coord)
    assert "Needs your decision" in html and "Team meeting" in html and "Awaiting your decision" in html


def test_admin_sees_shortcuts_and_today_block(client, room, requester, admin):
    from apps.bookings.models import Booking

    b = pending(requester, room)  # noqa: F405
    now = timezone.now()
    start, end = now - timedelta(minutes=5), now + timedelta(hours=1)
    Booking.objects.filter(pk=b.pk).update(
        status="CONFIRMED", start_at=start, end_at=end, reserved_start_at=start, reserved_end_at=end
    )  # fmt: skip
    html = page(client, admin)
    assert "Administration shortcuts" in html and "Add a resource" in html
    assert "Today on your resources" in html and "Team meeting" in html


def test_free_now_only_lists_open_unbooked_resources(db):
    from apps.core.dashboard import available_now

    user = mkuser("u")
    open_res = mkresource("OPEN", hours=(0, 23), days=(0, 1, 2, 3, 4, 5, 6))
    closed = mkresource("SHUT", days=())
    noon = timezone.make_aware(timezone.datetime(2030, 1, 7, 12, 0))
    assert [r.code for r in available_now(user, noon)] == ["OPEN"]
    bookings.create_booking(actor=user, resource=open_res, start=noon, end=noon + timedelta(hours=1),
                            data={"title": "x"})  # fmt: skip
    assert available_now(user, noon) == [] and closed.pk
