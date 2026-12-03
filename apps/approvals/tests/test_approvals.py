import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.accounts import roles
from apps.approvals import services as approvals
from apps.approvals.models import BookingApproval
from apps.audit.models import AuditLog
from apps.bookings import services as bookings
from apps.bookings.exceptions import BookingConflict, BookingError
from apps.bookings.models import Booking
from apps.bookings.tests.conftest import DATA, MON, at, mkresource, mkuser

from .conftest import pending

S = Booking.Status


# --- authority ---------------------------------------------------------------------------------
def test_assigned_coordinator_can_approve(room, requester, coord):
    b = approvals.approve_booking(actor=coord, booking=pending(requester, room), comment="OK")
    assert b.status == S.CONFIRMED
    (a,) = BookingApproval.objects.all()
    assert (a.approver, a.decision, a.comment, a.stage) == (coord, "APPROVED", "OK", 1)
    assert [h.to_status for h in b.history.all()] == ["PENDING", "CONFIRMED"]
    assert b.history.last().actor == coord


def test_global_manager_can_approve_any_resource(room, requester, admin):
    assert approvals.approve_booking(actor=admin, booking=pending(requester, room)).status == S.CONFIRMED


def test_unassigned_coordinator_cannot(room, requester):
    other = mkuser("other", roles.COORDINATOR)
    b = pending(requester, room)
    with pytest.raises(PermissionDenied):
        approvals.approve_booking(actor=other, booking=b)
    with pytest.raises(PermissionDenied):
        approvals.reject_booking(actor=other, booking=b, reason="no")
    b.refresh_from_db()
    assert b.status == S.PENDING and not BookingApproval.objects.exists()


def test_assignment_without_permission_cannot(room, requester):
    nobody = mkuser("nobody", roles.NORMAL_USER)
    room.coordinator_links.create(user=nobody)
    with pytest.raises(PermissionDenied):
        approvals.approve_booking(actor=nobody, booking=pending(requester, room))


def test_normal_user_and_requester_cannot_approve(room, requester):
    b = pending(requester, room)
    with pytest.raises(PermissionDenied):
        approvals.approve_booking(actor=requester, booking=b)


def test_nobody_approves_their_own_request_even_admins(room, admin, coord):
    mine = pending(admin, room)
    with pytest.raises(PermissionDenied):
        approvals.approve_booking(actor=admin, booking=mine)
    coords_own = pending(coord, room, "12:00", "13:00")
    with pytest.raises(PermissionDenied):
        approvals.approve_booking(actor=coord, booking=coords_own)


def test_cannot_approve_request_made_for_you(room, admin, coord):
    assistant = mkuser("assistant", perms=["book_on_behalf"])
    room.rule.allow_booking_on_behalf = True
    room.rule.save()
    b = bookings.create_booking(actor=assistant, resource=room, start=at(MON, "10:00"), end=at(MON, "11:00"),
                                data=DATA, beneficiary=coord, on_behalf_reason="travelling")  # fmt: skip
    with pytest.raises(PermissionDenied):
        approvals.approve_booking(actor=coord, booking=b)


# --- reject ------------------------------------------------------------------------------------
def test_reject_requires_reason_and_records_it(room, requester, coord):
    b = pending(requester, room)
    with pytest.raises(BookingError):
        approvals.reject_booking(actor=coord, booking=b, reason="  ")
    b.refresh_from_db()
    assert b.status == S.PENDING and not BookingApproval.objects.exists()
    approvals.reject_booking(actor=coord, booking=b, reason="Room reserved for exams")
    b.refresh_from_db()
    assert b.status == S.REJECTED
    assert BookingApproval.objects.get().comment == "Room reserved for exams"
    assert b.history.last().comment == "Room reserved for exams"


def test_rejected_booking_does_not_block_and_is_terminal(room, requester, coord):
    b = pending(requester, room)
    approvals.reject_booking(actor=coord, booking=b, reason="no")
    room.rule.approval_mode = "AUTO"
    room.rule.save()
    assert bookings.create_booking(actor=requester, resource=room, start=at(MON, "10:00"),
                                   end=at(MON, "11:00"), data=DATA).status == S.CONFIRMED  # fmt: skip
    with pytest.raises(BookingError):
        approvals.approve_booking(actor=coord, booking=b)


