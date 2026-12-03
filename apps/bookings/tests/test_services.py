from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import roles
from apps.bookings import services
from apps.bookings.exceptions import BookingConflict, BookingError
from apps.bookings.models import Booking, ResourceBlock

from .conftest import DATA, MON, TUE, at, mkresource, mkuser

S = Booking.Status


def book(user, resource, s="10:00", e="11:00", day=MON, **kw):
    return services.create_booking(actor=user, resource=resource, start=at(day, s), end=at(day, e),
                                   data=kw.pop("data", DATA), **kw)  # fmt: skip


# --- creation ---------------------------------------------------------------------------------
def test_auto_resource_confirms_and_records_history(alice, room):
    b = book(alice, room)
    assert b.status == S.CONFIRMED and b.requester == alice and b.beneficiary is None
    assert (b.reserved_start_at, b.reserved_end_at) == (b.start_at, b.end_at)
    assert [h.to_status for h in b.history.all()] == ["CONFIRMED"]


def test_approval_resource_creates_pending_that_does_not_hold_slot(alice, bob, approval_room):
    a, b = book(alice, approval_room), book(bob, approval_room)  # same slot, both allowed
    assert a.status == b.status == S.PENDING


def test_pending_request_for_a_confirmed_slot_is_rejected(alice, bob, room):
    room.rule.approval_mode = "REQUIRED"
    room.rule.save()
    Booking.objects.create(resource=room, requester=bob, title="x", start_at=at(MON, "10:00"),
                           end_at=at(MON, "11:00"), reserved_start_at=at(MON, "10:00"),
                           reserved_end_at=at(MON, "11:00"), status=S.CONFIRMED)  # fmt: skip
    with pytest.raises(BookingConflict):
        book(alice, room)


@pytest.mark.parametrize("s,e", [("08:00", "09:30"), ("16:30", "17:30"), ("10:00", "10:00")])
def test_rule_violations_rejected(alice, room, s, e):
    with pytest.raises(BookingError):
        book(alice, room, s, e)
    assert not Booking.objects.exists()


def test_overlap_rejected_adjacent_allowed(alice, bob, room):
    book(alice, room, "10:00", "11:00")
    with pytest.raises(BookingConflict) as exc:
        book(bob, room, "10:30", "11:30")
    assert "no longer available" in exc.value.messages[0]
    book(bob, room, "11:00", "12:00")  # touching end/start is fine
    book(bob, room, "09:00", "10:00")
    other = mkresource("OTHER")
    book(bob, other, "10:00", "11:00")  # different resource, same time
    assert Booking.objects.count() == 4


def test_buffers_apply_to_both_sides(alice, bob):
    r = mkresource("BUF", buffer_before_minutes=15, buffer_after_minutes=30)
    first = book(alice, r, "10:00", "11:00")
    assert (first.reserved_start_at, first.reserved_end_at) == (at(MON, "09:45"), at(MON, "11:30"))
    with pytest.raises(BookingConflict):
        book(bob, r, "11:00", "12:00")  # inside first's after-buffer
    with pytest.raises(BookingConflict):
        book(bob, r, "11:30", "12:00")  # candidate's own before-buffer (11:15) hits 11:30? 11:15<11:30 yes
    book(bob, r, "11:45", "12:30")  # 11:45-15 = 11:30 == first.reserved_end → free
    with pytest.raises(BookingConflict):
        book(bob, r, "09:00", "09:30")  # its after-buffer reaches 10:00 → collides with 09:45 start


def test_inactive_resource_and_invisible_resource(alice, room):
    room.is_active = False
    room.save()
    with pytest.raises(BookingError):
        book(alice, room)


def test_max_active_bookings_per_user(alice, bob):
    r = mkresource("LIM", max_active_bookings_per_user=1)
    book(alice, r, "10:00", "11:00")
    with pytest.raises(BookingError) as e:
        book(alice, r, "12:00", "13:00")
    assert "maximum" in e.value.messages[0]
    book(bob, r, "12:00", "13:00")


