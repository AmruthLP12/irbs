"""Database-level guarantees. PostgreSQL only: SQLite/MySQL cannot enforce exclusion constraints.
Run with: DATABASE_URL=postgres:///irbs_test uv run pytest apps/bookings/tests/test_postgres.py"""

import threading

import pytest
from django.db import IntegrityError, connection, connections, transaction

from apps.accounts import roles
from apps.bookings import services
from apps.bookings.exceptions import BookingError
from apps.bookings.models import Booking, ResourceBlock

from .conftest import DATA, MON, at, mkresource, mkuser

pytestmark = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="PostgreSQL exclusion constraints required"
)
S = Booking.Status


def raw(resource, user, s, e, status=S.CONFIRMED, rs=None, re=None):
    return Booking.objects.create(
        resource=resource, requester=user, title="t", start_at=at(MON, s), end_at=at(MON, e),
        reserved_start_at=at(MON, rs or s), reserved_end_at=at(MON, re or e), status=status,
    )  # fmt: skip


@pytest.mark.django_db
def test_constraint_rejects_overlapping_confirmed(alice, room):
    raw(room, alice, "10:00", "11:00")
    with pytest.raises(IntegrityError), transaction.atomic():
        raw(room, alice, "10:30", "11:30")


@pytest.mark.django_db
def test_constraint_allows_adjacent_other_resource_pending_and_cancelled(alice, room):
    first = raw(room, alice, "10:00", "11:00")
    raw(room, alice, "11:00", "12:00")  # adjacent
    raw(mkresource("OTHER"), alice, "10:00", "11:00")  # different resource
    raw(room, alice, "10:00", "11:00", status=S.PENDING)  # pending never blocks
    raw(room, alice, "10:00", "11:00", status=S.CANCELLED)
    raw(room, alice, "10:00", "11:00", status=S.REJECTED)
    first.status = S.CANCELLED  # cancelling releases the interval
    first.save()
    raw(room, alice, "10:15", "10:45")


@pytest.mark.django_db
def test_constraint_uses_reserved_interval_with_buffer(alice, room):
    raw(room, alice, "10:00", "11:00", re="11:30")
    with pytest.raises(IntegrityError), transaction.atomic():
        raw(room, alice, "11:15", "12:00")  # visible times don't overlap; reserved ones do
    raw(room, alice, "11:30", "12:00")


@pytest.mark.django_db
def test_constraint_blocks_confirming_a_pending_booking_into_occupied_slot(alice, bob, room):
    raw(room, alice, "10:00", "11:00")
    pending = raw(room, bob, "10:30", "11:30", status=S.PENDING)
    pending.status = S.CONFIRMED  # what an approval would do
    with pytest.raises(IntegrityError), transaction.atomic():
        pending.save()


@pytest.mark.django_db
def test_constraint_rejects_overlapping_active_blocks(room):
    ResourceBlock.objects.create(
        resource=room, start_at=at(MON, "10:00"), end_at=at(MON, "12:00"), reason="a"
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        ResourceBlock.objects.create(
            resource=room, start_at=at(MON, "11:00"), end_at=at(MON, "13:00"), reason="b"
        )
    ResourceBlock.objects.create(
        resource=room, start_at=at(MON, "12:00"), end_at=at(MON, "13:00"), reason="c"
    )


@pytest.mark.django_db
def test_service_translates_exclusion_violation_into_friendly_conflict(alice, bob, room, monkeypatch):
    raw(room, alice, "10:00", "11:00")
    monkeypatch.setattr(services, "_ensure_free", lambda *a, **k: None)  # skip pre-check: DB is the last line
    with pytest.raises(BookingError) as e:
        services.create_booking(
            actor=bob, resource=room, start=at(MON, "10:30"), end=at(MON, "11:30"), data=DATA
        )
    assert "just taken" in e.value.messages[0]


# --- real concurrency -------------------------------------------------------------------------
def run_parallel(jobs):
    """Run callables simultaneously (barrier-aligned). Returns a list of 'ok' | exception."""
    barrier, results = threading.Barrier(len(jobs)), [None] * len(jobs)

    def worker(i, job):
        try:
            barrier.wait(timeout=10)
            job()
            results[i] = "ok"
        except Exception as e:  # noqa: BLE001
            results[i] = e
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(i, j)) for i, j in enumerate(jobs)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    return results


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("n", [2, 8])
def test_concurrent_overlapping_requests_exactly_one_wins(room, n):
    users = [mkuser(f"u{i}") for i in range(n)]

    def job(u):
        return lambda: services.create_booking(
            actor=u, resource=room, start=at(MON, "10:00"), end=at(MON, "11:00"), data=DATA
        )

    results = run_parallel([job(u) for u in users])
    assert results.count("ok") == 1, results
    assert all(isinstance(r, BookingError) for r in results if r != "ok"), results
    assert Booking.objects.filter(status=S.CONFIRMED).count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_adjacent_requests_all_succeed(room):
    users = [mkuser(f"u{i}") for i in range(4)]
    slots = [("09:00", "10:00"), ("10:00", "11:00"), ("11:00", "12:00"), ("12:00", "13:00")]
    jobs = [
        (lambda u=u, s=s, e=e: services.create_booking(
            actor=u, resource=room, start=at(MON, s), end=at(MON, e), data=DATA))
        for u, (s, e) in zip(users, slots, strict=True)
    ]  # fmt: skip
    assert run_parallel(jobs) == ["ok"] * 4


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("round_", range(5))
def test_concurrent_booking_and_block_never_both_win(room, round_):
    """Bookings and blocks have no shared constraint; the resource-row lock protocol must hold."""
    admin, user = mkuser("radmin", roles.RESOURCE_ADMIN), mkuser("u")

    def make_booking():
        services.create_booking(
            actor=user, resource=room, start=at(MON, "10:00"), end=at(MON, "11:00"), data=DATA
        )

    def make_block():
        services.create_resource_block(actor=admin, resource=room, start=at(MON, "10:30"),
                                       end=at(MON, "12:00"), reason="x", block_type="OTHER")  # fmt: skip

    results = run_parallel([make_booking, make_block])
    assert results.count("ok") == 1, results  # the loser was told about the conflict
    booked = Booking.objects.filter(status=S.CONFIRMED).count()
    blocked = ResourceBlock.objects.filter(is_active=True).count()
    assert booked + blocked == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_reschedules_into_same_slot_one_wins(room):
    a, b = mkuser("a"), mkuser("b")
    ba = services.create_booking(
        actor=a, resource=room, start=at(MON, "09:00"), end=at(MON, "10:00"), data=DATA
    )
    bb = services.create_booking(
        actor=b, resource=room, start=at(MON, "13:00"), end=at(MON, "14:00"), data=DATA
    )

    def move(user, booking):
        return lambda: services.update_booking(actor=user, booking=booking, start=at(MON, "11:00"),
                                               end=at(MON, "12:00"), data=DATA)  # fmt: skip

    results = run_parallel([move(a, ba), move(b, bb)])
    assert results.count("ok") == 1, results
    assert Booking.objects.filter(start_at=at(MON, "11:00")).count() == 1