# --- approval-time re-checks -------------------------------------------------------------------
def test_second_approval_of_same_slot_conflicts_and_is_not_recorded(room, requester, coord):
    other = mkuser("other", roles.NORMAL_USER)
    first, second = pending(requester, room), pending(other, room, "10:30", "11:30")
    approvals.approve_booking(actor=coord, booking=first)
    with pytest.raises(BookingConflict):
        approvals.approve_booking(actor=coord, booking=second)
    second.refresh_from_db()
    assert second.status == S.PENDING  # stays pending: approver can reject or requester can move it
    assert BookingApproval.objects.count() == 1
    assert not AuditLog.objects.filter(action="booking.approved", object_id=str(second.pk)).exists()


def test_approval_checks_blocks_added_after_the_request(room, requester, coord, admin):
    b = pending(requester, room)
    bookings.create_resource_block(actor=admin, resource=room, start=at(MON, "09:00"), end=at(MON, "12:00"),
                                   reason="Repairs", block_type="MAINTENANCE")  # fmt: skip
    with pytest.raises(BookingConflict):
        approvals.approve_booking(actor=coord, booking=b)


def test_approval_rechecks_operating_hours(room, requester, coord):
    b = pending(requester, room)
    room.schedules.all().delete()  # the resource was closed after the request
    with pytest.raises(BookingError):
        approvals.approve_booking(actor=coord, booking=b)


def test_cannot_approve_after_start(room, requester, coord):
    b = pending(requester, room)
    from datetime import timedelta

    from django.utils import timezone

    started = timezone.now() - timedelta(hours=1)
    Booking.objects.filter(pk=b.pk).update(start_at=started, reserved_start_at=started)
    b.refresh_from_db()
    with pytest.raises(BookingError):
        approvals.approve_booking(actor=coord, booking=b)


def test_approval_ignores_notice_period_but_not_past(requester, coord):
    r = mkresource("NOTICE", approval="REQUIRED", minimum_notice_minutes=60 * 24 * 365 * 10)
    r.coordinator_links.create(user=coord)
    # request is created well within the notice rule? it would be refused at creation, so craft directly
    b = Booking.objects.create(resource=r, requester=requester, title="t", start_at=at(MON, "10:00"),
                               end_at=at(MON, "11:00"), reserved_start_at=at(MON, "10:00"),
                               reserved_end_at=at(MON, "11:00"))  # fmt: skip
    assert approvals.approve_booking(actor=coord, booking=b).status == S.CONFIRMED


def test_approval_refreshes_reserved_interval_with_current_buffers(room, requester, coord):
    b = pending(requester, room)
    room.rule.buffer_after_minutes = 30
    room.rule.save()
    b = approvals.approve_booking(actor=coord, booking=b)
    assert b.reserved_end_at == at(MON, "11:30")


def test_approved_booking_blocks_new_requests(room, requester, coord):
    approvals.approve_booking(actor=coord, booking=pending(requester, room))
    other = mkuser("other", roles.NORMAL_USER)
    with pytest.raises(BookingConflict):
        pending(other, room, "10:30", "11:30")


def test_reschedule_after_approval_returns_to_pending_and_can_be_decided_again(room, requester, coord):
    b = approvals.approve_booking(actor=coord, booking=pending(requester, room))
    b = bookings.update_booking(
        actor=requester, booking=b, start=at(MON, "14:00"), end=at(MON, "15:00"), data=DATA
    )
    assert b.status == S.PENDING
    assert approvals.approve_booking(actor=coord, booking=b).status == S.CONFIRMED
    assert BookingApproval.objects.filter(booking=b).count() == 2  # full decision history kept


def test_db_requires_reason_for_rejection(room, requester, coord):
    from django.db import IntegrityError, transaction

    b = pending(requester, room)
    with pytest.raises(IntegrityError), transaction.atomic():
        BookingApproval.objects.create(booking=b, approver=coord, decision="REJECTED", comment="")


# --- audit -------------------------------------------------------------------------------------
def test_decisions_and_lifecycle_are_audited(room, requester, coord):
    b = pending(requester, room)
    approvals.approve_booking(actor=coord, booking=b, comment="fine")
    bookings.cancel_booking(actor=coord, booking=b, reason="emergency")
    log = {e.action: e for e in AuditLog.objects.filter(object_type="booking", object_id=str(b.pk))}
    assert set(log) >= {"booking.created", "booking.approved", "booking.cancelled"}
    assert log["booking.approved"].actor == coord and log["booking.approved"].reason == "fine"
    assert log["booking.cancelled"].is_override and log["booking.cancelled"].reason == "emergency"
    assert not log["booking.created"].is_override