def test_booking_on_behalf_requires_permission_rule_and_reason(alice, bob):
    r = mkresource("BEH", allow_booking_on_behalf=True)
    with pytest.raises(PermissionDenied):
        book(alice, r, beneficiary=bob, on_behalf_reason="why")  # alice lacks the permission
    assistant = mkuser("assistant", perms=["book_on_behalf"])
    with pytest.raises(BookingError):
        book(assistant, r, beneficiary=bob, on_behalf_reason=" ")
    b = book(assistant, r, beneficiary=bob, on_behalf_reason="Bob is travelling")
    assert b.requester == assistant and b.beneficiary == bob  # actor never overwritten
    no_rule = mkresource("NOBEH")
    with pytest.raises(PermissionDenied):
        book(assistant, no_rule, beneficiary=bob, on_behalf_reason="x")


def test_db_check_constraint_reserved_interval_must_cover_booking(alice, room):
    with pytest.raises(IntegrityError), transaction.atomic():
        Booking.objects.create(resource=room, requester=alice, title="x", start_at=at(MON, "10:00"),
                               end_at=at(MON, "11:00"), reserved_start_at=at(MON, "10:30"),
                               reserved_end_at=at(MON, "11:00"))  # fmt: skip


# --- update / reschedule ----------------------------------------------------------------------
def upd(user, booking, s, e, day=MON, **data):
    return services.update_booking(actor=user, booking=booking, start=at(day, s), end=at(day, e),
                                   data={**DATA, **data})  # fmt: skip


def test_owner_reschedules_into_free_slot_and_not_into_occupied(alice, bob, room):
    mine, theirs = book(alice, room, "10:00", "11:00"), book(bob, room, "13:00", "14:00")
    moved = upd(alice, mine, "11:00", "12:00", title="Renamed")
    assert moved.title == "Renamed" and moved.start_at == at(MON, "11:00")
    with pytest.raises(BookingConflict):
        upd(alice, moved, "13:30", "14:30")
    moved.refresh_from_db()
    assert moved.start_at == at(MON, "11:00")  # unchanged after the failed attempt
    assert theirs.status == S.CONFIRMED


def test_reschedule_may_overlap_own_old_slot(alice, room):
    b = book(alice, room, "10:00", "11:00")
    assert upd(alice, b, "10:30", "11:30").start_at == at(MON, "10:30")


def test_confirmed_reschedule_on_approval_resource_returns_to_pending(alice, bob, approval_room):
    b = Booking.objects.create(resource=approval_room, requester=alice, title="x", start_at=at(MON, "10:00"),
                               end_at=at(MON, "11:00"), reserved_start_at=at(MON, "10:00"),
                               reserved_end_at=at(MON, "11:00"), status=S.CONFIRMED)  # fmt: skip
    b = upd(alice, b, "14:00", "15:00")
    assert b.status == S.PENDING
    assert b.history.last().comment.startswith("Rescheduled")
    # the old slot is released
    approval_room.rule.approval_mode = "AUTO"
    approval_room.rule.save()
    assert book(bob, approval_room, "10:00", "11:00").status == S.CONFIRMED


def test_manager_reschedule_keeps_confirmed(alice, approval_room):
    b = Booking.objects.create(resource=approval_room, requester=alice, title="x", start_at=at(MON, "10:00"),
                               end_at=at(MON, "11:00"), reserved_start_at=at(MON, "10:00"),
                               reserved_end_at=at(MON, "11:00"), status=S.CONFIRMED)  # fmt: skip
    boss = mkuser("boss", roles.RESOURCE_ADMIN)
    assert upd(boss, b, "14:00", "15:00").status == S.CONFIRMED


