"""Every route the project defines must refuse anonymous visitors, except the explicit public list.
A new view that forgets @login_required fails here instead of shipping."""

import uuid

import pytest
from django.urls import URLPattern, URLResolver, get_resolver

PUBLIC = {
    "login", "password_reset", "password_reset_done", "password_reset_confirm", "password_reset_complete",
    "brand_css",
}  # fmt: skip
SAMPLE = {"int": "1", "uuid": str(uuid.uuid4()), "str": "x", "slug": "x"}


def routes(patterns=None, prefix=""):
    for p in patterns or get_resolver().url_patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            if p.namespace == "admin":
                continue  # Django admin has its own login redirect, covered separately
            yield from routes(p.url_patterns, route)
        elif isinstance(p, URLPattern):
            yield p.name, route


def fill(route):
    import re

    return "/" + re.sub(r"<(?:(\w+):)?\w+>", lambda m: SAMPLE.get(m.group(1) or "str", "x"), route)


def test_anonymous_cannot_reach_anything_private(client, db):
    seen = 0
    for name, route in routes():
        if name in PUBLIC or name is None:
            continue
        url = fill(route)
        for method in (client.get, client.post):
            r = method(url)
            seen += 1
            assert r.status_code in (302, 401, 403, 404, 405), (
                f"{method.__name__.upper()} {url} -> {r.status_code}"
            )
            if r.status_code == 302:
                assert "/accounts/login/" in r.url, f"{url} redirects to {r.url}"
    assert seen > 40


def test_admin_requires_staff(client, db):
    from django.contrib.auth import get_user_model

    client.force_login(get_user_model().objects.create_user("plain", password="x" * 14))
    from django.conf import settings

    assert client.get(f"/{settings.ADMIN_URL}/").status_code == 302  # bounced to admin login


@pytest.mark.parametrize(
    "name", ["logout", "booking_cancel", "block_remove", "approval_approve", "approval_reject"]
)
def test_state_changing_routes_refuse_get(client, db, name):
    from django.contrib.auth import get_user_model

    client.force_login(get_user_model().objects.create_superuser("root", "r@example.org", "x" * 14))
    for n, route in routes():
        if n == name:
            assert client.get(fill(route)).status_code == 405
