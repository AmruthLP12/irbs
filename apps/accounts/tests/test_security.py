import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse

from apps.accounts.models import ThrottleEvent
from apps.audit.models import AuditLog

PW = "S3cure-pass-phrase!"


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user("alice", "alice@example.org", PW)


def attempt(client, username="alice", password="wrong", **extra):
    return client.post(reverse("login"), {"username": username, "password": password}, **extra)


def test_lockout_after_repeated_failures_even_with_correct_password(client, user):
    for _ in range(5):
        assert attempt(client).status_code == 200
    r = attempt(client, password=PW)  # right password, but locked
    assert r.status_code == 429 and b"Too many failed" in r.content
    assert "_auth_user_id" not in client.session
    assert AuditLog.objects.filter(action="auth.locked_out").exists()


def test_unknown_user_is_throttled_identically(client, db):
    for _ in range(5):
        attempt(client, username="ghost")
    assert attempt(client, username="ghost").status_code == 429  # no hint about existence


def test_success_resets_the_counter(client, user):
    for _ in range(3):
        attempt(client)
    assert attempt(client, password=PW).status_code == 302
    assert not ThrottleEvent.objects.filter(scope="login:user", key="alice").exists()


@override_settings(LOGIN_MAX_FAILURES=100, LOGIN_MAX_FAILURES_PER_IP=3)
def test_per_ip_limit_and_forwarded_header_only_when_trusted(client, user):
    for i in range(3):
        attempt(client, username=f"u{i}", HTTP_X_FORWARDED_FOR=f"1.1.1.{i}")  # forged header ignored
    assert attempt(client, username="u9").status_code == 429


@override_settings(TRUST_X_FORWARDED_FOR=True, LOGIN_MAX_FAILURES=100, LOGIN_MAX_FAILURES_PER_IP=2)
def test_trusted_proxy_uses_last_forwarded_hop(client, user):
    for _ in range(2):
        attempt(client, HTTP_X_FORWARDED_FOR="9.9.9.9, 10.0.0.5")
    assert attempt(client, HTTP_X_FORWARDED_FOR="8.8.8.8, 10.0.0.5").status_code == 429
    assert attempt(client, HTTP_X_FORWARDED_FOR="8.8.8.8, 10.0.0.6").status_code == 200


def test_login_events_audited_without_passwords(client, user):
    attempt(client, password="hunter2-secret")
    attempt(client, password=PW)
    log = AuditLog.objects.filter(action__startswith="auth.")
    assert {e.action for e in log} == {"auth.login_failed", "auth.login"}
    assert not any("hunter2" in f"{e.summary}{e.before_data}{e.after_data}" for e in log)
    assert all(e.ip_address for e in log)


@override_settings(RESET_MAX_REQUESTS_PER_IP=2)
def test_password_reset_requests_are_limited(client, user):
    for _ in range(2):
        assert client.post(reverse("password_reset"), {"email": "alice@example.org"}).status_code == 302
    assert client.post(reverse("password_reset"), {"email": "alice@example.org"}).status_code == 429


def test_security_headers_and_no_inline_scripts(client, user):
    client.force_login(user)
    r = client.get(reverse("dashboard"))
    csp = r["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp.split("style-src")[0]
    assert "frame-ancestors 'none'" in csp and r["X-Frame-Options"] == "DENY"
    assert r["X-Content-Type-Options"] == "nosniff" and "Permissions-Policy" in r
    html = r.content.decode()
    assert "<script>" not in html and " onclick=" not in html and " onsubmit=" not in html
