"""Approval races. PostgreSQL only (real parallel transactions)."""

import pytest
from django.db import connection

from apps.accounts import roles
from apps.approvals import services as approvals
from apps.approvals.models import BookingApproval
from apps.bookings import services as bookings
from apps.bookings.exceptions import BookingError
from apps.bookings.models import Booking, ResourceBlock
from apps.bookings.tests.conftest import MON, at, mkuser
from apps.bookings.tests.test_postgres import run_parallel

from .conftest import pending

pytestmark = pytest.mark.skipif(connection.vendor != "postgresql", reason="needs PostgreSQL")
S = Booking.Status


@pytest.mark.django_db(transaction=True)
def test_two_approvers_deciding_the_same_request_only_one_succeeds(room, requester, coord):
    second = mkuser("coord2", roles.COORDINATOR)
    room.coordinator_links.create(user=second)
    b = pending(requester, room)
    results = run_parallel(
        [lambda u=u: approvals.approve_booking(actor=u, booking=b) for u in (coord, second)]
    )
    assert results.count("ok") == 1 and all(isinstance(r, BookingError) for r in results if r != "ok"), (
        results
    )
    assert BookingApproval.objects.filter(booking=b).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("n", [2, 6])
def test_concurrent_approvals_of_overlapping_requests_at_most_one_confirmed(room, coord, n):
    reqs = [pending(mkuser(f"r{i}", roles.NORMAL_USER), room, "10:00", "11:00") for i in range(n)]
    results = run_parallel([lambda b=b: approvals.approve_booking(actor=coord, booking=b) for b in reqs])
    assert results.count("ok") == 1, results
    assert Booking.objects.filter(status=S.CONFIRMED).count() == 1
    assert BookingApproval.objects.count() == 1  # losers recorded nothing
    assert Booking.objects.filter(status=S.PENDING).count() == n - 1


@pytest.mark.django_db(transaction=True)
def test_approval_racing_a_block_never_yields_both(room, requester, coord, admin):
    b = pending(requester, room)

    def block():
        bookings.create_resource_block(actor=admin, resource=room, start=at(MON, "10:30"), end=at(MON, "12:00"),
                                       reason="x", block_type="OTHER")  # fmt: skip

    results = run_parallel([lambda: approvals.approve_booking(actor=coord, booking=b), block])
    b.refresh_from_db()
    # Either the approval won (then the block creation was refused), or the block won (approval refused).
    # The one forbidden outcome: a confirmed booking overlapping an active block.
    assert not (b.status == S.CONFIRMED and ResourceBlock.objects.filter(is_active=True).exists()), results
    assert results.count("ok") == 1, results


@pytest.mark.django_db(transaction=True)
def test_approval_racing_cancellation_stays_consistent(room, requester, coord):
    b = pending(requester, room)
    results = run_parallel([
        lambda: approvals.approve_booking(actor=coord, booking=b),
        lambda: bookings.cancel_booking(actor=requester, booking=b, reason="changed mind"),
    ])  # fmt: skip
    b.refresh_from_db()
    assert b.status in (S.CANCELLED, S.CONFIRMED) and all(
        r == "ok" or isinstance(r, Exception) for r in results
    )
    if b.status == S.CONFIRMED:  # approval won, cancel then released it (or failed): history must be coherent
        assert BookingApproval.objects.filter(booking=b).count() == 1
