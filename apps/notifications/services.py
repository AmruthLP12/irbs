"""Create notifications. Never raises into the caller's transaction: a booking must not fail
because a message could not be built or an SMTP server is down."""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.branding.models import BrandSettings
from apps.resources.services import approvers_for

from .models import Notification, NotificationPreference

log = logging.getLogger(__name__)
K = Notification.Kind


def _email_wanted(user):
    if not (settings.NOTIFICATION_EMAIL and user.email):
        return False
    pref = NotificationPreference.objects.filter(user=user).first()
    return pref.email_enabled if pref else True


def _send_email(notification):
    try:
        link = ""
        if notification.url:
            link = f"\n\nOpen: {settings.SITE_URL.rstrip('/')}{notification.url}"
        send_mail(
            f"[{BrandSettings.load().brand_name}] {notification.title}", f"{notification.message}{link}",
            settings.DEFAULT_FROM_EMAIL, [notification.recipient.email],
        )  # fmt: skip
    except Exception:  # noqa: BLE001 - email is best effort by design
        log.exception("Could not email notification %s", notification.pk)


def notify(users, *, kind, title, message="", booking=None):
    """One notification per distinct active user. Email goes out only after the commit."""
    seen = set()
    for user in users:
        if user is None or user.pk in seen or not user.is_active:
            continue
        seen.add(user.pk)
        n = Notification.objects.create(
            recipient=user, notification_type=kind, title=title[:200], message=message[:500],
            target_type="booking" if booking else "", target_id=str(booking.reference) if booking else "",
        )  # fmt: skip
        if _email_wanted(user):
            transaction.on_commit(lambda n=n: _send_email(n))


def _when(b, days=1):
    s = timezone.localtime(b.start_at)
    text = f"{s:%a %d %b %Y, %H:%M}–{timezone.localtime(b.end_at):%H:%M}"
    return text if days == 1 else f"{text} and {days - 1} more day(s)"


def _owners(b):
    return [b.requester, b.beneficiary]


def _is_owner(user, b):
    return user.pk in (b.requester_id, b.beneficiary_id)


def booking_event(event, booking, actor, *, days=1, note=""):
    """Translate a booking event into notifications for the people who care about it.
    Runs in a savepoint and swallows errors: notifying must never break the booking itself."""
    try:
        with transaction.atomic():
            _dispatch(event, booking, actor, days, note)
    except Exception:  # noqa: BLE001
        log.exception("Could not create %s notifications for booking %s", event, booking.pk)


def _dispatch(event, booking, actor, days, note):
    name, res = actor.name, booking.resource.name
    what = f"'{booking.title}' · {res} · {_when(booking, days)}"
    why = f" Reason: {note}" if note else ""
    owners = [u for u in _owners(booking) if u and u.pk != actor.pk]  # never tell people what they did
    staff = [u for u in approvers_for(booking.resource) if u.pk != actor.pk]
    mine = _is_owner(actor, booking)  # an owner's own action is news for staff, a staff action for owners
    kind, title, who, text = {
        "submitted": (K.SUBMITTED, "New booking request", staff, f"{name} requested {what}."),
        "approved": (K.APPROVED, "Booking approved", owners, f"{what} was approved.{why}"),
        "rejected": (K.REJECTED, "Booking rejected", owners, f"{what} was rejected.{why}"),
        "cancelled": (K.CANCELLED, "Booking cancelled", staff if mine else owners,
                      f"{name} cancelled {what}.{why}"),
        "changed": (K.CHANGED, "Booking changed", staff if mine else owners, f"{name} changed {what}."),
        "blocked": (K.BLOCKED, "Booking cancelled: resource unavailable", owners,
                    f"{what} was cancelled because {res} became unavailable.{why}"),
    }[event]  # fmt: skip
    notify(who, kind=kind, title=title, message=text, booking=booking)


def reminders_due(hours):
    """Confirmed bookings starting within `hours` that their owners have not been reminded of."""
    from apps.bookings.models import Booking

    now = timezone.now()
    made = 0
    qs = Booking.objects.filter(
        status=Booking.Status.CONFIRMED, start_at__gt=now, start_at__lte=now + timedelta(hours=hours)
    ).select_related("resource", "requester", "beneficiary")  # fmt: skip
    for b in qs:
        owner = b.owner
        if Notification.objects.filter(
            recipient=owner, notification_type=K.REMINDER, target_id=str(b.reference)
        ).exists():
            continue
        notify([owner], kind=K.REMINDER, title="Upcoming booking",
               message=f"'{b.title}' · {b.resource.name} · {_when(b)} starts soon.", booking=b)  # fmt: skip
        made += 1
    return made