def test_stranger_cannot_edit_or_cancel(alice, bob, room):
    b = book(alice, room)
    with pytest.raises(PermissionDenied):
        upd(bob, b, "12:00", "13:00")
    with pytest.raises(PermissionDenied):
        services.cancel_booking(actor=bob, booking=b)


def test_started_booking_cannot_be_edited_by_owner(alice, room):
    b = book(alice, room)
    started = timezone.now() - timedelta(minutes=5)
    Booking.objects.filter(pk=b.pk).update(start_at=started, reserved_start_at=started)
    b.refresh_from_db()
    with pytest.raises(BookingError):
        services.update_booking(
            actor=alice, booking=b, start=at(MON, "12:00"), end=at(MON, "13:00"), data=DATA
        )


# --- cancel -----------------------------------------------------------------------------------
def test_cancel_releases_slot_and_keeps_history(alice, bob, room):
    b = book(alice, room)
    services.cancel_booking(actor=alice, booking=b, reason="plans changed")
    b.refresh_from_db()
    assert b.status == S.CANCELLED and b.cancellation_reason == "plans changed"
    assert [h.to_status for h in b.history.all()] == ["CONFIRMED", "CANCELLED"]
    assert book(bob, room).status == S.CONFIRMED  # the slot is free again
    with pytest.raises(BookingError):
        services.cancel_booking(actor=alice, booking=b)  # terminal


def test_cancellation_cutoff_for_owner_but_not_manager(alice, bob):
    r = mkresource("CUT", cancellation_cutoff_minutes=60 * 24 * 365 * 10)  # always too late
    b = book(alice, r)
    with pytest.raises(BookingError):
        services.cancel_booking(actor=alice, booking=b)
    boss = mkuser("boss", roles.RESOURCE_ADMIN)
    services.cancel_booking(actor=boss, booking=b, reason="override")
    b.refresh_from_db()
    assert b.status == S.CANCELLED


def test_manager_must_give_reason_and_coordinator_scope(alice, room):
    b = book(alice, room)
    coord = mkuser("coord", roles.COORDINATOR)
    with pytest.raises(PermissionDenied):
        services.cancel_booking(actor=coord, booking=b, reason="x")  # not assigned
    room.coordinator_links.create(user=coord)
    with pytest.raises(BookingError):
        services.cancel_booking(actor=coord, booking=b)
    services.cancel_booking(actor=coord, booking=b, reason="room needed")
    b.refresh_from_db()
    assert b.status == S.CANCELLED


def test_complete_past_bookings(alice, room):
    b = book(alice, room)
    assert services.complete_past_bookings(now=at(MON, "12:00")) == 1
    b.refresh_from_db()
    assert b.status == S.COMPLETED
    assert services.complete_past_bookings(now=at(MON, "12:00")) == 0


def test_transition_map_blocks_illegal_changes(alice, room):
    b = book(alice, room)
    with pytest.raises(BookingError):
        services._transition(b, S.REJECTED, alice)  # confirmed → rejected is not allowed


# --- blocks -----------------------------------------------------------------------------------
@pytest.fixture
def admin(db):
    return mkuser("radmin", roles.RESOURCE_ADMIN)


def block(actor, resource, s="10:00", e="12:00", day=MON, **kw):
    return services.create_resource_block(actor=actor, resource=resource, start=at(day, s), end=at(day, e),
                                          reason=kw.pop("reason", "Repairs"),
                                          block_type=kw.pop("block_type", "MAINTENANCE"), **kw)  # fmt: skip


def test_block_prevents_bookings_but_not_adjacent(alice, room, admin):
    block(admin, room)
    with pytest.raises(BookingConflict) as e:
        book(alice, room, "11:00", "12:30")
    assert e.value.blocks
    book(alice, room, "12:00", "13:00")
    book(alice, room, "09:00", "10:00")


