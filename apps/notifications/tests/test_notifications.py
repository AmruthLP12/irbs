from datetime import timedelta

from django.core import mail
from django.urls import reverse
from django.utils import timezone

from apps.approvals import services as approvals
from apps.approvals.tests.conftest import *  # noqa: F403 - fixtures: room, requester, coord, admin
from apps.bookings import services as bookings
from apps.bookings.tests.conftest import DATA, MON, at
from apps.notifications.models import Notification, NotificationPreference
from apps.notifications.services import reminders_due

K = Notification.Kind


def kinds(user):
    return sorted(Notification.objects.filter(recipient=user).values_list("notification_type", flat=True))


def test_request_notifies_approvers_not_requester(room, requester, coord, admin):
    pending(requester, room)  # noqa: F405
    assert kinds(coord) == [K.SUBMITTED]
    assert kinds(requester) == []


def test_decision_notifies_requester_not_decider(room, requester, coord):
    b = pending(requester, room)  # noqa: F405
    approvals.approve_booking(actor=coord, booking=b, comment="ok")
    assert kinds(requester) == [K.APPROVED] and K.APPROVED not in kinds(coord)
    c = pending(requester, room, "12:00", "13:00")  # noqa: F405
    approvals.reject_booking(actor=coord, booking=c, reason="Clash with exam")
    assert K.REJECTED in kinds(requester)
    assert "Clash with exam" in Notification.objects.get(notification_type=K.REJECTED).message


def test_owner_cancel_notifies_staff_and_staff_cancel_notifies_owner(room, requester, coord):
    b = approvals.approve_booking(actor=coord, booking=pending(requester, room))  # noqa: F405
    bookings.cancel_booking(actor=requester, booking=b)
    assert K.CANCELLED in kinds(coord)
    c = approvals.approve_booking(actor=coord, booking=pending(requester, room, "12:00", "13:00"))  # noqa: F405
    bookings.cancel_booking(actor=coord, booking=c, reason="Maintenance")
    assert kinds(requester).count(K.CANCELLED) == 1


def test_block_cancelling_a_booking_notifies_owner(room, requester, coord):
    b = approvals.approve_booking(actor=coord, booking=pending(requester, room))  # noqa: F405
    bookings.create_resource_block(
        actor=coord, resource=room, start=b.start_at, end=b.end_at, reason="Repairs",
        block_type="MAINTENANCE", cancel_conflicting_bookings=True,
    )  # fmt: skip
    assert K.BLOCKED in kinds(requester)


def test_multi_day_request_is_one_notification(room, requester, coord):
    from datetime import date

    bookings.create_booking_series(
        actor=requester, resource=room, first_day=date(2030, 1, 7), last_day=date(2030, 1, 11),
        start_time=at(MON, "10:00").time(), end_time=at(MON, "11:00").time(), data=DATA,
    )  # fmt: skip
    assert kinds(coord) == [K.SUBMITTED]


def test_notification_never_breaks_a_booking(room, requester, monkeypatch):
    import apps.notifications.services as svc

    monkeypatch.setattr(svc, "notify", lambda *a, **k: 1 / 0)
    assert pending(requester, room).pk  # noqa: F405


def test_email_only_when_enabled_and_wanted(
    room, requester, coord, settings, django_capture_on_commit_callbacks
):
    settings.NOTIFICATION_EMAIL = True
    coord.email = "coord@example.org"
    coord.save()
    with django_capture_on_commit_callbacks(execute=True):
        pending(requester, room)  # noqa: F405
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["coord@example.org"]
    NotificationPreference.objects.create(user=coord, email_enabled=False)
    with django_capture_on_commit_callbacks(execute=True):
        pending(requester, room, "12:00", "13:00")  # noqa: F405
    assert len(mail.outbox) == 1
    settings.NOTIFICATION_EMAIL = False
    NotificationPreference.objects.filter(user=coord).update(email_enabled=True)
    with django_capture_on_commit_callbacks(execute=True):
        pending(requester, room, "14:00", "15:00")  # noqa: F405
    assert len(mail.outbox) == 1


def test_open_marks_read_only_for_recipient_and_list_is_private(client, room, requester, coord):
    pending(requester, room)  # noqa: F405
    n = Notification.objects.get(recipient=coord)
    client.force_login(requester)
    assert client.post(reverse("notification_open", args=[n.pk])).status_code == 404
    client.force_login(coord)
    r = client.post(reverse("notification_open", args=[n.pk]))
    assert r.status_code == 302 and r.url.startswith("/bookings/")
    n.refresh_from_db()
    assert n.is_read and n.read_at
    assert client.get(reverse("notification_list")).status_code == 200


def test_reminders_once(room, requester, coord, db):
    b = approvals.approve_booking(actor=coord, booking=pending(requester, room))  # noqa: F405
    near = timezone.now() + timedelta(hours=2)
    type(b).objects.filter(pk=b.pk).update(start_at=near, end_at=near + timedelta(hours=1),
                                           reserved_start_at=near, reserved_end_at=near + timedelta(hours=1))  # fmt: skip
    assert reminders_due(24) == 1 and reminders_due(24) == 0
    assert K.REMINDER in kinds(requester)
