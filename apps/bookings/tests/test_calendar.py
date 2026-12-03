from datetime import datetime, time, timedelta
from datetime import timezone as dt_tz

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone

from apps.accounts import roles
from apps.accounts.models import User
from apps.resources import services
from apps.resources.models import Resource, ResourceBookingRule, ResourceCategory, ResourceSchedule

PW = "S3cure-pass-phrase!"
MON = "2030-01-07"  # a Monday, far enough in the future for notice/advance rules
SUN = "2030-01-06"


@pytest.fixture
def cat(db):
    return ResourceCategory.objects.create(name="Rooms", slug="rooms")


@pytest.fixture
def logged(client, db):
    u = User.objects.create_user("u", "u@example.org", PW)
    client.force_login(u)
    return client


def make(cat, code="R1", hours=((9, 17),), days=(0, 1, 2, 3, 4), **rule):
    r = Resource.objects.create(name=code, code=code, category=cat)
    ResourceBookingRule.objects.create(resource=r, **rule)
    for d in days:
        for o, c in hours:
            ResourceSchedule.objects.create(
                resource=r, weekday=d, opens_at=time(o), closes_at=time(c)
            )
    return r


def at(day, hhmm):
    return timezone.make_aware(datetime.fromisoformat(f"{day}T{hhmm}"))


# --- validate_interval (pure rule checks) ---------------------------------------------------
def test_valid_interval_and_boundaries(cat):
    r = make(cat)
    assert (
        services.validate_interval(r, at(MON, "09:00"), at(MON, "17:00")) == []
    )  # exactly the open window


@pytest.mark.parametrize("start,end", [("08:00", "10:00"), ("16:00", "18:00"), ("12:00", "12:00")])
def test_outside_hours_or_empty(cat, start, end):
    r = make(cat)
    assert services.validate_interval(r, at(MON, start), at(MON, end))


def test_closed_day_and_split_hours(cat):
    r = make(cat, hours=((9, 12), (13, 17)))
    assert services.validate_interval(r, at(SUN, "10:00"), at(SUN, "11:00"))
    assert services.validate_interval(r, at(MON, "11:00"), at(MON, "14:00"))  # spans the lunch gap
    assert services.validate_interval(r, at(MON, "13:00"), at(MON, "14:00")) == []


def test_multi_day_rejected(cat):
    r = make(cat)
    errs = services.validate_interval(r, at(MON, "16:00"), at("2030-01-08", "10:00"))
    assert any("same day" in e for e in errs)


def test_duration_limits(cat):
    r = make(cat, minimum_duration_minutes=60, maximum_duration_minutes=120)
    assert services.validate_interval(r, at(MON, "10:00"), at(MON, "10:30"))
    assert services.validate_interval(r, at(MON, "10:00"), at(MON, "13:00"))
    assert services.validate_interval(r, at(MON, "10:00"), at(MON, "12:00")) == []


def test_slot_interval(cat):
    r = make(cat, slot_interval_minutes=30)
    assert services.validate_interval(r, at(MON, "10:15"), at(MON, "11:15"))
    assert services.validate_interval(r, at(MON, "10:00"), at(MON, "10:45"))
    assert services.validate_interval(r, at(MON, "10:00"), at(MON, "11:30")) == []


def test_notice_advance_and_past(cat):
    r = make(cat, minimum_notice_minutes=120, maximum_advance_days=30)
    now = at(MON, "08:00")
    assert services.validate_interval(r, at(MON, "09:00"), at(MON, "10:00"), now=now)  # < 2h notice
    assert services.validate_interval(r, at(MON, "11:00"), at(MON, "12:00"), now=now) == []
    assert services.validate_interval(
        r, at("2030-03-04", "10:00"), at("2030-03-04", "11:00"), now=now
    )
    assert services.validate_interval(r, at(MON, "09:00"), at(MON, "10:00"), now=at(MON, "12:00"))


def test_inactive_and_date_mode_rejected(cat):
    r = make(cat)
    r.is_active = False
    assert services.validate_interval(r, at(MON, "10:00"), at(MON, "11:00"))
    r.is_active, r.booking_mode = True, "DATE"
    assert "by date" in services.validate_interval(r, at(MON, "10:00"), at(MON, "11:00"))[0]


def test_closed_periods_complement_open_hours(cat):
    r = make(cat, hours=((9, 12), (13, 17)))
    spans = [
        (timezone.localtime(s).strftime("%H:%M"), timezone.localtime(e).strftime("%H:%M"))
        for s, e in services.closed_periods(
            r, datetime(2030, 1, 7).date(), datetime(2030, 1, 7).date()
        )
    ]
    assert spans == [("00:00", "09:00"), ("12:00", "13:00"), ("17:00", "00:00")]
    sunday = services.closed_periods(r, datetime(2030, 1, 6).date(), datetime(2030, 1, 6).date())
    assert len(sunday) == 1 and sunday[0][1] - sunday[0][0] == timedelta(days=1)


# --- endpoints ------------------------------------------------------------------------------
def test_anonymous_gets_401_json_and_page_redirects(client, cat):
    for name in ("calendar_resources", "calendar_events", "calendar_check"):
        r = client.get(reverse(name))
        assert r.status_code == 401 and r.json()["error"]
    assert client.get(reverse("calendar")).status_code == 302


