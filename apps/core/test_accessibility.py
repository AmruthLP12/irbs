"""Static accessibility checks on the main pages: language, one h1, a main landmark, and a label for
every form control. (Colour contrast and focus rings are verified by hand; see docs/deployment.md.)"""

from html.parser import HTMLParser

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

PAGES = ["dashboard", "resource_directory", "calendar", "my_bookings", "approval_inbox", "approval_history",
         "notification_list", "report", "audit_list", "user_list", "user_create", "department_list",
         "profile", "password_change", "resource_create"]  # fmt: skip


class Scan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.h1 = self.main = 0
        self.lang = False
        self.controls, self.labels, self.in_label = [], set(), 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html" and a.get("lang"):
            self.lang = True
        self.h1 += tag == "h1"
        self.main += tag == "main"
        if tag == "label":
            self.in_label += 1
            if a.get("for"):
                self.labels.add(a["for"])
        if tag in ("input", "select", "textarea") and a.get("type") not in ("hidden", "submit"):
            self.controls.append({**a, "wrapped": self.in_label > 0})

    def handle_endtag(self, tag):
        if tag == "label":
            self.in_label -= 1


@pytest.mark.parametrize("name", PAGES)
def test_page_is_structurally_accessible(client, db, name):
    client.force_login(get_user_model().objects.create_superuser("root", "r@example.org", "x" * 14))
    r = client.get(reverse(name))
    assert r.status_code == 200
    s = Scan()
    s.feed(r.content.decode())
    assert s.lang and s.main == 1 and s.h1 == 1, (name, s.lang, s.main, s.h1)
    for a in s.controls:
        assert a["wrapped"] or a.get("aria-label") or a.get("aria-labelledby") or a.get("id") in s.labels, (
            name,
            a,
        )
