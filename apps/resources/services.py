"""Resource business operations and object-level permission helpers."""

from datetime import time

from django.conf import settings
from django.db import transaction

from .models import ResourceBookingRule, ResourceCoordinatorAssignment, ResourceSchedule


# --- permissions -----------------------------------------------------------------------
def can_manage_resources(user):
    return user.is_authenticated and user.has_perm("resources.manage_resource")


def is_coordinator(user, resource):
    return user.is_authenticated and resource.coordinator_links.filter(user=user).exists()


def can_view_resource(user, resource):
    if not user.is_authenticated:
        return False
    return resource.is_active or can_manage_resources(user) or is_coordinator(user, resource)


def can_edit_schedule(user, resource):
    return can_manage_resources(user) or (
        user.has_perm("resources.manage_resource_schedule") and is_coordinator(user, resource)
    )


def can_edit_rules(user, resource):
    return can_manage_resources(user) or (
        user.has_perm("resources.manage_resource_rules") and is_coordinator(user, resource)
    )


# --- operations ------------------------------------------------------------------------
def sync_coordinators(resource, users):
    wanted = {u.pk for u in users}
    resource.coordinator_links.exclude(user_id__in=wanted).delete()
    have = set(resource.coordinator_links.values_list("user_id", flat=True))
    ResourceCoordinatorAssignment.objects.bulk_create(
        ResourceCoordinatorAssignment(resource=resource, user_id=pk) for pk in wanted - have
    )


@transaction.atomic
def save_resource(*, actor, form):
    """Create or update a resource from a validated ResourceForm.
    New resources get a default booking rule and default opening hours."""
    creating = form.instance.pk is None
    resource = form.save(commit=False)
    if creating:
        resource.created_by = actor
    resource.save()
    form.save_m2m()
    sync_coordinators(resource, form.cleaned_data["coordinator_users"])
    if creating:
        ResourceBookingRule.objects.create(resource=resource)
        opens, closes = (time.fromisoformat(t) for t in settings.DEFAULT_OPENING_HOURS)
        ResourceSchedule.objects.bulk_create(
            ResourceSchedule(resource=resource, weekday=d, opens_at=opens, closes_at=closes)
            for d in settings.DEFAULT_OPENING_WEEKDAYS
        )
    return resource


def operating_hours_for(resource, day):
    """Open intervals [(opens, closes)] for a date. Uses prefetched schedules if present."""
    return sorted((s.opens_at, s.closes_at) for s in resource.schedules.all() if s.applies_on(day))
