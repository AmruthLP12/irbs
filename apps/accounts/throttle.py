"""Rate limiting for login and password-reset. Counts events per key in a sliding window."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import ThrottleEvent


def client_ip(request):
    """Peer address. Behind our own reverse proxy, set TRUST_X_FORWARDED_FOR to use the last hop it
    appended; never enable that when the app is directly reachable (the header is client-forged)."""
    if settings.TRUST_X_FORWARDED_FOR:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "")


def _recent(scope, key, window):
    return ThrottleEvent.objects.filter(scope=scope, key=key, created_at__gte=timezone.now() - window)


def count(scope, key, window=None):
    return _recent(scope, key, window or timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)).count()


def hit(scope, key):
    ThrottleEvent.objects.create(scope=scope, key=key[:150])
    if ThrottleEvent.objects.count() % 200 == 0:  # opportunistic cleanup keeps the table small
        ThrottleEvent.objects.filter(created_at__lt=timezone.now() - timedelta(days=1)).delete()


def clear(scope, key):
    ThrottleEvent.objects.filter(scope=scope, key=key).delete()


def login_blocked(username, ip):
    return (
        count("login:user", username.lower()) >= settings.LOGIN_MAX_FAILURES
        or count("login:ip", ip) >= settings.LOGIN_MAX_FAILURES_PER_IP
    )
