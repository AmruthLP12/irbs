import pytest
from django.urls import reverse

from apps.accounts import roles
from apps.bookings import services
from apps.bookings.models import Booking, ResourceBlock

from .conftest import DATA, MON, at, mkresource, mkuser

S = Booking.Status


def post_data(room, **over):
    d = {"resource": room.pk, "start": f"{MON}T10:00", "end": f"{MON}T11:00", "title": "Seminar",
         "purpose": "Talk", "participant_count": "", "department": "", "contact_name": "",
         "contact_email": "", "notes": ""}  # fmt: skip
    d.update(over)
    return d


def make_booking(user, room, s="10:00", e="11:00"):
    return services.create_booking(actor=user, resource=room, start=at(MON, s), end=at(MON, e), data=DATA)


def test_create_via_form_confirms_on_auto_resource(client, alice, room):
    client.force_login(alice)
    r = client.post(reverse("booking_create"), post_data(room))
    b = Booking.objects.get()
    assert r.status_code == 302 and r.url == reverse("booking_detail", args=[b.reference])
    assert b.status == S.CONFIRMED and b.requester == alice


def test_form_cannot_set_status_or_reserved_interval(client, alice, approval_room):
    client.force_login(alice)
    client.post(reverse("booking_create"), post_data(approval_room, status="CONFIRMED",
                reserved_start_at="2000-01-01T00:00", requester=1))  # fmt: skip
    b = Booking.objects.get()
    assert b.status == S.PENDING and b.reserved_start_at == b.start_at and b.requester == alice


def test_form_shows_conflict_message_and_keeps_input(client, alice, bob, room):
    make_booking(bob, room)
    client.force_login(alice)
    r = client.post(reverse("booking_create"), post_data(room, title="Mine"))
    assert r.status_code == 200 and b"no longer available" in r.content and b"Mine" in r.content
    assert Booking.objects.count() == 1


def test_form_shows_rule_violation(client, alice, room):
    client.force_login(alice)
    r = client.post(reverse("booking_create"), post_data(room, start=f"{MON}T05:00", end=f"{MON}T06:00"))
    assert r.status_code == 200 and b"operating hours" in r.content


def test_capacity_validated(client, alice, room):
    room.capacity = 10
    room.save()
    client.force_login(alice)
    r = client.post(reverse("booking_create"), post_data(room, participant_count="50"))
    assert r.status_code == 200 and not Booking.objects.exists()


def test_prefill_from_calendar_link(client, alice, room):
    client.force_login(alice)
    r = client.get(reverse("booking_create"), {"resource": room.pk, "start": f"{MON}T10:00:00+05:30",
                                               "end": f"{MON}T11:00:00+05:30"})  # fmt: skip
    html = r.content.decode()
    assert f'value="{MON}T10:00"' in html and f'value="{MON}T11:00"' in html and "ROOM" in html


def test_on_behalf_fields_hidden_without_permission(client, alice, bob, room):
    room.rule.allow_booking_on_behalf = True
    room.rule.save()
    client.force_login(alice)
    assert b"beneficiary" not in client.get(reverse("booking_create")).content
    client.post(reverse("booking_create"), post_data(room, beneficiary=bob.pk, on_behalf_reason="x"))
    assert Booking.objects.get().beneficiary is None  # silently ignored: field was never accepted


def test_booking_detail_is_not_an_idor(client, alice, bob, room):
    b = make_booking(alice, room)
    url = reverse("booking_detail", args=[b.reference])
    client.force_login(bob)
    assert client.get(url).status_code == 403
    assert client.get(reverse("booking_edit", args=[b.reference])).status_code == 403
    assert client.post(reverse("booking_cancel", args=[b.reference])).status_code == 403
    b.refresh_from_db()
    assert b.status == S.CONFIRMED
    client.force_login(alice)
    assert client.get(url).status_code == 200
    anon = client.__class__()
    assert anon.get(url).status_code == 302


