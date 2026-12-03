import pytest

from apps.accounts import roles
from apps.bookings import services
from apps.bookings.tests.conftest import DATA, MON, at, mkresource, mkuser


@pytest.fixture
def room(db):
    return mkresource("APPR", approval="REQUIRED")


@pytest.fixture
def requester(db):
    return mkuser("req", roles.NORMAL_USER)


@pytest.fixture
def coord(room):
    u = mkuser("coord", roles.COORDINATOR)
    room.coordinator_links.create(user=u)
    return u


@pytest.fixture
def admin(db):
    return mkuser("radmin", roles.RESOURCE_ADMIN)


def pending(user, room, s="10:00", e="11:00"):
    return services.create_booking(actor=user, resource=room, start=at(MON, s), end=at(MON, e), data=DATA)
