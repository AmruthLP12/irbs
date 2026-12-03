from datetime import datetime, time, timedelta

import pytest
from django.contrib.auth.models import Group, Permission
from django.utils import timezone

from apps.accounts import roles
from apps.accounts.models import User
from apps.resources.models import Resource, ResourceBookingRule, ResourceCategory, ResourceSchedule

PW = "S3cure-pass-phrase!"
MON = "2030-01-07"  # a Monday, far in the future so notice/advance rules never interfere
TUE = "2030-01-08"


def at(day, hhmm):
    return timezone.make_aware(datetime.fromisoformat(f"{day}T{hhmm}"))


def mkuser(name, *group_names, perms=()):
    u = User.objects.create_user(name, f"{name}@example.org", PW)
    u.groups.set(Group.objects.filter(name__in=group_names))
    for codename in perms:
        u.user_permissions.add(Permission.objects.get(codename=codename))
    return u


def mkresource(code="R1", approval="AUTO", hours=(9, 17), days=(0, 1, 2, 3, 4), category=None, **rule):
    category = category or ResourceCategory.objects.get_or_create(slug="rooms", defaults={"name": "Rooms"})[0]
    r = Resource.objects.create(name=code, code=code, category=category)
    ResourceBookingRule.objects.create(resource=r, approval_mode=approval, **rule)
    for d in days:
        ResourceSchedule.objects.create(
            resource=r, weekday=d, opens_at=time(hours[0]), closes_at=time(hours[1])
        )
    return r


DATA = {"title": "Team meeting", "purpose": "Weekly sync"}


@pytest.fixture
def alice(db):
    return mkuser("alice", roles.NORMAL_USER)


@pytest.fixture
def bob(db):
    return mkuser("bob", roles.NORMAL_USER)


@pytest.fixture
def room(db):
    return mkresource("ROOM")


@pytest.fixture
def approval_room(db):
    return mkresource("APPR", approval="REQUIRED")


__all__ = ["at", "mkuser", "mkresource", "MON", "TUE", "DATA", "PW", "timedelta"]