def test_block_over_confirmed_booking_needs_explicit_resolution(alice, room, admin):
    b = book(alice, room, "10:00", "11:00")
    with pytest.raises(BookingConflict) as e:
        block(admin, room)
    assert e.value.bookings == [b] and not ResourceBlock.objects.exists()
    b.refresh_from_db()
    assert b.status == S.CONFIRMED  # nothing silently invalidated
    block(admin, room, cancel_conflicting_bookings=True)
    b.refresh_from_db()
    assert b.status == S.CANCELLED and "Repairs" in b.cancellation_reason
    assert ResourceBlock.objects.count() == 1


def test_block_respects_booking_buffers(alice, admin):
    r = mkresource("BB", buffer_after_minutes=30)
    book(alice, r, "10:00", "11:00")  # reserved until 11:30
    with pytest.raises(BookingConflict):
        block(admin, r, "11:15", "12:00")


def test_overlapping_blocks_rejected(room, admin):
    block(admin, room)
    with pytest.raises(BookingConflict):
        block(admin, room, "11:00", "13:00")
    block(admin, room, "12:00", "13:00")


def test_removing_block_frees_slot(alice, room, admin):
    bl = block(admin, room)
    services.deactivate_resource_block(actor=admin, block=bl)
    assert book(alice, room, "10:00", "11:00").status == S.CONFIRMED


def test_block_permissions_and_validation(alice, room, admin):
    with pytest.raises(PermissionDenied):
        block(alice, room)
    coord = mkuser("coord", roles.COORDINATOR)
    with pytest.raises(PermissionDenied):
        block(coord, room)  # role alone is not enough
    room.coordinator_links.create(user=coord)
    assert block(coord, room).created_by == coord
    with pytest.raises(BookingError):
        block(admin, room, "12:00", "11:00", day=TUE)
    with pytest.raises(BookingError):
        block(admin, room, "10:00", "11:00", day=TUE, reason=" ")


# --- multi-day bookings and 24-hour resources -------------------------------------------------
def test_series_books_every_open_day_and_skips_closed(db):
    from datetime import date

    from apps.bookings.models import Booking

    user, res = mkuser("ser"), mkresource("SER")  # open Mon-Fri 09:00-17:00 by default
    made = services.create_booking_series(
        actor=user, resource=res, first_day=date(2030, 1, 7), last_day=date(2030, 1, 13),
        start_time=at(MON, "10:00").time(), end_time=at(MON, "11:00").time(), data=DATA,
    )  # fmt: skip
    assert len(made) == 5 and len({b.series for b in made}) == 1  # Sat/Sun skipped
    assert Booking.objects.filter(series=made[0].series).count() == 5


def test_series_is_all_or_nothing(db):
    from datetime import date

    from apps.bookings.models import Booking

    user, other, res = mkuser("a"), mkuser("b"), mkresource("SER2")
    services.create_booking(actor=other, resource=res, start=at("2030-01-09", "10:00"),
                            end=at("2030-01-09", "11:00"), data=DATA)  # fmt: skip
    with pytest.raises(BookingError):
        services.create_booking_series(
            actor=user, resource=res, first_day=date(2030, 1, 7), last_day=date(2030, 1, 11),
            start_time=at(MON, "10:00").time(), end_time=at(MON, "11:00").time(), data=DATA,
        )  # fmt: skip
    assert Booking.objects.filter(requester=user).count() == 0


def test_whole_day_series_on_24_hour_resource(db):
    from datetime import date, time

    from apps.resources.models import ResourceSchedule

    user, res = mkuser("wd"), mkresource("WD")
    res.schedules.all().delete()
    for wd in range(7):
        ResourceSchedule.objects.create(
            resource=res, weekday=wd, opens_at=time(0), closes_at=time(23, 59, 59)
        )
    made = services.create_booking_series(
        actor=user, resource=res, first_day=date(2030, 1, 7), last_day=date(2030, 1, 9),
        data=DATA, whole_day=True,
    )  # fmt: skip
    assert len(made) == 3
    assert made[0].end_at - made[0].start_at == timedelta(hours=24)
