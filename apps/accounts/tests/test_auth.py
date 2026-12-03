import pytest
from django.urls import reverse

from apps.accounts.models import User

PW = "S3cure-pass-phrase!"


@pytest.fixture
def user(db):
    return User.objects.create_user("alice", "alice@example.org", PW)


def test_dashboard_requires_login(client):
    r = client.get(reverse("dashboard"))
    assert r.status_code == 302 and r.url.startswith(reverse("login"))


def test_login_logout(client, user):
    r = client.post(reverse("login"), {"username": "alice", "password": PW})
    assert r.status_code == 302
    assert client.get(reverse("dashboard")).status_code == 200
    assert client.post(reverse("logout")).status_code == 302
    assert client.get(reverse("dashboard")).status_code == 302


def test_logout_rejects_get(client, user):
    client.force_login(user)
    assert client.get(reverse("logout")).status_code == 405


def test_bad_password_rejected(client, user):
    r = client.post(reverse("login"), {"username": "alice", "password": "nope"})
    assert r.status_code == 200 and "_auth_user_id" not in client.session


def test_disabled_account_cannot_login(client, user):
    user.is_active = False
    user.save()
    r = client.post(reverse("login"), {"username": "alice", "password": PW})
    assert r.status_code == 200 and "_auth_user_id" not in client.session


def test_password_change(client, user):
    client.force_login(user)
    new = "An0ther-long-pass!"
    r = client.post(
        reverse("password_change"), {"old_password": PW, "new_password1": new, "new_password2": new}
    )
    assert r.status_code == 302
    user.refresh_from_db()
    assert user.check_password(new)


def test_profile_update_cannot_change_privileged_fields(client, user):
    client.force_login(user)
    client.post(
        reverse("profile"),
        {
            "display_name": "Al",
            "first_name": "A",
            "last_name": "L",
            "email": "a@x.org",
            "phone_number": "",
            "is_staff": "on",
            "is_superuser": "on",
        },
    )
    user.refresh_from_db()
    assert user.display_name == "Al" and not user.is_staff and not user.is_superuser


def test_password_reset_sends_email(client, user, mailoutbox):
    client.post(reverse("password_reset"), {"email": "alice@example.org"})
    assert len(mailoutbox) == 1 and "reset" in mailoutbox[0].body


def test_admin_requires_staff(client, user):
    client.force_login(user)
    assert client.get("/admin/").status_code == 302