def test_coordinator_and_admin_can_view_but_unassigned_coordinator_cannot(client, alice, room):
    b = make_booking(alice, room)
    url = reverse("booking_detail", args=[b.reference])
    coord = mkuser("coord", roles.COORDINATOR)
    client.force_login(coord)
    assert client.get(url).status_code == 403
    room.coordinator_links.create(user=coord)
    assert client.get(url).status_code == 200
    client.force_login(mkuser("radmin", roles.RESOURCE_ADMIN))
    assert client.get(url).status_code == 200


def test_cancel_via_view(client, alice, room):
    b = make_booking(alice, room)
    client.force_login(alice)
    r = client.post(reverse("booking_cancel", args=[b.reference]), {"reason": "no longer needed"})
    assert r.status_code == 302
    b.refresh_from_db()
    assert b.status == S.CANCELLED
    assert client.get(reverse("booking_cancel", args=[b.reference])).status_code == 405


def test_edit_via_view_reschedules(client, alice, room):
    b = make_booking(alice, room)
    client.force_login(alice)
    r = client.post(reverse("booking_edit", args=[b.reference]),
                    post_data(room, start=f"{MON}T13:00", end=f"{MON}T14:00", title="Moved"))  # fmt: skip
    assert r.status_code == 302
    b.refresh_from_db()
    assert b.title == "Moved" and b.start_at == at(MON, "13:00")


def test_edit_cannot_switch_resource(client, alice, room):
    other = mkresource("OTHER")
    b = make_booking(alice, room)
    client.force_login(alice)
    client.post(reverse("booking_edit", args=[b.reference]), post_data(other))
    b.refresh_from_db()
    assert b.resource == room


def test_my_bookings_tabs_only_show_own(client, alice, bob, room):
    make_booking(alice, room, "10:00", "11:00")
    make_booking(bob, room, "12:00", "13:00")
    client.force_login(alice)
    r = client.get(reverse("my_bookings"), {"tab": "upcoming"})
    assert [b.requester for b in r.context["page"]] == [alice]
    assert client.get(reverse("my_bookings"), {"tab": "bogus"}).status_code == 200


# --- blocks UI --------------------------------------------------------------------------------
def test_blocks_page_permissions(client, alice, room):
    client.force_login(alice)
    assert client.get(reverse("resource_blocks", args=[room.pk])).status_code == 403
    client.force_login(mkuser("radmin", roles.RESOURCE_ADMIN))
    assert client.get(reverse("resource_blocks", args=[room.pk])).status_code == 200


def test_block_with_conflict_requires_confirmation_checkbox(client, alice, room):
    b = make_booking(alice, room)
    client.force_login(mkuser("radmin", roles.RESOURCE_ADMIN))
    url = reverse("resource_blocks", args=[room.pk])
    data = {
        "block_type": "MAINTENANCE",
        "start": f"{MON}T09:30",
        "end": f"{MON}T12:00",
        "reason": "Paint",
    }
    r = client.post(url, data)
    assert (
        r.status_code == 200
        and b"Confirmed bookings affected" in r.content
        and not ResourceBlock.objects.exists()
    )
    r = client.post(url, data | {"cancel_conflicting": "on"})
    assert r.status_code == 302 and ResourceBlock.objects.count() == 1
    b.refresh_from_db()
    assert b.status == S.CANCELLED


def test_remove_block_requires_post_and_permission(client, alice, room):
    admin = mkuser("radmin", roles.RESOURCE_ADMIN)
    bl = services.create_resource_block(actor=admin, resource=room, start=at(MON, "10:00"),
                                        end=at(MON, "11:00"), reason="x", block_type="OTHER")  # fmt: skip
    url = reverse("block_remove", args=[bl.pk])
    client.force_login(alice)
    assert client.post(url).status_code == 403
    client.force_login(admin)
    assert client.get(url).status_code == 405
    assert client.post(url).status_code == 302
    bl.refresh_from_db()
    assert not bl.is_active