def test_failed_approval_leaves_no_audit_or_approval(room, requester, coord):
    first, second = pending(requester, room), pending(mkuser("o", roles.NORMAL_USER), room)
    approvals.approve_booking(actor=coord, booking=first)
    n = AuditLog.objects.count()
    with pytest.raises(BookingConflict):
        approvals.approve_booking(actor=coord, booking=second)
    assert AuditLog.objects.count() == n  # rolled back with the transaction


def test_on_behalf_and_block_actions_audited(room, admin, requester):
    room.rule.allow_booking_on_behalf = True
    room.rule.save()
    assistant = mkuser("assistant", perms=["book_on_behalf"])
    bookings.create_booking(actor=assistant, resource=room, start=at(MON, "10:00"), end=at(MON, "11:00"),
                            data=DATA, beneficiary=requester, on_behalf_reason="travelling")  # fmt: skip
    bl = bookings.create_resource_block(actor=admin, resource=room, start=at(MON, "13:00"), end=at(MON, "14:00"),
                                        reason="Cleaning", block_type="CLEANING")  # fmt: skip
    bookings.deactivate_resource_block(actor=admin, block=bl)
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {"booking.on_behalf", "block.created", "block.removed"} <= actions
    assert AuditLog.objects.get(action="booking.on_behalf").reason == "travelling"


def test_block_cancelling_bookings_audits_each_as_override(room, admin, requester, coord):
    b = approvals.approve_booking(actor=coord, booking=pending(requester, room))
    bookings.create_resource_block(actor=admin, resource=room, start=at(MON, "09:00"), end=at(MON, "12:00"),
                                   reason="Paint", block_type="MAINTENANCE", cancel_conflicting_bookings=True)  # fmt: skip
    e = AuditLog.objects.get(action="booking.cancelled", object_id=str(b.pk))
    assert e.is_override and e.actor == admin


def test_audit_scrubs_secrets(db):
    from apps.audit import services as audit

    e = audit.record(actor=None, action="x", object_type="t", object_id="1", summary="s",
                     after={"password": "hunter2", "nested": {"api_key": "k", "ok": 1}, "session_id": "z", "name": "n"})  # fmt: skip
    assert e.after_data == {"nested": {"ok": 1}, "name": "n"}


def test_audit_log_has_no_modify_permissions_or_admin_edit(db, client):
    from django.contrib.auth.models import Permission

    assert not Permission.objects.filter(content_type__app_label="audit", codename__in=[
        "add_auditlog", "change_auditlog", "delete_auditlog"]).exists()  # fmt: skip
    from django.contrib import admin

    ma = admin.site._registry[AuditLog]
    assert (
        not ma.has_change_permission(None)
        and not ma.has_delete_permission(None)
        and not ma.has_add_permission(None)
    )


# --- views -------------------------------------------------------------------------------------
def test_inbox_shows_only_what_the_user_may_decide(client, room, requester, coord):
    mine = pending(requester, room)
    other_room = mkresource("OTHER", approval="REQUIRED")
    theirs = pending(requester, other_room)
    client.force_login(coord)
    page = client.get(reverse("approval_inbox")).context["page"]
    assert [b.pk for b in page] == [mine.pk]
    client.force_login(mkuser("radmin", roles.RESOURCE_ADMIN))
    assert {b.pk for b in client.get(reverse("approval_inbox")).context["page"]} == {mine.pk, theirs.pk}


def test_inbox_requires_approver_permission(client, requester):
    client.force_login(requester)
    assert client.get(reverse("approval_inbox")).status_code == 403
    assert client.get(reverse("approval_history")).status_code == 403
    client.logout()
    assert client.get(reverse("approval_inbox")).status_code == 302


def test_inbox_flags_conflicting_requests_and_disables_approve(client, room, requester, coord):
    first = pending(requester, room)
    second = pending(mkuser("o", roles.NORMAL_USER), room, "10:30", "11:30")
    approvals.approve_booking(actor=coord, booking=first)
    client.force_login(coord)
    page = client.get(reverse("approval_inbox")).context["page"]
    (b,) = list(page)
    assert b.pk == second.pk and "Overlaps a confirmed booking." in b.problems


def test_approve_via_htmx_returns_row_fragment(client, room, requester, coord):
    b = pending(requester, room)
    client.force_login(coord)
    r = client.post(reverse("approval_approve", args=[b.reference]), HTTP_HX_REQUEST="true")
    assert r.status_code == 200 and b"<html" not in r.content and b"confirmed" in r.content
    b.refresh_from_db()
    assert b.status == S.CONFIRMED