def test_resources_endpoint_dynamic_and_filtered(logged, cat):
    other = ResourceCategory.objects.create(name="Vehicles", slug="vehicles")
    a, b = make(cat, "A"), make(other, "B")
    ids = lambda **p: sorted(x["id"] for x in logged.get(reverse("calendar_resources"), p).json())  # noqa: E731
    assert ids() == sorted([str(a.pk), str(b.pk)])
    assert ids(category=other.pk) == [str(b.pk)]
    assert ids(ids=str(a.pk)) == [str(a.pk)]
    c = make(cat, "C")  # a new resource shows up with no code change
    assert str(c.pk) in ids()
    b.is_active = False
    b.save()
    assert str(b.pk) not in ids()
    other.is_active = False
    other.save()
    a.category.is_active = False
    a.category.save()
    assert ids() == []  # deactivated categories drop out of the calendar


def test_resources_payload_shape_uses_stable_ids(logged, cat):
    r = make(cat, "A")
    row = logged.get(reverse("calendar_resources")).json()[0]
    assert row["id"] == str(r.pk) and row["title"] == "A"


@pytest.mark.parametrize("params", [{"category": "x"}, {"ids": "1,abc"}])
def test_resources_bad_params(logged, params):
    assert logged.get(reverse("calendar_resources"), params).status_code == 400


def test_events_return_closed_background_only_for_requested_resources(logged, cat):
    a = make(cat, "A")
    make(cat, "B")  # exists but is not requested
    r = logged.get(
        reverse("calendar_events"),
        {"start": f"{MON}T00:00:00+05:30", "end": f"{MON}T23:59:59+05:30", "resources": str(a.pk)},
    )
    ev = r.json()
    assert r.status_code == 200 and ev
    assert {e["resourceIds"][0] for e in ev} == {str(a.pk)}
    assert all(e["display"] == "background" for e in ev)
    assert len(ev) == 2  # 00:00-09:00 and 17:00-24:00


def test_events_range_validation(logged, cat):
    url = reverse("calendar_events")
    assert logged.get(url).status_code == 400
    assert logged.get(url, {"start": "nope", "end": "nope"}).status_code == 400
    assert logged.get(url, {"start": "2030-01-08", "end": "2030-01-07"}).status_code == 400
    assert logged.get(url, {"start": "2030-01-01", "end": "2031-06-01"}).status_code == 400


def test_events_hide_inactive_resources(logged, cat):
    r = make(cat, "A")
    r.is_active = False
    r.save()
    ev = logged.get(
        reverse("calendar_events"), {"start": MON, "end": "2030-01-08", "resources": str(r.pk)}
    )
    assert ev.json() == []


def test_check_endpoint_verdicts(logged, cat):
    r = make(cat, "A")
    url = reverse("calendar_check")
    ok = logged.get(url, {"resource": r.pk, "start": f"{MON}T10:00", "end": f"{MON}T11:00"}).json()
    assert ok["ok"] and ok["errors"] == []
    bad = logged.get(url, {"resource": r.pk, "start": f"{MON}T20:00", "end": f"{MON}T21:00"}).json()
    assert not bad["ok"] and "operating hours" in bad["errors"][0]


def test_check_endpoint_timezone_handling(logged, cat):
    r = make(cat, "A")  # open 09-17 Asia/Kolkata
    url = reverse("calendar_check")
    utc = datetime(2030, 1, 7, 5, 0, tzinfo=dt_tz.utc)  # = 10:30 IST
    ok = logged.get(
        url,
        {"resource": r.pk, "start": utc.isoformat(), "end": (utc + timedelta(hours=1)).isoformat()},
    )
    assert ok.json()["ok"]
    early = datetime(2030, 1, 7, 2, 0, tzinfo=dt_tz.utc)  # = 07:30 IST
    bad = logged.get(
        url,
        {
            "resource": r.pk,
            "start": early.isoformat(),
            "end": (early + timedelta(hours=1)).isoformat(),
        },
    )
    assert not bad.json()["ok"]


def test_check_endpoint_hides_unavailable_resources_and_bad_input(logged, cat):
    r = make(cat, "A")
    r.is_active = False
    r.save()
    url = reverse("calendar_check")
    assert (
        logged.get(
            url, {"resource": r.pk, "start": f"{MON}T10:00", "end": f"{MON}T11:00"}
        ).status_code
        == 404
    )
    assert (
        logged.get(
            url, {"resource": 99999, "start": f"{MON}T10:00", "end": f"{MON}T11:00"}
        ).status_code
        == 404
    )
    assert logged.get(url, {"resource": "x", "start": "a", "end": "b"}).status_code == 400
    assert logged.get(url).status_code == 400


def test_pages_render(logged, cat):
    r = make(cat, "A")
    page = logged.get(reverse("calendar"))
    assert page.status_code == 200 and b"calendar-app" in page.content
    detail = logged.get(reverse("resource_detail", args=[r.pk]))
    assert b'data-resource-id="%d"' % r.pk in detail.content


def test_inactive_resource_detail_has_no_calendar(client, cat):
    admin = User.objects.create_user("ra", "ra@example.org", PW)
    admin.groups.set(Group.objects.filter(name=roles.RESOURCE_ADMIN))
    r = make(cat, "A")
    r.is_active = False
    r.save()
    client.force_login(admin)
    assert b"calendar-app" not in client.get(reverse("resource_detail", args=[r.pk])).content