# --- calendar privacy -------------------------------------------------------------------------
def events(client, room):
    r = client.get(reverse("calendar_events"), {"start": f"{MON}T00:00:00+05:30",
                                                "end": f"{MON}T23:59:59+05:30", "resources": room.pk})  # fmt: skip
    assert r.status_code == 200
    return [e for e in r.json() if e["id"].startswith(("booking", "block"))]


def test_availability_only_hides_everything(client, alice, bob, room):
    room.rule.calendar_visibility = "AVAILABILITY"
    room.rule.save()
    make_booking(alice, room)
    client.force_login(bob)
    (e,) = events(client, room)
    assert e["title"] == "Booked" and e["extendedProps"] == {
        "kind": "booking",
        "status": "Confirmed",
    }
    assert "Team meeting" not in client.get(reverse("calendar_events"), {
        "start": f"{MON}T00:00:00+05:30", "end": f"{MON}T23:59:59+05:30"}).content.decode()  # fmt: skip


def test_basic_shows_title_not_purpose_or_requester(client, alice, bob, room):
    room.rule.calendar_visibility = "BASIC"
    room.rule.save()
    make_booking(alice, room)
    client.force_login(bob)
    (e,) = events(client, room)
    assert (
        e["title"] == "Team meeting"
        and "purpose" not in e["extendedProps"]
        and "url" not in e["extendedProps"]
    )


def test_full_visibility_for_everyone_but_no_link(client, alice, bob, room):
    room.rule.calendar_visibility = "FULL"
    room.rule.save()
    make_booking(alice, room)
    client.force_login(bob)
    (e,) = events(client, room)
    assert e["extendedProps"]["purpose"] == "Weekly sync" and "url" not in e["extendedProps"]


def test_owner_and_managers_see_everything_including_pending(client, alice, bob, approval_room):
    approval_room.rule.calendar_visibility = "AVAILABILITY"
    approval_room.rule.save()
    make_booking(alice, approval_room)  # pending
    client.force_login(bob)
    assert events(client, approval_room) == []  # pending is invisible to others
    client.force_login(alice)
    (e,) = events(client, approval_room)
    assert e["title"] == "Pending: Team meeting" and e["extendedProps"]["url"].startswith("/bookings/")
    client.force_login(mkuser("radmin", roles.RESOURCE_ADMIN))
    assert len(events(client, approval_room)) == 1
    coord = mkuser("coord", roles.COORDINATOR)
    client.force_login(coord)
    assert events(client, approval_room) == []
    approval_room.coordinator_links.create(user=coord)
    assert len(events(client, approval_room)) == 1


def test_cancelled_bookings_do_not_appear(client, alice, bob, room):
    b = make_booking(alice, room)
    services.cancel_booking(actor=alice, booking=b)
    client.force_login(alice)
    assert events(client, room) == []


def test_block_events_hide_reason_from_non_managers(client, alice, room):
    admin = mkuser("radmin", roles.RESOURCE_ADMIN)
    services.create_resource_block(actor=admin, resource=room, start=at(MON, "10:00"), end=at(MON, "11:00"),
                                   reason="Secret reason", block_type="MAINTENANCE")  # fmt: skip
    client.force_login(alice)
    (e,) = events(client, room)
    assert e["title"] == "Unavailable: Maintenance" and "reason" not in e["extendedProps"]
    client.force_login(admin)
    assert events(client, room)[0]["extendedProps"]["reason"] == "Secret reason"


def test_roles_grant_booking_permissions(db):
    from django.contrib.auth.models import Group

    assert (
        Group.objects.get(name=roles.RESOURCE_ADMIN)
        .permissions.filter(codename="manage_any_booking")
        .exists()
    )
    co = Group.objects.get(name=roles.COORDINATOR).permissions
    assert (
        co.filter(codename="manage_resource_blocks").exists()
        and not co.filter(codename="manage_any_booking").exists()
    )


@pytest.mark.parametrize("name", ["my_bookings", "booking_create"])
def test_pages_require_login(client, name):
    assert client.get(reverse(name)).status_code == 302
