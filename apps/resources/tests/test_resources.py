import io
from datetime import date, time

import pytest
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.accounts import roles
from apps.accounts.models import User
from apps.resources import services
from apps.resources.models import (
    Resource,
    ResourceBookingRule,
    ResourceCategory,
    ResourceFeature,
    ResourceSchedule,
)

PW = "S3cure-pass-phrase!"


def user(name, *groups):
    u = User.objects.create_user(name, f"{name}@example.org", PW)
    u.groups.set(Group.objects.filter(name__in=groups))
    return u


@pytest.fixture
def admin(db):
    return user("radmin", roles.RESOURCE_ADMIN)


@pytest.fixture
def cat(db):
    return ResourceCategory.objects.create(name="Rooms", slug="rooms", icon="door-open")


def make_resource(cat, code="R1", **kw):
    r = Resource.objects.create(name=kw.pop("name", code), code=code, category=cat, **kw)
    ResourceBookingRule.objects.create(resource=r)
    return r


def resource_payload(cat, **over):
    d = {
        "name": "Hall A",
        "code": "hall-a",
        "category": cat.pk,
        "booking_mode": "TIME",
        "description": "",
        "location_name": "",
        "building": "Main",
        "floor": "",
        "room_number": "",
        "capacity": "50",
        "attributes": "Seating: Theatre",
        "display_order": 0,
        "is_active": "on",
    }
    d.update(over)
    return d