def test_approve_non_htmx_redirects_with_message(client, room, requester, coord):
    b = pending(requester, room)
    client.force_login(coord)
    r = client.post(reverse("approval_approve", args=[b.reference]))
    assert r.status_code == 302 and r.url == reverse("approval_inbox")


def test_conflict_at_approval_is_reported_not_500(client, room, requester, coord):
    first = pending(requester, room)
    second = pending(mkuser("o", roles.NORMAL_USER), room)
    approvals.approve_booking(actor=coord, booking=first)
    client.force_login(coord)
    r = client.post(reverse("approval_approve", args=[second.reference]), HTTP_HX_REQUEST="true")
    assert r.status_code == 200 and b"no longer available" in r.content
    second.refresh_from_db()
    assert second.status == S.PENDING


def test_reject_view_requires_reason(client, room, requester, coord):
    b = pending(requester, room)
    client.force_login(coord)
    r = client.post(reverse("approval_reject", args=[b.reference]), {"reason": ""}, HTTP_HX_REQUEST="true")
    assert b"reason is required" in r.content
    b.refresh_from_db()
    assert b.status == S.PENDING
    client.post(reverse("approval_reject", args=[b.reference]), {"reason": "Not available"})
    b.refresh_from_db()
    assert b.status == S.REJECTED


def test_decision_endpoints_are_idor_safe_and_post_only(client, room, requester):
    b = pending(requester, room)
    outsider = mkuser("outsider", roles.COORDINATOR)
    client.force_login(outsider)
    assert client.post(reverse("approval_approve", args=[b.reference])).status_code == 403
    assert client.post(reverse("approval_reject", args=[b.reference]), {"reason": "x"}).status_code == 403
    client.force_login(requester)
    assert client.post(reverse("approval_approve", args=[b.reference])).status_code == 403
    assert client.get(reverse("approval_approve", args=[b.reference])).status_code == 405
    b.refresh_from_db()
    assert b.status == S.PENDING


def test_requester_sees_decision_and_reason_on_booking_page(client, room, requester, coord):
    b = pending(requester, room)
    approvals.reject_booking(actor=coord, booking=b, reason="Exams that week")
    client.force_login(requester)
    html = client.get(reverse("booking_detail", args=[b.reference])).content.decode()
    assert "Exams that week" in html and "Rejected" in html


def test_history_scoped_to_user(client, room, requester, coord, admin):
    approvals.approve_booking(actor=coord, booking=pending(requester, room))
    other_room = mkresource("OTHER", approval="REQUIRED")
    approvals.approve_booking(actor=admin, booking=pending(requester, other_room))
    client.force_login(coord)
    assert len(client.get(reverse("approval_history")).context["page"]) == 1
    client.force_login(admin)
    assert len(client.get(reverse("approval_history")).context["page"]) == 2


def test_audit_page_permissions_and_filters(client, room, requester, coord, admin):
    approvals.approve_booking(actor=coord, booking=pending(requester, room))
    client.force_login(requester)
    assert client.get(reverse("audit_list")).status_code == 403
    client.force_login(coord)
    assert client.get(reverse("audit_list")).status_code == 403  # coordinators do not read the audit log
    client.force_login(admin)
    r = client.get(reverse("audit_list"), {"action": "booking.approved"})
    assert r.status_code == 200 and [e.action for e in r.context["page"]] == ["booking.approved"]
    assert len(client.get(reverse("audit_list"), {"actor": "coord"}).context["page"]) == 1


def test_nav_shows_approvals_only_to_approvers(client, room, requester, coord):
    client.force_login(requester)
    assert "Approvals" not in client.get(reverse("dashboard")).content.decode()
    client.force_login(coord)
    assert "Approvals" in client.get(reverse("dashboard")).content.decode()


def test_manager_booking_skips_approval(room, requester, admin):
    assert pending(requester, room).status == "PENDING"
    assert pending(admin, room, "12:00", "13:00").status == "CONFIRMED"


def test_multi_day_request_is_decided_as_a_whole(room, requester, coord):
    from datetime import date

    made = bookings.create_booking_series(
        actor=requester, resource=room, first_day=date(2030, 1, 7), last_day=date(2030, 1, 11),
        start_time=at(MON, "10:00").time(), end_time=at(MON, "11:00").time(), data=DATA,
    )  # fmt: skip
    assert {b.status for b in made} == {"PENDING"} and len(made) == 5
    approvals.approve_booking(actor=coord, booking=made[2])
    days = Booking.objects.filter(series=made[0].series)
    assert {b.status for b in days} == {"CONFIRMED"}