def png(size=(10, 10), fmt="PNG", name="a.png"):
    buf = io.BytesIO()
    Image.new("RGB", size).save(buf, fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


# --- categories & features ---------------------------------------------------------------
def test_admin_creates_category_with_generated_slug(client, admin):
    client.force_login(admin)
    r = client.post(
        reverse("category_create"),
        {"name": "Guest House", "slug": "", "icon": "bed", "display_order": 1, "is_active": "on"},
    )
    assert r.status_code == 302
    assert ResourceCategory.objects.get(name="Guest House").slug == "guest-house"


def test_category_icon_validated(client, admin):
    client.force_login(admin)
    r = client.post(reverse("category_create"), {"name": "X", "icon": "<script>", "display_order": 0})
    assert r.status_code == 200 and not ResourceCategory.objects.filter(name="X").exists()


def test_feature_crud(client, admin):
    client.force_login(admin)
    client.post(reverse("feature_create"), {"name": "Projector", "is_active": "on"})
    f = ResourceFeature.objects.get(name="Projector")
    client.post(reverse("feature_edit", args=[f.pk]), {"name": "Projector"})
    f.refresh_from_db()
    assert not f.is_active


def test_normal_user_cannot_manage_catalog(client, db, cat):
    client.force_login(user("plain", roles.NORMAL_USER))
    for url in (
        reverse("category_list"),
        reverse("category_create"),
        reverse("feature_list"),
        reverse("resource_create"),
    ):
        assert client.get(url).status_code == 403
    assert client.post(reverse("category_edit", args=[cat.pk]), {"name": "Hacked"}).status_code == 403
    cat.refresh_from_db()
    assert cat.name == "Rooms"


# --- resource creation ---------------------------------------------------------------------
def test_create_resource_seeds_rule_hours_and_coordinator(client, admin, cat):
    feat = ResourceFeature.objects.create(name="Projector")
    coord = user("coord", roles.COORDINATOR)
    client.force_login(admin)
    r = client.post(
        reverse("resource_create"),
        resource_payload(cat, features=[feat.pk], coordinator_users=[coord.pk]),
    )
    assert r.status_code == 302
    res = Resource.objects.get(code="HALL-A")
    assert res.created_by == admin and res.attributes == {"Seating": "Theatre"}
    assert list(res.features.all()) == [feat] and list(res.coordinators.all()) == [coord]
    assert res.rule.approval_mode == "REQUIRED"
    assert res.schedules.count() == 5


def test_new_resource_requires_active_category(client, admin, cat):
    cat.is_active = False
    cat.save()
    client.force_login(admin)
    r = client.post(reverse("resource_create"), resource_payload(cat))
    assert r.status_code == 200 and not Resource.objects.exists()


def test_existing_resource_keeps_deactivated_category(client, admin, cat):
    res = make_resource(cat)
    cat.is_active = False
    cat.save()
    client.force_login(admin)
    r = client.post(reverse("resource_edit", args=[res.pk]), resource_payload(cat, code="R1", name="New"))
    assert r.status_code == 302
    res.refresh_from_db()
    assert res.name == "New" and res.category == cat


def test_duplicate_code_rejected(client, admin, cat):
    make_resource(cat, code="HALL-A")
    client.force_login(admin)
    r = client.post(reverse("resource_create"), resource_payload(cat))
    assert r.status_code == 200 and Resource.objects.count() == 1


def test_booking_mode_cannot_change_after_creation(client, admin, cat):
    res = make_resource(cat, code="R1")
    client.force_login(admin)
    client.post(
        reverse("resource_edit", args=[res.pk]),
        resource_payload(cat, code="R1", booking_mode="DATE"),
    )
    res.refresh_from_db()
    assert res.booking_mode == "TIME"


def test_bad_attribute_line_rejected(client, admin, cat):
    client.force_login(admin)
    r = client.post(reverse("resource_create"), resource_payload(cat, attributes="no colon here"))
    assert r.status_code == 200 and not Resource.objects.exists()


def test_image_upload_validation(client, admin, cat, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    client.force_login(admin)
    ok = client.post(reverse("resource_create"), resource_payload(cat, image=png()))
    assert ok.status_code == 302
    stored = Resource.objects.get().image.name
    assert stored.startswith("resources/") and not stored.endswith("/a.png")  # filename not trusted
    assert len(stored.rsplit("/", 1)[1].split(".")[0]) == 32  # random uuid name
    bad = SimpleUploadedFile("evil.png", b"<?php echo 1;", content_type="image/png")
    r = client.post(reverse("resource_create"), resource_payload(cat, code="X2", image=bad))
    assert r.status_code == 200 and Resource.objects.count() == 1
    gif = png(fmt="GIF", name="a.gif")
    r = client.post(reverse("resource_create"), resource_payload(cat, code="X3", image=gif))
    assert r.status_code == 200 and Resource.objects.count() == 1


# --- directory & visibility ----------------------------------------------------------------
def test_directory_hides_inactive_from_normal_users(client, cat):
    make_resource(cat, "A1", name="Open Hall")
    make_resource(cat, "A2", name="Closed Hall", is_active=False)
    client.force_login(user("plain", roles.NORMAL_USER))
    html = client.get(reverse("resource_directory")).content.decode()
    assert "Open Hall" in html and "Closed Hall" not in html


def test_inactive_detail_is_404_for_normal_user_but_visible_to_admin(client, admin, cat):
    res = make_resource(cat, "A2", is_active=False)
    client.force_login(user("plain"))
    assert client.get(reverse("resource_detail", args=[res.pk])).status_code == 404
    client.force_login(admin)
    assert client.get(reverse("resource_detail", args=[res.pk])).status_code == 200


def test_directory_search_filters_sort_and_partial(client, cat):
    other = ResourceCategory.objects.create(name="Vehicles", slug="vehicles")
    make_resource(cat, "A1", name="Main Auditorium", capacity=200, building="Block A")
    make_resource(cat, "A2", name="Seminar Room", capacity=20, building="Block B")
    make_resource(other, "V1", name="Van", building="Garage")
    client.force_login(user("plain"))

    def names(**p):
        return [r.name for r in client.get(reverse("resource_directory"), p).context["page"]]

    assert names(q="audit") == ["Main Auditorium"]
    assert names(category=other.pk) == ["Van"]
    assert names(capacity=100) == ["Main Auditorium"]
    assert names(location="block b") == ["Seminar Room"]
    assert names(sort="name") == ["Main Auditorium", "Seminar Room", "Van"]
    r = client.get(reverse("resource_directory"), {"q": "van"}, HTTP_HX_REQUEST="true")
    assert b"<html" not in r.content and b"Van" in r.content


def test_new_resource_appears_without_code_changes(client, admin, cat):
    client.force_login(admin)
    client.post(reverse("resource_create"), resource_payload(cat, name="Brand New Thing"))
    client.force_login(user("plain"))
    assert b"Brand New Thing" in client.get(reverse("resource_directory")).content


def test_status_filter_ignored_for_non_managers(client, cat):
    make_resource(cat, "A2", name="Closed Hall", is_active=False)
    client.force_login(user("plain"))
    assert b"Closed Hall" not in client.get(reverse("resource_directory"), {"status": "all"}).content


# --- coordinators: object-level permissions ------------------------------------------------
def test_coordinator_manages_only_assigned_resource(client, cat):
    mine, theirs = make_resource(cat, "M1"), make_resource(cat, "T1")
    coord = user("coord", roles.COORDINATOR)
    mine.coordinator_links.create(user=coord)
    client.force_login(coord)
    assert client.get(reverse("resource_schedule", args=[mine.pk])).status_code == 200
    assert client.get(reverse("resource_rules", args=[mine.pk])).status_code == 200
    assert client.get(reverse("resource_schedule", args=[theirs.pk])).status_code == 403
    assert client.get(reverse("resource_rules", args=[theirs.pk])).status_code == 403
    assert client.get(reverse("resource_edit", args=[mine.pk])).status_code == 403  # identity is admin-only
    r = client.post(
        reverse("resource_rules", args=[mine.pk]),
        {
            "approval_mode": "AUTO",
            "minimum_notice_minutes": 0,
            "buffer_before_minutes": 0,
            "buffer_after_minutes": 0,
            "calendar_visibility": "BASIC",
        },
    )
    assert r.status_code == 302
    mine.rule.refresh_from_db()
    assert mine.rule.approval_mode == "AUTO"


def test_coordinator_role_alone_grants_nothing(client, cat):
    res = make_resource(cat)
    client.force_login(user("coord", roles.COORDINATOR))  # not assigned
    assert client.get(reverse("resource_schedule", args=[res.pk])).status_code == 403


def test_assignment_without_role_permission_grants_nothing(client, cat):
    res = make_resource(cat)
    u = user("assigned_only", roles.NORMAL_USER)
    res.coordinator_links.create(user=u)
    client.force_login(u)
    assert client.get(reverse("resource_schedule", args=[res.pk])).status_code == 403


# --- schedule & rules validation -----------------------------------------------------------
def sched_post(res, rows):
    data = {
        "schedules-TOTAL_FORMS": len(rows),
        "schedules-INITIAL_FORMS": 0,
        "schedules-MIN_NUM_FORMS": 0,
        "schedules-MAX_NUM_FORMS": 1000,
    }
    for i, (wd, o, c) in enumerate(rows):
        data |= {
            f"schedules-{i}-weekday": wd,
            f"schedules-{i}-opens_at": o,
            f"schedules-{i}-closes_at": c,
        }
    return data


def test_schedule_split_hours_ok_and_overlap_rejected(client, admin, cat):
    res = make_resource(cat)
    client.force_login(admin)
    url = reverse("resource_schedule", args=[res.pk])
    assert (
        client.post(url, sched_post(res, [(0, "09:00", "12:00"), (0, "13:00", "17:00")])).status_code == 302
    )
    assert res.schedules.count() == 2
    bad = client.post(url, sched_post(res, [(1, "09:00", "12:00"), (1, "11:00", "13:00")]))
    assert bad.status_code == 200 and b"Overlapping" in bad.content
    bad = client.post(url, sched_post(res, [(1, "12:00", "09:00")]))
    assert bad.status_code == 200 and res.schedules.count() == 2


def test_operating_hours_for_respects_weekday_and_validity(cat):
    res = make_resource(cat)
    ResourceSchedule.objects.create(resource=res, weekday=0, opens_at=time(9), closes_at=time(17))
    ResourceSchedule.objects.create(
        resource=res, weekday=0, opens_at=time(18), closes_at=time(20), valid_from=date(2030, 1, 1)
    )
    monday = date(2029, 12, 31)  # a Monday
    assert monday.weekday() == 0
    assert services.operating_hours_for(res, monday) == [(time(9), time(17))]
    assert len(services.operating_hours_for(res, date(2030, 1, 7))) == 2
    assert services.operating_hours_for(res, date(2030, 1, 6)) == []  # Sunday: closed


def test_rule_validation(client, admin, cat):
    res = make_resource(cat)
    client.force_login(admin)
    r = client.post(
        reverse("resource_rules", args=[res.pk]),
        {
            "approval_mode": "AUTO",
            "minimum_duration_minutes": 120,
            "maximum_duration_minutes": 60,
            "minimum_notice_minutes": 0,
            "buffer_before_minutes": 0,
            "buffer_after_minutes": 0,
            "calendar_visibility": "BASIC",
        },
    )
    assert r.status_code == 200 and b"Minimum duration" in r.content
    r = client.post(
        reverse("resource_rules", args=[res.pk]),
        {
            "approval_mode": "AUTO",
            "minimum_notice_minutes": -5,
            "buffer_before_minutes": 0,
            "buffer_after_minutes": 0,
            "calendar_visibility": "BASIC",
        },
    )
    assert r.status_code == 200


def test_anonymous_redirected(client, cat):
    res = make_resource(cat)
    for url in (reverse("resource_directory"), reverse("resource_detail", args=[res.pk])):
        assert client.get(url).status_code == 302


def test_roles_grant_resource_perms(db):
    ra = Group.objects.get(name=roles.RESOURCE_ADMIN)
    assert ra.permissions.filter(codename="manage_resource").exists()
    co = Group.objects.get(name=roles.COORDINATOR)
    assert co.permissions.filter(codename="manage_resource_schedule").exists()
    assert not co.permissions.filter(codename="manage_resource").exists()


# --- audit of configuration changes ---------------------------------------------------------
def test_resource_changes_are_audited(client, admin, cat):
    from apps.audit.models import AuditLog

    coord = user("coord", roles.COORDINATOR)
    client.force_login(admin)
    client.post(reverse("resource_create"), resource_payload(cat))
    res = Resource.objects.get()
    assert AuditLog.objects.filter(action="resource.created", object_id=str(res.pk), actor=admin).exists()
    # edit: name + coordinator + deactivation
    p = resource_payload(cat, name="Renamed", coordinator_users=[coord.pk])
    p.pop("is_active")
    client.post(reverse("resource_edit", args=[res.pk]), p)
    e = AuditLog.objects.get(action="resource.deactivated")
    assert e.before_data["name"] == "Hall A" and e.after_data["name"] == "Renamed"
    assert e.before_data["is_active"] is True and e.after_data["is_active"] is False
    assert AuditLog.objects.get(action="resource.coordinators_changed").after_data == {"user_ids": [coord.pk]}


def test_unchanged_save_writes_no_audit_noise(client, admin, cat):
    from apps.audit.models import AuditLog

    res = make_resource(cat, "R9", name="Same")
    client.force_login(admin)
    client.post(reverse("resource_edit", args=[res.pk]), resource_payload(cat, code="R9", name="Same",
                building="", attributes="", capacity="", display_order=0))  # fmt: skip
    assert not AuditLog.objects.filter(action__startswith="resource.updated").exists()


def test_rules_and_schedule_changes_are_audited(client, admin, cat):
    from apps.audit.models import AuditLog

    res = make_resource(cat)
    client.force_login(admin)
    client.post(reverse("resource_rules", args=[res.pk]), {"approval_mode": "AUTO", "minimum_notice_minutes": 30,
                "buffer_before_minutes": 0, "buffer_after_minutes": 10, "calendar_visibility": "FULL"})  # fmt: skip
    e = AuditLog.objects.get(action="resource.rules_changed")
    assert e.before_data["approval_mode"] == "REQUIRED" and e.after_data["approval_mode"] == "AUTO"
    assert e.after_data["buffer_after_minutes"] == 10 and e.actor == admin
    client.post(reverse("resource_schedule", args=[res.pk]), sched_post(res, [(0, "08:00", "12:00")]))
    e = AuditLog.objects.get(action="resource.schedule_changed")
    assert e.before_data["hours"] == [] and e.after_data["hours"] == ["Monday 08:00-12:00"]


def test_schedule_form_open_24_hours():
    from datetime import time

    from apps.resources.forms import ScheduleForm

    f = ScheduleForm({"weekday": 2, "all_day": "on"})
    assert f.is_valid(), f.errors
    assert f.cleaned_data["opens_at"] == time(0) and f.cleaned_data["closes_at"] == time(23, 59, 59)
    assert not ScheduleForm({"weekday": 2, "opens_at": "09:00"}).is_valid()  # closing time missing
